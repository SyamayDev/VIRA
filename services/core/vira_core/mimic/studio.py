"""Suara milik pengguna: memeriksa contoh rekaman, mempelajarinya, dan menyimpannya di laptop ini.

Rekaman aslinya tidak pernah disimpan. Yang disimpan hanya potongan pendek yang dipakai meniru, dan ikut terhapus bersama suaranya."""

from __future__ import annotations

import asyncio
import base64
import difflib
import io
import json
import logging
import re
import secrets
import shutil
import sys
import time
from collections.abc import Callable
from pathlib import Path

import numpy as np

from .. import paths
from ..textnorm import for_speech
from . import sample
from .engine import RATE, Changer
from .isolate import voice_only

log = logging.getLogger("vira.mimic")
LONGEST = 6 * 60  # detik rekaman yang boleh dikirim
BASES = ("mayla", "nina", "maya")  # suara dasar yang dicoba, yang hasilnya paling mirip dan jelas yang dipakai
LINES = ("Halo, aku senang banget bisa ngobrol sama kamu hari ini.", "Yang penting jangan lupa istirahat, nanti aku temani lagi ya.", "Eh, langitnya cerah sekali, jadi pengen jalan-jalan sebentar.")
_ID = re.compile(r"[0-9a-f]{12}")


class Shelf:
    """Suara-suara yang sudah dipelajari, satu folder untuk setiap suara."""

    def __init__(self, folder: Path | None = None):
        self._folder = folder
        self._loaded: dict[str, dict] = {}

    @property
    def folder(self) -> Path:
        return self._folder or paths.DATA / "suara"

    def all(self) -> list[dict]:
        out = []
        for f in self.folder.glob("*/info.json"):
            try:
                info = json.loads(f.read_text(encoding="utf-8"))
                if _ID.fullmatch(f.parent.name) and (f.parent / "suara.npz").exists():
                    out.append({"id": f.parent.name, "name": str(info["name"]), "base": str(info["base"]), "like": float(info["like"]), "made": float(info["made"])})
            except (OSError, ValueError, KeyError, TypeError):
                log.warning("Satu suara tidak bisa dibaca dan dilewati")
        return sorted(out, key=lambda i: i["made"])

    def load(self, id: str) -> dict:
        if id not in self._loaded:
            if not _ID.fullmatch(id):
                raise KeyError(id)
            with np.load(self.folder / id / "suara.npz", allow_pickle=False) as z:
                voice = {k: z[k] for k in ("tokens", "color", "shape")}
            info = json.loads((self.folder / id / "info.json").read_text(encoding="utf-8"))
            self._loaded = {id: {"voice": voice, "base": str(info["base"]), "gain": float(info["gain"])}}  # cukup satu yang diingat
        return self._loaded[id]

    def save(self, name: str, voice: dict, base: str, gain: float, like: float, clip: np.ndarray) -> str:
        id = secrets.token_hex(6)
        temp = self.folder / f".{id}"
        temp.mkdir(parents=True)
        try:
            np.savez_compressed(temp / "suara.npz", **voice)
            (temp / "contoh.wav").write_bytes(wav_bytes(clip))
            (temp / "info.json").write_text(json.dumps({"name": tidy(name), "base": base, "gain": round(gain, 3), "like": round(like, 3), "made": time.time()}, ensure_ascii=False), encoding="utf-8")
            temp.rename(self.folder / id)
        except BaseException:
            shutil.rmtree(temp, ignore_errors=True)
            raise
        return id

    def rename(self, id: str, name: str) -> None:
        if not _ID.fullmatch(id):
            return
        f = self.folder / id / "info.json"
        info = json.loads(f.read_text(encoding="utf-8"))
        temp = f.with_suffix(".baru")
        temp.write_text(json.dumps({**info, "name": tidy(name)}, ensure_ascii=False), encoding="utf-8")
        temp.replace(f)

    def remove(self, id: str) -> None:
        if _ID.fullmatch(id) and (self.folder / id).is_dir():
            shutil.rmtree(self.folder / id)
            self._loaded.pop(id, None)


def tidy(name: str) -> str:
    return " ".join(re.sub(r"[^\w\s.'()-]", " ", name).split())[:40] or "Suaraku"


def wav_bytes(x: np.ndarray) -> bytes:
    import soundfile as sf

    buf = io.BytesIO()
    sf.write(buf, x, RATE, format="WAV", subtype="PCM_16")
    return buf.getvalue()


