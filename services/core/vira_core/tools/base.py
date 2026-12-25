"""Kerangka alat: pendaftaran, pemeriksaan argumen, internet, risiko, dan konfirmasi."""

from __future__ import annotations

import asyncio
import json
import logging
import subprocess
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..activity import Activity
from ..music import Music

if TYPE_CHECKING:
    from ..connectivity import Connectivity
    from ..memory import Memory
    from ..settings import SettingsStore

log = logging.getLogger("vira.tools")
NO_WINDOW = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
MAX_RESULT = 9000


DENIED = {"ok": False, "error": "dibatalkan", "yang_terjadi": "Dia menekan tombol JANGAN, jadi tindakannya batal atas keinginannya sendiri. Tidak ada yang rusak atau ditolak sistem.",
          "saran": "Jawab singkat dan santai bahwa ini nggak jadi, misalnya: Oke, nggak jadi ya. Jangan memintanya menekan tombol lagi."}
UNANSWERED = {"ok": False, "error": "belum disetujui", "yang_terjadi": "Pertanyaan izinnya sudah tampil dua menit tanpa dijawab, lalu ditutup. Tindakannya tidak dijalankan.",
              "saran": "Bilang belum dikerjakan karena belum disetujui, dan dia bisa memintanya lagi kapan saja."}


class ToolError(Exception):
    """Kegagalan yang boleh diceritakan kepada pengguna."""


class Blocked(ToolError):
    """Tindakan yang tidak pernah dijalankan, juga dengan persetujuan."""


@dataclass
class Confirm:
    title: str
    detail: str = ""


@dataclass
class Step:
    text: str
    tool: str = ""
    done: bool = False


@dataclass
class Turn:
    """Catatan satu giliran bicara. Dipakai untuk menahan perintah yang diselipkan di web, file, atau layar."""

    user_text: str = ""
    tainted: bool = False
    seen_urls: set[str] = field(default_factory=set)
    denied: bool = False
    plan: list[Step] = field(default_factory=list)


async def _no_model(_prompt: str, _max: int = 300) -> str:
    raise ToolError("Otak lokalku belum siap")


@dataclass
class Ctx:
    settings: SettingsStore
    memory: Memory
    net: Connectivity
    confirm: Callable[[Confirm], Awaitable[bool | None]]  # None berarti tidak dijawab
    emit: Callable[..., None]
    look: Callable[[str, str], Awaitable[str]]  # (pertanyaan, area) -> jawaban model penglihatan lokal
    release_gpu: Callable[[], Awaitable[None]]
    turn: Turn = field(default_factory=Turn)
    last_window: int = 0
    music: Music = field(default_factory=Music)
    activity: Activity = field(default_factory=Activity)
    ask: Callable[[str, int], Awaitable[str]] = _no_model  # (perintah, panjang maksimal) -> jawaban model lokal, untuk meringkas bahan bacaan
    undo: list[tuple[Path, Path]] = field(default_factory=list)  # pemindahan banyak file yang terakhir
    links: dict[str, str] = field(default_factory=dict)  # "hasil-1" -> alamat lengkap dari pencarian terakhir


Handler = Callable[..., Awaitable[Any]]


@dataclass
class Tool:
    name: str
    description: str
    params: dict[str, dict]
    required: list[str]
    label: Callable[[dict], str]
    fn: Handler
    risk: Callable[[Ctx, dict], Confirm | None] | None = None
    internet: bool = False
    timeout: float = 60
    taints: bool = False

    def schema(self) -> dict:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": {"type": "object", "properties": self.params, "required": self.required},
            },
        }


REGISTRY: dict[str, Tool] = {}


def tool(name: str, description: str, params: dict[str, dict] | None = None, required: list[str] | None = None, *,
         label: str | Callable[[dict], str], risk=None, internet=False, timeout: float = 60, taints=False):
    def wrap(fn: Handler) -> Handler:
        lab = label if callable(label) else (lambda _a, _l=label: _l)
        REGISTRY[name] = Tool(name, description, params or {}, required or [], lab, fn, risk, internet, timeout, taints)
        return fn

    return wrap


def S(desc: str, **extra) -> dict:
    return {"type": "string", "description": desc, **extra}


def I(desc: str) -> dict:  # noqa: E743
    return {"type": "integer", "description": desc}


def B(desc: str) -> dict:
    return {"type": "boolean", "description": desc}


_CAST = {
    "string": lambda v: v if isinstance(v, str) else json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else str(v),
    "integer": lambda v: int(float(v)),
    "number": float,
    "boolean": lambda v: v if isinstance(v, bool) else str(v).strip().lower() in ("true", "1", "ya", "yes"),
}


