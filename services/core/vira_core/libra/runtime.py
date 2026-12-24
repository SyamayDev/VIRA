"""Menjalankan Libra di CPU dan mengeluarkan suaranya sepotong-sepotong selagi kalimatnya masih dibuat."""

from __future__ import annotations

import json
import queue
import re
import threading
from collections.abc import Callable, Iterator
from pathlib import Path

import numpy as np

RATE = 24000
FRAME = 1920  # 80 milidetik
FIRST = 8  # bingkai di potongan pertama: cukup pendek supaya cepat terdengar, cukup panjang supaya tidak terputus
# Suara VIRA sendiri: campuran suara bawaan Libra. Diukur 23 Des 2026 dengan UTMOS (nilai kealamian 1 sampai 5, tiga kali uji):
# maya 3,5 dan aliya 3,5, tetapi campurannya 3,8.
BLENDS = {"mayla": {"maya": 0.6, "aliya": 0.4}, "mayna": {"maya": 0.6, "nina": 0.4}, "malina": {"maya": 0.4, "aliya": 0.3, "nina": 0.3}}
TAG = re.compile(r"<[^<>]{1,40}>")
_STOP = object()


def _session(path: Path, threads: int, spin: bool):
    import onnxruntime as ort

    o = ort.SessionOptions()
    o.intra_op_num_threads = threads
    o.log_severity_level = 3
    o.add_session_config_entry("session.intra_op.allow_spinning", "1" if spin else "0")
    return ort.InferenceSession(str(path), o, providers=["CPUExecutionProvider"])


class _Stack:
    """Satu tumpukan lapis dengan ingatan yang ditulis di tempat, jadi tidak ada yang disalin ulang tiap langkah."""

    def __init__(self, path: Path, layers: int, width: int, threads: int, outputs: tuple[str, ...]) -> None:
        self.session, self.layers, self.outputs = _session(path, threads, threads > 1), layers, outputs
        self.room = self.used = 0
        self.memory: dict = {}
        self.x, self.last, self.total = (self._value(a) for a in (np.zeros((1, 1, width), np.float32), np.zeros(1, np.int32), np.array(0, np.int32)))

    @staticmethod
    def _value(a: np.ndarray):
        import onnxruntime as ort

        return ort.OrtValue.ortvalue_from_numpy(a)

    def reset(self, room: int) -> None:
        self.used = 0
        if room > self.room:
            self.room = room
            self.memory = {f"{k}.{i}": self._value(np.zeros((1, 8, room, 128), np.float32)) for k in "kv" for i in range(self.layers)}
            self.binding = self._bind(self.x)

    def _bind(self, x):
        b = self.session.io_binding()
        for name, v in (("x", x), ("seqlens_k", self.last), ("total", self.total)):
            b.bind_ortvalue_input(name, v)
        for name in self.outputs:
            b.bind_output(name)
        for k, v in self.memory.items():
            b.bind_ortvalue_input("past_" + k, v)
            b.bind_ortvalue_output("present_" + k, v)
        return b

    def __call__(self, x: np.ndarray) -> list[np.ndarray]:
        x = np.ascontiguousarray(x[None], np.float32)
        self.used += x.shape[1]
        if self.used > self.room:
            raise ValueError("Kalimat terlalu panjang untuk suara Libra")
        self.last.update_inplace(np.array([self.used - 1], np.int32))
        self.total.update_inplace(np.array(self.used, np.int32))
        if x.shape[1] == 1:
            self.x.update_inplace(x)
            b = self.binding
        else:
            b = self._bind(self._value(x))
        self.session.run_with_iobinding(b)
        return [v.numpy()[0] for v in b.get_outputs()[: len(self.outputs)]]


def _mix(h: np.ndarray) -> np.ndarray:
    h = (h ^ (h >> np.uint32(16))) * np.uint32(0x85EBCA6B)
    h = (h ^ (h >> np.uint32(13))) * np.uint32(0xC2B2AE35)
    return h ^ (h >> np.uint32(16))


def pick(logits: np.ndarray, top: int, temperature: float, seed: int, frame: int, group: int) -> int:
    """Pilihan acak yang bisa diulang, dari beberapa kode teratas. Hasilnya sama dengan pustaka aslinya."""
    ids = np.argpartition(logits, -top)[-top:]
    with np.errstate(over="ignore", divide="ignore", invalid="ignore"):
        h = _mix(np.array([(seed * 0x9E3779B1 + frame * 0x85EBCA77 + group * 0xC2B2AE3D) & 0xFFFFFFFF], np.uint32))
        h = _mix(_mix(h ^ (ids.astype(np.uint32) * np.uint32(0x27D4EB2F))) + np.uint32(0x6A09E667))
        noise = -np.log(-np.log(((h >> np.uint32(8)).astype(np.float32) + 0.5) / float(1 << 24)))
    y = logits[ids] / temperature + noise
    return int(ids[np.argmax(np.where(np.isnan(y), -np.inf, y))])


