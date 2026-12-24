"""Menyusun ulang graf ONNX Libra yang asli menjadi graf ringkas. Dijalankan sekali saat pemasangan.

    python -m vira_core.libra.convert <folder unduhan> <folder tujuan>

Bobotnya sama. Yang berubah hanya cara menghitungnya: satu operasi GroupQueryAttention menggantikan puluhan operasi
kecil per lapis, dan matriksnya disimpan 8-bit. Dengan bits=32 hasilnya sama persis dengan graf asli.
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import numpy as np

HEAD_DIM, HEADS, KV_HEADS, MAX_LEN = 128, 16, 8, 2048


def _weights(path: Path) -> tuple[dict, list, list]:
    """Semua bobot, lalu matriks dan skala norma sesuai urutan pemakaiannya di graf."""
    import onnx
    from onnx import numpy_helper

    g = onnx.load(path).graph
    w = {i.name: numpy_helper.to_array(i) for i in g.initializer}
    mats = [w[n.input[1]] for n in g.node if n.op_type == "MatMul" and n.input[1] in w]
    norms = [w[x] for n in g.node if n.op_type == "Mul" for x in n.input if x in w]
    return w, mats, norms


def quantize(w: np.ndarray, block: int = 32) -> tuple[np.ndarray, np.ndarray]:
    """Matriks [K, N] menjadi 8-bit simetris per blok, dalam susunan yang dipakai MatMulNBits."""
    k, n = w.shape
    blocks = -(-k // block)
    a = np.zeros((n, blocks * block), np.float32)
    a[:, :k] = w.T
    a = a.reshape(n, blocks, block)
    scale = np.take_along_axis(a, np.abs(a).argmax(-1, keepdims=True), -1) / -128
    scale = np.where(scale == 0, 1, scale).astype(np.float32)
    return np.clip(np.round(a / scale) + 128, 0, 255).astype(np.uint8), scale[..., 0]


class _Graph:
    def __init__(self, bits: int) -> None:
        self.bits, self.nodes, self.inits, self.count = bits, [], [], 0

    def name(self, kind: str) -> str:
        self.count += 1
        return f"{kind}{self.count}"

    def init(self, name: str, a) -> str:
        from onnx import numpy_helper

        self.inits.append(numpy_helper.from_array(np.ascontiguousarray(a).reshape(np.shape(a)), name))
        return name

    def op(self, kind: str, inputs: list[str], outputs: list[str] | None = None, domain: str = "", **attrs) -> str:
        from onnx import helper

        out = outputs or [self.name("t")]
        self.nodes.append(helper.make_node(kind, inputs, out, domain=domain, **attrs))
        return out[0]

    def mat(self, x: str, w: np.ndarray) -> str:
        name = self.name("w")
        if self.bits == 32:
            return self.op("MatMul", [x, self.init(name, w)])
        q, scale = quantize(w)
        return self.op("MatMulNBits", [x, self.init(name + "q", q), self.init(name + "s", scale)], domain="com.microsoft",
                       K=w.shape[0], N=w.shape[1], bits=8, block_size=32, accuracy_level=4)

    def rms(self, x: str, scale: np.ndarray) -> str:
        return self.op("SimplifiedLayerNormalization", [x, self.init(self.name("r"), scale)], axis=-1, epsilon=1e-6, stash_type=1)


def _stack(g: _Graph, x: str, layers: int, mats: list, norms: list) -> tuple[str, list, list, list]:
    from onnx import TensorProto, helper

    angle = np.arange(MAX_LEN)[:, None] / (1e6 ** (np.arange(0, HEAD_DIM, 2) / HEAD_DIM))[None]
    cos, sin = g.init("cos", np.cos(angle).astype(np.float32)), g.init("sin", np.sin(angle).astype(np.float32))
    split = {h: g.init(f"split{h}", np.array([1, -1, h, HEAD_DIM])) for h in (HEADS, KV_HEADS)}
    join = {h: g.init(f"join{h}", np.array([1, -1, h * HEAD_DIM])) for h in (HEADS, KV_HEADS)}
    m, n = iter(mats), iter(norms)
    inputs, outputs = [], []

    def low(y: str) -> str:  # setiap matriks aslinya sudah berupa perkalian dua matriks ramping
        return g.mat(g.mat(y, next(m)), next(m))

    def normed(y: str, h: int) -> str:
        return g.op("Reshape", [g.rms(g.op("Reshape", [y, split[h]]), next(n)), join[h]])

    for i in range(layers):
        a = g.rms(x, next(n))
        q = normed(low(a), HEADS)
        k = normed(low(a), KV_HEADS)
        v = low(a)
        past, now = [f"past_k.{i}", f"past_v.{i}"], [f"present_k.{i}", f"present_v.{i}"]
        att = g.op("GroupQueryAttention", [q, k, v, *past, "seqlens_k", "total", cos, sin], [g.name("t"), *now], "com.microsoft",
                   num_heads=HEADS, kv_num_heads=KV_HEADS, do_rotary=1, rotary_interleaved=0)
        x = g.op("Add", [x, low(att)])
        a = g.rms(x, next(n))
        gate = g.op("QuickGelu", [low(a)], domain="com.microsoft", alpha=1.0)
        x = g.op("Add", [x, low(g.op("Mul", [gate, low(a)]))])
        shape = [1, KV_HEADS, "M", HEAD_DIM]
        inputs += [helper.make_tensor_value_info(p, TensorProto.FLOAT, shape) for p in past]
        outputs += [helper.make_tensor_value_info(p, TensorProto.FLOAT, shape) for p in now]
    x = g.op("Gather", [x, g.init("last", np.array(-1))], axis=1)
    return g.rms(x, next(n)), inputs, outputs, list(m)


def _save(g: _Graph, path: Path, inputs: list, outputs: list, results: dict[str, int], width: int) -> None:
    import onnx
    from onnx import TensorProto, helper

    head = [helper.make_tensor_value_info("x", TensorProto.FLOAT, [1, "T", width]),
            helper.make_tensor_value_info("seqlens_k", TensorProto.INT32, [1]), helper.make_tensor_value_info("total", TensorProto.INT32, [])]
    out = [helper.make_tensor_value_info(k, TensorProto.FLOAT, [1, v]) for k, v in results.items()]
    model = helper.make_model(helper.make_graph(g.nodes, path.stem, head + inputs, out + outputs, g.inits), ir_version=9,
                              opset_imports=[helper.make_opsetid("", 17), helper.make_opsetid("com.microsoft", 1)])
    onnx.save(model, path)


def convert(src: Path, dst: Path, bits: int = 8) -> None:
    cfg = json.loads((src / "config.json").read_text(encoding="utf-8"))
    tmp = dst / "sementara"
    tmp.mkdir(parents=True, exist_ok=True)
    w, mats, norms = _weights(src / "onnx" / "predictor.onnx")
    g = _Graph(bits)
    x = g.op("Add", [g.mat("x", mats[0]), g.init("bias", w["proj.b"])])
    h, i, o, rest = _stack(g, x, cfg["predictor"]["layers"], mats[1:], norms)
    if rest:
        raise ValueError("Susunan model Libra berbeda dari yang dikenal")
    g.op("Identity", [h], ["h"])
    _save(g, tmp / "predictor.onnx", i, o, {"h": cfg["predictor"]["hidden"]}, cfg["talker"]["hidden"])
    emb = {"sub_a": w["eA"], "sub_b": w["eB"], "out_u": w["hU"], "out_v": w["hV"], "code": w["codec_emb.W"]}

    w, mats, norms = _weights(src / "onnx" / "talker.onnx")
    width = cfg["talker"]["hidden"]
    first = next(j for j, a in enumerate(mats) if a.shape[0] == width and a.shape[1] < width)
    fc1, fc2 = (a for a in mats[:first] if a.shape == (width, width))
    for j in range(cfg["num_code_groups"] - 1):  # bagian kecil memakai tabel yang sama, jadi cukup disimpan sekali
        if not (np.array_equal(w[f"pred_emb.{j}.A"], emb["sub_a"][j]) and np.array_equal(w[f"pred_emb.{j}.B"], emb["sub_b"][j])):
            raise ValueError("Tabel kode Libra berbeda dari yang dikenal")
    g = _Graph(bits)
    h, i, o, rest = _stack(g, "x", cfg["talker"]["layers"], mats[first:], norms)
    g.op("Identity", [h], ["h"])
    g.op("Identity", [g.mat(h, rest[0])], ["logits"])
    _save(g, tmp / "talker.onnx", i, o, {"h": width, "logits": cfg["talker"]["vocab"]}, width)
    emb |= {"text_a": w["text_emb.A"].astype(np.float16), "text_b": w["text_emb.B"], "fc1": fc1, "fc1_bias": w["fc1.b"],
            "fc2": fc2, "fc2_bias": w["fc2.b"], "pad": w["pad"]}
    for name, a in emb.items():
        np.save(tmp / f"{name}.npy", a)
    for name in ("config.json", "tokenizer.json", "onnx/decoder.onnx"):
        shutil.copyfile(src / name, tmp / Path(name).name)
    for p in tmp.iterdir():  # dipindah paling akhir, supaya pemasangan yang terputus tidak terlihat seperti sudah selesai
        if p.name != "talker.onnx":
            p.replace(dst / p.name)
    (tmp / "talker.onnx").replace(dst / "talker.onnx")
    tmp.rmdir()


if __name__ == "__main__":
    convert(Path(sys.argv[1]), Path(sys.argv[2]))
    print("  terpasang suara Libra", flush=True)
