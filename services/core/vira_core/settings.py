"""Pengaturan VIRA: satu sumber, divalidasi, dan tahan terhadap berkas rusak."""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import time
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from . import paths

log = logging.getLogger("vira.settings")
VERSION = 3
DEFAULT_NAME = "VIRA"


class _M(BaseModel):
    model_config = ConfigDict(extra="ignore", validate_assignment=True)


class User(_M):
    nickname: str = Field("", max_length=40)
    onboarded: bool = False


class LLM(_M):
    provider: Literal["ollama", "openai_compatible"] = "ollama"
    base_url: str = "http://127.0.0.1:11434"
    model: str = "gemma4:12b"
    fallback_model: str = "qwen3.5:9b"
    temperature: float = Field(0.6, ge=0, le=2)
    context_length: int = Field(16384, ge=2048, le=65536)
    max_tokens: int = Field(700, ge=64, le=4096)
    keep_alive_minutes: int = Field(30, ge=0, le=720)
    # Otak online bersifat opsional dan mati sampai pengguna mengisinya sendiri.
    online_enabled: bool = False
    online_base_url: str = ""
    online_model: str = ""

    def remote(self, online: bool) -> bool:
        """Benar kalau obrolan diproses di luar laptop. Judul jendela tidak pernah ikut dikirim ke sana."""
        if self.provider == "openai_compatible":
            return urlparse(self.base_url).hostname not in ("127.0.0.1", "localhost", "::1")
        return bool(online and self.online_enabled and self.online_base_url and self.online_model)


class Speech(_M):
    engine: Literal["libra", "tiru", "supertonic", "edge"] = "libra"
    voice: str = "mayla"
    speed: float = Field(1.05, ge=0.6, le=1.6)
    sweetness: float = Field(0.0, ge=0, le=4)  # nada dinaikkan sekian semiton. Makin tinggi makin imut, tetapi makin terdengar buatan
    volume: float = Field(0.9, ge=0, le=1)
    muted: bool = False
    lip_sync: bool = True
    mic: str = Field("", max_length=200)  # nama mikrofon, kosong berarti VIRA mencari sendiri yang bersuara
    stt_device: Literal["auto", "cpu", "cuda"] = "auto"
    language: Literal["id", "en", "auto"] = "id"
    barge_in: bool = True


class Avatar(_M):
    model: str = "Victoria_Rubin.vrm"
    scale: float = Field(1.0, ge=0.5, le=2.0)
    fps: Literal[30, 60] = 60
    framing: Literal["half", "full"] = "half"
    look_at_cursor: bool = True
    reduce_motion: bool = False


class Companion(_M):
    name: str = Field(DEFAULT_NAME, max_length=24)  # nama panggilan asistennya. Nama aplikasinya sendiri tetap VIRA
    proactive_enabled: bool = True
    greet_once_per_session: bool = True
    # Bawaannya tingkat "bawel", sesuai permintaan pemilik. Tingkat lain ada di Pengaturan.
    idle_prompt_minutes: int = Field(12, ge=3, le=240)
    cooldown_minutes: int = Field(10, ge=3, le=240)
    max_per_hour: int = Field(4, ge=0, le=12)
    mode: Literal["normal", "focus", "quiet"] = "normal"
    quiet_when_fullscreen: bool = True
    dance: bool = True
    quiet_apps: list[str] = Field(default_factory=lambda: ["zoom.exe", "ms-teams.exe", "obs64.exe"])

    @field_validator("name")
    @classmethod
    def _tidy(cls, v: str) -> str:
        """Hanya huruf, angka, dan tanda baca yang wajar untuk nama. Kosong berarti kembali ke VIRA."""
        return " ".join(re.sub(r"[^\w\s.'-]", " ", v).split()) or DEFAULT_NAME


class Privacy(_M):
    memory_enabled: bool = False  # ditanyakan di panduan awal, tidak pernah menyala sendiri
    summaries_enabled: bool = False
    save_history: bool = False
    screen_allowed: bool = True
    activity_allowed: bool = True  # nama aplikasi yang sedang dibuka, hanya di memori dan tidak pernah dikirim keluar