def likeness(value: float) -> str:
    """Rekaman orang yang sama biasanya 0,8 ke atas, dua orang yang berbeda di bawah 0,4."""
    return "tinggi" if value >= 0.7 else "sedang" if value >= 0.55 else "rendah"


class Studio:
    def __init__(self, emit: Callable, changer: Changer, shelf: Shelf, libra, whisper):
        self._emit, self.changer, self.shelf, self.libra, self.whisper = emit, changer, shelf, libra, whisper
        self._loop: asyncio.AbstractEventLoop | None = None
        self._wav = np.zeros(0, np.float32)
        self.task: asyncio.Task | None = None
        self._parts: dict[int, bytes] = {}
        self._id = ""
        self.sample: sample.Sample | None = None

    # model pendukungnya, diunduh hanya kalau fitur ini dipakai
    def ready(self) -> bool:
        return self.changer.installed() and (self.changer.folder / "pisah.onnx").exists()

    @property
    def busy(self) -> bool:
        return bool(self.task and not self.task.done())

    def state(self) -> dict:
        spec = _group()
        return {"ready": self.ready(), "possible": self.libra.installed(), "mb": round(sum(f["bytes"] for f in spec["files"]) / 1e6), "busy": self.busy,
                "items": [{**i, "like": likeness(i["like"])} for i in self.shelf.all()]}

    def emit(self, type_: str, **data) -> None:
        """Boleh dipanggil dari benang lain, karena pekerjaan beratnya tidak berjalan di jalur utama."""
        self._loop.call_soon_threadsafe(lambda: self._emit(type_, **data))

    def start(self, work) -> None:
        if self.busy:
            work.close()
            return
        self._loop = asyncio.get_running_loop()
        self.task = asyncio.create_task(self._guard(work))

    async def _guard(self, work) -> None:
        try:
            await work
        except asyncio.CancelledError:
            self.emit("voice_step", cancelled=True)
            raise
        except sample.Unusable as e:
            self.emit("voice_step", error=str(e))
        except Exception as e:
            log.warning("Suara gagal dipelajari: %s", type(e).__name__)
            self.emit("voice_step", error="Ada yang gagal saat memproses suaranya. Coba sekali lagi.")

    async def cancel(self) -> None:
        if self.busy:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
        self.sample, self._parts = None, {}

    async def install(self) -> None:
        """Dijalankan sebagai program terpisah supaya VIRA tetap lancar, dan bisa dilanjutkan kalau terputus."""
        spec, box = _group(), paths.MODELS
        total = sum(f["bytes"] for f in spec["files"])
        if shutil.disk_usage(box if box.exists() else paths.ROOT).free < total * 3:
            self.emit("voice_step", error=f"Butuh ruang kosong sekitar {total * 3 / 1e9:.0f} GB di drive tempat VIRA dipasang.")
            return
        p = await asyncio.create_subprocess_exec(sys.executable, str(paths.ROOT / "scripts" / "download_models.py"), "tiru", cwd=str(paths.ROOT),
                                                 stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL, creationflags=0x08000000 if sys.platform == "win32" else 0)
        try:
            while p.returncode is None:
                have = 0
                for f in spec["files"]:
                    for path in (box / f["dest"], box / (f["dest"] + ".part")):
                        have += path.stat().st_size if path.exists() else 0
                self.emit("voice_step", text="Menyiapkan" if have >= total else "Mengunduh", done=have, total=total)
                try:
                    await asyncio.wait_for(p.wait(), 0.7)
                except TimeoutError:
                    pass
        finally:
            if p.returncode is None:
                p.terminate()
        if self.ready():
            self.emit("voice_step", installed=True)
        else:
            self.emit("voice_step", error="Unduhannya belum berhasil. Periksa internet, lalu coba lagi. Yang sudah terunduh tidak hilang.")

    # rekaman contoh dari jendela pengaturan, 24 kHz 16 bit, dikirim sepotong-sepotong
    def receive(self, id: str, i: int, n: int, data: str) -> bool:
        if id != self._id:
            self._id, self._parts = id, {}
        if 0 <= i < n <= 64:
            self._parts[i] = base64.b64decode(data, validate=True)
        if len(self._parts) < n or sum(map(len, self._parts.values())) > (LONGEST + 1) * RATE * 2:
            return False
        raw, self._parts = b"".join(self._parts[k] for k in range(n)), {}
        self._wav = np.frombuffer(raw[: len(raw) // 2 * 2], "<i2").astype(np.float32) / 32768
        return True

    async def check(self) -> None:
        self.sample = None
        self.emit("voice_step", text="Mencari bagian yang paling jernih")
        s, cleaned = await asyncio.to_thread(self._check, self._wav)
        self._wav = np.zeros(0, np.float32)
        self.sample = s
        self.emit("voice_step", checked=True, parts=s.parts, seconds=round(len(s.clip) / RATE, 1), notes=s.notes, cleaned=cleaned, wav=base64.b64encode(wav_bytes(s.clip)).decode())

    def _check(self, wav: np.ndarray) -> tuple[sample.Sample, bool]:
        from ..stt import Vad

        vad = Vad()
        s = sample.choose(wav, vad, self.changer.color)
        if s.noise >= 30:
            return s, False
        # Ada musik atau bunyi lain. Kalimat-kalimat terbaiknya dibersihkan dulu, lalu dipilih lagi.
        self.emit("voice_step", text="Memisahkan suaranya dari musik")
        wide = sample.choose(wav, vad, self.changer.color, 22.0)
        clean = voice_only(wide.clip, self.changer.folder / "pisah.onnx", step=lambda f: self.emit("voice_step", text="Memisahkan suaranya dari musik", done=f, total=1))
        try:
            t = sample.choose(clean, vad, self.changer.color)
        except sample.Unusable:
            return s, False
        t.parts, t.others = wide.parts, s.others
        t.notes = [n for n in t.notes if n != sample.CROWD] + ([sample.CROWD] if s.others else [])
        return t, True

    async def learn(self, name: str) -> None:
        s = self.sample
        if s is None:
            self.emit("voice_step", error="Contoh suaranya belum ada. Pilih berkasnya dulu.")
            return
        steps = len(BASES) + 1
        self.emit("voice_step", text="Mengenali warna suaranya", done=0, total=steps)
        voice = await asyncio.to_thread(self.changer.learn, s.clip)
        target = await asyncio.to_thread(self.changer.color, s.clip)
        best = None
        for k, (base, line) in enumerate(zip(BASES, LINES, strict=True)):
            self.emit("voice_step", text=f"Berlatih mengucapkan kalimat {k + 1} dari {len(BASES)}", done=k + 1, total=steps)
            said = np.concatenate([w async for w, _ in self.libra.stream(for_speech(line), base, 1.0, "id", "senang")])
            out = await asyncio.to_thread(self.changer.speak, said, voice)
            like = float(await asyncio.to_thread(self.changer.color, out) @ target)
            clear = await self._clear(line, out)
            log.info("Suara dasar %s: mirip %.2f, jelas %.2f", base, like, clear)
            if best is None or like + clear > best[0]:
                best = (like + clear, base, like, out, said)
        _, base, like, out, said = best
        gain = float(np.clip(_strength(said) / max(1e-4, _strength(out)), 0.3, 3))
        id = await asyncio.to_thread(self.shelf.save, name, voice, base, gain, like, s.clip)
        self.changer.unload("warna")
        self.sample = None
        self.emit("voice_step", learned=id, like=likeness(like))

    async def _clear(self, line: str, out: np.ndarray) -> float:
        """Seberapa jelas kalimatnya, dinilai pendengaran VIRA sendiri. Tanpa pendengaran, semua dianggap sama jelas."""
        if not self.whisper.installed():
            return 1.0
        heard = (await asyncio.to_thread(self.whisper.transcribe, sample.down(out), "id")).text
        bare = [re.sub(r"\W", "", t.lower()) for t in (line, heard)]
        return difflib.SequenceMatcher(None, *bare).ratio()


def _strength(x: np.ndarray) -> float:
    """Keras suara saat bicara, tanpa menghitung jedanya."""
    n = len(x) // 480
    e = np.mean(np.square(x[: n * 480].reshape(n, 480)), 1)
    return float(np.sqrt(np.mean(e[e > e.max() * 0.01]))) if n and e.max() > 0 else 0.0


def _group() -> dict:
    return json.loads((paths.ROOT / "assets" / "models.json").read_text(encoding="utf-8"))["groups"]["tiru"]
