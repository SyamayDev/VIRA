"""Menyiapkan teks: memisahkan tanda ekspresi, memotong per kalimat, dan mengubah angka menjadi kata untuk diucapkan."""

from __future__ import annotations

import re
from collections.abc import Iterator

EMOTIONS = ("netral", "senang", "semangat", "usil", "malu", "bingung", "kaget", "sedih", "khawatir", "ngantuk", "ngambek")
_TAG = re.compile(r"\[\s*(" + "|".join(EMOTIONS) + r")\s*\]\s*", re.I)
_EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\uFE0F\u200D\u20E3]+")
# Model dibiarkan memakai emoji secara alami. Emoji menggerakkan wajah VIRA, lalu dibuang dari teks dan suara.
FACES = {c: name for name, chars in {
    "senang": "😀😃😄😁😊🙂☺😇🥰😍😘💕❤💖🤗🙌👋🥹😌👍☕🌸", "semangat": "🤩🥳🔥🎉✨💪🚀⭐🌟🎵🎶", "usil": "😜😝😛🤪😏😆😂🤣😈😋😉😎🙃", "malu": "😳🙈☺🫣",
    "bingung": "🤔🤨🧐😕😐🤷😵❓", "kaget": "😮😲😯😱🤯‼❗", "sedih": "😢😭😞😔🥺💔😿", "khawatir": "😟😰😥😨😬🙁☹😓😅⚠", "ngantuk": "😴🥱😪🌙💤", "ngambek": "😤😠😡🙄😾😒",
}.items() for c in chars}


class ReplyParser:
    """Memproses teks yang datang sepotong-sepotong. Tanda [ekspresi] dan blok <think> tidak ikut tampil."""

    def __init__(self) -> None:
        self.buf = ""
        self.thinking = False
        self._trim = False
        self._started = False

    def feed(self, delta: str, final: bool = False) -> Iterator[tuple[str, str]]:
        self.buf += delta
        if self._trim:
            self.buf = self.buf.lstrip()
        while self.buf:
            self._trim = False
            if self.thinking:
                end = self.buf.find("</think>")
                if end < 0:
                    self.buf = "" if final else self.buf[-8:]
                    return
                self.buf, self.thinking = self.buf[end + 8:].lstrip(), False
                self._trim = not self.buf
                continue
            if face := _EMOJI.search(self.buf):
                if name := next((FACES[c] for c in face.group() if c in FACES), None):
                    yield "emotion", name
                gap = " " if self.buf[:face.start()][-1:].strip() and self.buf[face.end():][:1].isalnum() else ""
                self.buf = re.sub(r"[ \t]+(?=[.,!?…])|(?<=\s)[ \t]+", "", self.buf[:face.start()] + gap + self.buf[face.end():])
                continue
            if not self._started:
                self.buf = self.buf.lstrip()
                if not self.buf:
                    return
            self.buf = re.sub(r"^[ \t]{2,}", " ", self.buf)
            if re.match(r"\s+[.,!?…]", self.buf):
                self.buf = self.buf.lstrip()
            i = min((x for x in (self.buf.find("["), self.buf.find("<")) if x >= 0), default=-1)
            if i < 0:
                text = self.buf.rstrip()  # spasi di ujung ditahan, mungkin disusul emoji lalu tanda baca
                if text:
                    self._started = True
                    yield "text", text
                self.buf = "" if final else self.buf[len(text):]
                return
            if i > 0:
                self._started = True
                yield "text", self.buf[:i]
                self.buf = self.buf[i:]
            if self.buf.startswith("<think>"):
                self.buf, self.thinking = self.buf[7:], True
                continue
            m = _TAG.match(self.buf)
            if m and (m.end() < len(self.buf) or final or self.buf[-1] != "]"):
                yield "emotion", m.group(1).lower()
                self.buf = self.buf[m.end():]
                continue
            if m:  # tag utuh tepat di ujung, spasi sesudahnya mungkin belum datang
                yield "emotion", m.group(1).lower()
                self.buf = ""
                return
            if not final and len(self.buf) < 14 and "]" not in self.buf and ("<think>".startswith(self.buf) or self.buf[0] == "["):
                return
            yield "text", self.buf[0]
            self.buf = self.buf[1:]


