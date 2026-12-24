"""Apa yang sedang dibuka pengguna, dan berapa lama laptopnya ditinggal. Semuanya data nyata dari Windows.

Catatan ini hanya ada di memori selama VIRA menyala: tidak disimpan ke berkas, tidak masuk log, dan tidak dikirim keluar.
Isi jendela tidak pernah dibaca di sini. Judul jendela pribadi, pengelola kata sandi, dan perbankan diganti sebelum dicatat.
"""

from __future__ import annotations

import datetime as dt
import itertools
import logging
import re
import time
import xml.etree.ElementTree as ET
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

log = logging.getLogger("vira.activity")

_SECRET_APPS = re.compile(r"bitwarden|1password|keepass|lastpass|dashlane|authenticator|authy|credential|wallet", re.I)
_SECRET_TITLES = re.compile(
    r"incognito|inprivate|private browsing|penjelajahan (pribadi|samaran)|penyamaran|samaran|kata sandi|sandi|password|passphrase|\bpin\b|\botp\b|log ?in|sign ?in|masuk ke akun|"
    r"\bbank|banking|\bbca\b|\bbri(mo)?\b|\bbni\b|mandiri|livin|dompet|wallet|kartu kredit|credit card|m-banking", re.I)
_SHELL = {"explorer.exe", "searchhost.exe", "startmenuexperiencehost.exe", "shellexperiencehost.exe", "lockapp.exe", "textinputhost.exe",
          "applicationframehost.exe", "consent.exe", "credentialuibroker.exe", "taskmgr.exe", "rundll32.exe", "pickerhost.exe"}
AWAY = 45 * 60  # sesudah ini, kembali ke laptop dianggap "balik lagi"
LONG_USE = 90 * 60  # satu aplikasi tanpa jeda selama ini pantas diingatkan istirahat
SHORT_BREAK = 5 * 60


