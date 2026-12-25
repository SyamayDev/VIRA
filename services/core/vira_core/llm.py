"""Penyedia model bahasa. Ollama lokal adalah bawaan, layanan online hanya dipakai kalau pengguna mengaktifkannya."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import re
import time
from collections.abc import AsyncIterator
from contextlib import aclosing
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx

from . import vram

log = logging.getLogger("vira.llm")


# Terjadi kalau pembaruan otomatis Ollama terputus di tengah jalan: programnya masih menyala, tetapi mesin modelnya hilang.
BROKEN = "Ollama di laptop ini tidak lengkap, biasanya karena pembaruannya terputus. Pasang ulang dari ollama.com/download. Model yang sudah diunduh tetap aman."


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


class _NoSilence(Exception):
    """Sebagian model tidak bisa menjawab tanpa berpikir dulu."""


class _Copied(Exception):
    """Model kecil kadang menyalin jawabannya sendiri yang sebelumnya, padahal pertanyaannya sudah lain."""


COPIED = 30  # huruf pertama yang sama persis sebelum dianggap menyalin. Sapaan seperti "Halo Syah!" masih boleh sama
_AGAIN = re.compile(r"\b(ulang\w*|sekali lagi|repeat|again|(bilang|ngomong|jawab\w*|kata\w*)\b.{0,12}\btadi)\b", re.I)

_GLOOMY = re.compile(r"\b(sedih|capek|cape|lelah|sakit|dimarahi\w*|gagal|kecewa|nangis|stres+|takut|kesel|putus|sad|tired|sick)\b", re.I)


class Ollama:
    name = "ollama"

    def __init__(self, base_url: str, model: str, context: int, keep_alive_minutes: int):
        self.base, self.model, self.context = base_url.rstrip("/"), model, context
        self.keep_alive = f"{max(1, keep_alive_minutes)}m"  # nol membuat sebagian model macet saat dipanggil lagi
        self.http = httpx.AsyncClient(timeout=_timeout(), trust_env=False)
        self._can: set[str] | None = None
        self._quiet = True  # pikiran panjangnya dimatikan, kecuali modelnya menolak
        self.fit: dict | None = None  # pengaturan yang muat di kartu grafis. None berarti belum dihitung
        self._looked, self._squeeze, self._active = 0.0, 0, 0
        self.used = False  # sudah membaca kepribadian VIRA sejak dimuat, diisi oleh Brain
        self._settling = asyncio.Lock()

    @property
    def _full(self) -> str:
        return self.model if ":" in self.model else f"{self.model}:latest"

    async def catalog(self) -> list[dict]:
        """Model yang ada di laptop, beserta ukuran dan kemampuannya."""
        try:
            r = await self.http.get(f"{self.base}/api/tags", timeout=5)
            r.raise_for_status()
            found = r.json().get("models") or []
        except (httpx.HTTPError, ValueError) as e:
            raise LLMError("offline", "Ollama tidak berjalan") from e
        return [{"name": m["name"], "size": m.get("size", 0), "can": set(m["capabilities"]) if "capabilities" in m else await self._ask(m["name"])} for m in found]

    async def status(self) -> dict:
        """models hanya berisi model yang bisa diajak bicara, jadi model pencari teks tidak pernah terpilih sebagai pengganti."""
        try:
            names = [m["name"] for m in await self.catalog() if "completion" in m["can"]]
        except LLMError as e:
            return {"status": "offline", "detail": e.message}
        if self._full not in names:
            return {"status": "missing", "detail": f"Model {self.model} belum diunduh", "models": names}
        return {"status": "ready", "detail": self.model, "models": names}

    async def _ask(self, name: str) -> set[str]:
        try:
            r = await self.http.post(f"{self.base}/api/show", json={"model": name}, timeout=10)
        except httpx.HTTPError as e:
            raise LLMError("offline", "Ollama tidak berjalan") from e
        return set(r.json().get("capabilities", ["completion"])) if r.status_code == 200 else set()

    async def abilities(self) -> set[str]:
        """Yang bisa dilakukan model ini: tools, vision, thinking."""
        if not self._can:
            self._can = await self._ask(self.model)
        return self._can

    async def chat(self, messages, tools, max_tokens, temperature):
        await self._settle()
        self._active += 1
        try:
            async with aclosing(self._answer(messages, tools, max_tokens, temperature)) as answer:
                async for c in answer:
                    yield c
        finally:
            self._active -= 1

    async def _answer(self, messages, tools, max_tokens, temperature):
        can = await self.abilities()
        body: dict[str, Any] = {
            "model": self.model,
            "messages": [_to_ollama(m) for m in messages],
            "stream": True,
            "keep_alive": self.keep_alive,
            "options": {"num_ctx": self.context, **(self.fit or {}), "num_predict": max_tokens, "temperature": temperature, "top_p": 0.9, "presence_penalty": 0.0},
        }
        if tools and "tools" in can:
            body["tools"] = tools
        if "thinking" in can and self._quiet:
            body["think"] = False  # jawaban cepat lebih penting untuk percakapan suara
        asked = next((m.get("content") or "" for m in reversed(messages) if m["role"] == "user"), "")
        if not self.model.startswith("gemma4"):
            names = {t["function"]["name"] for t in body.get("tools", [])}
            earlier = [] if _AGAIN.search(asked) else [t for m in messages if m["role"] == "assistant" and len(t := _letters(m.get("content") or "")) >= COPIED]
            while True:
                try:
                    async for c in _fresh(_spelled(self._send(body), names), earlier):
                        yield c
                    return
                except _NoSilence:
                    self._quiet = False
                    del body["think"]
                    body["options"]["num_predict"] = max_tokens + 1500  # pikirannya ikut memakai jatah panjang jawaban
                except _Copied:
                    earlier = []
                    body["options"] |= {"repeat_penalty": 1.07, "repeat_last_n": 400}
                    if (last := body["messages"][-1])["role"] == "user":
                        body["messages"][-1] = {**last, "content": last["content"] + "\n(Jangan mengulang jawabanmu yang sebelumnya. Jawab yang barusan ditanyakan.)"}
        body["logprobs"] = True  # satu-satunya cara melihat blok pikiran kosong yang disembunyikan Ollama
        # Diukur 23 Des 2026: penalti pengulangan memutus sebagian besar putaran. Sisanya hilang kalau jawaban sudah dibukakan
        # dengan emoji, yang sekaligus menjadi ekspresi wajah VIRA.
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
                    if "think" in detail.lower() and "think" in body:
                        raise _NoSilence
                    if "memory" in detail.lower():
                        raise LLMError("memory", "Memori tidak cukup untuk memuat model")
                    if "binary not found" in detail.lower():
                        raise LLMError("broken", BROKEN)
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

    async def _settle(self, now: bool = False) -> None:
        """Menyesuaikan diri dengan sisa memori kartu grafis, sebelum model dimuat dan selama dipakai."""
        async with self._settling:
            if self.fit is not None and (self._active or (not now and time.monotonic() - self._looked < 60)):
                return  # pengaturan yang berganti di tengah jawaban membuat Ollama memuat ulang modelnya
            self._looked = time.monotonic()
            free = await asyncio.to_thread(vram.free_mb)
            if free is None:
                self.fit = self.fit if self.fit is not None else {}
                return
            loaded = await self._loaded()
            if self.fit is None:
                self._squeeze = 0
            elif loaded:
                if free >= vram.TIGHT or self._squeeze >= 2 or self.fit.get("num_gpu") == 0:
                    return
                self._squeeze += 1  # muat pas-pasan, atau aplikasi lain baru saja mengambil tempatnya
            if loaded:
                await self._drop()
                free = await self._vacated(free)
            size, layers = await self._shape()
            self.fit = vram.plan(free - vram.booking(), self.model, size, layers, self._squeeze)
            log.info("Sisa memori kartu grafis %d MB, pengaturan model: %s", free, self.fit or "biasa")

    async def _loaded(self) -> bool:
        try:
            r = await self.http.get(f"{self.base}/api/ps", timeout=5)
            return self._full in {m.get("name") for m in r.json().get("models") or []}
        except (httpx.HTTPError, ValueError):
            return False

    async def _shape(self) -> tuple[int, int]:
        """Besar model dalam MB dan jumlah lapisannya."""
        try:
            tags = (await self.http.get(f"{self.base}/api/tags", timeout=5)).json().get("models") or []
            info = (await self.http.post(f"{self.base}/api/show", json={"model": self.model}, timeout=10)).json().get("model_info") or {}
        except (httpx.HTTPError, ValueError):
            return 0, 0
        return next((m.get("size", 0) for m in tags if m.get("name") == self._full), 0) // 2**20, next((v for k, v in info.items() if k.endswith(".block_count")), 0)

    async def _drop(self) -> None:
        self.used = False
        try:
            await self.http.post(f"{self.base}/api/generate", json={"model": self.model, "keep_alive": 0}, timeout=20)
        except httpx.HTTPError:
            pass

    async def _vacated(self, full: int) -> int:
        """Tempatnya baru kosong setelah mesin modelnya benar-benar berhenti, satu sampai dua detik kemudian."""
        free = full
        for _ in range(12):
            await asyncio.sleep(0.4)
            before, free = free, await asyncio.to_thread(vram.free_mb) or 0
            if free > full + 300 and free - before < 100:
                break
        return free

    async def unload(self, wait: bool = True) -> None:
        """Lepas model dari VRAM, misalnya sebelum membuat gambar atau berganti model."""
        full = await asyncio.to_thread(vram.free_mb) if wait and await self._loaded() else None
        await self._drop()
        self.fit = None
        if full is not None:
            await self._vacated(full)

    async def warm(self) -> float:
        """Memuat model, lalu memastikan sisa memorinya cukup. Kalau tidak, dimuat ulang dengan pengaturan yang lebih hemat."""
        t = time.perf_counter()
        await self._settle(True)
        for _ in range(3):
            fit = self.fit
            try:
                await self.http.post(
                    f"{self.base}/api/generate",
                    json={"model": self.model, "keep_alive": self.keep_alive, "options": {"num_ctx": self.context, **(fit or {})}},
                )
            except httpx.HTTPError as e:
                raise LLMError("offline", "Ollama tidak berjalan") from e
            await self._settle(True)
            if self.fit is fit:
                break
        return time.perf_counter() - t


def _letters(text: str) -> str:
    return re.sub(r"\W+", "", text).lower()


async def _fresh(chunks: AsyncIterator[Chunk], earlier: list[str]) -> AsyncIterator[Chunk]:
    """Menahan awal jawaban hanya selama persis sama dengan jawaban lama. Jawaban baru lewat tanpa jeda."""
    held, open_ = "", bool(earlier)
    async with aclosing(chunks):
        async for c in chunks:
            if open_:
                held += c.text
                start = _letters(held)
                if not c.tool_calls and any(e.startswith(start) for e in earlier):
                    if len(start) >= COPIED:
                        raise _Copied
                    if not c.done:
                        continue
                open_ = False
                c = Chunk(held, c.tool_calls, c.done)
            yield c
    if open_ and held:
        yield Chunk(held)


async def _spelled(chunks: AsyncIterator[Chunk], names: set[str]) -> AsyncIterator[Chunk]:
    """Sebagian model menulis panggilan alatnya sebagai teks JSON. Teks seperti itu dijadikan panggilan sungguhan, bukan dibacakan."""
    held, open_ = "", bool(names)
    async with aclosing(chunks):
        async for c in chunks:
            if c.tool_calls or not open_:
                open_ = False
                yield Chunk(held + c.text, c.tool_calls, c.done) if held else c
                held = ""
                continue
            held += c.text
            start = held.lstrip()
            if start and not any(start.startswith(m[: len(start)]) for m in _MARKS) and not start.startswith(_MARKS):
                open_ = False
                yield Chunk(held, [], c.done)
                held = ""
            elif c.done:
                calls = _calls(held, names)
                yield Chunk("" if calls else held, calls, True)
                held = ""
    if held:
        yield Chunk(held)


_MARKS = ("{", "[{", "```", "<tool_call>", "<tools>")


def _calls(text: str, names: set[str]) -> list[ToolCall]:
    out, reader, at = [], json.JSONDecoder(), 0
    while (at := text.find("{", at)) >= 0:
        try:
            d, at = reader.raw_decode(text, at)
        except ValueError:
            at += 1
            continue
        d = d.get("function", d) if isinstance(d.get("function", d), dict) else d
        args = d.get("arguments", d.get("parameters", {}))
        if d.get("name") in names and isinstance(args, (dict, str)):
            out.append(ToolCall(d["name"], _args(args)))
    return out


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