def clean_args(t: Tool, raw: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, spec in t.params.items():
        v = raw.get(key)
        if v is None or v == "":
            if key in t.required:
                raise ToolError(f"Argumen '{key}' wajib diisi")
            continue
        try:
            v = _CAST[spec["type"]](v)
        except (TypeError, ValueError) as e:
            raise ToolError(f"Argumen '{key}' harus {spec['type']}") from e
        if "enum" in spec and v not in spec["enum"]:
            raise ToolError(f"Argumen '{key}' harus salah satu dari {spec['enum']}")
        out[key] = v
    return out


def schemas(ctx: Ctx) -> list[dict]:
    s = ctx.settings.value
    out = []
    for t in REGISTRY.values():
        if not s.control.enabled and t.name not in ("remember", "recall", "forget", "set_reminder"):
            continue
        if t.name in ("remember", "recall", "forget") and not s.privacy.memory_enabled:
            continue
        if t.name == "look_at_screen" and not s.privacy.screen_allowed:
            continue
        if t.name == "what_is_open" and not s.privacy.activity_allowed:
            continue
        out.append(t.schema())
    return out


async def run(ctx: Ctx, name: str, raw_args: dict[str, Any]) -> dict[str, Any]:
    """Jalankan satu alat. Selalu mengembalikan dict, tidak pernah melempar kecuali dibatalkan."""
    t = REGISTRY.get(name)
    if t is None or t.schema() not in schemas(ctx):
        return {"ok": False, "error": f"Alat '{name}' tidak tersedia"}
    args: dict[str, Any] | None = None
    try:
        args = clean_args(t, raw_args)
        ctx.emit("tool", name=name, label=t.label(args), status="running")
        if t.internet and not await ctx.net.check(max_age=2):
            ctx.emit("tool", name=name, label=t.label(args), status="offline")
            return {"ok": False, "error": "offline", "saran": "Internet mati. Ajak dia menyalakan wifi dulu dengan santai."}
        ask = t.risk(ctx, args) if t.risk else None
        if ask is not None:
            if ctx.turn.denied:
                ctx.emit("tool", name=name, label=t.label(args), status="denied")
                return DENIED
            ctx.emit("tool", name=name, label=t.label(args), status="waiting")
            approved = await ctx.confirm(ask)
            if not approved:
                ctx.turn.denied = True
                ctx.emit("tool", name=name, label=t.label(args), status="denied")
                return UNANSWERED if approved is None else DENIED
            ctx.emit("tool", name=name, label=t.label(args), status="running")
        result = await asyncio.wait_for(t.fn(ctx, **args), t.timeout)
        if t.taints:
            ctx.turn.tainted = True
        ctx.emit("tool", name=name, label=t.label(args), status="done")
        return {"ok": True, **(result if isinstance(result, dict) else {"hasil": result})}
    except asyncio.CancelledError:  # dihentikan pengguna: kartunya tidak boleh terus berputar
        if args is not None:
            ctx.emit("tool", name=name, label=t.label(args), status="denied")
        raise
    except ToolError as e:
        if args is not None:  # argumen yang belum lengkap diperbaiki model sendiri, belum ada yang dikerjakan
            ctx.emit("tool", name=name, label=t.name, status="failed", detail=str(e))
        return {"ok": False, "error": str(e)}
    except TimeoutError:
        ctx.emit("tool", name=name, label=t.name, status="failed", detail="waktu habis")
        return {"ok": False, "error": "Waktu habis sebelum selesai"}
    except Exception as e:
        # Jenis error saja yang dicatat, isinya bisa memuat data pribadi.
        log.exception("Alat %s gagal: %s", name, type(e).__name__) if log.isEnabledFor(logging.DEBUG) else log.error(
            "Alat %s gagal: %s", name, type(e).__name__)
        ctx.emit("tool", name=name, label=t.name, status="failed", detail=type(e).__name__)
        return {"ok": False, "error": f"Gagal: {type(e).__name__}: {str(e)[:200]}"}


def to_text(result: dict[str, Any]) -> str:
    s = json.dumps(result, ensure_ascii=False, default=str)
    return s if len(s) <= MAX_RESULT else s[:MAX_RESULT] + " …(dipotong)"


async def powershell(script: str, timeout: float = 30) -> tuple[int, str]:
    """Skrip internal VIRA yang tetap. Teks dari pengguna atau model tidak pernah disisipkan ke sini."""
    proc = await asyncio.create_subprocess_exec(
        "powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
        "[Console]::OutputEncoding=[Text.Encoding]::UTF8;" + script,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT, creationflags=NO_WINDOW,
    )
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout)
    except (TimeoutError, asyncio.CancelledError):
        proc.kill()
        raise
    return proc.returncode or 0, out.decode("utf-8", "replace").strip()
