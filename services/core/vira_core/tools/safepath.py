"""Menerjemahkan nama folder sehari-hari ke lokasi nyata, dan menjaga lokasi yang tidak boleh disentuh."""

from __future__ import annotations

import ctypes
import os
import re
from ctypes import wintypes
from functools import lru_cache
from pathlib import Path
from uuid import UUID

from .. import paths
from .base import Blocked, ToolError

_KNOWN = {
    "desktop": "B4BFCC3A-DB2C-424C-B029-7FE99A87C641",
    "downloads": "374DE290-123F-4565-9164-39C4925E467B",
    "documents": "FDD39AD0-238F-46AF-ADB4-6C85480369C7",
    "pictures": "33E28130-4E1E-4676-835A-98395C3BC3BB",
    "music": "4BD8D571-6D19-48D3-BE97-422220080E43",
    "videos": "18989B1D-99B5-455B-841C-AB7C74E4DDFC",
}
_ALIAS = {
    "unduhan": "downloads", "download": "downloads", "dokumen": "documents", "document": "documents",
    "my documents": "documents", "gambar": "pictures", "foto": "pictures", "picture": "pictures",
    "musik": "music", "video": "videos", "layar utama": "desktop",
}


class _GUID(ctypes.Structure):
    _fields_ = [("a", wintypes.DWORD), ("b", wintypes.WORD), ("c", wintypes.WORD), ("d", ctypes.c_ubyte * 8)]


@lru_cache
def known_folder(name: str) -> Path:
    u = UUID(_KNOWN[name])
    g = _GUID(u.time_low, u.time_mid, u.time_hi_version, (ctypes.c_ubyte * 8)(*u.bytes[8:]))
    out = ctypes.c_wchar_p()
    if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(out)) == 0 and out.value:
        path = Path(out.value)
        ctypes.windll.ole32.CoTaskMemFree(out)
        return path
    return Path.home() / name.capitalize()


def resolve(text: str, default: str = "desktop") -> Path:
    """'Downloads/foto', 'D:\\kerja', atau 'VIRA Assets' menjadi path lengkap."""
    raw = os.path.expandvars(text.strip().strip("\"'")).replace("/", "\\")
    if raw.startswith("\\\\") or raw.lower().startswith("file:"):
        raise Blocked("Lokasi jaringan tidak didukung")
    if re.match(r"^[A-Za-z]:$", raw):
        raw += "\\"
    if raw.startswith("~"):
        p = Path.home() / raw[1:].lstrip("\\")
    elif re.match(r"^[A-Za-z]:\\", raw):
        p = Path(raw)
    else:
        parts = [x for x in raw.split("\\") if x and x != "."]
        if not parts:
            return known_folder(default)
        head = re.sub(r"^folder\s+", "", parts[0].lower()).strip()
        head = _ALIAS.get(head, head)
        p = known_folder(head).joinpath(*parts[1:]) if head in _KNOWN else known_folder(default).joinpath(*parts)
    if any(ch in str(p)[2:] for ch in '<>:"|?*'):
        raise ToolError("Nama file atau folder mengandung karakter yang tidak boleh dipakai Windows")
    return Path(os.path.realpath(p))


def _inside(p: Path, root: Path) -> bool:
    a, b = os.path.normcase(str(p)), os.path.normcase(os.path.realpath(root))
    return a == b or a.startswith(b.rstrip("\\") + "\\")


def _env(name: str, fallback: str) -> Path:
    return Path(os.environ.get(name) or fallback)


@lru_cache
def _system_roots() -> tuple[Path, ...]:
    return (
        _env("SystemRoot", r"C:\Windows"), _env("ProgramFiles", r"C:\Program Files"),
        _env("ProgramFiles(x86)", r"C:\Program Files (x86)"), _env("ProgramData", r"C:\ProgramData"),
        Path.home() / "AppData", paths.ROOT,
    )


_SECRET_DIRS = {".ssh", ".gnupg", ".aws", ".azure", ".kube", ".docker", ".claude", "credentials", "protect"}
_SECRET_NAMES = re.compile(
    r"^(\.env(\..+)?|\.netrc|\.npmrc|\.pypirc|\.git-credentials|id_(rsa|dsa|ecdsa|ed25519).*|login data.*|cookies.*|"
    r"key4\.db|logins\.json|ntuser\.dat.*|.*\.(pem|key|pfx|p12|kdbx|ppk|jks))$", re.I)


# Catatan akun yang disimpan pengguna sendiri. Boleh dipindah atau dihapus dengan izin, tetapi isinya tidak dibaca.
_ACCOUNT_NOTES = re.compile(r"(passw|apppass|kata.?sandi|\bpw\b|pw\.\w+$|credential|kredensial|\bakun\b|recovery.?code|seed.?phrase)", re.I)


def guard_content(p: Path) -> Path:
    guard_read(p)
    if _ACCOUNT_NOTES.search(p.name):
        raise Blocked("Nama filenya menandakan catatan akun atau kata sandi, jadi isinya tidak aku baca")
    return p


def guard_read(p: Path) -> Path:
    if p.name.lower() != ".env.example" and (
        _SECRET_NAMES.match(p.name) or any(x.lower() in _SECRET_DIRS for x in p.parts)
    ):
        raise Blocked("File itu berisi data rahasia, jadi tidak aku buka")
    return p


def guard_write(p: Path) -> Path:
    guard_read(p)
    if p.parent == p:
        raise Blocked("Akar drive tidak boleh diubah")
    for root in _system_roots():
        if _inside(p, root):
            raise Blocked(f"Folder sistem tidak boleh diubah: {root}")
    if _inside(p, Path.home().parent) and not _inside(p, Path.home()):
        raise Blocked("Folder pengguna lain tidak boleh diubah")
    if p in (Path(os.path.realpath(known_folder(k))) for k in _KNOWN) or p == Path(os.path.realpath(Path.home())):
        raise Blocked("Folder utama Windows tidak boleh diubah atau dihapus")
    return p


def pretty(p: Path) -> str:
    home = os.path.realpath(Path.home())
    s = str(p)
    return s.replace(home + "\\", "") if s.lower().startswith(home.lower() + "\\") else s
