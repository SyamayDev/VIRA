"""Mengetahui apakah ada musik yang sedang diputar, lewat kontrol media bawaan Windows.

Di latar belakang VIRA hanya membaca statusnya (diputar atau tidak). Judul lagu dibaca hanya kalau pengguna bertanya.
"""

from __future__ import annotations

import re
import time

# Pemutar yang isinya memang musik. Browser tidak termasuk, karena videonya bisa saja kuliah atau rapat.
_PLAYERS = re.compile(r"spotify|applemusic|itunes|zunemusic|youtube.?music|deezer|tidal|foobar|musicbee|winamp|aimp", re.I)
PLAYING, PAUSED = 4, 5


async def _sessions() -> list:
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Manager

    return list((await Manager.request_async()).get_sessions())


def _status(s) -> int:
    info = s.get_playback_info()
    return int(info.playback_status) if info else 0


class Music:
    """VIRA ikut bergoyang untuk pemutar musik, dan untuk lagu di browser yang dia putar sendiri."""

    def __init__(self) -> None:
        self.on = False
        self._mine = 0.0  # waktu VIRA terakhir memutar lagu di browser

    def started(self) -> None:
        self._mine = time.monotonic()

    async def check(self) -> bool:
        try:
            playing = [s.source_app_user_model_id or "" for s in await _sessions() if _status(s) == PLAYING]
        except Exception:  # layanan media Windows tidak tersedia
            playing = []
        mine = self._mine > 0 and any(not _PLAYERS.search(a) for a in playing)
        if self._mine and not playing and time.monotonic() - self._mine > 45:  # lagunya sudah selesai atau dijeda
            self._mine = 0.0
        self.on = mine or any(_PLAYERS.search(a) for a in playing)
        return self.on


async def playing_now() -> dict | None:
    """Judul yang sedang diputar atau dijeda. Dipanggil hanya saat pengguna bertanya."""
    found = sorted(((_status(s), s) for s in await _sessions()), key=lambda x: x[0] != PLAYING)
    for status, s in found:
        if status not in (PLAYING, PAUSED):
            continue
        p = await s.try_get_media_properties_async()
        if p and p.title:
            return {"judul": p.title, "oleh": p.artist or "", "status": "sedang diputar" if status == PLAYING else "sedang dijeda"}
    return None
