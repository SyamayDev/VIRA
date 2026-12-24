from __future__ import annotations

import asyncio
import os
import shutil
import time
from pathlib import Path

from .base import B, Confirm, Ctx, I, S, ToolError, tool
from .safepath import guard_content, guard_read, guard_write, pretty, resolve

RUNNABLE = {".exe", ".bat", ".cmd", ".com", ".msi", ".msix", ".appx", ".ps1", ".psm1", ".vbs", ".vbe", ".js", ".jse", ".wsf",
            ".hta", ".scr", ".pif", ".reg", ".lnk", ".url", ".jar", ".cpl", ".msc", ".inf", ".application", ".py", ".pyw"}
SKIP_DIRS = {"node_modules", ".git", ".venv", "venv", "__pycache__", "$recycle.bin", "system volume information", "appdata", "dist", "build"}


@tool("list_folder", "Melihat isi sebuah folder.", {"folder": S("Contoh: Downloads, Desktop/Proyek, D:\\kerja")}, ["folder"],
      label=lambda a: f"Melihat folder {a['folder']}")
async def list_folder(ctx: Ctx, folder: str):
    p = guard_read(resolve(folder))
    if not p.is_dir():
        raise ToolError(f"Folder tidak ditemukan: {pretty(p)}")

    def work():
        items = []
        for e in os.scandir(p):
            try:
                st = e.stat()
                items.append((e.is_dir(), e.name, st.st_size, st.st_mtime))
            except OSError:
                continue
        items.sort(key=lambda x: (-x[0], -x[3]))
        return items

    items = await asyncio.to_thread(work)
    return {
        "folder": str(p), "jumlah": len(items),
        "isi": [f"[folder] {n}" if d else f"{n} ({s / 1024:.0f} KB)" for d, n, s, _ in items[:80]],
    }


@tool("create_folder", "Membuat folder baru. Tanpa lokasi berarti di Desktop.", {"path": S("Contoh: VIRA Assets, Documents/Tugas")}, ["path"],
      label=lambda a: f"Membuat folder {a['path']}")
async def create_folder(ctx: Ctx, path: str):
    p = guard_write(resolve(path))
    if p.exists():
        return {"catatan": "Sudah ada sebelumnya", "lokasi": str(p)}
    p.mkdir(parents=True)
    return {"lokasi": str(p)}


@tool("find_files", "Mencari file berdasarkan nama.",
      {"name": S("Sebagian nama file"), "folder": S("Tempat mencari. Kosong berarti Desktop, Documents, dan Downloads")}, ["name"],
      label=lambda a: f"Mencari file {a['name']}", timeout=40)
async def find_files(ctx: Ctx, name: str, folder: str = ""):
    roots = [guard_read(resolve(folder))] if folder else [resolve(x) for x in ("desktop", "documents", "downloads")]
    words = name.lower().split()

    def work():
        found, stop = [], time.monotonic() + 15
        for root in roots:
            for base, dirs, files in os.walk(root):
                dirs[:] = [d for d in dirs if d.lower() not in SKIP_DIRS]
                for f in files + dirs:
                    if all(w in f.lower() for w in words):
                        found.append(os.path.join(base, f))
                if len(found) >= 30 or time.monotonic() > stop:
                    return found
        return found

    hits = await asyncio.to_thread(work)
    return {"jumlah": len(hits), "file": hits[:30]}


