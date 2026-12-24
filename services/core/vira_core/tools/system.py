from __future__ import annotations

import asyncio
import ctypes
import datetime as dt
import re

import psutil

from ..music import playing_now
from .base import NO_WINDOW, Blocked, Confirm, Ctx, I, S, ToolError, powershell, tool
from .safepath import guard_write, resolve

_HARI = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]
_BULAN = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus", "September", "Oktober", "November", "Desember"]


def tanggal(now: dt.datetime | None = None) -> str:
    n = now or dt.datetime.now()
    return f"{_HARI[n.weekday()]}, {n.day} {_BULAN[n.month - 1]} {n.year}, jam {n:%H:%M}"


def _volume(change=None) -> dict:
    """Membaca volume, atau mengubahnya kalau change diisi."""
    import comtypes
    from pycaw.pycaw import AudioUtilities

    comtypes.CoInitialize()
    try:
        v = AudioUtilities.GetSpeakers().EndpointVolume
        if change:
            change(v)
        return {"volume": round(v.GetMasterVolumeLevelScalar() * 100), "bisu": bool(v.GetMute())}
    finally:
        comtypes.CoUninitialize()


@tool("system_info", "Melihat keadaan laptop: baterai, volume suara, memori, CPU, GPU, ruang disk, dan internet.", label="Memeriksa keadaan laptop")
async def system_info(ctx: Ctx):
    bat = psutil.sensors_battery()
    mem = psutil.virtual_memory()
    out = {
        "waktu": tanggal(),
        "internet": "online" if ctx.net.online else "offline",
        "ram": f"{mem.percent:.0f}% terpakai dari {mem.total / 2**30:.0f} GB",
        "cpu": f"{await asyncio.to_thread(psutil.cpu_percent, 0.4):.0f}%",
        "disk": {},
    }
    if bat:
        out["baterai"] = f"{bat.percent:.0f}%{', sedang dicas' if bat.power_plugged else ''}"
    try:
        v = await asyncio.to_thread(_volume)
        out["volume"] = f"{v['volume']}%{', sedang dibisukan' if v['bisu'] else ''}"
    except Exception:
        out["volume"] = "tidak terbaca"
    for part in psutil.disk_partitions():
        if "fixed" in part.opts:
            u = psutil.disk_usage(part.mountpoint)
            out["disk"][part.mountpoint] = f"{u.free / 2**30:.0f} GB kosong dari {u.total / 2**30:.0f} GB"
    try:
        p = await asyncio.create_subprocess_exec(
            "nvidia-smi", "--query-gpu=name,memory.used,memory.total,temperature.gpu", "--format=csv,noheader,nounits",
            stdout=asyncio.subprocess.PIPE, creationflags=NO_WINDOW)
        n, used, total, temp = (await asyncio.wait_for(p.communicate(), 5))[0].decode().strip().split(", ")
        out["gpu"] = f"{n}, VRAM {int(used) / 1024:.1f} dari {int(total) / 1024:.0f} GB, {temp} derajat"
    except Exception:
        pass
    return out


@tool("set_volume", "Mengatur volume suara laptop.", {"level": I("0 sampai 100"), "action": S("Atau aksi", enum=["up", "down", "mute", "unmute"])},
      label="Mengatur volume")
async def set_volume(ctx: Ctx, level: int = -1, action: str = ""):
    def change(v):
        if action in ("mute", "unmute"):
            v.SetMute(action == "mute", None)
            return
        now = round(v.GetMasterVolumeLevelScalar() * 100)
        new = level if level >= 0 else now + (10 if action == "up" else -10 if action == "down" else 0)
        v.SetMasterVolumeLevelScalar(max(0, min(100, new)) / 100, None)

    return await asyncio.to_thread(_volume, change)


@tool("set_brightness", "Mengatur kecerahan layar laptop.", {"level": I("0 sampai 100")}, ["level"], label="Mengatur kecerahan layar")
async def set_brightness(ctx: Ctx, level: int):
    n = max(5, min(100, int(level)))
    code, _ = await powershell(
        f"$m=Get-CimInstance -Namespace root/wmi -ClassName WmiMonitorBrightnessMethods -ErrorAction Stop | Select-Object -First 1;"
        f"Invoke-CimMethod -InputObject $m -MethodName WmiSetBrightness -Arguments @{{Timeout=[uint32]1;Brightness=[byte]{n}}} | Out-Null", 15)
    if code:
        raise ToolError("Layar ini tidak bisa diatur kecerahannya lewat Windows")
    return {"kecerahan": n}


_MEDIA = {"play_pause": 0xB3, "next": 0xB0, "previous": 0xB1, "stop": 0xB2}


@tool("media_control", "Mengontrol musik atau video yang sedang diputar.", {"action": S("Aksi", enum=list(_MEDIA))}, ["action"], label="Mengontrol pemutar media")
async def media_control(ctx: Ctx, action: str):
    ctypes.windll.user32.keybd_event(_MEDIA[action], 0, 0, 0)
    ctypes.windll.user32.keybd_event(_MEDIA[action], 0, 2, 0)
    return {"aksi": action}


