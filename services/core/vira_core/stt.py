"""Pendengaran VIRA: deteksi suara (Silero VAD) dan pengenalan ucapan (Whisper), semuanya lokal."""

from __future__ import annotations

import logging
import os
import re
import shutil
import threading
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import paths, vram

log = logging.getLogger("vira.stt")
RATE = 16000
FRAME = 512  # 32 ms
NEED_MB = 1100  # terukur 1.000 MB. Di CPU satu kalimat butuh 7 sampai 13 detik, di GPU 0,2 detik.

# Kalimat yang sering dikarang Whisper saat rekaman hening.
_GHOST = re.compile(
    r"^\W*(terima kasih( (telah|sudah|atas).*)?|sampai jumpa.*|jangan lupa (like|subscribe).*|selamat menikmati|"
    r"subtitle.*|thanks? (you )?for watching|thank you|you|bye|(musik|tepuk tangan))\W*$", re.I)


@dataclass
class Transcript:
    text: str
    seconds: float
    took: float
    confident: bool


class Whisper:
    def __init__(self, device: str = "auto", folder: Path | None = None):
        self.folder = folder or paths.MODELS / "whisper-large-v3-turbo"
        self.want, self.device, self.model = device, "", None
        self._lock = threading.Lock()

    def installed(self) -> bool:
        return (self.folder / "model.bin").exists()

    def booking(self) -> int:
        return NEED_MB if not self.model and self.want != "cpu" and self.installed() else 0

    def load(self) -> str:
        with self._lock:
            if self.model:
                return self.device
            from faster_whisper import WhisperModel

            if self.want in ("auto", "cuda") and _cuda_ready(self.want == "cuda"):
                try:
                    model = WhisperModel(str(self.folder), device="cuda", compute_type="int8_float16")  # sekitar 1 GB VRAM
                    list(model.transcribe(np.zeros(RATE, np.float32), language="id")[0])  # DLL yang hilang baru ketahuan di sini
                    self.model, self.device = model, "cuda"
                    return self.device
                except Exception as e:
                    log.warning("Whisper tidak bisa memakai GPU (%s), pindah ke CPU", type(e).__name__)
            self.model = WhisperModel(str(self.folder), device="cpu", compute_type="int8", cpu_threads=8)
            self.device = "cpu"
            return self.device

    def transcribe(self, audio: np.ndarray, language: str = "id", hint: str = "") -> Transcript:
        self.load()
        audio = boost(audio)
        t = time.perf_counter()

        def run() -> list:
            with self._lock:
                return list(self.model.transcribe(
                    audio, language=None if language == "auto" else language, beam_size=2 if self.device == "cuda" else 1, temperature=0.0,
                    condition_on_previous_text=False, without_timestamps=True, initial_prompt=hint or None)[0])

        try:
            segs = run()
        except RuntimeError as e:
            if self.device != "cuda":
                raise
            log.warning("Whisper gagal di GPU (%s), diulang di CPU", type(e).__name__)
            self._swap("cpu")
            segs = run()
        text = " ".join(s.text.strip() for s in segs).strip()
        sure = bool(segs) and max(s.no_speech_prob for s in segs) < 0.7 and min(s.avg_logprob for s in segs) > -1.2
        if _GHOST.match(text) and (len(audio) < RATE * 1.0 or not sure or rms(audio) < 0.006):
            text = ""
        return Transcript(text, len(audio) / RATE, time.perf_counter() - t, sure)

    def _swap(self, want: str) -> None:
        keep, self.want = self.want, want
        try:
            self.unload()
            self.load()
        finally:
            self.want = keep

    def promote(self) -> bool:
        """Pindah dari CPU ke GPU kalau sekarang sudah ada tempat. Dipanggil saat mikrofon dinyalakan."""
        if self.want != "auto" or self.device != "cpu" or not _cuda_ready(False):
            return False
        self._swap("auto")
        log.info("Pendengaran pindah ke %s", self.device)
        return self.device == "cuda"

    def unload(self) -> None:
        with self._lock:
            self.model, self.device = None, ""


CUBLAS = ("cublasLt64_12.dll", "cublas64_12.dll")


def _cuda_libraries() -> bool:
    """CTranslate2 butuh cuBLAS 12. VIRA memakai salinannya sendiri dan tidak pernah memegang berkas milik Ollama: selama
    berkas itu dipegang, Ollama gagal memperbarui diri, pemasangnya membatalkan semuanya, dan AI di laptop ini ikut mati."""
    import ctypes

    own = paths.ROOT / "bin" / "cuda"
    ready = [f for f in (paths.ROOT / "bin" / "sdcpp", own) if all((f / name).exists() for name in CUBLAS)]
    if not ready and not _copy_cublas(own):
        return False
    folder = ready[0] if ready else own
    os.add_dll_directory(str(folder))
    try:
        # Dimuat lebih dulu dengan path lengkap supaya CTranslate2 menemukannya lewat nama.
        for name in CUBLAS:
            ctypes.WinDLL(str(folder / name))
    except OSError:
        if folder == own:  # tersalin tidak utuh, misalnya tepat saat Ollama sedang diperbarui: salin lagi lain kali
            for name in CUBLAS:
                (own / name).unlink(missing_ok=True)
        raise
    return True


