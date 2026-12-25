from __future__ import annotations

import asyncio
import platform
import shutil
import sys

import psutil

from . import __version__, paths
from .tools import image
from .tools.base import NO_WINDOW


async def gpu() -> dict | None:
    try:
        p = await asyncio.create_subprocess_exec(
            "nvidia-smi", "--query-gpu=name,memory.total,memory.used,driver_version", "--format=csv,noheader,nounits",
            stdout=asyncio.subprocess.PIPE, creationflags=NO_WINDOW)
        name, total, used, driver = (await asyncio.wait_for(p.communicate(), 5))[0].decode().strip().splitlines()[0].split(", ")
        return {"name": name, "total_gb": round(int(total) / 1024, 1), "used_gb": round(int(used) / 1024, 1), "driver": driver}
    except Exception:
        return None


async def collect(core) -> dict:
    brain = await core.brain.local()
    llm = await brain.status()
    mem = psutil.virtual_memory()
    g = await gpu()
    items = [
        {"name": "Otak (Ollama)", "ok": llm["status"] == "ready", "detail": llm["detail"],
         "help": {"offline": "Buka aplikasi Ollama dari Start Menu.",
                  "missing": f"Jalankan: ollama pull {core.store.value.llm.model}"}.get(llm["status"], "")},
        {"name": "Pendengaran (Whisper)", "ok": core.whisper.installed(),
         "detail": {"cuda": "aktif di GPU", "cpu": "aktif di CPU"}.get(core.whisper.device, "siap dimuat" if core.whisper.installed() else "belum diunduh"),
         "help": "" if core.whisper.installed() else "Jalankan: python scripts/download_models.py stt"},
        {"name": "Suara", "ok": core.speaker.pick(core.store.value.speech.engine, core.net.online) is not None,
         "detail": ", ".join(e["label"] for e in core.speaker.describe() if e["installed"]) or "belum diunduh",
         "help": "" if core.speaker.engines["libra"].installed() else "Suara yang paling natural belum ada. Jalankan: python scripts/download_models.py suara"},
        {"name": "Pembuat gambar", "ok": image.ready(), "detail": "FLUX.2 klein 4B" if image.ready() else "belum diunduh",
         "help": "" if image.ready() else "Jalankan: python scripts/download_models.py gambar"},
        {"name": "Internet", "ok": core.net.online, "detail": "online" if core.net.online else "offline, fitur lokal tetap jalan", "help": ""},
        {"name": "Kartu grafis", "ok": g is not None,
         "detail": f"{g['name']}, VRAM {g['used_gb']} dari {g['total_gb']} GB" if g else "NVIDIA tidak terdeteksi, memakai CPU",
         "help": "Memorinya sempit, jadi modelnya memakai pengaturan hemat. Tutup game atau emulator lalu buka ulang VIRA supaya lebih cepat." if g and brain.fit else ""},
    ]
    return {
        "version": __version__, "items": items, "timings": core.timings,
        "system": f"Windows {platform.version()}, {psutil.cpu_count()} thread, RAM {mem.total / 2**30:.0f} GB, Python {sys.version.split()[0]}, "
                  f"ruang kosong {shutil.disk_usage(paths.ROOT).free / 2**30:.0f} GB",
    }
