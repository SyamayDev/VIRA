"""Penyedia model bahasa. Ollama lokal adalah bawaan, layanan online hanya dipakai kalau pengguna mengaktifkannya."""

from __future__ import annotations

import base64
import json
import logging
import re
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx

log = logging.getLogger("vira.llm")


class LLMError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


@dataclass
class ToolCall:
    name: str
    args: dict[str, Any]
    id: str = ""


@dataclass
class Chunk:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    done: bool = False


class Provider(Protocol):
    name: str
    model: str

    async def status(self) -> dict: ...
    def chat(self, messages: list[dict], tools: list[dict], max_tokens: int, temperature: float) -> AsyncIterator[Chunk]: ...
    async def unload(self) -> None: ...


def _timeout() -> httpx.Timeout:
    # Memuat model pertama kali bisa lama, tetapi sambungan ke localhost harus cepat.
    return httpx.Timeout(connect=4, read=180, write=30, pool=10)


class _Looped(Exception):
    """Gemma 4 kadang mengulang blok pikiran kosong tanpa henti, sehingga jawabannya tidak pernah muncul."""


_GLOOMY = re.compile(r"\b(sedih|capek|cape|lelah|sakit|dimarahi\w*|gagal|kecewa|nangis|stres+|takut|kesel|putus|sad|tired|sick)\b", re.I)


class Ollama:
    name = "ollama"

    def __init__(self, base_url: str, model: str, context: int, keep_alive_minutes: int):
        self.base, self.model, self.context = base_url.rstrip("/"), model, context
        self.keep_alive = f"{keep_alive_minutes}m" if keep_alive_minutes else 0
        self.http = httpx.AsyncClient(timeout=_timeout(), trust_env=False)
        self._thinks: bool | None = None

    async def models(self) -> list[str]:
        try:
            r = await self.http.get(f"{self.base}/api/tags", timeout=5)
            r.raise_for_status()
            return [m["name"] for m in r.json().get("models", [])]
        except httpx.HTTPError as e:
            raise LLMError("offline", "Ollama tidak berjalan") from e

    async def status(self) -> dict:
        try:
            names = await self.models()
        except LLMError as e:
            return {"status": "offline", "detail": e.message}
        full = self.model if ":" in self.model else f"{self.model}:latest"
        if full not in names:
            return {"status": "missing", "detail": f"Model {self.model} belum diunduh", "models": names}
        return {"status": "ready", "detail": self.model, "models": names}

    async def _capabilities(self) -> set[str]:
        try:
            r = await self.http.post(f"{self.base}/api/show", json={"model": self.model}, timeout=10)
        except httpx.HTTPError as e:
            raise LLMError("offline", "Ollama tidak berjalan") from e
        return set(r.json().get("capabilities", [])) if r.status_code == 200 else set()

    async def chat(self, messages, tools, max_tokens, temperature):
        if self._thinks is None:
            self._thinks = "thinking" in await self._capabilities()
        body: dict[str, Any] = {
            "model": self.model,
            "messages": [_to_ollama(m) for m in messages],
            "stream": True,
            "keep_alive": self.keep_alive,
            "options": {"num_ctx": self.context, "num_predict": max_tokens, "temperature": temperature, "top_p": 0.9, "presence_penalty": 0.0},
        }
        if tools:
            body["tools"] = tools
        if self._thinks:
            body["think"] = False  # jawaban cepat lebih penting untuk percakapan suara
        if not self.model.startswith("gemma4"):
            async for c in self._send(body):
                yield c
            return
        body["logprobs"] = True  # satu-satunya cara melihat blok pikiran kosong yang disembunyikan Ollama
        # Diukur 23 Des 2026: penalti pengulangan memutus sebagian besar putaran. Sisanya hilang kalau jawaban sudah dibukakan
        # dengan emoji, yang sekaligus menjadi ekspresi wajah VIRA.
        asked = next((m.get("content") or "" for m in reversed(messages) if m["role"] == "user"), "")
        face = {"role": "assistant", "content": "🥺" if _GLOOMY.search(asked) else "😊"}
        history = body["messages"]
        for penalty, opening, patience in ((1.2, [], 3), (1.2, [face], 12), (1.3, [face], 12)):
            body["messages"], body["options"]["repeat_penalty"] = history + opening, penalty
            started = False
            try:
                async for c in self._send(body, patience):
                    if opening and not started and (c.text or c.tool_calls):
                        yield Chunk(face["content"] + " ")
                    started = started or bool(c.text or c.tool_calls)
                    yield c
                return
            except _Looped:
                continue
        raise LLMError("error", "Model berputar di tempat")

    async def _send(self, body: dict, patience: int = 0) -> AsyncIterator[Chunk]:
        empty_thoughts = 0
        try:
            async with self.http.stream("POST", f"{self.base}/api/chat", json=body) as r:
                if r.status_code != 200:
                    detail = (await r.aread()).decode("utf-8", "replace")[:300]
                    if r.status_code == 404:
                        raise LLMError("missing", f"Model {self.model} belum diunduh")
                    if "memory" in detail.lower():
                        raise LLMError("memory", "Memori tidak cukup untuk memuat model")
                    raise LLMError("error", f"Ollama menjawab {r.status_code}: {detail}")
                async for line in r.aiter_lines():
                    if not line.strip():
                        continue
                    d = json.loads(line)
                    if d.get("error"):
                        raise LLMError("error", str(d["error"])[:300])
                    msg = d.get("message") or {}
                    empty_thoughts += sum(x.get("token") == "<|channel>" for x in d.get("logprobs") or [])
                    if patience and empty_thoughts > patience and not msg.get("content"):
                        raise _Looped
                    calls = [
                        ToolCall(c["function"]["name"], _args(c["function"].get("arguments")), c.get("id") or "")
                        for c in msg.get("tool_calls") or []
                    ]
                    yield Chunk(msg.get("content") or "", calls, bool(d.get("done")))
        except httpx.ConnectError as e:
            raise LLMError("offline", "Ollama tidak berjalan") from e
        except httpx.TimeoutException as e:
            raise LLMError("timeout", "Model terlalu lama menjawab") from e
        except httpx.HTTPError as e:
            raise LLMError("error", f"Sambungan ke Ollama terputus ({type(e).__name__})") from e

    async def unload(self) -> None:
        """Lepas model dari VRAM, misalnya sebelum membuat gambar."""
        try:
            await self.http.post(f"{self.base}/api/generate", json={"model": self.model, "keep_alive": 0}, timeout=20)
        except httpx.HTTPError:
            pass

    async def warm(self) -> float:
        t = time.perf_counter()
        await self.http.post(
            f"{self.base}/api/generate",
            json={"model": self.model, "keep_alive": self.keep_alive, "options": {"num_ctx": self.context}},
        )
        return time.perf_counter() - t


