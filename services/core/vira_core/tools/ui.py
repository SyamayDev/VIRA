"""Mengoperasikan jendela lain lewat UI Automation, bukan koordinat mouse."""

from __future__ import annotations

import asyncio
import ctypes
import re
import time
from ctypes import wintypes

from .apps import find_window, focus_or_explain, guard_window
from .base import Blocked, Confirm, Ctx, S, ToolError, tool

_SENSITIVE = re.compile(r"\b(kirim|send|submit|post(ing)?|publish|terbitkan|bayar|pay|beli|buy|order|checkout|transfer|hapus|delete|remove|"
                        r"uninstall|format|reset|setuju|agree|accept|izinkan|allow|sign ?out|keluar akun|confirm|konfirmasi|run as|install|pasang|yes|ya)\b", re.I)
_SHELLS = {"powershell.exe", "pwsh.exe", "cmd.exe", "windowsterminal.exe", "conhost.exe", "openconsole.exe", "wt.exe", "bash.exe", "mintty.exe",
           "regedit.exe", "mmc.exe", "code.exe", "wsl.exe"}


def _target_window(ctx: Ctx, name: str) -> dict:
    import psutil
    import win32gui
    import win32process

    if name:
        w = find_window(name)
        if not w:
            raise ToolError(f"Tidak ada jendela '{name}' yang terbuka")
        return guard_window(w)
    h = ctx.last_window
    if not h or not win32gui.IsWindow(h):
        raise ToolError("Tidak jelas jendela mana. Sebutkan nama aplikasinya")
    pid = win32process.GetWindowThreadProcessId(h)[1]
    return guard_window({"hwnd": h, "title": win32gui.GetWindowText(h), "exe": psutil.Process(pid).name()})


def _is_shell(w: dict) -> bool:
    import win32gui

    return w["exe"].lower() in _SHELLS or (win32gui.GetClassName(w["hwnd"]) == "#32770" and w["exe"].lower() == "explorer.exe")


class _KI(ctypes.Structure):
    _fields_ = [("vk", wintypes.WORD), ("scan", wintypes.WORD), ("flags", wintypes.DWORD), ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]


class _INPUT(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [("ki", _KI), ("pad", ctypes.c_byte * 32)]

    _fields_ = [("type", wintypes.DWORD), ("u", _U)]


def _send(vk: int = 0, scan: int = 0, flags: int = 0) -> None:
    inp = _INPUT(type=1)
    inp.u.ki = _KI(vk, scan, flags, 0, 0)
    ctypes.windll.user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(_INPUT))


def type_unicode(text: str, hwnd: int) -> int:
    import win32gui

    units = text.replace("\r\n", "\n").encode("utf-16-le")
    sent = 0
    for i in range(0, len(units), 2):
        if i % 40 == 0 and win32gui.GetForegroundWindow() != hwnd:
            raise ToolError(f"Jendelanya berpindah, jadi aku berhenti mengetik setelah {sent} huruf")
        code = int.from_bytes(units[i:i + 2], "little")
        if code == 10:
            _send(vk=0x0D)
            _send(vk=0x0D, flags=2)
        else:
            _send(scan=code, flags=4)
            _send(scan=code, flags=6)
        sent += 1
        time.sleep(0.004)
    return sent


def _focused_password() -> bool:
    import uiautomation as auto

    with auto.UIAutomationInitializerInThread():
        c = auto.GetFocusedControl()
        return bool(c and c.Element.CurrentIsPassword)


def _type_risk(ctx: Ctx, a: dict) -> Confirm | None:
    w = _target_window(ctx, a.get("window", ""))
    if _is_shell(w) or ctx.turn.tainted or ctx.settings.value.control.careful:
        return Confirm(f"Ketik di {w['title'][:50]}?", a["text"][:600])
    return None


@tool("type_text", "Mengetik teks di jendela aplikasi yang sedang dipakai.", {"text": S("Teks yang diketik"), "window": S("Nama aplikasi tujuan")}, ["text"],
      label="Mengetik teks", risk=_type_risk, timeout=120)
async def type_text(ctx: Ctx, text: str, window: str = ""):
    w = _target_window(ctx, window)

    def work():
        focus_or_explain(w)
        if _focused_password():
            raise Blocked("Itu kolom kata sandi. Silakan ketik sendiri ya")
        return type_unicode(text, w["hwnd"])

    return {"diketik": await asyncio.to_thread(work), "di": w["title"][:90]}


_KEYS = {"enter": 0x0D, "tab": 9, "esc": 0x1B, "escape": 0x1B, "backspace": 8, "delete": 0x2E, "space": 0x20, "up": 0x26, "down": 0x28,
         "left": 0x25, "right": 0x27, "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22, "ctrl": 0x11, "control": 0x11,
         "alt": 0x12, "shift": 0x10, "win": 0x5B, **{f"f{i}": 0x6F + i for i in range(1, 13)},
         "=": 0xBB, "+": 0xBB, "-": 0xBD, ",": 0xBC, ".": 0xBE, "/": 0xBF}


