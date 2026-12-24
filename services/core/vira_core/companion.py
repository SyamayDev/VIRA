"""Kapan VIRA boleh bicara duluan. Semua jeda dan batas ada di sini, bukan di UI dan bukan keputusan model."""

from __future__ import annotations

import ctypes
import logging
import os
import time
from collections import deque
from collections.abc import Callable
from ctypes import wintypes
from dataclasses import dataclass
from enum import Enum
from pathlib import PureWindowsPath

from .activity import LONG_USE, Activity, app_name, clean_title
from .settings import Companion as Config

log = logging.getLogger("vira.companion")


class State(str, Enum):
    IDLE = "idle"
    LISTENING = "listening"
    THINKING = "thinking"
    SPEAKING = "speaking"
    ERROR = "error"


ALLOWED = {
    State.IDLE: {State.LISTENING, State.THINKING, State.SPEAKING, State.ERROR},
    State.LISTENING: {State.IDLE, State.THINKING, State.ERROR},
    State.THINKING: {State.IDLE, State.SPEAKING, State.LISTENING, State.ERROR},
    State.SPEAKING: {State.IDLE, State.LISTENING, State.THINKING, State.ERROR},
    State.ERROR: {State.IDLE, State.LISTENING, State.THINKING},
}


class StateMachine:
    def __init__(self, on_change: Callable[[State], None] | None = None):
        self.state = State.IDLE
        self._cb = on_change

    def to(self, new: State) -> bool:
        if new == self.state:
            return True
        if new not in ALLOWED[self.state]:
            log.warning("Perpindahan status ditolak: %s ke %s", self.state.value, new.value)
            return False
        self.state = new
        if self._cb:
            self._cb(new)
        return True


@dataclass
class Presence:
    """Keadaan komputer. Judul jendela hanya terisi kalau pengguna mengizinkan VIRA tahu aplikasi yang dibuka."""

    idle_seconds: float = 0.0
    fullscreen: bool = False
    app: str = ""  # nama berkas program di depan
    name: str = ""
    title: str = ""


class _LASTINPUT(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


def read_presence(titles: bool = False) -> Presence:
    p = Presence()
    try:
        info = _LASTINPUT(ctypes.sizeof(_LASTINPUT), 0)
        if ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
            p.idle_seconds = ((ctypes.windll.kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF) / 1000
        state = ctypes.c_int(0)
        # 2 = sibuk/layar penuh, 3 = game Direct3D, 4 = presentasi
        if ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state)) == 0:
            p.fullscreen = state.value in (2, 3, 4)
        import psutil
        import win32gui
        import win32process

        window = win32gui.GetForegroundWindow()
        _, pid = win32process.GetWindowThreadProcessId(window)
        if pid:
            proc = psutil.Process(pid)
            p.app = proc.name().lower()
            if titles and pid != int(os.environ.get("VIRA_UI_PID") or 0):
                p.name = app_name(proc.exe())
                p.title = clean_title(win32gui.GetWindowText(window), p.name, p.app)
    except Exception as e:  # informasi tambahan saja, jangan sampai menghentikan VIRA
        log.debug("Gagal membaca keadaan komputer: %s", type(e).__name__)
    return p


SETTLED = 90  # aplikasi yang baru dibuka sekilas tidak dikomentari


class ProactivePolicy:
    def __init__(self, config: Callable[[], Config], clock: Callable[[], float] = time.monotonic):
        self._config, self._clock = config, clock
        self._spoken: deque[float] = deque()
        self._last_activity = clock()
        self._greeted = False
        self._unanswered = 0

    def user_activity(self) -> None:
        self._last_activity = self._clock()
        self._unanswered = 0

    def blocked_reason(self, state: State, presence: Presence) -> str | None:
        c = self._config()
        now = self._clock()
        while self._spoken and now - self._spoken[0] > 3600:
            self._spoken.popleft()
        if not c.proactive_enabled:
            return "dimatikan"
        if c.mode != "normal":
            return f"mode {c.mode}"
        if state != State.IDLE:
            return f"sedang {state.value}"
        if c.quiet_when_fullscreen and presence.fullscreen:
            return "layar penuh"
        if presence.app and presence.app in {PureWindowsPath(a).name.lower() for a in c.quiet_apps}:
            return "aplikasi tenang"
        if len(self._spoken) >= c.max_per_hour:
            return "batas per jam"
        if self._spoken and now - self._spoken[-1] < c.cooldown_minutes * 60:
            return "jeda"
        return None

    def next_event(self, state: State, presence: Presence, activity: Activity | None = None) -> str | None:
        """'greeting', 'back', 'long', 'app', 'idle', atau None. Pemanggil wajib memanggil spoken() setelah benar-benar bicara."""
        c = self._config()
        if self.blocked_reason(state, presence):
            return None
        if c.greet_once_per_session and not self._greeted:
            return "greeting"
        if presence.idle_seconds > 180:  # orangnya tidak di depan laptop
            return None
        if activity and activity.just_back():
            return "back"
        if activity and activity.app and self._unanswered < 3:
            if activity.seconds >= LONG_USE and f"lama:{activity.app}" not in activity.mentioned:
                return "long"
            if SETTLED <= activity.seconds <= 10 * SETTLED and activity.app not in activity.mentioned:
                return "app"
        if self._unanswered >= 2:  # dua kali tidak ditanggapi, tunggu sampai diajak bicara
            return None
        if self._clock() - self._last_activity >= c.idle_prompt_minutes * 60:
            return "idle"
        return None

    def spoken(self, kind: str) -> None:
        now = self._clock()
        self._spoken.append(now)
        self._last_activity = now
        if kind == "greeting":
            self._greeted = True
        else:
            self._unanswered += 1
