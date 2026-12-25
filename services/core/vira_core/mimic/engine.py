"""Pengubah suara: ucapan siapa pun dibunyikan lagi dengan warna suara contoh."""

from __future__ import annotations

import threading
from pathlib import Path

import numpy as np

RATE = 24000
TOKEN = RATE // 25  # satu satuan ucapan mewakili 40 ms
KEEP = 75  # satuan contoh yang dibaca ulang setiap kali bicara, 3 detik. Dibanding 7 detik: sepertiga lebih cepat, kemiripan 0,88 jadi 0,87.
_HUSH = np.full((1, 3), 4299, np.int64)  # satuan hening, supaya akhir kalimat tidak terpotong


class Changer:
    def __init__(self, folder: Path, threads: int = 8):
        self.folder, self.threads = folder, threads
        self._s: dict[str, object] = {}
        self._lock = threading.Lock()

    def installed(self) -> bool:
        return all((self.folder / f"{n}.onnx").exists() for n in ("ucapan", "warna", "bunyi"))

    def _run(self, name: str, feed: dict) -> list[np.ndarray]:
        with self._lock:
            if name not in self._s:
                import onnxruntime as ort

                o = ort.SessionOptions()
                o.intra_op_num_threads, o.log_severity_level = self.threads, 3
                o.add_session_config_entry("session.intra_op.allow_spinning", "0")
                self._s[name] = ort.InferenceSession(str(self.folder / f"{name}.onnx"), o, providers=["CPUExecutionProvider"])
            s = self._s[name]
        return s.run(None, feed)

    def unload(self, *names: str) -> None:
        with self._lock:
            for n in names or tuple(self._s):
                self._s.pop(n, None)

    def color(self, wav: np.ndarray) -> np.ndarray:
        """Warna suara sebagai satu arah berpanjang 1. Dua rekaman orang yang sama arahnya berdekatan."""
        e = self._run("warna", {"audio_values": wav[None].astype(np.float32)})[0][0]
        return e / np.linalg.norm(e)

    def learn(self, wav: np.ndarray) -> dict[str, np.ndarray]:
        """Semua yang perlu diingat dari contoh suara. wav: 24 kHz, satu saluran, sekitar 3 sampai 8 detik."""
        wav = wav[: len(wav) // TOKEN * TOKEN].astype(np.float32)
        color, shape = self._run("warna", {"audio_values": wav[None]})
        tokens = self._run("ucapan", {"audio_values": wav[None]})[0]
        n = min(tokens.shape[1], shape.shape[1] // 2)  # tepat dua baris bentuk suara untuk setiap satuan ucapan
        return {"tokens": tokens[:, :n].astype(np.int64), "color": color.astype(np.float32), "shape": shape[:, : n * 2].astype(np.float32)}

    def speak(self, wav: np.ndarray, voice: dict[str, np.ndarray]) -> np.ndarray:
        """wav 24 kHz diucapkan ulang dengan suara contoh. Panjang dan temponya sama."""
        size = len(wav)
        short = max(0, RATE // 2 - size)
        said = self._run("ucapan", {"audio_values": np.pad(wav, (0, short))[None].astype(np.float32)})[0]
        out = self._run("bunyi", {"speech_tokens": np.concatenate([voice["tokens"][:, :KEEP], said.astype(np.int64), _HUSH], 1),
                                  "speaker_embeddings": voice["color"], "speaker_features": voice["shape"][:, :KEEP * 2]})[0][0]
        out = out[:size].copy()
        fade = min(len(out) // 2, RATE // 200)
        if fade:
            ramp = np.linspace(0, 1, fade, dtype=np.float32)
            out[:fade] *= ramp
            out[-fade:] *= ramp[::-1]
        return out
