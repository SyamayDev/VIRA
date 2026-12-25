"""Menyiapkan pengubah suara: python -m vira_core.mimic.convert <folder unduhan> <folder tujuan>

Unduhannya bentuk ringkas (8 bit) supaya kecil. Di CPU, bentuk itu lebih lambat daripada angka biasa, jadi bobotnya dibuka lagi di sini.
Penyandi aslinya juga dipisah: bagian yang membaca ucapan dipakai terus, bagian yang mengenali warna suara hanya dipakai saat belajar."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import onnx
from onnx import helper, numpy_helper
from onnx.utils import Extractor

PARTS = {"ucapan": ("speech_encoder", "audio_values", ["audio_tokens"]), "warna": ("speech_encoder", "audio_values", ["speaker_embeddings", "speaker_features"]), "bunyi": ("conditional_decoder", "", [])}


def unpack(q: np.ndarray, scale: np.ndarray, zero: np.ndarray | None, rows: int, cols: int, bits: int, block: int) -> np.ndarray:
    """Kebalikan dari MatMulNBits. Hasilnya matriks [cols, rows] seperti yang diminta MatMul."""
    q = q.reshape(cols, -1, block * bits // 8)
    if bits == 4:
        q = np.stack([q & 15, q >> 4], -1).reshape(cols, q.shape[1], block)
    n = q.shape[1]
    if zero is None:
        z = np.full((cols, n), 1 << (bits - 1), np.float32)
    elif bits == 4:
        z = zero.reshape(cols, -1)
        z = np.stack([z & 15, z >> 4], -1).reshape(cols, -1)[:, :n].astype(np.float32)
    else:
        z = zero.reshape(cols, n).astype(np.float32)
    return ((q.astype(np.float32) - z[..., None]) * scale.reshape(cols, n, 1)).reshape(cols, -1)[:, :rows].T


def widen(model: onnx.ModelProto) -> None:
    g = model.graph
    held = {i.name: i for i in g.initializer}
    dead = set()
    for k, n in enumerate(g.node):
        if n.op_type != "MatMulNBits":
            continue
        a = {x.name: helper.get_attribute_value(x) for x in n.attribute}
        if len(n.input) > 4 and any(n.input[4:]):
            raise ValueError("Bentuk bobotnya tidak dikenal")
        raw = [numpy_helper.to_array(held[i]) if i else None for i in n.input[1:4]]
        w = unpack(raw[0], raw[1], raw[2] if len(raw) > 2 else None, a["K"], a["N"], a["bits"], a["block_size"])
        name = f"{n.output[0]}_bobot"
        g.initializer.append(numpy_helper.from_array(w.astype(np.float32), name))
        dead.update(i for i in n.input[1:4] if i)
        g.node[k].CopyFrom(helper.make_node("MatMul", [n.input[0], name], list(n.output), n.name))
    keep = [i for i in g.initializer if i.name not in dead]
    del g.initializer[:]
    g.initializer.extend(keep)


def main(src: Path, dst: Path) -> None:
    dst.mkdir(parents=True, exist_ok=True)
    whole: dict[str, onnx.ModelProto] = {}
    for part, (file, inp, outs) in PARTS.items():
        if file not in whole:
            whole.clear()
            whole[file] = onnx.load(str(src / f"{file}_quantized.onnx"))
            widen(whole[file])
        m = Extractor(whole[file]).extract_model([inp], outs) if outs else whole[file]
        for old in (dst / f"{part}.onnx", dst / f"{part}.onnx_data"):
            old.unlink(missing_ok=True)
        onnx.save(m, str(dst / f"{part}.onnx"), save_as_external_data=True, location=f"{part}.onnx_data", size_threshold=1024)
        print(f"  {part}: {(dst / f'{part}.onnx_data').stat().st_size / 1e6:.0f} MB", flush=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