def words(seconds: float) -> str:
    """Lama waktu dalam kata: '2 hari 3 jam', '1 jam 20 menit', '45 menit'."""
    m = int(seconds // 60)
    d, h, m = m // 1440, m // 60 % 24, m % 60
    parts = [(d, "hari"), (h, "jam"), (0 if d else m, "menit")]
    return " ".join(f"{n} {u}" for n, u in parts if n) or "kurang dari semenit"


@lru_cache(maxsize=256)
def app_name(path: str) -> str:
    """Nama yang dikenal orang, misalnya 'Google Chrome' untuk chrome.exe, dari keterangan di berkas programnya."""
    try:
        import win32api

        lang, code = win32api.GetFileVersionInfo(path, r"\VarFileInfo\Translation")[0]
        if name := (win32api.GetFileVersionInfo(path, rf"\StringFileInfo\{lang:04x}{code:04x}\FileDescription") or "").strip():
            return name[:60]
    except Exception:  # banyak program tidak menuliskan keterangan
        pass
    return Path(path).stem[:60]


def clean_title(title: str, app: str, exe: str = "") -> str:
    """Judul yang aman dan ringkas. Kosong kalau isinya mungkin rahasia."""
    if _SECRET_APPS.search(exe) or _SECRET_APPS.search(app) or _SECRET_TITLES.search(title):
        return ""
    title = re.sub(r"[\x00-\x1f\u200b-\u200f\u202a-\u202e()\[\]{}<>]+", " ", title)
    title = re.sub(rf"\s[-–—|]\s*{re.escape(app)}\s*$", "", title, flags=re.I)
    title = re.sub(r"\s+", " ", title).strip(" ●*•")
    return "" if title.lower() == app.lower() else title[:80]


@dataclass
class Doing:
    app: str = ""
    title: str = ""
    seconds: float = 0.0


class Activity:
    """Diperbarui setiap beberapa detik. Jendela VIRA sendiri dan bagian Windows tidak dihitung sebagai aplikasi."""

    def __init__(self, clock: Callable[[], float] = time.time):
        self._clock = clock
        self.app = self.title = ""
        self.since = 0.0  # awal pemakaian aplikasi ini tanpa jeda panjang
        self.away = 0.0  # berapa lama ditinggal, terisi sesaat setelah pengguna kembali
        self.back_at = 0.0
        self.today: dict[str, float] = {}
        self._active = 0.0  # terakhir kali ada ketikan atau gerakan mouse
        self._tick = 0.0
        self._started = 0.0  # awal duduk di depan laptop
        self.mentioned: set[str] = set()

    def update(self, idle: float, exe: str = "", app: str = "", title: str = "") -> None:
        now = self._clock()
        active = now - idle
        gap = active - self._active if self._active else 0.0
        if gap >= AWAY:
            self.away, self.back_at = gap, now
        if gap >= SHORT_BREAK or not self._started:
            self.since = self._started = now
        step = min(now - self._tick, 30) if self._tick else 0.0
        self._tick, self._active = now, max(active, self._active)
        if not app or exe.lower() in _SHELL:
            return
        if app != self.app:
            self.app, self.since = app, now
        self.title = title
        if idle < 120:
            self.today[app] = self.today.get(app, 0.0) + step

    @property
    def seconds(self) -> float:
        return self._clock() - self.since if self.app else 0.0

    def doing(self) -> Doing:
        return Doing(self.app, self.title, self.seconds)

    def just_back(self) -> bool:
        return self.away > 0 and self._clock() - self.back_at < 180

    def clear(self) -> None:
        self.__init__(self._clock)

    def summary(self) -> list[str]:
        top = sorted(self.today.items(), key=lambda x: -x[1])[:6]
        return [f"{name}: {words(s)}" for name, s in top if s >= 60]


# Catatan daya Windows: kapan laptop mati atau tidur, dan kapan hidup lagi.
_OFF, _ON = {("K", 42), ("K", 109), ("K", 506), ("G", 13), ("E", 6006)}, {("K", 507), ("G", 12), ("E", 6005), ("B", 27), ("P", 1)}
_FROM = {"Microsoft-Windows-Kernel-Power": "K", "Microsoft-Windows-Kernel-General": "G", "EventLog": "E", "Microsoft-Windows-Kernel-Boot": "B",
         "Microsoft-Windows-Power-Troubleshooter": "P"}
_QUERY = "*[System[" + " or ".join(
    f"(Provider[@Name='{name}'] and ({' or '.join(f'EventID={i}' for k, i in sorted(_OFF | _ON) if k == key)}))" for name, key in _FROM.items()) + "]]"
_NS = "{http://schemas.microsoft.com/win/2004/08/events/event}"


def parse_event(xml: str) -> tuple[float, bool] | None:
    """(waktu, True kalau hidup) dari satu catatan Windows."""
    s = ET.fromstring(xml).find(f"{_NS}System")  # noqa: S314 catatan dari Windows sendiri
    key = (_FROM.get(s.find(f"{_NS}Provider").get("Name"), ""), int(s.find(f"{_NS}EventID").text))
    if key not in _OFF | _ON:
        return None
    stamp = s.find(f"{_NS}TimeCreated").get("SystemTime")
    when = dt.datetime.fromisoformat(re.sub(r"(\.\d{1,6})\d*Z?$", r"\1", stamp.rstrip("Z"))).replace(tzinfo=dt.UTC)
    return when.timestamp(), key in _ON


def power_events(limit: int = 60) -> list[tuple[float, bool]]:
    """Catatan mati dan hidup terakhir, dari yang paling lama. Bisa dibaca tanpa hak administrator."""
    import win32evtlog as w

    q = w.EvtQuery("System", w.EvtQueryChannelPath | w.EvtQueryReverseDirection, _QUERY)
    found = [parse_event(w.EvtRender(e, w.EvtRenderEventXml)) for e in w.EvtNext(q, limit, 3000, 0)]
    return [e for e in reversed(found) if e]


def last_absence(events: list[tuple[float, bool]], now: float, fresh: float = 30 * 60) -> tuple[float, float] | None:
    """Masa mati terpanjang yang baru saja berakhir: (mulai, selesai). None kalau tidak ada catatannya, jadi tidak ada yang dikarang."""
    pairs = [(a, b) for (a, on_a), (b, on_b) in itertools.pairwise(events) if not on_a and on_b and now - fresh <= b <= now + 60]
    return max(pairs, key=lambda p: p[1] - p[0], default=None)
