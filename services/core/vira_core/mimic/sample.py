"""Memilih bagian terbaik dari rekaman contoh: orang yang paling banyak bicara, jernih, dan tidak tertimpa suara lain."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np

from .engine import RATE

HOP = 512 / 16000  # detik per potongan pendeteksi ucapan
BEST, LEAST = 7.0, 3.0  # detik ucapan yang dipakai, dan paling sedikit yang masih bisa ditiru
CROWD = "Terdengar lebih dari satu orang. Yang ditiru adalah suara yang paling banyak bicara."
MUSIC = "Ada musik atau suara lain di belakangnya, jadi hasilnya bisa kurang bersih. Rekaman orang bicara tanpa musik jauh lebih bagus."


class Unusable(Exception):
    """Rekamannya tidak bisa dipakai. Pesannya ditampilkan apa adanya kepada pengguna."""


@dataclass
class Sample:
    clip: np.ndarray
    parts: list[tuple[float, float]]  # detik di rekaman asli
    noise: float  # selisih keras ucapan dengan latarnya dalam dB, makin besar makin jernih
    others: bool  # ada orang lain di rekaman ini
    notes: list[str] = field(default_factory=list)


def down(wav: np.ndarray) -> np.ndarray:
    """24 kHz ke 16 kHz tanpa bunyi palsu, dikerjakan per potong supaya rekaman panjang tidak memakan memori."""
    k = np.arange(-24, 25)
    low = np.sinc(k * 0.63) * np.hamming(49)
    x = np.convolve(wav, (low / low.sum()).astype(np.float32), "same")
    n = len(wav) * 2 // 3
    return np.interp(np.arange(n) * 1.5, np.arange(len(x)), x).astype(np.float32)


def speech(wav: np.ndarray, vad) -> np.ndarray:
    """Peluang ada orang bicara untuk setiap 32 ms."""
    x = down(wav)
    peak = float(np.percentile(np.abs(x), 99.5)) if len(x) else 0
    x = x * min(10, 0.5 / peak) if peak > 1e-4 else x
    vad.reset()
    return np.array([vad(x[i: i + 512]) for i in range(0, len(x) - 511, 512)], np.float32)


def spans(p: np.ndarray, loud: np.ndarray, gap: float = 0.25, least: float = 0.6, most: float = 6.0) -> list[tuple[float, float]]:
    """Kalimat-kalimat dalam rekaman, dalam detik. Jeda pendek dianggap masih satu kalimat.

    Suara tinggi khas anime sering hanya diragukan pendeteksinya, jadi yang ragu tetap dihitung kalau bunyinya sekeras orang bicara."""
    out: list[list[float]] = []
    for i in np.flatnonzero((p > 0.5) | ((p > 0.12) & loud)):
        a, b = float(i * HOP), float((i + 1) * HOP)
        if out and a - out[-1][1] <= gap and b - out[-1][0] <= most:
            out[-1][1] = b
        else:
            out.append([a, b])
    return [(a, b) for a, b in out if b - a >= least and p[int(a / HOP): int(b / HOP) + 1].max() > 0.4]


def loudness(x: np.ndarray) -> np.ndarray:
    n = len(x) // 480
    return 10 * np.log10(np.mean(np.square(x[: n * 480].reshape(n, 480)), 1) + 1e-9) if n else np.array([-90.0])


def choose(wav: np.ndarray, vad, color: Callable[[np.ndarray], np.ndarray], best: float = BEST) -> Sample:
    if len(wav) < RATE or float(np.abs(wav).max()) < 0.003:
        raise Unusable("Rekamannya kosong atau terlalu pelan. Coba berkas lain.")
    p, level = speech(wav, vad), loudness(wav)
    level = np.interp(np.arange(len(p)) * HOP, np.arange(len(level)) * 0.02, level)
    found = spans(p, level > np.percentile(level, 95) - 25)
    total = sum(b - a for a, b in found)
    if total < LEAST:
        raise Unusable(f"Baru terdengar {total:.0f} detik orang bicara. Butuh paling sedikit {LEAST:.0f} detik, dan paling bagus 10 detik atau lebih." if total >= 1 else "Tidak terdengar orang bicara di rekaman ini. Pastikan isinya suara orang berbicara, bukan hanya musik.")

    # Latar diukur dari sela-sela kalimat. Kalau tidak ada selanya, dari saat paling pelan di dalam kalimat.
    quiet = np.ones(len(p), bool)
    for a, b in found:
        quiet[max(0, int(a / HOP) - 4): int(b / HOP) + 5] = False
    floor = float(np.median(level[quiet])) if quiet.sum() > 15 else float(np.percentile(level, 3))

    def piece(a: float, b: float) -> np.ndarray:
        return wav[int(a * RATE): int(b * RATE)]

    # Rekaman panjang cukup dinilai dari 24 kalimat yang tersebar, supaya tidak lama.
    long = [s for s in found if s[1] - s[0] >= 1.0]
    test = long if sum(b - a for a, b in long) >= best else found
    if len(test) > 24:
        test = [test[int(i)] for i in np.linspace(0, len(test) - 1, 24)]
    colors = np.stack([color(piece(a, b)) for a, b in test])
    length = np.array([b - a for a, b in test])
    near = colors @ colors.T
    main = int(np.argmax(np.where(near > 0.45, near, 0) @ length))  # yang paling banyak temannya adalah tokoh utamanya
    same = near[main] > 0.45
    center = (colors[same] * length[same, None]).sum(0)
    center /= np.linalg.norm(center)
    alike = colors @ center
    loud = np.array([float(np.percentile(loudness(piece(a, b)), 75)) for a, b in test])
    clipped = np.array([float(np.mean(np.abs(piece(a, b)) > 0.985)) for a, b in test])
    score = alike + np.clip((loud - floor) / 40, 0, 1) - np.clip(clipped * 50, 0, 1) + np.clip(length / 10, 0, 0.3)
    picked, have = [], 0.0
    for i in np.argsort(-score):
        if have >= best or (alike[i] < 0.5 and have >= LEAST):
            break
        a, b = test[i]
        b = min(b, a + best - have + 0.3)
        if b - a >= 0.6:
            picked.append((a, b))
            have += b - a
    picked.sort()
    if have < LEAST:  # kalimat pendek-pendek: ambil semuanya yang ada
        picked = found[: next((k for k in range(1, len(found) + 1) if sum(b - a for a, b in found[:k]) >= best), len(found))]

    rest, fade = np.zeros(int(0.12 * RATE), np.float32), int(0.01 * RATE)
    ramp, clip = np.linspace(0, 1, fade, dtype=np.float32), []
    for a, b in picked:
        x = piece(max(0, a - 0.04), b + 0.06).astype(np.float32).copy()
        x[:fade] *= ramp
        x[-fade:] *= ramp[::-1]
        clip += [x, rest]
    x = np.concatenate(clip[:-1])
    x = x * min(20, 0.7 / max(1e-4, float(np.percentile(np.abs(x), 99.8))))
    noise = float(np.percentile(np.concatenate([loudness(piece(a, b)) for a, b in picked]), 75)) - floor
    others = float(length[near[main] < 0.3].sum()) > max(1.5, 0.12 * float(length.sum()))
    s = Sample(np.clip(x, -1, 1), [(round(a, 2), round(b, 2)) for a, b in picked], noise, others)
    if noise < 18:
        s.notes.append(MUSIC)
    if others:
        s.notes.append(CROWD)
    if have < 5:
        s.notes.append("Contohnya pendek. Kalau hasilnya kurang mirip, coba rekaman yang lebih panjang.")
    return s
