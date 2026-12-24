"""Rencana untuk tugas beberapa langkah. Tampil di layar, dan tercentang sendiri saat alatnya berhasil."""

from __future__ import annotations

import re
from textwrap import shorten

from .base import REGISTRY, Ctx, S, Step, ToolError, tool

_DOING = {
    "list_folder": "Melihat isi folder", "tidy_folder": "Merapikan folder", "create_folder": "Membuat folder", "find_files": "Mencari file", "read_file": "Membaca file",
    "write_file": "Menulis dokumen", "move_file": "Memindahkan file", "copy_file": "Menyalin file", "delete_file": "Menghapus file", "open_path": "Membuka hasilnya",
    "batch_files": "Mengurus banyak file", "zip_files": "Mengurus file zip", "create_spreadsheet": "Membuat Excel", "process_table": "Mengolah tabel", "create_presentation": "Membuat PowerPoint",
    "export_pdf": "Membuat PDF", "research": "Mencari dan membaca sumber", "search_web": "Mencari di internet", "read_webpage": "Membaca situs", "summarize_document": "Membaca dokumen",
    "compose_message": "Menyiapkan pesan", "open_website": "Membuka situs", "open_app": "Membuka aplikasi", "create_image": "Membuat gambar", "system_info": "Mengecek laptop",
    "set_volume": "Mengatur volume", "set_reminder": "Memasang pengingat", "calculate": "Menghitung", "download_file": "Mengunduh file", "play_youtube": "Memutar YouTube",
}


# Laporan yang tidak diminta hanya mengotori folder pengguna, jadi langkahnya dibuang.
_MAKES_FILE = {"write_file", "create_spreadsheet", "create_presentation", "export_pdf"}
_WANTS_FILE = re.compile(r"\b(?:di|mem|men|me)?(buat|bikin|tulis|simpan|jadiin|jadikan|catat|ekspor|export|konversi|convert|ubah|susun|ketik|siapin|siapkan|save|create|write|make)", re.I)


def _human(words: str, name: str) -> str:
    """Model kadang menulis isian alat, bukan kalimat. Yang tampil di layar harus enak dibaca."""
    words = re.sub(r"\b[a-z_]+=", "", words).strip(" .\"'")
    words = re.sub(r"[\"']?[A-Za-z]:\\(?:[^\\/:*?\"<>|\n]+\\)*([^\\/:*?\"<>|\n]*?\.\w{2,5}\b|[^\\/:*?\"<>|\s]*)[\"']?", r"\1", words)  # cukup nama filenya
    if name in _DOING and (len(words.split()) < 3 or "\\" in words or "/" in words):
        return f"{_DOING[name]}{': ' + words if words else ''}"
    return words[:1].upper() + words[1:]


def parse(text: str) -> list[Step]:
    steps = []
    for ln in re.split(r"\n|\\n|;", text):
        s = re.sub(r"^\s*(\d+[.)]|[-*•])\s*", "", ln).strip()
        if not s:
            continue
        m = re.match(r"^`?(\w+)`?\s*(?:[:\-–|]|=>|→)\s*(.+)$", s)
        name = m[1] if m and m[1] in REGISTRY else next((w for w in re.findall(r"\w+", s) if w in REGISTRY), "")
        words = m[2] if m and m[1] == name else re.sub(rf"\b{name}\b", "", s) if name else s
        if name != "make_plan":
            steps.append(Step(shorten(_human(words, name), 90, placeholder="…"), name))
    return steps


def show(ctx: Ctx) -> None:
    ctx.emit("plan", steps=[{"text": s.text, "done": s.done} for s in ctx.turn.plan])


def tick(ctx: Ctx, name: str) -> None:
    """Alat yang berhasil mencentang langkahnya, sekaligus langkah tanpa alat sebelum itu."""
    todo = [i for i, s in enumerate(ctx.turn.plan) if not s.done]
    hit = next((i for i in todo if ctx.turn.plan[i].tool == name), None)
    if hit is None:
        return
    for i in todo:
        if i == hit or (i < hit and not ctx.turn.plan[i].tool):
            ctx.turn.plan[i].done = True
    show(ctx)


@tool("make_plan", "Menulis rencana SEBELUM mengerjakan tugas yang butuh beberapa langkah. Setelah ini langsung kerjakan langkahnya satu per satu.",
      {"steps": S("Satu langkah per baris, dengan bentuk: nama_alat: kalimat pendek yang enak dibaca. Contoh: research: cari manfaat tidur siang\\nwrite_file: tulis dokumennya\\nopen_path: buka dokumennya")},
      ["steps"], label="Menyusun rencana")
async def make_plan(ctx: Ctx, steps: str):
    plan = parse(steps)
    if len(plan) < 2:
        raise ToolError("Tulis minimal dua langkah, satu per baris")
    extra = "" if _WANTS_FILE.search(ctx.turn.user_text) else "Hasilnya disampaikan langsung di obrolan, tidak perlu dibuatkan file. "
    if extra:
        plan = [s for s in plan if s.tool not in _MAKES_FILE]
        if len(plan) < 2:
            first = plan[0].tool if plan and plan[0].tool else ""
            return {"rencana": "tidak perlu", "sekarang": extra + (f"Panggil {first}, lalu ceritakan hasilnya" if first else "Langsung jawab")}
    ctx.turn.plan = plan[:12]
    show(ctx)
    return {"rencana": [f"{i}. {s.text}" for i, s in enumerate(ctx.turn.plan, 1)], "sekarang": extra + f"Kerjakan langkah 1 dengan memanggil {ctx.turn.plan[0].tool or 'alatnya'}"}
