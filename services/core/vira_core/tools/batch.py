"""Mengurus banyak file sekaligus: merapikan folder, memindah, mengganti nama, zip, dan mengembalikan seperti semula."""

from __future__ import annotations

import asyncio
import datetime as dt
import fnmatch
import os
import re
import shutil
import zipfile
from collections import Counter
from pathlib import Path

from .base import Confirm, Ctx, S, ToolError, tool
from .files import _trash
from .safepath import guard_read, guard_write, pretty, resolve

KINDS = {
    "Gambar": "jpg jpeg png gif webp bmp heic svg tif tiff ico psd ai", "Video": "mp4 mkv mov avi webm m4v 3gp wmv",
    "Musik": "mp3 wav flac m4a ogg aac wma opus", "PDF": "pdf", "Dokumen": "doc docx odt rtf txt md pages epub",
    "Tabel": "xls xlsx xlsm csv tsv ods", "Presentasi": "ppt pptx odp key", "Arsip": "zip rar 7z tar gz bz2 xz iso",
    "Installer": "exe msi msix appx apk dmg", "Kode": "py js ts tsx jsx html css json xml java c cpp h cs php sql ipynb yml yaml sh ps1 bat",
    "Font": "ttf otf woff woff2", "Model 3D": "blend fbx obj glb gltf vrm stl",
}
_KIND_OF = {e: k for k, v in KINDS.items() for e in v.split()}
_ALIAS = {"foto": "Gambar", "gambar": "Gambar", "image": "Gambar", "images": "Gambar", "photo": "Gambar", "video": "Video", "film": "Video", "musik": "Musik",
          "lagu": "Musik", "audio": "Musik", "dokumen": "Dokumen", "word": "Dokumen", "excel": "Tabel", "tabel": "Tabel", "powerpoint": "Presentasi",
          "presentasi": "Presentasi", "arsip": "Arsip", "installer": "Installer", "aplikasi": "Installer", "kode": "Kode"}
_LEAVE = {".lnk", ".url", ".crdownload", ".part", ".tmp", ".unduhan", ".opdownload"}
_MONTHS = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus", "September", "Oktober", "November", "Desember"]
_HIDDEN = 0x2 | 0x4


def kind(p: Path) -> str:
    return _KIND_OF.get(p.suffix.lower().lstrip("."), "Lainnya")


def _files(folder: Path) -> list[Path]:
    if not folder.is_dir():
        raise ToolError(f"Folder tidak ditemukan: {pretty(folder)}")
    out = []
    for e in os.scandir(folder):
        try:
            if e.is_file() and not e.name.startswith(("~$", ".")) and Path(e.name).suffix.lower() not in _LEAVE and not e.stat().st_file_attributes & _HIDDEN:
                out.append(Path(e.path))
        except OSError:
            continue
    return sorted(out, key=lambda p: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", p.name.lower())])


def pick(folder: Path, pattern: str) -> list[Path]:
    """Pola bisa berupa jenis (foto, pdf, excel), akhiran (*.jpg, .png), atau potongan nama. Beberapa pola dipisah koma."""
    pats = [x.strip().lower() for x in re.split(r"[,;]| dan ", pattern or "*") if x.strip()]

    def ok(p: Path) -> bool:
        n = p.name.lower()
        for x in pats:
            if x in ("*", "*.*", "semua") or (x in _ALIAS and kind(p) == _ALIAS[x]) or fnmatch.fnmatch(n, x):
                return True
            if re.fullmatch(r"\.?\w{2,5}", x) and n.endswith("." + x.lstrip(".")):
                return True
            if x not in _ALIAS and "*" not in x and not x.startswith(".") and x in n:
                return True
        return False

    return [p for p in _files(folder) if ok(p)]


def _free(p: Path, taken: set[str]) -> Path:
    q, n = p, 2
    while str(q).lower() in taken or q.exists():
        q, n = p.with_name(f"{p.stem} ({n}){p.suffix}"), n + 1
    taken.add(str(q).lower())
    return q


def _tidy_plan(folder: str, by: str) -> tuple[Path, list[tuple[Path, Path]]]:
    root = guard_read(resolve(folder, "downloads"))
    taken: set[str] = set()
    moves = []
    for p in _files(root):
        t = dt.datetime.fromtimestamp(p.stat().st_mtime)
        sub = kind(p) if by != "bulan" else f"{t.year}-{t.month:02d} {_MONTHS[t.month - 1]}"
        moves.append((guard_write(p), _free(guard_write(root / sub / p.name), taken)))
    return root, moves


def _tidy_risk(ctx: Ctx, a: dict) -> Confirm:
    root, moves = _tidy_plan(a["folder"], a.get("by", ""))
    if not moves:
        raise ToolError("Tidak ada file lepas yang perlu dirapikan di folder itu")
    count = Counter(d.parent.name for _, d in moves)
    return Confirm(f"Rapikan {len(moves)} file ini?", f"{root}\n" + "\n".join(f"{n} file ke {k}" for k, n in count.most_common()) + "\nBisa dikembalikan lagi.")


async def _move(ctx: Ctx, moves: list[tuple[Path, Path]]) -> tuple[int, list[str]]:
    done, failed = [], []

    def work():
        for a, b in moves:
            try:
                b.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(a), str(b))
                done.append((a, b))
            except OSError:
                failed.append(a.name)

    try:
        await asyncio.to_thread(work)
    finally:
        if done:
            ctx.undo = done  # tetap bisa dikembalikan walaupun dihentikan di tengah jalan
    return len(done), failed


