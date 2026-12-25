"""Suara VIRA. Setiap mesin memakai bentuk yang sama sehingga bisa diganti tanpa mengubah bagian lain."""

from __future__ import annotations

import asyncio
import io
import logging
import re
import threading
import time
import wave
import zlib
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import numpy as np

from . import paths
from .mimic.engine import RATE as MIMIC_RATE
from .mimic.engine import Changer
from .mimic.studio import Shelf
from .textnorm import for_speech

log = logging.getLogger("vira.tts")


class TTSError(Exception):
    pass


@dataclass
class Voice:
    id: str
    label: str


class Engine(Protocol):
    """Setiap mesin mengeluarkan suara sepotong-sepotong. Yang tidak bisa mencicil cukup mengeluarkan satu potong."""

    name: str
    label: str
    online: bool
    default: str

    def installed(self) -> bool: ...
    def voices(self) -> list[Voice]: ...
    def stream(self, text: str, voice: str, speed: float, lang: str, mood: str = "netral", quick: bool = False) -> AsyncIterator[tuple[np.ndarray, int]]: ...


# Nada bicara untuk setiap perasaan VIRA, dengan kata-kata yang memang dikenal modelnya.
MOODS = {
    "netral": "light and cheerful", "senang": "bright and happy", "semangat": "excited and energetic", "usil": "wry and amused", "malu": "soft and affectionate",
    "bingung": "light and cheerful", "kaget": "thrilled and lively", "sedih": "sad and subdued", "khawatir": "soft and kind", "ngantuk": "relaxed and peaceful",
    "ngambek": "animated and theatrical",
}
LOUDNESS = {"mayla": 0.87, "mayna": 0.95, "malina": 0.89, "nina": 1.05, "maya": 0.95, "aliya": 0.9, "sofia": 1.7}  # supaya semua pilihan sama kerasnya
_SOUNDS = [(r"\b(?:he){2,}h?\b|\bhi(?:hi)+\b", "<giggle>"), (r"\bha(?: ?ha)+h?\b", "<laugh>"), (r"\bhu+f+t*\b|\bfiuh+\b", "<sigh>")]


def with_sounds(text: str) -> str:
    """Tawa dan helaan napas yang tertulis menjadi suara sungguhan, bukan dibaca huruf demi huruf."""
    for pattern, tag in _SOUNDS:
        text = re.sub(rf"(?:{pattern})[\s,.!~]*", f"{tag} ", text, flags=re.I)
    return re.sub(r"(<\w+> )\1+", r"\1", text).strip()


class Libra:
    """Libra-TTS (Apache-2.0). Suara paling hidup: punya nada perasaan dan bisa tertawa. Berjalan di CPU, sepenuhnya offline."""

    name, label, online, default = "libra", "Libra (natural)", False, "mayla"

    def __init__(self, folder: Path | None = None):
        self.folder = folder or paths.MODELS / "libra"
        self._run = None
        self._lock = threading.Lock()

    def installed(self) -> bool:
        return (self.folder / "talker.onnx").exists()

    def voices(self) -> list[Voice]:
        return [Voice(v, v.capitalize() + (" (paling natural)" if v == self.default else "")) for v in ("mayla", "mayna", "malina", "maya", "nina", "aliya", "sofia")]

    def _load(self):
        if self._run is None:
            import psutil

            from .libra.runtime import Runtime

            self._run = Runtime(self.folder, psutil.cpu_count(logical=False) or 4)
        return self._run

    async def stream(self, text, voice, speed, lang, mood="netral", quick=False):
        style = MOODS.get(mood, MOODS["netral"]) + (", quickly" if speed >= 1.2 else ", slowly" if speed <= 0.85 else "")
        loop, pieces, stop = asyncio.get_running_loop(), asyncio.Queue(), threading.Event()

        def work() -> None:
            try:
                with self._lock:
                    if not stop.is_set():
                        for wav in self._load().stream(with_sounds(text), voice, lang, style, zlib.crc32(text.encode()) & 0x7FFFFFFF, stop.is_set):
                            loop.call_soon_threadsafe(pieces.put_nowait, wav)
                loop.call_soon_threadsafe(pieces.put_nowait, None)
            except Exception as e:
                loop.call_soon_threadsafe(pieces.put_nowait, e)

        loop.run_in_executor(None, work)
        try:
            while (item := await pieces.get()) is not None:
                if isinstance(item, Exception):
                    raise TTSError("Suara Libra sedang bermasalah") from item
                yield np.clip(item * LOUDNESS.get(voice, 1.0), -1, 1), 24000
        finally:
            stop.set()


