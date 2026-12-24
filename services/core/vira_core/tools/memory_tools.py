from __future__ import annotations

import datetime as dt
import re
import time

from ..memory import CATEGORIES, SecretRefused
from .base import Ctx, I, S, ToolError, tool


@tool("remember", "Menyimpan satu fakta tentang dia ke memori jangka panjang, saat dia minta diingat atau menyebut hal penting tentang dirinya.",
      {"fact": S("Fakta singkat, sudut pandang orang ketiga. Contoh: Suka musik lo-fi saat ngoding"), "category": S("Jenis", enum=list(CATEGORIES))}, ["fact"],
      label="Menyimpan ke memori")
async def remember(ctx: Ctx, fact: str, category: str = "lainnya"):
    fact = re.sub(r"^(kamu|dia|user|pengguna)\s+(?=\w)", "", fact.strip(), flags=re.IGNORECASE)
    fact = fact[:1].upper() + fact[1:]
    try:
        ctx.memory.add_fact(fact, category)
    except SecretRefused as e:
        raise ToolError(str(e)) from e
    ctx.emit("memory_changed")
    return {"tersimpan": fact}


@tool("recall", "Mencari di memori jangka panjang tentang dia. Untuk hal yang baru saja dibicarakan, lihat obrolan di atas, bukan alat ini.", {"query": S("Kata kunci")}, ["query"], label="Mengingat-ingat")
async def recall(ctx: Ctx, query: str):
    facts = [f["text"] for f in (ctx.memory.find_facts(query) or ctx.memory.facts()[:15])]
    return {"memori": facts} if facts else {"memori": [], "catatan": "Tidak ada di memori jangka panjang. Cek dulu obrolan di atas, mungkin jawabannya ada di sana. Kalau tidak ada juga, bilang terus terang."}


@tool("forget", "Menghapus fakta dari memori kalau dia memintanya.", {"query": S("Isi memori yang harus dilupakan")}, ["query"], label="Menghapus dari memori")
async def forget(ctx: Ctx, query: str):
    hits = ctx.memory.find_facts(query)
    if not hits:
        raise ToolError("Tidak ada memori yang cocok")
    if len(hits) > 1:
        return {"catatan": "Ada beberapa yang cocok, tanyakan yang mana", "cocok": [h["text"] for h in hits]}
    ctx.memory.delete_fact(hits[0]["id"])
    ctx.emit("memory_changed")
    return {"dilupakan": hits[0]["text"]}


@tool("set_reminder", "Memasang pengingat atau timer.",
      {"text": S("Yang harus diingatkan"), "in_minutes": I("Berapa menit lagi"), "at_time": S("Atau jam tertentu, format HH:MM")}, ["text"],
      label=lambda a: f"Memasang pengingat: {a['text'][:50]}")
async def set_reminder(ctx: Ctx, text: str, in_minutes: int = 0, at_time: str = ""):
    if at_time:
        try:
            t = dt.datetime.strptime(at_time.replace(".", ":").strip(), "%H:%M")
        except ValueError as e:
            raise ToolError("Jam harus berbentuk HH:MM") from e
        now = dt.datetime.now()
        due = now.replace(hour=t.hour, minute=t.minute, second=0, microsecond=0)
        if due <= now:
            due += dt.timedelta(days=1)
        ts = due.timestamp()
    elif in_minutes > 0:
        ts = time.time() + in_minutes * 60
    else:
        raise ToolError("Waktu pengingat belum jelas")
    ctx.memory.add_reminder(text, ts)
    return {"pengingat": text, "waktu": dt.datetime.fromtimestamp(ts).strftime("%d/%m %H:%M")}