@tool("tidy_folder", "Merapikan file yang berantakan di sebuah folder ke subfolder menurut jenis atau bulan. Folder yang sudah ada tidak disentuh.",
      {"folder": S("Contoh: Downloads"), "by": S("Dasar pengelompokan", enum=["jenis", "bulan"])}, ["folder"],
      label=lambda a: f"Merapikan folder {a['folder']}", risk=_tidy_risk, timeout=900)
async def tidy_folder(ctx: Ctx, folder: str, by: str = "jenis"):
    root, moves = _tidy_plan(folder, by)
    n, failed = await _move(ctx, moves)
    out = {"folder": str(root), "dipindahkan": n, "per_folder": dict(Counter(d.parent.name for _, d in moves).most_common()), "catatan": "undo_files bisa mengembalikannya"}
    return out | ({"gagal_karena_sedang_dipakai": failed[:10]} if failed else {})


def _batch_plan(a: dict) -> tuple[list[Path], list[tuple[Path, Path]]]:
    root = guard_read(resolve(a["folder"], "downloads"))
    found = pick(root, a.get("pattern", ""))
    if not found:
        raise ToolError(f"Tidak ada file yang cocok dengan '{a.get('pattern') or '*'}' di {pretty(root)}")
    act, taken, moves = a["action"], set(), []
    if act == "delete":
        return [guard_write(p) for p in found], []
    if act == "rename":
        name = (a.get("new_name") or "").strip()
        if not name:
            raise ToolError("Isi new_name, misalnya liburan-{n}")
        if "{n}" not in name:
            name += "-{n}"
        name = re.sub(r"\.\w{2,4}$", "", name)
        own = {str(p).lower() for p in found}
        for i, p in enumerate(found, 1):
            q = p.with_name(name.replace("{n}", str(i)).replace("{nama}", p.stem) + p.suffix)
            if q == p:
                continue
            moves.append((guard_write(p), guard_write(q) if str(q).lower() in own else _free(guard_write(q), taken)))
        return found, moves
    if not a.get("destination"):
        raise ToolError("Isi destination dengan folder tujuannya")
    dest = resolve(a["destination"])
    for p in found:
        moves.append((guard_write(p) if act == "move" else guard_read(p), _free(guard_write(dest / p.name), taken)))
    return found, moves


def _batch_risk(ctx: Ctx, a: dict) -> Confirm | None:
    found, moves = _batch_plan(a)
    verb = {"move": "Pindahkan", "copy": "Salin", "rename": "Ganti nama", "delete": "Pindahkan ke Recycle Bin:"}[a["action"]]
    if a["action"] != "delete" and len(found) <= 10 and not ctx.turn.tainted and not ctx.settings.value.control.careful:
        return None
    show = [f"{x.name} → {y.name}" for x, y in moves[:5]] if a["action"] == "rename" else [p.name for p in found[:5]]
    more = f"\ndan {len(found) - 5} lainnya" if len(found) > 5 else ""
    where = f"\nke {moves[0][1].parent}" if a["action"] in ("move", "copy") else ""
    return Confirm(f"{verb} {len(found)} file ini?", "\n".join(show) + more + where)


@tool("batch_files", "Memindahkan, menyalin, mengganti nama, atau menghapus BANYAK file sekaligus di satu folder.",
      {"action": S("Yang dilakukan", enum=["move", "copy", "rename", "delete"]), "folder": S("Folder asal"),
       "pattern": S("File yang dipilih: jenis (foto, pdf, video), akhiran (*.jpg), atau potongan nama. Kosong berarti semua"),
       "destination": S("Folder tujuan, untuk move dan copy"), "new_name": S("Pola nama baru untuk rename, {n} menjadi nomor urut. Contoh: liburan-{n}")},
      ["action", "folder"], label=lambda a: {"move": "Memindahkan", "copy": "Menyalin", "rename": "Mengganti nama", "delete": "Menghapus"}.get(a["action"], "Mengurus") + " beberapa file",
      risk=_batch_risk, timeout=900)