GROW = 1.35  # potongan berikutnya harus jadi selagi potongan sebelumnya masih terdengar, jadi panjangnya naik sedikit demi sedikit


class Mimic:
    """Suara dari contoh rekaman pengguna. Libra yang mengucapkan kalimatnya, lalu warnanya diubah. Sepenuhnya di laptop ini."""

    name, label, online, default = "tiru", "Suaramu sendiri", False, ""

    def __init__(self, libra: Libra, changer: Changer | None = None, shelf: Shelf | None = None):
        self.libra, self.changer, self.shelf = libra, changer or Changer(paths.MODELS / "tiru"), shelf or Shelf()
        self.lag = 0.8  # detik ancang-ancang supaya kalimatnya tidak terputus, menyesuaikan diri dengan laptopnya

    def installed(self) -> bool:
        return self.libra.installed() and self.changer.installed() and bool(self.shelf.all())

    def voices(self) -> list[Voice]:
        return [Voice(i["id"], i["name"]) for i in self.shelf.all()]

    async def stream(self, text, voice, speed, lang, mood="netral", quick=False):
        try:
            v = await asyncio.to_thread(self.shelf.load, voice)
        except Exception as e:
            raise TTSError("Suara ini tidak bisa dibaca") from e
        said, held, least = self.libra.stream(text, v["base"], speed, lang, mood, quick), [], 1.2 if quick else 2.0

        async def change() -> np.ndarray:
            whole = np.concatenate(held)
            held.clear()
            try:
                return np.clip(await asyncio.to_thread(self.changer.speak, whole, v["voice"]) * v["gain"], -1, 1)
            except Exception as e:
                raise TTSError("Pengubah suara sedang bermasalah") from e

        start, played, late, head = 0.0, 0.0, 0.0, self.lag if quick else 0.0

        def timed(wav: np.ndarray) -> tuple[np.ndarray, int]:
            nonlocal start, played, late
            now = time.perf_counter()
            if start:
                late = max(late, now - start - played)
            elif head:
                wav = np.concatenate([np.zeros(round(head * MIMIC_RATE), wav.dtype), wav])
                played -= head
            start = start or now
            played += len(wav) / MIMIC_RATE
            return wav, MIMIC_RATE

        try:
            async for wav, _ in said:  # potongan Libra selalu berakhir di titik sunyi, jadi sambungannya tidak terdengar
                held.append(wav)
                if sum(map(len, held)) >= least * MIMIC_RATE:
                    yield timed(await change())
                    least = min(2.6, least * GROW)
            if held:
                yield timed(await change())
            if quick:
                self.lag = round(min(2.0, max(late + 0.1, self.lag * 0.9)), 2)
        finally:
            await said.aclose()