class OpenAICompatible:
    """Untuk layanan online pilihan pengguna, atau server lokal lain seperti LM Studio dan llama.cpp."""

    name = "openai_compatible"

    def __init__(self, base_url: str, model: str, api_key: str = ""):
        self.base, self.model = base_url.rstrip("/"), model
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self.http = httpx.AsyncClient(timeout=_timeout(), headers=headers)

    async def status(self) -> dict:
        try:
            r = await self.http.get(f"{self.base}/models", timeout=8)
        except httpx.HTTPError:
            return {"status": "offline", "detail": "Layanan tidak bisa dihubungi"}
        if r.status_code in (401, 403):
            return {"status": "error", "detail": "Kunci API ditolak"}
        return {"status": "ready", "detail": self.model}

    async def chat(self, messages, tools, max_tokens, temperature):
        body: dict[str, Any] = {
            "model": self.model, "messages": [_to_openai(m) for m in messages], "stream": True,
            "max_tokens": max_tokens, "temperature": temperature,
        }
        if tools:
            body["tools"] = tools
        pending: dict[int, dict] = {}
        try:
            async with self.http.stream("POST", f"{self.base}/chat/completions", json=body) as r:
                if r.status_code != 200:
                    await r.aread()
                    code = "auth" if r.status_code in (401, 403) else "error"
                    raise LLMError(code, f"Layanan online menjawab {r.status_code}")
                async for line in r.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    choice = (json.loads(data).get("choices") or [{}])[0]
                    delta = choice.get("delta") or {}
                    for c in delta.get("tool_calls") or []:
                        slot = pending.setdefault(c.get("index", 0), {"id": "", "name": "", "args": ""})
                        slot["id"] = c.get("id") or slot["id"]
                        fn = c.get("function") or {}
                        slot["name"] += fn.get("name") or ""
                        slot["args"] += fn.get("arguments") or ""
                    if delta.get("content"):
                        yield Chunk(delta["content"])
        except httpx.ConnectError as e:
            raise LLMError("offline", "Layanan online tidak bisa dihubungi") from e
        except httpx.TimeoutException as e:
            raise LLMError("timeout", "Layanan online terlalu lama menjawab") from e
        except httpx.HTTPError as e:
            raise LLMError("error", f"Sambungan terputus ({type(e).__name__})") from e
        calls = [ToolCall(s["name"], _args(s["args"]), s["id"]) for _, s in sorted(pending.items()) if s["name"]]
        yield Chunk("", calls, True)

    async def unload(self) -> None:
        return None


def _args(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    try:
        value = json.loads(raw or "{}")
        return value if isinstance(value, dict) else {}
    except ValueError:
        return {}


# Bentuk pesan di dalam VIRA: {"role", "content", "images"?: [bytes], "tool_calls"?: [ToolCall], "tool_name"?, "tool_id"?}
def _to_ollama(m: dict) -> dict:
    out: dict[str, Any] = {"role": m["role"], "content": m.get("content") or ""}
    if m.get("images"):
        out["images"] = [base64.b64encode(i).decode() for i in m["images"]]
    if m.get("tool_calls"):
        out["tool_calls"] = [{"function": {"name": c.name, "arguments": c.args}} for c in m["tool_calls"]]
    if m.get("tool_name"):
        out["tool_name"] = m["tool_name"]
    return out


def _to_openai(m: dict) -> dict:
    content: Any = m.get("content") or ""
    if m.get("images"):
        content = [{"type": "text", "text": content}] + [
            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(i).decode()}}
            for i in m["images"]
        ]
    out: dict[str, Any] = {"role": m["role"], "content": content}
    if m.get("tool_calls"):
        out["tool_calls"] = [
            {"id": c.id or f"call_{n}", "type": "function", "function": {"name": c.name, "arguments": json.dumps(c.args)}}
            for n, c in enumerate(m["tool_calls"])
        ]
    if m["role"] == "tool":
        out["tool_call_id"] = m.get("tool_id") or "call_0"
    return out