async def batch_files(ctx: Ctx, action: str, folder: str, pattern: str = "", destination: str = "", new_name: str = ""):
    found, moves = _batch_plan({"action": action, "folder": folder, "pattern": pattern, "destination": destination, "new_name": new_name})
    if action == "delete":
        for p in found:
            await asyncio.to_thread(_trash, p)
        return {"dipindahkan_ke": "Recycle Bin", "jumlah": len(found)}
    if action == "copy":
        def work():
            for a, b in moves:
                b.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(a, b)

        await asyncio.to_thread(work)
        return {"disalin": len(moves), "ke": str(moves[0][1].parent)}
    if action == "rename":  # lewat nama sementara, supaya foto-1 dan foto-2 bisa bertukar nama
        temp = [(a, a.with_name(f".vira-{i}-{a.name}")) for i, (a, _) in enumerate(moves)]
        _, bad = await _move(ctx, temp)
        moved = [(t, b, a) for (a, t), (_, b) in zip(temp, moves, strict=True) if a.name not in bad]
        await _move(ctx, [(t, b) for t, b, _ in moved])
        ctx.undo = [(a, b) for _, b, a in moved]
        return {"diganti": len(moved), "contoh": [f"{a.name} menjadi {b.name}" for _, b, a in moved[:6]]} | ({"gagal": bad[:10]} if bad else {})
    n, failed = await _move(ctx, moves)
    return {"dipindahkan": n, "ke": str(moves[0][1].parent), "file": [b.name for _, b in moves[:15]]} | ({"gagal_karena_sedang_dipakai": failed[:10]} if failed else {})


@tool("undo_files", "Mengembalikan pemindahan atau penggantian nama banyak file yang terakhir dilakukan VIRA.", label="Mengembalikan file ke tempat semula", timeout=900)
async def undo_files(ctx: Ctx):
    if not ctx.undo:
        raise ToolError("Tidak ada pemindahan yang bisa dikembalikan")
    back = [(b, a) for a, b in reversed(ctx.undo) if b.exists() and not a.exists()]
    n, failed = await _move(ctx, back)
    ctx.undo = []
    for d in {b.parent for b, _ in back}:
        try:
            d.rmdir()  # hanya berhasil kalau foldernya kosong
        except OSError:
            pass
    return {"dikembalikan": n} | ({"gagal": failed[:10]} if failed else {})


@tool("zip_files", "Membungkus file atau folder menjadi zip, atau membuka isi zip.",
      {"action": S("zip untuk membungkus, unzip untuk membuka", enum=["zip", "unzip"]), "source": S("File, folder, atau zip asal"), "destination": S("Zip atau folder tujuan, boleh kosong")},
      ["action", "source"], label=lambda a: f"{'Membuka' if a['action'] == 'unzip' else 'Membuat'} zip {Path(a['source']).name}", timeout=900)
async def zip_files(ctx: Ctx, action: str, source: str, destination: str = ""):
    src = guard_read(resolve(source))
    if not src.exists():
        raise ToolError(f"Tidak ditemukan: {pretty(src)}")
    if action == "zip":
        dst = guard_write(resolve(destination) if destination else src.with_name(src.stem + ".zip"))
        dst = dst if dst.suffix.lower() == ".zip" else dst.with_name(dst.name + ".zip")
        if dst.exists():
            raise ToolError(f"Sudah ada: {pretty(dst)}. Pakai nama lain.")

        def pack():
            n = 0
            with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as z:
                for p in [src] if src.is_file() else sorted(x for x in src.rglob("*") if x.is_file()):
                    try:
                        guard_read(p)
                    except ToolError:
                        continue  # file rahasia tidak ikut dibungkus
                    if p != dst:
                        z.write(p, p.name if src.is_file() else Path(src.name) / p.relative_to(src))
                        n += 1
            return n

        n = await asyncio.to_thread(pack)
        return {"file": str(dst), "isi": n, "ukuran_mb": round(dst.stat().st_size / 1e6, 1)}
    dst = guard_write(resolve(destination) if destination else src.with_suffix(""))

    def unpack():
        with zipfile.ZipFile(src) as z:
            infos = z.infolist()
            if sum(i.file_size for i in infos) > 20e9 or len(infos) > 50_000:
                raise ToolError("Isi zip ini terlalu besar")
            root = os.path.realpath(dst)
            for i in infos:
                if not os.path.realpath(os.path.join(root, i.filename)).startswith(root + os.sep):
                    raise ToolError("Zip ini mencoba menulis ke luar foldernya, jadi tidak aku buka")
            if dst.exists() and any(dst.iterdir()):
                raise ToolError(f"Folder tujuan sudah berisi: {pretty(dst)}. Pakai nama lain.")
            z.extractall(dst)
            return len(infos)

    try:
        return {"folder": str(dst), "isi": await asyncio.to_thread(unpack)}
    except zipfile.BadZipFile as e:
        raise ToolError("Itu bukan file zip yang bisa dibuka") from e