class Supertonic:
    """Supertonic 3 (OpenRAIL-M). Ringan, berjalan di CPU, dan sepenuhnya offline."""

    name, label, online, default = "supertonic", "Supertonic (ringan)", False, "F2"

    def __init__(self, folder: Path | None = None, steps: int = 8):
        self.folder, self.steps = folder or paths.MODELS / "supertonic-3", steps
        self._tts = None
        self._styles: dict[str, object] = {}
        self._lock = threading.Lock()

    def installed(self) -> bool:
        return (self.folder / "onnx" / "vector_estimator.onnx").exists()

    def voices(self) -> list[Voice]:
        ids = sorted(p.stem for p in (self.folder / "voice_styles").glob("*.json"))
        return [Voice(i, f"{'Perempuan' if i.startswith('F') else 'Laki-laki'} {i[1:]}") for i in ids]

    def _load(self):
        if self._tts is None:
            from supertonic import TTS

            self._tts = TTS(model="supertonic-3", model_dir=self.folder, auto_download=False, intra_op_num_threads=6, inter_op_num_threads=1)
        return self._tts

    def _run(self, text: str, voice: str, speed: float, lang: str, steps: int) -> tuple[np.ndarray, int]:
        with self._lock:
            tts = self._load()
            if voice not in self._styles:
                self._styles[voice] = tts.get_voice_style(voice)
            wav, _ = tts.synthesize(text, voice_style=self._styles[voice], lang=lang, speed=speed, total_steps=steps)
            return np.asarray(wav, np.float32).reshape(-1), int(tts.sample_rate)

    async def stream(self, text, voice, speed, lang, mood="netral", quick=False):
        wav, sr = await asyncio.to_thread(self._run, text, voice, speed, lang, 5 if quick else self.steps)
        yield level(trim(wav, sr)), sr


class Edge:
    """Suara Microsoft Edge. Butuh internet dan mengirim teks jawaban ke Microsoft, jadi hanya aktif kalau dipilih sendiri."""

    name, label, online, default = "edge", "Microsoft Gadis (online)", True, "id-ID-GadisNeural"

    def installed(self) -> bool:
        try:
            import edge_tts  # noqa: F401
        except ImportError:
            return False
        return True

    def voices(self) -> list[Voice]:
        return [Voice("id-ID-GadisNeural", "Gadis"), Voice("id-ID-ArdiNeural", "Ardi")]

    async def stream(self, text, voice, speed, lang, mood="netral", quick=False):
        import edge_tts

        if not voice.startswith("id-") or lang == "en":
            voice = "en-US-AriaNeural" if lang == "en" else "id-ID-GadisNeural"
        buf = bytearray()
        try:
            async for c in edge_tts.Communicate(text, voice, rate=f"{round((speed - 1) * 100):+d}%").stream():
                if c["type"] == "audio":
                    buf += c["data"]
        except Exception as e:
            raise TTSError("Suara online tidak bisa dihubungi") from e
        wav, sr = await asyncio.to_thread(_decode, bytes(buf))
        yield level(trim(wav, sr)), sr


def _decode(data: bytes) -> tuple[np.ndarray, int]:
    import soundfile as sf

    wav, sr = sf.read(io.BytesIO(data), dtype="float32", always_2d=True)
    return wav.mean(axis=1), sr


def trim(wav: np.ndarray, sr: int, keep: float = 0.06) -> np.ndarray:
    """Buang hening di awal dan akhir supaya jeda antar kalimat terasa wajar."""
    loud = np.flatnonzero(np.abs(wav) > 0.006)
    if not len(loud):
        return wav[:0]
    pad = int(keep * sr)
    return wav[max(0, loud[0] - pad): loud[-1] + pad]


def level(wav: np.ndarray) -> np.ndarray:
    """Samakan keras suaranya antar kalimat."""
    peak = float(np.max(np.abs(wav))) if len(wav) else 0
    return wav * min(0.92 / peak, 2.5) if peak > 0 else wav


def to_wav(wav: np.ndarray, sr: int) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((np.clip(wav, -1, 1) * 32767).astype("<i2").tobytes())
    return buf.getvalue()


_EN = re.compile(r"\b(the|is|are|you|your|and|what|this|that|have|with|for|it's|i'm|don't|can|me|my|how|why|tell|please|of|to|we|do|does|will|would|could)\b", re.I)
_ID = re.compile(r"\b(yang|aku|kamu|nggak|udah|ini|itu|dan|di|ke|bisa|mau|lagi|banget|sih|deh|yuk|dong|kita|ada|apa)\b", re.I)


def guess_lang(text: str) -> str:
    return "en" if len(_EN.findall(text)) >= 2 and len(_EN.findall(text)) > len(_ID.findall(text)) * 2 else "id"


