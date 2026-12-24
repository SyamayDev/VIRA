"""Server lokal untuk antarmuka VIRA. Hanya 127.0.0.1, dengan token acak dan pemeriksaan asal."""

from __future__ import annotations

import asyncio
import hmac
import json
import logging
import os
import secrets
import socket
import sys
from contextlib import asynccontextmanager
from logging.handlers import RotatingFileHandler

import uvicorn
from fastapi import FastAPI, WebSocket, WebSocketDisconnect

from . import paths
from .core import Core

log = logging.getLogger("vira.server")
TOKEN = os.environ.get("VIRA_TOKEN") or secrets.token_urlsafe(32)
ORIGINS = {"app://vira", "file://", "null", ""} | {o for o in os.environ.get("VIRA_DEV_ORIGIN", "").split(",") if o}
MAX_TEXT = 200_000


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.core = Core()
    await app.state.core.start()
    yield
    await app.state.core.shutdown()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.websocket("/ws")
async def ws(sock: WebSocket):
    if sock.headers.get("origin", "") not in ORIGINS:
        await sock.close(1008)
        return
    await sock.accept()
    core: Core = sock.app.state.core
    try:
        hello = json.loads(await asyncio.wait_for(sock.receive_text(), 5))
        if hello.get("type") != "hello" or not hmac.compare_digest(str(hello.get("token", "")), TOKEN):
            raise ValueError
    except (TimeoutError, ValueError, KeyError, AttributeError, WebSocketDisconnect):
        await sock.close(1008)
        return

    out: asyncio.Queue[dict] = asyncio.Queue()
    main = hello.get("role") != "settings"
    clients.add(out)
    if main:
        core.send = lambda m: [q.put_nowait(m) for q in clients]

    async def pump():
        while True:
            await sock.send_text(json.dumps(await out.get(), ensure_ascii=False))

    pumping = asyncio.create_task(pump())
    out.put_nowait({"type": "snapshot", **core.snapshot()})
    try:
        while True:
            m = await sock.receive()
            if m["type"] == "websocket.disconnect":
                break
            if m.get("bytes") is not None:
                if main and len(m["bytes"]) <= 64_000:
                    await core.mic_audio(m["bytes"])
                continue
            if len(m.get("text") or "") > MAX_TEXT:
                continue
            try:
                data = json.loads(m["text"])
                if isinstance(data, dict):
                    await core.handle(data)
            except (ValueError, KeyError, TypeError) as e:
                log.warning("Pesan tidak sah: %s", type(e).__name__)
    except WebSocketDisconnect:
        pass
    finally:
        pumping.cancel()
        clients.discard(out)
        if main:
            core.send = None
            await core.mic_stop(cancel=True)
            await core.stop()


clients: set[asyncio.Queue] = set()


def _setup_logs() -> None:
    paths.ensure()
    h = RotatingFileHandler(paths.DATA / "vira.log", maxBytes=1_000_000, backupCount=2, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(h)
    for noisy in ("httpx", "httpcore", "faster_whisper", "supertonic", "comtypes", "primp", "ddgs", "trafilatura"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


async def _watch_parent() -> None:
    """Berhenti kalau aplikasi desktopnya sudah tidak ada, supaya tidak tertinggal di latar belakang."""
    import psutil

    pid = int(os.environ.get("VIRA_UI_PID") or 0)
    while pid:
        await asyncio.sleep(3)
        if not psutil.pid_exists(pid):
            server.should_exit = True
            return


server: uvicorn.Server


def main() -> None:
    global server
    _setup_logs()
    import ctypes

    ctypes.windll.shcore.SetProcessDpiAwareness(2)
    sock = socket.socket()
    sock.bind(("127.0.0.1", int(os.environ.get("VIRA_PORT") or 0)))
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning", access_log=False, ws_max_size=1_000_000, timeout_graceful_shutdown=3))

    async def go():
        watcher = asyncio.create_task(_watch_parent())
        serving = asyncio.create_task(server.serve(sockets=[sock]))
        while not server.started and not serving.done():
            await asyncio.sleep(0.05)
        print("VIRA_READY " + json.dumps({"port": sock.getsockname()[1]}), flush=True)
        await serving
        watcher.cancel()

    asyncio.run(go())
    sys.exit(0)
