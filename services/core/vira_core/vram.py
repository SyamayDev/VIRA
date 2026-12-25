"""Sisa memori kartu grafis NVIDIA, dan pengaturan model yang muat di dalamnya.

Game, emulator, dan penyunting video memakai kartu yang sama dengan VIRA. Kalau sisanya terlalu sempit, Windows memindahkan
isi kartu bolak-balik ke RAM, dan model yang biasanya membaca 1.700 token per detik tinggal 100 (diukur 25 Des 2026, kartu 12 GB).
"""

from __future__ import annotations

import math
import subprocess

import psutil

ROOM = 800  # MB yang sengaja dikosongkan
TIGHT = 600  # sisa di bawah ini berarti Windows sudah mulai memindahkan isinya
LIGHT = {"num_batch": 512, "draft_num_predict": 0}  # tanpa model penebak kata: menulis 30% lebih lambat, hemat sekitar 600 MB

# MB yang terpakai di kartu grafis dengan percakapan 16.384 token: pengaturan biasa, lalu yang hemat.
NEED = {
    "gemma4:12b": (9210, 8590),
    "gemma4:e4b": (5000, 4800),
    "qwen3.5:9b": (7050, 6920),
    "qwen3.5:4b": (4400, 4310),
    "qwen3.5:2b": (3400, 3310),
}


def booking() -> int:
    """MB untuk pendengaran yang belum dimuat, supaya tempatnya tidak dipakai model lebih dulu. Diisi oleh Core."""
    return 0


def free_mb() -> int | None:
    """None kalau tidak ada kartu NVIDIA. Ollama mengatur kartu merek lain dan prosesor sendiri."""
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
                             capture_output=True, timeout=5, creationflags=0x08000000).stdout
        return int(out.split()[0])
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None


def plan(free: int, name: str, size: int, layers: int, squeeze: int = 0) -> dict:
    """Pengaturan Ollama yang muat di sisa memori. Yang tidak muat dihitung prosesor: lebih lambat, tetapi tidak macet.

    size dalam MB. squeeze naik setiap kali perkiraan sebelumnya ternyata masih terlalu besar.
    """
    full, light = NEED.get(name, (size * 1.1 + 1700, size + 1000))
    room = free - ROOM * (1 + squeeze)
    if room >= full:
        return {}
    if room >= light or not layers:
        return dict(LIGHT)
    short = light - room - size * 0.08  # lapisan hasil pindah lebih dulu, besarnya sekitar 8% dari model
    moved = min(layers, 1 + math.ceil(max(0.0, short) / (size / layers)))
    # Tanpa batas, model memakai semua inti prosesor, padahal menulisnya tidak lebih cepat dan suara VIRA jadi terputus-putus.
    return LIGHT | {"num_gpu": layers - moved, "num_thread": max(2, min(4 + moved // 8, (psutil.cpu_count(logical=False) or 4) // 2))}