_MOODS = [
    ("sedih", r"\b(turut sedih|sedih|sabar ya|maaf ya|kasihan)\b"), ("khawatir", r"\b(gagal|belum bisa|nggak bisa|error|hati-hati|capek|istirahat|sakit)\b"),
    ("bingung", r"\b(bingung|nggak tahu|belum tahu|kurang paham|hmm+|yang mana)\b"), ("usil", r"\b(wkwk\w*|hehe\w*|haha\w*|bercanda|ketahuan)\b"),
    ("kaget", r"\b(wah|waduh|astaga|loh|serius)\b"), ("semangat", r"\b(ayo|yuk|gas|keren|mantap|semangat|berhasil)\b"), ("senang", r"\b(siap|sip|beres|udah|halo|hai|senang|oke)\b"),
]


def guess_emotion(sentence: str) -> str:
    """Cadangan kalau model tidak memberi emoji: tebakan sederhana dari kata-kata VIRA sendiri."""
    return next((name for name, pattern in _MOODS if re.search(pattern, sentence, re.IGNORECASE)), "netral")


class SentenceSplitter:
    """Memotong aliran teks menjadi kalimat agar suara mulai secepat mungkin."""

    _END = re.compile(r"([.!?…]+[\"')\]]*)(\s+|$)|\n+")
    _ABBR = re.compile(r"\b(dr|dll|dsb|no|jl|bpk|ny|tn|prof|vs|st|mr|mrs|ms|yth|hlm|a\.n|d\.a)\.$", re.I)

    def __init__(self, min_len: int = 12, soft_len: int = 90, first_len: int = 42):
        self.buf, self.min_len, self.soft_len, self.first_len = "", min_len, soft_len, first_len
        self.started = False

    def feed(self, delta: str) -> Iterator[str]:
        self.buf += delta
        pos = 0
        while True:
            m = self._END.search(self.buf, pos)
            if not m or (m.end() == len(self.buf) and m.group(0)[-1:] not in ("\n", " ")):
                break
            head = self.buf[: m.end()].strip()
            if self._ABBR.search(head) or len(head) < self.min_len:
                pos = m.end()
                continue
            self.started = True
            yield head
            self.buf, pos = self.buf[m.end():], 0
        limit = self.soft_len if self.started else self.first_len  # potongan pertama lebih pendek supaya VIRA cepat bersuara
        if len(self.buf) > limit:
            low = 30 if self.started else 14
            cut = max(self.buf.rfind(", ", low, limit), self.buf.rfind("; ", low, limit))
            if cut > 0:
                self.started = True
                yield self.buf[: cut + 1].strip()
                self.buf = self.buf[cut + 2:]

    def flush(self) -> str:
        out, self.buf = self.buf.strip(), ""
        return out


def _num(n: float | int) -> str:
    from num2words import num2words

    return str(num2words(n, lang="id"))


def _decimal(txt: str) -> str:
    """Angka gaya Indonesia (1.234,5) atau Inggris (3.5) menjadi kata."""
    if re.fullmatch(r"\d{1,3}(\.\d{3})+(,\d+)?", txt):
        txt = txt.replace(".", "").replace(",", ".")
    else:
        txt = txt.replace(",", ".")
    if "." in txt:
        a, b = txt.split(".", 1)
        return _num(int(a or 0)) + " koma " + " ".join(_num(int(d)) for d in b)
    if len(txt) > 1 and txt.startswith("0"):
        return " ".join("nol" if d == "0" else _num(int(d)) for d in txt)
    return _num(int(txt)) if len(txt) <= 13 else " ".join("nol" if d == "0" else _num(int(d)) for d in txt)


