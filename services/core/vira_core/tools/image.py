"""Pembuatan gambar lokal lewat stable-diffusion.cpp dan FLUX.2 klein 4B."""

from __future__ import annotations

import asyncio
import os
import random
import re
import time
from pathlib import Path

from .. import paths
from .base import NO_WINDOW, Ctx, S, ToolError, tool
from .safepath import guard_write, resolve

SIZES = {"square": (1024, 1024), "landscape": (1216, 832), "portrait": (832, 1216)}
_lock = asyncio.Lock()


def engine() -> dict[str, Path]:
    d = paths.MODELS / "image"
    exe = next((p for n in ("sd-cli.exe", "sd.exe") for p in (paths.BIN / "sdcpp").glob(n)), paths.BIN / "sdcpp" / "sd-cli.exe")
    return {"exe": exe, "model": d / "flux-2-klein-4b-Q4_0.gguf", "llm": d / "Qwen3-4B-Q4_K_M.gguf", "vae": d / "flux2-vae.safetensors"}


def ready() -> bool:
    return all(p.exists() for p in engine().values())


def command(prompt: str, out: Path, size: tuple[int, int], seed: int) -> list[str]:
    e = engine()
    return [
        str(e["exe"]), "--diffusion-model", str(e["model"]), "--llm", str(e["llm"]), "--vae", str(e["vae"]),
        "-p", prompt, "-o", str(out), "-W", str(size[0]), "-H", str(size[1]), "--steps", "4", "--cfg-scale", "1.0",
        "--seed", str(seed), "--offload-to-cpu", "--attn-type", "off,diffusion=flash",
    ]


@tool("create_image", "Membuat gambar baru dari deskripsi dan menyimpannya. Berjalan di laptop, tanpa internet.",
      {"prompt": S("Deskripsi gambar yang rinci dalam bahasa Inggris: subjek, gaya, cahaya, suasana"),
       "folder": S("Folder penyimpanan. Kosong berarti Downloads"), "filename": S("Nama file singkat"),
       "shape": S("Bentuk gambar", enum=list(SIZES))}, ["prompt"],
      label="Membuat gambar", timeout=420)
async def create_image(ctx: Ctx, prompt: str, folder: str = "", filename: str = "", shape: str = "landscape"):
    if not ready():
        raise ToolError("Model gambar belum terpasang. Jalankan scripts/setup.ps1 untuk mengunduhnya")
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", filename.removesuffix(".png").removesuffix(".jpg")).strip()[:80] or time.strftime("VIRA %Y-%m-%d %H.%M.%S")
    dest = guard_write(resolve(folder or "downloads", "downloads") / f"{stem}.png")
    n = 2
    while dest.exists():
        dest = dest.with_name(f"{stem} ({n}).png")
        n += 1
    tmp = paths.DATA / f"gambar-{os.getpid()}-{int(time.time() * 1000)}.png"
    async with _lock:
        await ctx.release_gpu()
        t = time.perf_counter()
        proc = await asyncio.create_subprocess_exec(
            *command(prompt[:1500], tmp, SIZES[shape], random.randrange(2**31)), stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT, creationflags=NO_WINDOW)
        try:
            out, _ = await proc.communicate()
        except asyncio.CancelledError:
            proc.kill()
            tmp.unlink(missing_ok=True)
            raise
        if proc.returncode or not tmp.exists():
            tail = out.decode("utf-8", "replace")[-300:]
            raise ToolError("Memori GPU tidak cukup untuk membuat gambar" if "memory" in tail.lower() else f"Pembuat gambar gagal (kode {proc.returncode})")
    dest.parent.mkdir(parents=True, exist_ok=True)
    import shutil

    await asyncio.to_thread(shutil.move, str(tmp), str(dest))
    ctx.emit("image", path=str(dest))
    return {"file": str(dest), "detik": round(time.perf_counter() - t, 1)}