def quietest(wav: np.ndarray, start: int, end: int) -> int:
    """Titik terpelan di antara start dan end, tepat di perpindahan tanda gelombangnya."""
    n = RATE // 100
    k = (end - start) // n
    if k < 1:
        return end
    at = start + int((wav[start:start + k * n].reshape(k, n) ** 2).mean(1).argmin()) * n
    turn = np.flatnonzero(np.signbit(wav[at:at + n - 1]) != np.signbit(wav[at + 1:at + n]))
    return at + int(turn[0]) + 1 if len(turn) else at


class Runtime:
    def __init__(self, folder: Path, cores: int = 8) -> None:
        from tokenizers import Tokenizer

        self.cfg = json.loads((folder / "config.json").read_text(encoding="utf-8"))
        self.tok = Tokenizer.from_file(str(folder / "tokenizer.json"))
        self.t = {p.stem: np.load(p) for p in folder.glob("*.npy")}
        width = self.cfg["talker"]["hidden"]
        self.talker = _Stack(folder / "talker.onnx", self.cfg["talker"]["layers"], width, max(2, min(6, cores // 2)), ("h", "logits"))
        self.sub = _Stack(folder / "predictor.onnx", self.cfg["predictor"]["layers"], width, max(1, min(3, cores // 4)), ("h",))
        self.decoder = _session(folder / "decoder.onnx", max(2, min(10, cores // 2 + 2)), False)
        self.fresh = {i.name: i.shape for i in self.decoder.get_inputs() if i.name not in ("codes", "start")}
        self.voices = {v["name"]: v for v in self.cfg["voices"]}
        self.cfg["sampling"].update(temperature=0.7, sub_temperature=0.6)  # sedikit lebih bervariasi dari bawaan 0,5, kejelasannya sama
        for name, parts in BLENDS.items():
            self._blend(name, parts)

    def _blend(self, name: str, parts: dict[str, float]) -> None:
        """Warna suara Libra adalah satu baris angka, jadi suara baru cukup rata-rata berbobot dengan panjang yang sama."""
        table = self.t["code"]
        rows = [table[self.voices[n]["id"]].astype(np.float32) for n in parts]
        mix = sum(w * r for w, r in zip(parts.values(), rows, strict=True))
        mix *= np.mean([np.linalg.norm(r) for r in rows]) / np.linalg.norm(mix)
        self.t["code"] = np.vstack([table, mix[None].astype(table.dtype)])
        self.voices[name] = {"name": name, "id": len(table)}

    # teks menjadi masukan
    def prompt(self, text: str, voice: str, lang: str, style: str | None) -> np.ndarray:
        c, k, t = self.cfg["codec_ids"], self.cfg["tokens"], self.t

        def ids(s: str) -> list[int]:
            return self.tok.encode(s, add_special_tokens=False).ids

        text = " ".join(TAG.sub(lambda m: f"{m.group()} ", text).split())
        body = ids(f"<|im_start|>assistant\n{text}<|im_end|>\n<|im_start|>assistant\n")[3:-5]
        role = (ids(f"<|im_start|>user\n{style}<|im_end|>\n") if style else []) + [k["im_start"], k["assistant"], k["newline"]]
        control = [c["think"], c["think_bos"], self.cfg["languages"][lang]["id"], c["think_eos"], self.voices[voice]["id"], c["pad"]]
        words = role + [k["tts_pad"]] * 5 + [k["tts_bos"]] + body + [k["tts_eos"], k["tts_pad"]]
        codes = control + [c["pad"]] * (len(body) + 1) + [c["bos"]]
        y = (t["text_a"][words].astype(np.float32) @ t["text_b"]) @ t["fc1"] + t["fc1_bias"]
        x = (y / (1 + np.exp(-y))) @ t["fc2"] + t["fc2_bias"]
        x[len(role):] += t["code"][codes]
        return x

    # masukan menjadi kode suara
    def frames(self, x: np.ndarray, seed: int, limit: int) -> Iterator[list[int]]:
        t, s, eos = self.t, self.cfg["sampling"], self.cfg["codec_ids"]["eos"]
        low, high = self.cfg["suppressed_code0"]
        groups = self.cfg["num_code_groups"]
        self.talker.reset(-(-(len(x) + limit) // 256) * 256)
        h, logits = self.talker(x)
        seen = np.zeros(len(logits), bool)
        for f in range(limit):
            z = np.where(seen, np.where(logits < 0, logits * s["repetition_penalty"], logits / s["repetition_penalty"]), logits)
            keep = z[eos] if f >= s["min_new_frames"] else -np.inf
            z[low:high] = -np.inf
            z[eos] = keep
            c = pick(z, s["top_k"], s["temperature"], seed, f, 0)
            if c == eos:
                return
            seen[c] = True
            self.sub.reset(groups + 1)
            e = t["code"][c]
            codes, mix, step = [c], e + t["pad"], np.stack([h, e])
            for g in range(1, groups):
                (o,) = self.sub(step)
                c = pick(t["out_u"][g - 1] @ (t["out_v"][g - 1] @ o), s["sub_top_k"], s["sub_temperature"], seed, f, g)
                codes.append(c)
                e = t["sub_a"][g - 1][c] @ t["sub_b"][g - 1]
                mix = mix + e
                step = e[None]
            yield codes
            if f + 1 < limit:
                h, logits = self.talker(mix[None])

    # kode menjadi gelombang suara
    def waves(self, chunks: Iterator[list[list[int]]]) -> Iterator[np.ndarray]:
        state = {k: np.zeros(s, np.float32) for k, s in self.fresh.items()}
        names, at = ["wave", *("new_" + k for k in state)], 0
        for chunk in chunks:
            r = self.decoder.run(names, {"codes": np.array(chunk, np.int64)[None], "start": np.array([at], np.int64), **state})
            state = dict(zip(state, r[1:], strict=True))
            at += len(chunk)
            yield r[0][0]

    def stream(self, text: str, voice: str, lang: str = "id", style: str | None = None, seed: int = 0,
               cancelled: Callable[[], bool] = lambda: False) -> Iterator[np.ndarray]:
        """Potongan suara yang berhenti di titik sunyi. Kode dan gelombangnya dihitung bersamaan di dua benang."""
        x = self.prompt(text, voice, lang, style)
        seconds = max(0.6, len(TAG.sub("", text)) / self.cfg["languages"][lang]["chars_per_second"]) + 0.6 * len(TAG.findall(text))
        limit = min(500, int(seconds * 12.5 * 2.2) + 25)
        ready: queue.Queue = queue.Queue()
        stop = threading.Event()

        def think() -> None:
            try:
                for codes in self.frames(x, seed, limit):
                    if stop.is_set() or cancelled():
                        break
                    ready.put(codes)
                ready.put(_STOP)
            except Exception as e:
                ready.put(e)

        def chunks() -> Iterator[list[list[int]]]:
            size, done = FIRST, False
            while not done:
                chunk: list = []
                while len(chunk) < size and not done:
                    item = ready.get()
                    if isinstance(item, Exception):
                        raise item
                    if item is _STOP:
                        done = True
                    else:
                        chunk.append(item)
                if chunk:
                    yield chunk
                size = 8

        worker = threading.Thread(target=think, daemon=True)
        worker.start()
        held, heard, silent = np.zeros(0, np.float32), False, 0
        pad = RATE // 20
        try:
            for wave in self.waves(chunks()):
                if cancelled():
                    return
                held = np.concatenate([held, wave])
                loud = np.flatnonzero(np.abs(held) > 0.008)
                if not len(loud):
                    silent += len(wave)
                    if heard and silent > 1.6 * RATE:  # kalimatnya sudah selesai, tetapi modelnya terus mengisi hening
                        break
                    continue
                silent = 0
                if not heard:  # hening di awal dibuang supaya langsung terdengar
                    heard, held = True, held[max(0, loud[0] - pad):]
                    loud = loud - max(0, loud[0] - pad)
                # Pemutarnya menyambung tepat per sampel, jadi cukup dipotong di titik terpelan. Hening di ujung ditahan
                # dulu, karena mungkin itu akhir kalimat.
                end = min(len(held), int(loud[-1]) + pad)
                cut = end if end < len(held) else quietest(held, end - min(end // 3, RATE // 4), end)
                yield held[:cut]
                held = held[cut:]
            loud = np.flatnonzero(np.abs(held) > 0.008)
            if heard and len(loud):
                yield held[:int(loud[-1]) + pad]
        finally:
            stop.set()
            worker.join(5)
