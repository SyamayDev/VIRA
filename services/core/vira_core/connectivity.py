"""Mendeteksi internet tanpa mengirim data apa pun: hanya mencoba membuka sambungan TCP."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable

HOSTS = [("1.1.1.1", 443), ("8.8.8.8", 443), ("www.msftconnecttest.com", 80)]


async def _probe(host: str, port: int, timeout: float) -> bool:
    try:
        _, writer = await asyncio.wait_for(asyncio.open_connection(host, port), timeout)
        writer.close()
        return True
    except (TimeoutError, OSError):
        return False


class Connectivity:
    def __init__(self, mode: Callable[[], str], hosts=HOSTS, interval: float = 6.0):
        self._mode, self._hosts, self.interval = mode, hosts, interval
        self.online = False
        self._checked = 0.0
        self.listeners: list[Callable[[bool], None]] = []

    async def check(self, max_age: float = 0.0, timeout: float = 1.8) -> bool:
        if self._mode() == "offline":
            self._set(False)
            return False
        if max_age and time.monotonic() - self._checked < max_age:
            return self.online
        ok = await _probe(*self._hosts[0], min(timeout, 0.7))  # satu sambungan cukup kalau internet hidup
        tasks = [] if ok else [asyncio.create_task(_probe(h, p, timeout)) for h, p in self._hosts]
        try:
            for fut in asyncio.as_completed(tasks):
                if await fut:
                    ok = True
                    break
        finally:
            for t in tasks:
                t.cancel()
        self._checked = time.monotonic()
        self._set(ok)
        return ok

    def _set(self, value: bool) -> None:
        if value != self.online:
            self.online = value
            for cb in self.listeners:
                cb(value)

    async def run(self) -> None:
        while True:
            await self.check()
            await asyncio.sleep(self.interval * (4 if self.online else 1))