_UNITS = {"km": "kilometer", "cm": "sentimeter", "mm": "milimeter", "kg": "kilogram", "gb": "gigabyte", "mb": "megabyte", "kb": "kilobyte",
          "tb": "terabyte", "ghz": "gigahertz", "hz": "hertz", "fps": "fps", "m": "meter", "g": "gram", "ml": "mililiter", "px": "piksel"}
_WORDS = {"yg": "yang", "dgn": "dengan", "utk": "untuk", "krn": "karena", "tdk": "tidak", "dll": "dan lain-lain", "dsb": "dan sebagainya",
          "gak": "nggak", "ga": "nggak", "gk": "nggak", "wkwk": "hehe", "wkwkwk": "hehe", "haha": "ha ha", "hmm": "hem", "btw": "ngomong-ngomong"}
_N = r"\d[\d.,]*\d|\d"


def for_speech(text: str) -> str:
    """Bersihkan markdown, tautan, dan emoji, lalu ucapkan angka dan satuan dalam bahasa Indonesia."""
    t = _TAG.sub("", text)
    t = re.sub(r"```.*?```", " ", t, flags=re.S)
    t = re.sub(r"!?\[([^\]]+)\]\([^)]+\)", r"\1", t)
    t = re.sub(r"https?://(?:www\.)?([^\s/]+)\S*", lambda m: m.group(1).replace(".", " titik "), t)
    t = _EMOJI.sub("", t)
    t = re.sub(r"[*_`#~|<>{}\[\]\\^]+", " ", t)
    t = re.sub(r"^\s*[-•]\s+", "", t, flags=re.M)
    t = re.sub(r"\b(\d{1,2})[:.](\d{2})\b(?=\s*(wib|wita|wit|pagi|siang|sore|malam)\b)|\b(\d{1,2}):(\d{2})\b",
               lambda m: _clock(m.group(1) or m.group(4), m.group(2) or m.group(5)), t, flags=re.I)
    t = re.sub(rf"\bRp\.?\s?({_N})(\s*(ribu|juta|miliar|triliun))?", lambda m: f"{_decimal(m.group(1))}{m.group(2) or ''} rupiah", t, flags=re.I)
    t = re.sub(rf"\$\s?({_N})", lambda m: f"{_decimal(m.group(1))} dolar", t)
    t = re.sub(rf"({_N})\s?%", lambda m: f"{_decimal(m.group(1))} persen", t)
    t = re.sub(rf"({_N})\s?°\s?c\b", lambda m: f"{_decimal(m.group(1))} derajat", t, flags=re.I)
    t = re.sub(rf"\b({_N})\s?({'|'.join(sorted(_UNITS, key=len, reverse=True))})\b", lambda m: f"{_decimal(m.group(1))} {_UNITS[m.group(2).lower()]}", t, flags=re.I)
    t = re.sub(rf"\bke-({_N})\b", lambda m: "ke" + _decimal(m.group(1)), t, flags=re.I)
    t = re.sub(rf"(?<![A-Za-z\d])({_N})(?![\d])", lambda m: _decimal(m.group(1)), t)
    t = re.sub(r"([A-Za-z])(\d+)\b", lambda m: f"{m.group(1)} {_decimal(m.group(2))}", t)
    t = t.replace("&", " dan ").replace("+", " plus ").replace("=", " sama dengan ").replace("/", " ")
    t = re.sub(r"\b[\w]+\b", lambda m: _WORDS.get(m.group(0).lower(), m.group(0)), t)
    t = re.sub(r"\s*[—–]\s*", ", ", t)
    return re.sub(r"\s+", " ", t).strip()


def _clock(h: str, m: str) -> str:
    out = _num(int(h))
    return out if int(m) == 0 else f"{out} lewat {_num(int(m))}"
