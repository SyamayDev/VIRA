"""Penghitung yang aman: hanya angka, teks, perbandingan, dan beberapa fungsi. Tidak ada akses ke Python."""

from __future__ import annotations

import ast
import math
import operator as op
import re
from collections.abc import Callable, Mapping
from typing import Any

from .base import ToolError

_BIN = {ast.Add: op.add, ast.Sub: op.sub, ast.Mult: op.mul, ast.Div: op.truediv, ast.FloorDiv: op.floordiv, ast.Mod: op.mod}
_CMP = {ast.Eq: op.eq, ast.NotEq: op.ne, ast.Lt: op.lt, ast.LtE: op.le, ast.Gt: op.gt, ast.GtE: op.ge}


def _flat(args):
    for a in args:
        yield from a if isinstance(a, (list, tuple)) else (a,)


def _avg(*a):
    v = [x for x in _flat(a) if x is not None]
    return sum(v) / len(v) if v else 0


FUNCS: dict[str, Callable] = {
    "sum": lambda *a: sum(_flat(a)), "jumlah": lambda *a: sum(_flat(a)), "avg": _avg, "average": _avg, "mean": _avg, "rata": _avg, "rata_rata": _avg,
    "min": lambda *a: min(_flat(a)), "max": lambda *a: max(_flat(a)), "round": lambda x, n=0: round(x, int(n)), "abs": abs,
    "sqrt": math.sqrt, "log": math.log10, "ln": math.log, "sin": math.sin, "cos": math.cos, "tan": math.tan, "ceil": math.ceil, "floor": math.floor,
    "if_": lambda c, a, b: a if c else b, "contains": lambda a, b: str(b).lower() in str(a).lower(), "lower": lambda a: str(a).lower(),
}
_CONST = {"pi": math.pi, "e": math.e, "true": True, "false": False}


def key(name: str) -> str:
    return re.sub(r"\W+", "_", name.strip().lower()).strip("_")


def evaluate(expr: str, names: Mapping[str, Any] | None = None) -> Any:
    """Contoh: (12.500 + 7500) * 3, atau round(rata(matematika, bahasa), 1) dengan names berisi nilai kolom."""
    text = re.sub(r"\[([^\]]+)\]", lambda m: key(m[1]), expr.strip().lstrip("="))
    text = re.sub(r"(?<![\w.,])(\d{1,3}(?:\.\d{3})+)(?![\w.])", lambda m: m[1].replace(".", ""), text)  # 1.250.000 gaya Indonesia
    text = re.sub(r"(\d+(?:\.\d+)?)\s*%", r"(\1/100)", text)
    text = re.sub(r"\bif\s*\(", "if_(", text, flags=re.I).replace("^", "**").replace("×", "*").replace("÷", "/").replace("<>", "!=")
    text = re.sub(r"(?<![<>=!])=(?!=)", "==", text)
    if len(text) > 500:
        raise ToolError("Rumusnya terlalu panjang")
    try:
        tree = ast.parse(text.strip(), mode="eval").body
    except (SyntaxError, ValueError) as e:
        raise ToolError(f"Rumus tidak bisa dibaca: {expr}") from e
    vals = names or {}

    def walk(n: ast.AST) -> Any:
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float, str, bool)):
            return n.value
        if isinstance(n, ast.Name):
            k = key(n.id)
            if k in vals:
                return vals[k]
            if k in _CONST:
                return _CONST[k]
            raise ToolError(f"'{n.id}' tidak dikenal. Yang ada: {', '.join(list(vals)[:20]) or 'hanya angka'}")
        if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Pow):
            a, b = walk(n.left), walk(n.right)
            if abs(b) > 100 or abs(a) > 1e9:
                raise ToolError("Pangkatnya terlalu besar")
            return a ** b
        if isinstance(n, ast.BinOp) and type(n.op) in _BIN:
            return _BIN[type(n.op)](walk(n.left), walk(n.right))
        if isinstance(n, ast.UnaryOp):
            v = walk(n.operand)
            return -v if isinstance(n.op, ast.USub) else (not v) if isinstance(n.op, ast.Not) else v
        if isinstance(n, ast.BoolOp):
            parts = [walk(v) for v in n.values]
            return all(parts) if isinstance(n.op, ast.And) else any(parts)
        if isinstance(n, ast.Compare):
            left = walk(n.left)
            for o, c in zip(n.ops, n.comparators, strict=True):
                right = walk(c)
                a, b = (left.lower(), right.lower()) if isinstance(left, str) and isinstance(right, str) else (left, right)
                if type(o) not in _CMP or not _CMP[type(o)](a, b):
                    return False
                left = right
            return True
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id.lower() in FUNCS and not n.keywords:
            return FUNCS[n.func.id.lower()](*[walk(a) for a in n.args])
        raise ToolError(f"Bagian rumus ini tidak didukung: {ast.unparse(n)[:60]}")

    try:
        return walk(tree)
    except ZeroDivisionError as e:
        raise ToolError("Ada pembagian dengan nol") from e
    except (TypeError, ValueError, OverflowError) as e:
        raise ToolError(f"Rumus tidak bisa dihitung: {e}") from e


_ID = re.compile(r"^-?\d{1,3}(\.\d{3})+(,\d+)?$")
_EN = re.compile(r"^-?\d{1,3}(,\d{3})+(\.\d+)?$")


def number(text: Any) -> tuple[float | int | None, str]:
    """'Rp1.200.000' menjadi (1200000, 'rp'). Jenisnya: rp, usd, %, atau kosong. None kalau bukan angka."""
    if isinstance(text, (int, float)) and not isinstance(text, bool):
        return text, ""
    s = str(text).strip()
    kind = ""
    if m := re.match(r"^(rp\.?|idr)\s*", s, re.I):
        kind, s = "rp", s[m.end():]
    elif s.startswith("$"):
        kind, s = "usd", s[1:].strip()
    if s.endswith("%"):
        kind, s = "%", s[:-1].strip()
    if m := re.match(r"^(-?[\d.,]+)\s*(ribu|rb|juta|jt|miliar|m)$", s, re.I):
        base, _ = number(m[1])
        scale = {"ribu": 1e3, "rb": 1e3, "juta": 1e6, "jt": 1e6, "miliar": 1e9, "m": 1e9}[m[2].lower()]
        return (None, "") if base is None else (_tidy(base * scale), kind)
    if _ID.match(s):
        s = s.replace(".", "").replace(",", ".")
    elif _EN.match(s):
        s = s.replace(",", "")
    elif re.match(r"^-?\d+,\d+$", s):
        s = s.replace(",", ".")
    if not re.match(r"^-?\d+(\.\d+)?$", s) or (re.match(r"^0\d", s) and "." not in s) or len(s) > 15:
        return None, ""
    v = float(s)
    return (v / 100 if kind == "%" else _tidy(v)), kind


def _tidy(v: float) -> float | int:
    return int(v) if float(v).is_integer() else round(v, 6)
