"""Memori jangka panjang di SQLite. Hanya fakta yang boleh disimpan, dan selalu bisa dilihat serta dihapus."""

from __future__ import annotations

import re
import shutil
import sqlite3
import threading
import time
from pathlib import Path

from . import paths

SCHEMA = 1
CATEGORIES = ("profil", "preferensi", "proyek", "kebiasaan", "lainnya")

_SECRET = re.compile(
    r"(kata\s*sandi|password|passwd|passphrase|\bpin\b|\botp\b|\bcvv\b|token|api[\s_-]?key|secret|"
    r"private\s*key|seed\s*phrase|no(mor)?\.?\s*(kartu|rekening|ktp|nik|paspor)|\bnik\b)",
    re.I,
)
_LONG_NUMBER = re.compile(r"(?:\d[ -]?){12,}")
_KEYLIKE = re.compile(r"\b(sk-|ghp_|xox[abp]-|AKIA)[A-Za-z0-9_-]{8,}")


class SecretRefused(ValueError):
    pass


def looks_secret(text: str) -> bool:
    return bool(_SECRET.search(text) or _LONG_NUMBER.search(text) or _KEYLIKE.search(text))


class Memory:
    def __init__(self, file: Path | None = None):
        self.file = file or paths.DATA / "memory.sqlite"
        self.file.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self.recovered = False
        try:
            self.db = self._open()
        except sqlite3.DatabaseError:
            backup = self.file.with_name(f"memory.rusak-{int(time.time())}.sqlite")
            shutil.move(self.file, backup)
            self.recovered = True
            self.db = self._open()

    def _open(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.file, check_same_thread=False)
        try:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA secure_delete=ON")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version > SCHEMA:
                raise RuntimeError("Database memori dibuat oleh versi VIRA yang lebih baru")
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS facts(
                  id INTEGER PRIMARY KEY, text TEXT NOT NULL UNIQUE, category TEXT NOT NULL,
                  created REAL NOT NULL, updated REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS summaries(
                  id INTEGER PRIMARY KEY, text TEXT NOT NULL, created REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS reminders(
                  id INTEGER PRIMARY KEY, text TEXT NOT NULL, due REAL NOT NULL, done INTEGER NOT NULL DEFAULT 0);
                CREATE TABLE IF NOT EXISTS history(
                  id INTEGER PRIMARY KEY, role TEXT NOT NULL, text TEXT NOT NULL, created REAL NOT NULL);
                """
            )
            db.execute(f"PRAGMA user_version={SCHEMA}")
            db.commit()
            return db
        except BaseException:
            db.close()
            raise

    def _q(self, sql: str, args: tuple = ()) -> list[dict]:
        with self._lock:
            rows = [dict(r) for r in self.db.execute(sql, args).fetchall()]
            self.db.commit()
            return rows

    def _x(self, sql: str, args: tuple = ()) -> sqlite3.Cursor:
        with self._lock:
            cur = self.db.execute(sql, args)
            self.db.commit()
            return cur

    # fakta
    def facts(self) -> list[dict]:
        return self._q("SELECT * FROM facts ORDER BY updated DESC")

    def add_fact(self, text: str, category: str = "lainnya") -> int:
        text = " ".join(text.split())[:400]
        if not text:
            raise ValueError("Isi memori kosong")
        if looks_secret(text):
            raise SecretRefused("Data rahasia seperti kata sandi, PIN, token, atau nomor kartu tidak disimpan")
        category = category if category in CATEGORIES else "lainnya"
        now = time.time()
        self._x(
            "INSERT INTO facts(text,category,created,updated) VALUES(?,?,?,?) "
            "ON CONFLICT(text) DO UPDATE SET updated=excluded.updated, category=excluded.category",
            (text, category, now, now),
        )
        return self._q("SELECT id FROM facts WHERE text=?", (text,))[0]["id"]

    def update_fact(self, fact_id: int, text: str) -> bool:
        text = " ".join(text.split())[:400]
        if not text:
            raise ValueError("Isi memori kosong")
        if looks_secret(text):
            raise SecretRefused("Data rahasia tidak disimpan")
        return self._x("UPDATE facts SET text=?, updated=? WHERE id=?", (text, time.time(), fact_id)).rowcount > 0

    def delete_fact(self, fact_id: int) -> bool:
        return self._x("DELETE FROM facts WHERE id=?", (fact_id,)).rowcount > 0

    def find_facts(self, query: str) -> list[dict]:
        words = [w for w in re.findall(r"\w+", query.lower()) if len(w) > 2]
        scored = [(sum(w in f["text"].lower() for w in words), f) for f in self.facts()]
        best = max((s for s, _ in scored), default=0)
        return [f for s, f in scored if s and s == best]

    # ringkasan
    def add_summary(self, text: str) -> None:
        if text.strip() and not looks_secret(text):
            self._x("INSERT INTO summaries(text,created) VALUES(?,?)", (text.strip()[:600], time.time()))
            self._x("DELETE FROM summaries WHERE id NOT IN (SELECT id FROM summaries ORDER BY id DESC LIMIT 20)")

    def summaries(self, limit: int = 3) -> list[dict]:
        return self._q("SELECT * FROM summaries ORDER BY id DESC LIMIT ?", (limit,))

    def delete_summary(self, summary_id: int) -> None:
        self._x("DELETE FROM summaries WHERE id=?", (summary_id,))

    # pengingat
    def add_reminder(self, text: str, due: float) -> int:
        return int(self._x("INSERT INTO reminders(text,due) VALUES(?,?)", (text[:300], due)).lastrowid or 0)

    def reminders(self) -> list[dict]:
        return self._q("SELECT * FROM reminders WHERE done=0 ORDER BY due")

    def due_reminders(self, now: float) -> list[dict]:
        rows = self._q("SELECT * FROM reminders WHERE done=0 AND due<=? ORDER BY due", (now,))
        for r in rows:
            self._x("UPDATE reminders SET done=1 WHERE id=?", (r["id"],))
        return rows

    def delete_reminder(self, reminder_id: int) -> bool:
        return self._x("DELETE FROM reminders WHERE id=?", (reminder_id,)).rowcount > 0

    # riwayat (hanya kalau pengguna mengaktifkannya)
    def add_history(self, role: str, text: str) -> None:
        self._x("INSERT INTO history(role,text,created) VALUES(?,?,?)", (role, text[:4000], time.time()))
        self._x("DELETE FROM history WHERE id NOT IN (SELECT id FROM history ORDER BY id DESC LIMIT 400)")

    def history(self, limit: int = 100) -> list[dict]:
        return self._q("SELECT * FROM (SELECT * FROM history ORDER BY id DESC LIMIT ?) ORDER BY id", (limit,))

    def clear(self, what: str = "all") -> None:
        tables = {"facts": ["facts"], "summaries": ["summaries"], "history": ["history"], "reminders": ["reminders"],
                  "all": ["facts", "summaries", "history", "reminders"]}[what]
        for t in tables:
            self._x(f"DELETE FROM {t}")
        with self._lock:
            self.db.execute("VACUUM")

    def close(self) -> None:
        self.db.close()