def cushion(text: str, pace: float) -> float:
    """Detik suara yang ditabung sebelum mulai bicara. Nol kalau mesinnya cukup cepat.

    pace adalah detik suara yang dihasilkan tiap detik. Di bawah 1,15 pemutarnya bisa kehabisan suara di tengah kalimat."""
    return 0.0 if pace >= 1.15 else min(2.5, len(text) / 13 * (1.15 / max(pace, 0.3) - 1))


class Speaker:
    def __init__(self) -> None:
        self.pace: dict[str, float] = {}
        libra = Libra()
        self.engines: dict[str, Engine] = {e.name: e for e in (libra, Mimic(libra), Supertonic(), Edge())}

    def pick(self, name: str, online: bool) -> Engine | None:
        """Mesin pilihan pengguna, atau pengganti yang offline. Tidak pernah berpindah sendiri ke layanan online."""
        e = self.engines.get(name)
        if e and e.installed() and (online or not e.online):
            return e
        return next((x for x in self.engines.values() if not x.online and x.installed()), None)

    async def stream(self, text: str, engine: str, voice: str, speed: float, online: bool, mood: str = "netral",
                     quick: bool = False, sweet: float = 0.0) -> AsyncIterator[tuple[bytes, float]]:
        """Potongan WAV siap putar beserta lamanya. Kalau satu mesin gagal sebelum bersuara, mesin offline lain mengambil alih.

        sweet menaikkan nada sekian semiton dengan memutar suaranya sedikit lebih cepat, jadi tanpa cacat olahan."""
        clean = for_speech(text)
        if not re.search(r"\w", clean):
            return
        chosen = self.pick(engine, online)
        if chosen is None:
            raise TTSError("Belum ada mesin suara yang terpasang")
        t, first, total = time.perf_counter(), 0.0, 0.0
        for e in (chosen, *(x for x in self.engines.values() if x is not chosen and not x.online and x.installed())):
            ids = [v.id for v in e.voices()]
            v = voice if voice in ids else e.default if e.default in ids else next(iter(ids), "")
            pieces = e.stream(clean, v, speed, guess_lang(clean), mood, quick)
            need, saved, start, ahead = cushion(clean, self.pace.get(e.name, 2.0)) if e.name != "tiru" or not quick else 0.0, [], 0.0, 0.0
            try:
                async for wav, sr in pieces:
                    if not len(wav):
                        continue
                    if e.name != "tiru":  # suara tiruan dibiarkan seperti contohnya
                        sr = round(sr * 2 ** (sweet / 12))
                    piece = (to_wav(wav, sr), len(wav) / sr)
                    now = time.perf_counter()
                    if start:
                        ahead += piece[1]
                        if now - start > 0.8:
                            self.pace[e.name] = round(ahead / (now - start), 2)
                    start = start or now
                    if saved is not None:
                        saved.append(piece)
                        if sum(s for _, s in saved) < need:
                            continue
                    for p in saved or [piece]:
                        first = first or time.perf_counter() - t
                        total += p[1]
                        yield p
                    saved = None
                for p in saved or []:
                    first = first or time.perf_counter() - t
                    total += p[1]
                    yield p
                break
            except Exception as err:
                log.warning("Mesin suara %s gagal: %s", e.name, type(err.__cause__ or err).__name__)
                if total:
                    break
            finally:
                await pieces.aclose()
        else:
            raise TTSError("Mesin suara sedang bermasalah")
        log.info("Suara %s: %.1f dtk audio, terdengar setelah %.2f dtk, selesai %.2f dtk", e.name, total, first, time.perf_counter() - t)

    async def warm(self, engine: str, voice: str) -> None:
        async for _ in self.stream("Halo.", engine, voice, 1.0, False):
            pass

    def describe(self) -> list[dict]:
        return [{"id": e.name, "label": e.label, "online": e.online, "installed": e.installed(),
                 "voices": [v.__dict__ for v in e.voices()] if e.installed() else []} for e in self.engines.values()]
