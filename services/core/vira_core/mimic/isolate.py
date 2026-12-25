"""Memisahkan suara orang dari musik dan bunyi lain, dengan HT-Demucs FT (MIT, Meta) yang berjalan di CPU."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import numpy as np

from .engine import RATE

_RATE, _SIZE = 44100, 343980  # yang diminta modelnya: 44,1 kHz, 7,8 detik per potong


def resample(x: np.ndarray, src: int, dst: int) -> np.ndarray:
    """Lewat frekuensi, untuk rekaman paling lama sekitar satu menit."""
    if src == dst or not len(x):
        return x
    n = round(len(x) * dst / src)
    f = np.fft.rfft(x)
    g = np.zeros(n // 2 + 1, complex)
    k = min(len(f), len(g))
    g[:k] = f[:k]
    return (np.fft.irfft(g, n) * (n / len(x))).astype(np.float32)


def voice_only(wav: np.ndarray, model: Path, threads: int = 8, step: Callable[[float], None] = lambda _: None) -> np.ndarray:
    import onnxruntime as ort

    o = ort.SessionOptions()
    o.intra_op_num_threads, o.log_severity_level = threads, 3
    s = ort.InferenceSession(str(model), o, providers=["CPUExecutionProvider"])
    x = resample(wav, RATE, _RATE)
    hop = _SIZE * 3 // 4
    window = np.minimum(1, np.minimum(np.arange(1, _SIZE + 1), np.arange(_SIZE, 0, -1)) / (_SIZE // 4)).astype(np.float32)
    out, weight = np.zeros(len(x) + _SIZE, np.float32), np.full(len(x) + _SIZE, 1e-6, np.float32)
    starts = range(0, max(1, len(x) - _SIZE // 4), hop)
    for i, a in enumerate(starts):
        part = x[a: a + _SIZE]
        part = np.pad(part, (0, _SIZE - len(part)))
        stems = s.run(["stems"], {"mix": np.stack([part, part])[None].astype(np.float32)})[0][0]
        out[a: a + _SIZE] += stems[3].mean(0) * window
        weight[a: a + _SIZE] += window
        step((i + 1) / len(starts))
    return resample((out / weight)[: len(x)], _RATE, RATE)[: len(wav)]