def parse_keys(keys: str) -> list[int]:
    out = []
    for k in re.split(r"\s*\+\s*", keys.strip().lower()):
        if k in _KEYS:
            out.append(_KEYS[k])
        elif len(k) == 1 and k.isalnum():
            out.append(ord(k.upper()))
        else:
            raise ToolError(f"Tombol '{k}' tidak dikenal")
    if 0x5B in out and any(chr(v) in "RX" for v in out if v != 0x5B):
        raise Blocked("Pintasan itu membuka jalur perintah sistem")
    return out


def _keys_risk(ctx: Ctx, a: dict) -> Confirm | None:
    vks = parse_keys(a["keys"])
    w = _target_window(ctx, a.get("window", ""))
    risky = _is_shell(w) or ctx.turn.tainted or ctx.settings.value.control.careful or 0x2E in vks or (0x0D in vks and 0x11 in vks)
    return Confirm(f"Tekan {a['keys']} di {w['title'][:50]}?") if risky else None


@tool("press_keys", "Menekan tombol atau pintasan keyboard di jendela aplikasi, misalnya ctrl+s.", {"keys": S("Contoh: ctrl+s, enter, alt+tab"), "window": S("Nama aplikasi tujuan")}, ["keys"],
      label=lambda a: f"Menekan {a['keys']}", risk=_keys_risk)
async def press_keys(ctx: Ctx, keys: str, window: str = ""):
    vks, w = parse_keys(keys), _target_window(ctx, window)

    def work():
        focus_or_explain(w)
        for v in vks:
            _send(vk=v)
        for v in reversed(vks):
            _send(vk=v, flags=2)

    await asyncio.to_thread(work)
    return {"ditekan": keys, "di": w["title"][:90]}


_CLICKABLE = {"ButtonControl", "HyperlinkControl", "MenuItemControl", "TabItemControl", "ListItemControl", "CheckBoxControl", "RadioButtonControl",
              "EditControl", "ComboBoxControl", "TreeItemControl", "SplitButtonControl"}


def _scan(hwnd: int, limit: int = 1500, seconds: float = 6):
    import uiautomation as auto

    stop = time.monotonic() + seconds
    for seen, (c, _) in enumerate(auto.WalkControl(auto.ControlFromHandle(hwnd), maxDepth=22), 1):
        if seen > limit or time.monotonic() > stop:
            return
        if c.ControlTypeName in _CLICKABLE and c.Name.strip() and not c.IsOffscreen:
            yield c


@tool("list_ui", "Melihat tombol, tautan, dan kolom yang ada di jendela aplikasi, sebelum menekan salah satunya.", {"window": S("Nama aplikasi")},
      label="Membaca tampilan aplikasi", taints=True)
async def list_ui(ctx: Ctx, window: str = ""):
    w = _target_window(ctx, window)

    def work():
        import uiautomation as auto

        with auto.UIAutomationInitializerInThread():
            return list(dict.fromkeys(f"{c.Name.strip()[:70]} ({c.ControlTypeName.removesuffix('Control')})" for c in _scan(w["hwnd"])))

    return {"jendela": w["title"][:90], "kontrol": (await asyncio.to_thread(work))[:90]}


def _click_risk(ctx: Ctx, a: dict) -> Confirm | None:
    w = _target_window(ctx, a.get("window", ""))
    asked = a["name"].lower() in ctx.turn.user_text.lower()
    if _SENSITIVE.search(a["name"]) or ctx.settings.value.control.careful or (ctx.turn.tainted and not asked):
        return Confirm(f"Tekan \"{a['name']}\"?", f"Di jendela {w['title'][:80]}")
    return None


@tool("click_ui", "Menekan tombol, menu, atau tautan di jendela aplikasi berdasarkan tulisannya.", {"name": S("Tulisan pada tombol"), "window": S("Nama aplikasi")}, ["name"],
      label=lambda a: f"Menekan \"{a['name']}\"", risk=_click_risk)
async def click_ui(ctx: Ctx, name: str, window: str = ""):
    w = _target_window(ctx, window)

    def work():
        import uiautomation as auto

        with auto.UIAutomationInitializerInThread():
            focus_or_explain(w)
            q = re.sub(r"\s*\(\w+\)$", "", name).strip().lower()
            items = list(_scan(w["hwnd"]))
            hit = next((c for c in items if c.Name.strip().lower() == q), None) or next((c for c in items if q in c.Name.lower()), None)
            if not hit:
                raise ToolError(f"Tombol '{name}' tidak ada di jendela itu")
            if _SENSITIVE.search(hit.Name) and not _SENSITIVE.search(name):
                raise ToolError(f"Tombol yang cocok bertuliskan '{hit.Name[:60]}'. Sebutkan nama lengkapnya")
            pattern = hit.GetPattern(auto.PatternId.InvokePattern)
            if pattern:
                pattern.Invoke()
            else:
                hit.Click(simulateMove=False)
            return hit.Name

    return {"ditekan": (await asyncio.to_thread(work))[:90], "di": w["title"][:90]}