def load_text(path: str) -> tuple[Path, str]:
    """Isi file sebagai teks: teks biasa, kode, PDF, Word, Excel, atau PowerPoint."""
    p = guard_content(resolve(path))
    if not p.is_file():
        raise ToolError(f"File tidak ditemukan: {pretty(p)}")
    ext = p.suffix.lower()
    if p.stat().st_size > (80_000_000 if ext in (".pdf", ".docx", ".pptx", ".xlsx") else 20_000_000):
        raise ToolError("File terlalu besar untuk dibaca")
    if ext == ".pdf":
        from pypdf import PdfReader

        return p, "\n".join((pg.extract_text() or "") for pg in PdfReader(p).pages[:400])
    if ext == ".docx":
        from docx import Document
        from docx.table import Table

        doc = Document(str(p))
        out = []
        for b in doc.iter_inner_content():
            out += [" | ".join(c.text.strip() for c in r.cells) for r in b.rows] if isinstance(b, Table) else [b.text]
        return p, "\n".join(out)
    if ext == ".pptx":
        from pptx import Presentation

        return p, "\n".join(f"Slide {i}: " + "\n".join(x.text_frame.text for x in s.shapes if x.has_text_frame and x.text_frame.text.strip()) for i, s in enumerate(Presentation(str(p)).slides, 1))
    if ext in (".xlsx", ".xlsm"):
        from openpyxl import load_workbook

        wb = load_workbook(p, read_only=True, data_only=True)
        try:
            out = []
            for ws in wb.worksheets[:8]:
                out.append(f"Lembar {ws.title}:")
                out += [" | ".join("" if v is None else str(v) for v in r) for r in ws.iter_rows(max_row=2000, values_only=True) if any(v is not None for v in r)]
            return p, "\n".join(out)
        finally:
            wb.close()
    data = p.read_bytes()
    if b"\0" in data[:4000] and not data.startswith((b"\xff\xfe", b"\xfe\xff")):
        raise ToolError("Itu bukan file teks")
    for enc in ("utf-8-sig", "utf-16", "cp1252"):
        try:
            return p, data.decode(enc)
        except UnicodeError:
            continue
    return p, data.decode("utf-8", "replace")


@tool("read_file", "Membaca isi file teks, kode, PDF, Word, Excel, atau PowerPoint. Untuk dokumen yang panjang pakai summarize_document.",
      {"path": S("Lokasi file"), "start_line": I("Mulai dari baris ke berapa")}, ["path"],
      label=lambda a: f"Membaca {Path(a['path']).name}", taints=True)
async def read_file(ctx: Ctx, path: str, start_line: int = 1):
    p, text = await asyncio.to_thread(load_text, path)
    lines = text.splitlines()
    start = max(1, start_line)
    body, used = [], 0
    for ln in lines[start - 1:]:
        used += len(ln) + 1
        if used > 7000:
            break
        body.append(ln)
    out = {"file": str(p), "total_baris": len(lines), "isi": "\n".join(body)}
    if start - 1 + len(body) < len(lines):
        out["lanjut_dari_baris"] = start + len(body)
    return out


def _write_risk(ctx: Ctx, a: dict) -> Confirm | None:
    p = guard_write(resolve(a["path"], "documents"))
    if p.exists() and not a.get("append"):
        return Confirm("Timpa file yang sudah ada?", f"{p}\nVersi lama dipindahkan ke Recycle Bin.")
    if p.suffix.lower() in RUNNABLE and ctx.turn.tainted:
        return Confirm("Tulis file yang bisa dijalankan?", str(p))
    return None


@tool("write_file", "Membuat dokumen Word (.docx) atau file teks/kode (txt, md, html, py, dan lain-lain). Tanpa folder berarti di Documents.",
      {"path": S("Lokasi dan nama file lengkap dengan akhiran"), "content": S("Isi lengkap dan jadi, bukan kerangka. Untuk docx pakai gaya markdown: # judul, ## subjudul, - poin, **tebal**, dan tabel |"),
       "append": B("true untuk menambah di akhir file")}, ["path", "content"],
      label=lambda a: f"Menulis {Path(a['path']).name}", risk=_write_risk)
async def write_file(ctx: Ctx, path: str, content: str, append: bool = False):
    p = guard_write(resolve(path, "documents"))
    if not p.suffix:
        p = p.with_suffix(".txt")

    def work():
        p.parent.mkdir(parents=True, exist_ok=True)
        if p.suffix.lower() == ".docx":
            from .office import write_docx

            write_docx(p, content, append)
            return
        if p.exists() and not append:
            _trash(p)
        with p.open("a" if append else "w", encoding="utf-8", newline="\n") as f:
            f.write(content)

    await asyncio.to_thread(work)
    return {"file": str(p), "ukuran": p.stat().st_size}


def _trash(p: Path) -> None:
    from send2trash import send2trash

    send2trash(str(p))


def _move_risk(ctx: Ctx, a: dict) -> Confirm | None:
    src, dst = guard_write(resolve(a["source"])), _target(a)
    if dst.exists():
        raise ToolError(f"Tujuan sudah ada: {pretty(dst)}. Pakai nama lain.")
    return Confirm("Pindahkan file ini?", f"{src}\nke\n{dst}") if ctx.settings.value.control.careful or ctx.turn.tainted else None


