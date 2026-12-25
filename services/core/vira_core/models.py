"""Pilihan otak VIRA: daftar model AI, kecocokannya dengan laptop ini, pengunduhan lewat Ollama, dan uji cobanya."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
import shutil
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import httpx
import psutil

from .llm import LLMError, Ollama

log = logging.getLogger("vira.models")
NAME = re.compile(r"\w[\w.\-]*(/\w[\w.\-]*){0,2}(:\w[\w.\-]*)?")
SPARE_GB = 2  # ruang yang harus tetap kosong setelah mengunduh


@dataclass(frozen=True)
class Choice:
    name: str
    label: str
    gb: float  # besar unduhan
    about: str
    sees: bool = True


# Urut dari yang paling pintar. Yang ada di sini hanya model yang sudah diuji menjawab, memakai alat, dan melihat layar bersama VIRA.
CATALOG = (
    Choice("gemma4:12b", "Gemma 4 12B", 7.7, "Paling luwes berbahasa Indonesia dan paling bisa diandalkan untuk tugas rumit."),
    Choice("qwen3.5:9b", "Qwen 3.5 9B", 6.6, "Pintar dan cepat, cocok untuk kartu grafis 8 GB."),
    Choice("gemma4:e4b", "Gemma 4 E4B", 6.6, "Ramah dan lancar mengobrol, tetap enak dipakai di laptop yang lebih sederhana."),
    Choice("qwen3.5:4b", "Qwen 3.5 4B", 3.3, "Ringan, untuk kartu grafis 4 sampai 6 GB atau RAM 16 GB."),
    Choice("qwen3.5:2b", "Qwen 3.5 2B", 2.7, "Paling ringan, untuk laptop tanpa kartu grafis. Jawabannya sederhana, kadang berulang atau salah paham, dan kurang cocok untuk tugas panjang."),
)


def fit(gb: float, vram: float, ram: float) -> str:
    """Perkiraan dari besar model. Selain bobotnya, percakapan butuh sekitar 1,2 GB, dan Windows memakai sebagian RAM."""
    need = gb + 1.2
    if need <= vram + 0.5 and vram >= 3:  # setengah GB boleh dihitung prosesor, bedanya tidak terasa
        return "lancar"
    if need > vram + max(0.0, ram - 6) * 0.75:
        return "berat"
    return "lancar" if gb <= 3 and ram >= 12 else "lambat"


def recommend(vram: float, ram: float) -> str:
    """Model terpintar yang masih lancar. Kalau tidak ada, yang paling ringan."""
    return next((c.name for c in CATALOG if fit(c.gb, vram, ram) == "lancar"), CATALOG[-1].name)


def folder() -> Path:
    return Path(os.environ.get("OLLAMA_MODELS") or Path.home() / ".ollama" / "models")


def free_gb() -> float:
    p = folder()
    while not p.exists() and p != p.parent:
        p = p.parent
    return shutil.disk_usage(p).free / 1e9


async def machine() -> dict:
    from .diagnostics import gpu

    g = await gpu()
    return {"ram": round(psutil.virtual_memory().total / 2**30), "gpu": g["name"] if g else "", "vram": g["total_gb"] if g else 0.0, "free": round(free_gb())}


async def describe(ollama: Ollama) -> dict:
    """Semua yang dibutuhkan layar pemilihan: keadaan Ollama, laptopnya, dan daftar modelnya."""
    m = await machine()
    try:
        have = {x["name"]: x for x in await ollama.catalog()}
        running = True
    except LLMError:
        have, running = {}, False
    best = recommend(m["vram"], m["ram"])
    items = []
    for c in CATALOG:
        items.append({"name": c.name, "label": c.label, "gb": c.gb, "about": c.about, "sees": c.sees, "tools": True, "tested": True,
                      "installed": c.name in have, "fit": fit(c.gb, m["vram"], m["ram"]), "best": c.name == best})
    known = {c.name for c in CATALOG}
    for name, x in have.items():
        can = x["can"]
        if name in known or "completion" not in can:
            continue  # model pencari teks tidak bisa diajak bicara
        gb = round(x["size"] / 1e9, 1)
        items.append({"name": name, "label": name.removesuffix(":latest"), "gb": gb, "about": "Sudah ada di laptop ini, bukan dari daftar VIRA.", "sees": "vision" in can,
                      "tools": "tools" in can, "tested": False, "installed": True, "fit": fit(gb, m["vram"], m["ram"]), "best": False})
    return {"running": running, "machine": m, "items": items}


def _mend() -> int:
    """Laptop yang mati mendadak saat mengunduh meninggalkan catatan potongan yang isinya nol semua, dan Ollama menolak
    model itu terus-menerus. Potongan yang rusak dibuang supaya bagian itu diunduh ulang; model yang sudah jadi tidak disentuh."""
    blobs = folder() / "blobs"
    broken = {p.name.rsplit("-partial", 1)[0] for p in blobs.glob("sha256-*-partial-*") if p.stat().st_size < 4096 and not p.read_bytes().strip(b"\0")}
    for name in broken:
        for p in blobs.glob(f"{name}-partial*"):
            p.unlink(missing_ok=True)
    return len(broken)


def damaged(name: str) -> list[Path]:
    """Berkas model yang isinya tidak cocok dengan sidik jarinya. Ollama tetap memuatnya, lalu modelnya menjawab huruf acak."""
    repo, _, tag = name.partition(":")
    where = repo.split("/")
    where = (["registry.ollama.ai", "library"] if len(where) == 1 else ["registry.ollama.ai"] if len(where) == 2 else []) + where
    try:
        book = json.loads(folder().joinpath("manifests", *where, tag or "latest").read_text(encoding="utf-8"))
        marks = [x["digest"] for x in (*book["layers"], book["config"])]
    except (OSError, ValueError, KeyError, TypeError):
        return []  # disimpan di tempat lain, jadi tidak bisa diperiksa dari sini
    bad = []
    for mark in marks:
        p = folder() / "blobs" / str(mark).replace(":", "-")
        if not re.fullmatch(r"sha256-[0-9a-f]{64}", p.name) or not p.is_file():
            continue
        with p.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != p.name[7:]:
                bad.append(p)
    return bad


def discard(name: str) -> bool:
    """Membuang bagian model yang rusak supaya diunduh ulang. Benar kalau memang ada yang rusak."""
    bad = damaged(name)
    for p in bad:
        p.unlink()
    return bool(bad)


class Puller:
    """Satu unduhan model pada satu waktu. Ollama melanjutkan sendiri unduhan yang pernah terputus."""

    def __init__(self, emit: Callable[..., None]):
        self.emit, self.task, self.state = emit, None, {}

    @property
    def busy(self) -> bool:
        return bool(self.task and not self.task.done())

    def report(self, **data) -> None:
        self.state = data
        self.emit("model_pull", **data)

    async def run(self, base: str, name: str, mended: bool = False) -> bool:
        """Benar kalau modelnya sudah siap dipakai. Kegagalannya dijelaskan dengan kalimat biasa."""
        size = next((c.gb for c in CATALOG if c.name == name), 0.0)
        if size and size + SPARE_GB > free_gb():
            self.report(name=name, error=f"Ruang kosong tinggal {free_gb():.0f} GB, sedangkan model ini butuh {size:.1f} GB. Kosongkan dulu sebagian, atau pilih yang lebih kecil.")
            return False
        parts: dict[str, tuple[int, int]] = {}
        last = 0.0
        self.report(name=name, done=0, total=int(size * 1e9))
        try:
            async with (httpx.AsyncClient(timeout=httpx.Timeout(connect=5, read=120, write=30, pool=10), trust_env=False) as http,
                        http.stream("POST", f"{base.rstrip('/')}/api/pull", json={"model": name}) as r):
                if r.status_code != 200:
                    await r.aread()
                    raise LLMError("error", _why(r.text))
                async for line in r.aiter_lines():
                    d = json.loads(line) if line.strip() else {}
                    if d.get("error"):
                        if not mended and "invalid character" in str(d["error"]) and await asyncio.to_thread(_mend):
                            log.warning("Potongan unduhan %s rusak, bagian itu diunduh ulang", name)
                            return await self.run(base, name, mended=True)
                        raise LLMError("error", _why(str(d["error"])))
                    if d.get("status") == "success":
                        if any(total > 1e6 for _, total in parts.values()):
                            self.report(name=name, checking=True)
                            if await asyncio.to_thread(discard, name):
                                log.warning("Hasil unduhan %s tidak cocok dengan sidik jarinya", name)
                                if mended:
                                    raise LLMError("error", "Unduhannya rusak dua kali. Coba lagi nanti dengan internet yang lebih stabil.")
                                return await self.run(base, name, mended=True)
                        self.report(name=name, ok=True)
                        return True
                    if d.get("digest") and d.get("total"):
                        parts[d["digest"]] = (int(d.get("completed") or 0), int(d["total"]))
                        total = sum(t for _, t in parts.values())
                        if not size and total / 1e9 + SPARE_GB > free_gb() + sum(c for c, _ in parts.values()) / 1e9:
                            raise LLMError("disk", f"Model ini butuh {total / 1e9:.1f} GB, ruang kosongnya tidak cukup.")
                        if time.monotonic() - last > 0.3:
                            last = time.monotonic()
                            self.report(name=name, done=sum(c for c, _ in parts.values()), total=max(total, int(size * 1e9)))
            raise LLMError("error", "Unduhannya berhenti sebelum selesai. Coba lagi, nanti dilanjutkan dari yang sudah ada.")
        except asyncio.CancelledError:
            self.report(name=name, cancelled=True)
            raise
        except LLMError as e:
            self.report(name=name, error=e.message)
        except httpx.ConnectError:
            self.report(name=name, error="Ollama belum menyala. Buka aplikasi Ollama dari Start Menu, lalu coba lagi.")
        except (httpx.HTTPError, OSError, ValueError) as e:
            log.warning("Unduhan model terputus: %s", type(e).__name__)
            self.report(name=name, error="Sambungannya terputus. Coba lagi, nanti dilanjutkan dari yang sudah ada.")
        return False


def _why(text: str) -> str:
    low = text.lower()
    if "file does not exist" in low or "not found" in low or "invalid model name" in low:
        return "Model dengan nama itu tidak ada di Ollama. Cek lagi penulisannya di ollama.com/library."
    if "requires a newer version" in low:
        return "Model ini butuh Ollama versi lebih baru. Perbarui Ollama dulu, lalu coba lagi."
    if "no space" in low or "not enough space" in low:
        return "Ruang kosongnya tidak cukup untuk model ini."
    if any(w in low for w in ("lookup", "dial tcp", "timeout", "connection", "no such host")):
        return "Internetnya belum tersambung, jadi modelnya belum bisa diunduh."
    return "Ollama gagal mengunduh model ini. Coba lagi sebentar lagi."


_TOOL = [{"type": "function", "function": {"name": "open_app", "description": "Membuka aplikasi di komputer", "parameters": {
    "type": "object", "properties": {"name": {"type": "string", "description": "Nama aplikasi"}}, "required": ["name"]}}}]


async def trial(ollama: Ollama) -> dict:
    """Uji sungguhan: apakah model ini menjawab, seberapa cepat, dan apakah bisa memakai alat."""
    can = await ollama.abilities()
    load = await ollama.warm()
    t = time.perf_counter()
    first, text = 0.0, ""
    ask = [{"role": "system", "content": "Kamu asisten yang ceria. Jawab dalam bahasa Indonesia sehari-hari, satu kalimat pendek."},
           {"role": "user", "content": "Halo! Kenalan dulu yuk, kamu bisa apa saja?"}]
    async for c in ollama.chat(ask, [], 80, 0.5):
        if c.text.strip() and not first:
            first = time.perf_counter() - t
        text += c.text
    took = time.perf_counter() - t
    if not re.search(r"[A-Za-z]{2}", re.sub(r"<[^<>]*>|\[[^\]]*\]", "", text)):
        raise LLMError("garbled", "Model ini hanya menjawab huruf acak. Pilih model lain dulu, ya.")
    used = False
    if "tools" in can:
        async for c in ollama.chat([{"role": "system", "content": "Kalau diminta membuka aplikasi, panggil alatnya."}, {"role": "user", "content": "Tolong bukain Kalkulator dong."}], _TOOL, 200, 0.2):
            used = used or any(x.name == "open_app" for x in c.tool_calls)
    return {"text": text.strip(), "load": round(load, 1), "first": round(first, 2), "speed": round(len(text) / max(took - first, 0.05)), "tools": used, "sees": "vision" in can}


if __name__ == "__main__":  # dipakai pemasang: mencetak model yang disarankan untuk laptop ini
    here = asyncio.run(machine())
    print(recommend(here["vram"], here["ram"]))