@tool("now_playing", "Melihat judul lagu atau video yang sedang diputar di laptop.", label="Melihat lagu yang diputar")
async def now_playing(ctx: Ctx):
    try:
        found = await playing_now()
    except Exception as e:
        raise ToolError("Pemutar media Windows tidak bisa dibaca") from e
    return found or {"hasil": "Tidak ada lagu atau video yang sedang diputar"}


# Perintah yang tidak pernah dijalankan, juga dengan persetujuan.
_NEVER = re.compile(
    r"((?<![-\w])format(\.com)?\s+(/\S+\s+)*[a-z]:|\bformat-volume\b|\bdiskpart\b|\bbcdedit\b|\bvssadmin\b|\bcipher\b\s*/w|\bclear-disk\b|\binitialize-disk\b|\bremove-partition\b|"
    r"set-mppreference|add-mppreference|disable-windowsoptionalfeature|netsh\s+advfirewall|set-netfirewallprofile|"
    r"\breg(\.exe)?\s+(delete|add)\s+\"?hk(lm|ey_local)|\btakeown\b|\bicacls\b|-verb\s+runas|\brunas\b|\bsudo\b|"
    r"-enc(odedcommand)?\b|frombase64string|\bmimikatz\b|\bsekurlsa\b|"
    r"\b(remove-item|rm|ri|del|erase|rd|rmdir)\b[^|;&\n]*\s[\"']?([a-z]:\\?|~|\$home|\$env:userprofile|\\|/)[\"']?\s*(\*|-|$|;|\|))", re.I)


def check_command(cmd: str) -> None:
    if _NEVER.search(cmd):
        raise Blocked("Perintah itu bisa merusak sistem atau mematikan perlindungan, jadi tidak aku jalankan")


def _cmd_risk(ctx: Ctx, a: dict) -> Confirm:
    check_command(a["command"])
    where = f"\n\nDi folder: {guard_write(resolve(a['folder']))}" if a.get("folder") else ""
    return Confirm("Jalankan perintah ini?", a["command"] + where)


@tool("run_command", "Menjalankan perintah PowerShell dan membaca hasilnya. Pakai hanya kalau tidak ada alat lain yang cocok.",
      {"command": S("Perintah PowerShell"), "folder": S("Folder kerja")}, ["command"], label="Menjalankan perintah", risk=_cmd_risk, timeout=150, taints=True)
async def run_command(ctx: Ctx, command: str, folder: str = ""):
    check_command(command)
    cwd = guard_write(resolve(folder)) if folder else resolve("documents")
    proc = await asyncio.create_subprocess_exec(
        "powershell.exe", "-NoProfile", "-NonInteractive", "-Command", "[Console]::OutputEncoding=[Text.Encoding]::UTF8;\n" + command,
        cwd=str(cwd), stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT, creationflags=NO_WINDOW)
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), 120)
    except (TimeoutError, asyncio.CancelledError) as e:
        for child in psutil.Process(proc.pid).children(recursive=True) if psutil.pid_exists(proc.pid) else []:
            child.kill()
        proc.kill()
        if isinstance(e, asyncio.CancelledError):
            raise
        raise ToolError("Perintah dihentikan karena lebih dari 2 menit") from e
    return {"kode_keluar": proc.returncode, "hasil": out.decode("utf-8", "replace").strip()[-4000:]}


@tool("wifi", "Memeriksa wifi, menyalakannya, atau membuka pengaturan wifi. Tidak bisa mematikan.",
      {"action": S("Aksi", enum=["status", "turn_on", "open_settings"])}, ["action"], label="Mengatur wifi",
      risk=lambda ctx, a: Confirm("Nyalakan wifi?", "VIRA akan menyalakan radio wifi laptop.") if a["action"] == "turn_on" else None)
async def wifi(ctx: Ctx, action: str):
    import os

    if action == "open_settings":
        await asyncio.to_thread(os.startfile, "ms-settings:network-wifi")
        return {"dibuka": "Pengaturan wifi"}
    from winrt.windows.devices.radios import Radio, RadioAccessStatus, RadioKind, RadioState

    radios = [r for r in await Radio.get_radios_async() if r.kind == RadioKind.WI_FI]
    if not radios:
        raise ToolError("Laptop ini tidak punya wifi yang bisa diatur")
    if action == "turn_on" and radios[0].state != RadioState.ON:
        if await Radio.request_access_async() != RadioAccessStatus.ALLOWED or await radios[0].set_state_async(RadioState.ON) != RadioAccessStatus.ALLOWED:
            raise ToolError("Windows tidak mengizinkan. Coba buka pengaturan wifi")
        for _ in range(12):
            await asyncio.sleep(1)
            if await ctx.net.check():
                break
    return {"radio_wifi": "nyala" if radios[0].state == RadioState.ON else "mati", "internet": "online" if ctx.net.online else "offline"}