def _target(a: dict) -> Path:
    src = resolve(a["source"])
    dst = resolve(a["destination"], "desktop") if any(c in a["destination"] for c in "\\/:") else None
    if dst is None:
        from .safepath import _ALIAS, _KNOWN

        k = a["destination"].strip().lower()
        k = _ALIAS.get(k, k)
        dst = resolve(k) if k in _KNOWN else src.parent / a["destination"].strip()
    return guard_write(dst / src.name if dst.is_dir() else dst)


@tool("move_file", "Memindahkan atau mengganti nama file/folder.",
      {"source": S("File atau folder asal"), "destination": S("Folder tujuan, lokasi lengkap, atau nama baru")}, ["source", "destination"],
      label=lambda a: f"Memindahkan {Path(a['source']).name}", risk=_move_risk, timeout=600)
async def move_file(ctx: Ctx, source: str, destination: str):
    src, dst = guard_write(resolve(source)), _target({"source": source, "destination": destination})
    if not src.exists():
        raise ToolError(f"Tidak ditemukan: {pretty(src)}")
    dst.parent.mkdir(parents=True, exist_ok=True)
    await asyncio.to_thread(shutil.move, str(src), str(dst))
    return {"dari": str(src), "ke": str(dst)}


@tool("copy_file", "Menyalin file atau folder.",
      {"source": S("File atau folder asal"), "destination": S("Folder tujuan atau lokasi lengkap")}, ["source", "destination"],
      label=lambda a: f"Menyalin {Path(a['source']).name}", timeout=600)
async def copy_file(ctx: Ctx, source: str, destination: str):
    src, dst = guard_read(resolve(source)), _target({"source": source, "destination": destination})
    if not src.exists():
        raise ToolError(f"Tidak ditemukan: {pretty(src)}")
    if dst.exists():
        raise ToolError(f"Tujuan sudah ada: {pretty(dst)}")
    dst.parent.mkdir(parents=True, exist_ok=True)
    await asyncio.to_thread(shutil.copytree if src.is_dir() else shutil.copy2, str(src), str(dst))
    return {"dari": str(src), "ke": str(dst)}


def _delete_risk(ctx: Ctx, a: dict) -> Confirm:
    p = guard_write(resolve(a["path"]))
    if not p.exists():
        raise ToolError(f"Tidak ditemukan: {pretty(p)}")
    extra = ""
    if p.is_dir():
        n = sum(len(f) for _, _, f in os.walk(p))
        extra = f"\nFolder ini berisi {n} file."
    return Confirm("Pindahkan ke Recycle Bin?", f"{p}{extra}")


@tool("delete_file", "Menghapus file atau folder (dipindahkan ke Recycle Bin, bisa dikembalikan).", {"path": S("Lokasi file atau folder")}, ["path"],
      label=lambda a: f"Menghapus {Path(a['path']).name}", risk=_delete_risk)
async def delete_file(ctx: Ctx, path: str):
    p = guard_write(resolve(path))
    await asyncio.to_thread(_trash, p)
    return {"dipindahkan_ke": "Recycle Bin", "dari": str(p)}


def _open_risk(ctx: Ctx, a: dict) -> Confirm | None:
    p = guard_read(resolve(a["path"]))
    return Confirm("Jalankan file ini?", str(p)) if p.suffix.lower() in RUNNABLE else None


@tool("open_path", "Membuka file atau folder dengan program bawaannya. Bisa juga membukanya di Visual Studio Code.",
      {"path": S("Lokasi file atau folder"), "in_vscode": B("true untuk membuka di Visual Studio Code")}, ["path"],
      label=lambda a: f"Membuka {Path(a['path']).name or a['path']}", risk=_open_risk)
async def open_path(ctx: Ctx, path: str, in_vscode: bool = False):
    p = guard_read(resolve(path))
    if not p.exists():
        raise ToolError(f"Tidak ditemukan: {pretty(p)}")
    if in_vscode:
        code = shutil.which("code.cmd") or shutil.which("code")
        if not code:
            raise ToolError("Visual Studio Code tidak ditemukan")
        exe = Path(code).resolve().parent.parent / "Code.exe"
        await asyncio.create_subprocess_exec(str(exe if exe.exists() else code), str(p))
    else:
        await asyncio.to_thread(os.startfile, str(p))
    return {"dibuka": str(p)}