def _copy_cublas(own: Path) -> bool:
    source = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "lib" / "ollama" / "cuda_v12"
    try:
        size = sum((source / name).stat().st_size for name in CUBLAS)
        if shutil.disk_usage(paths.ROOT).free < size + 2e9:
            return False
        own.mkdir(parents=True, exist_ok=True)
        for name in CUBLAS:
            part = own / f"{name}.sebagian"
            shutil.copyfile(source / name, part)
            part.replace(own / name)
    except OSError as e:
        log.info("Pustaka cuBLAS belum bisa disalin: %s", type(e).__name__)
        return False
    return True


def _cuda_ready(force: bool) -> bool:
    """GPU dipakai hanya kalau pustakanya ada dan VRAM bebas cukup, supaya tidak berebut dengan model bahasa."""
    try:
        import ctranslate2

        if not ctranslate2.get_cuda_device_count() or not _cuda_libraries():
            return False
        if force:
            return True
        return (vram.free_mb() or 0) > NEED_MB
    except Exception:
        return False


def rms(x: np.ndarray) -> float:
    return float(np.sqrt(np.mean(np.square(x, dtype=np.float64)))) if len(x) else 0.0


def boost(x: np.ndarray, target: float = 0.5, most: float = 12.0) -> np.ndarray:
    """Mengeraskan rekaman yang pelan. Puncak sesaat seperti bunyi klik tidak ikut menentukan."""
    peak = float(np.percentile(np.abs(x), 99.5)) if len(x) else 0.0
    gain = min(most, target / peak) if peak > 1e-4 else 1.0
    return np.clip(x * gain, -1, 1).astype(np.float32) if gain > 1 else x


class Vad:
    """Silero VAD bawaan faster-whisper, dipanggil per potongan 32 ms dengan status yang berlanjut."""

    def __init__(self) -> None:
        import faster_whisper
        import onnxruntime as ort

        f = next((Path(faster_whisper.__file__).parent / "assets").glob("silero_vad*.onnx"))
        o = ort.SessionOptions()
        o.intra_op_num_threads = o.inter_op_num_threads = 1
        self.s = ort.InferenceSession(str(f), o, providers=["CPUExecutionProvider"])
        self.inputs = {i.name: i.shape for i in self.s.get_inputs()}
        self.reset()

    def reset(self) -> None:
        self.h = np.zeros((1, 1, 128), np.float32)
        self.c = np.zeros((1, 1, 128), np.float32)
        self.state = np.zeros((2, 1, 128), np.float32)
        self.ctx = np.zeros(64, np.float32)

    def __call__(self, frame: np.ndarray) -> float:
        x = np.concatenate([self.ctx, frame])[None].astype(np.float32)
        self.ctx = frame[-64:]
        if "state" in self.inputs:
            out, self.state = self.s.run(None, {"input": x, "state": self.state, "sr": np.array(RATE, np.int64)})[:2]
        else:
            out, self.h, self.c = self.s.run(None, {"input": x, "h": self.h, "c": self.c})[:3]
        return float(np.asarray(out).reshape(-1)[0])


class Segmenter:
    """Menentukan kapan orang mulai dan selesai bicara. Tidak menyimpan rekaman ke disk."""

    def __init__(self, vad, end_silence: float = 0.65, max_seconds: float = 30.0):
        self.vad, self.max = vad, int(max_seconds * RATE / FRAME)
        self.end_silence = end_silence
        self.reset()

    def reset(self, end_silence: float | None = None) -> None:
        self.end_frames = int((end_silence or self.end_silence) * RATE / FRAME)
        self.vad.reset()
        self.pre: deque[np.ndarray] = deque(maxlen=12)
        self.frames: list[np.ndarray] = []
        self.active, self.hits, self.quiet = False, 0, 0
        self.rest = np.zeros(0, np.float32)

    def feed(self, audio: np.ndarray, strict: bool = False) -> list[tuple[str, np.ndarray | None]]:
        """Hasil: ('start', None) atau ('end', rekaman). strict dipakai saat VIRA sedang bicara, agar gema tidak dianggap sela."""
        events: list[tuple[str, np.ndarray | None]] = []
        data = np.concatenate([self.rest, audio])
        n = len(data) // FRAME
        self.rest = data[n * FRAME:]
        for i in range(n):
            f = data[i * FRAME:(i + 1) * FRAME]
            p = self.vad(f)
            if not self.active:
                self.pre.append(f)
                self.hits = self.hits + 1 if p > (0.8 if strict else 0.55) else max(0, self.hits - 1)
                if self.hits >= (9 if strict else 4):
                    self.active, self.quiet, self.frames = True, 0, list(self.pre)
                    self.pre.clear()
                    events.append(("start", None))
                continue
            self.frames.append(f)
            self.quiet = 0 if p > 0.35 else self.quiet + 1
            if self.quiet >= self.end_frames or len(self.frames) >= self.max:
                events.append(("end", np.concatenate(self.frames)))
                self.active, self.hits, self.frames = False, 0, []
        return events