class Control(_M):
    enabled: bool = True
    careful: bool = False
    max_steps: int = Field(12, ge=1, le=40)
    network_mode: Literal["auto", "offline"] = "auto"


class Window(_M):
    always_on_top: bool = True
    hotkey_talk: str = "Control+Alt+V"
    hotkey_toggle: str = "Control+Alt+H"
    launch_on_login: bool = True  # baru berlaku setelah panduan awal selesai, dan bisa dimatikan di sana


class Settings(_M):
    version: int = VERSION
    user: User = Field(default_factory=User)
    llm: LLM = Field(default_factory=LLM)
    speech: Speech = Field(default_factory=Speech)
    avatar: Avatar = Field(default_factory=Avatar)
    companion: Companion = Field(default_factory=Companion)
    privacy: Privacy = Field(default_factory=Privacy)
    control: Control = Field(default_factory=Control)
    window: Window = Field(default_factory=Window)


def _merge(base: dict, patch: dict) -> dict:
    out = dict(base)
    for k, v in patch.items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def _upgrade(raw: dict) -> None:
    """Versi 2: ingatan kerja digandakan untuk tugas rumit. Diukur 23 Des 2026, tambahannya hanya sekitar 150 MB VRAM."""
    if raw.get("version", 1) < 2:
        for section, name, old, new in (("llm", "context_length", 8192, 16384), ("control", "max_steps", 10, 12)):
            part = raw.get(section)
            if isinstance(part, dict) and part.get(name) == old:
                part[name] = new
    if raw.get("version", 1) < 3:
        # Versi 3: pemilik merasa maya paling bagus tetapi masih seperti AI. Penyebabnya penaik nada: +2 menurunkan nilai kealamian
        # dari 3,6 menjadi 2,9. Suara maya yang baru dicampur aliya dan memakai nada aslinya, nilainya 3,8.
        part = raw.get("speech")
        if isinstance(part, dict) and part.get("engine", "libra") == "libra" and part.get("voice", "nina") in ("maya", "nina"):
            part.update(voice="mayla", sweetness=0.0)
    raw["version"] = VERSION


def _salvage(raw: dict) -> Settings:
    """Ambil setiap bagian yang masih sah, sisanya kembali ke bawaan."""
    good: dict[str, Any] = {}
    for section, value in raw.items():
        if section not in Settings.model_fields or not isinstance(value, dict):
            continue
        kept: dict[str, Any] = {}
        for key, v in value.items():
            try:
                Settings.model_validate({section: {**kept, key: v}})
                kept[key] = v
            except ValidationError:
                log.warning("Pengaturan %s.%s tidak sah, memakai bawaan", section, key)
        good[section] = kept
    return Settings.model_validate(good)


class SettingsStore:
    def __init__(self, file: Path | None = None):
        self.file = file or paths.DATA / "settings.json"
        self.recovered = False
        self.value = self._load()

    def _load(self) -> Settings:
        if not self.file.exists():
            return Settings()
        try:
            raw = json.loads(self.file.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise ValueError("bukan objek JSON")
        except (OSError, ValueError) as e:
            backup = self.file.with_name(f"settings.rusak-{int(time.time())}.json")
            shutil.copy2(self.file, backup)
            log.error("settings.json rusak (%s), disalin ke %s", e, backup.name)
            self.recovered = True
            return Settings()
        _upgrade(raw)
        try:
            return Settings.model_validate(raw)
        except ValidationError:
            self.recovered = True
            return _salvage(raw)

    def save(self) -> None:
        self.file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.file.with_suffix(".tmp")
        tmp.write_text(self.value.model_dump_json(indent=2), encoding="utf-8")
        for wait in (0.05, 0.2, 0.5, None):
            try:
                os.replace(tmp, self.file)
                return
            except PermissionError:  # antivirus kadang sedang memeriksa berkasnya sebentar
                if wait is None:
                    raise
                time.sleep(wait)

    def patch(self, patch: dict) -> Settings:
        """Terapkan perubahan sebagian. Melempar ValidationError kalau nilainya tidak sah."""
        new = Settings.model_validate(_merge(self.value.model_dump(), patch))
        self.value = new
        self.save()
        return new
