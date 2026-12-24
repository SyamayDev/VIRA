"""Excel, PowerPoint, dan Word yang rapi, ditambah ekspor PDF lewat Microsoft Office kalau terpasang."""

from __future__ import annotations

import asyncio
import csv
import io
import re
import zlib
from pathlib import Path

from .base import B, Confirm, Ctx, S, ToolError, tool
from .formula import evaluate, key, number
from .safepath import guard_content, guard_read, guard_write, pretty, resolve

MAX_ROWS = 20_000


def target(path: str, ext: str, default: str = "documents") -> Path:
    p = guard_write(resolve(path, default))
    return p if p.suffix.lower() == ext else p.with_suffix(ext) if p.suffix.lower() in (".xls", ".csv", ".ppt", ".doc", ".txt") else p.with_name(p.name + ext)


def replace_risk(ext: str):
    def risk(ctx: Ctx, a: dict) -> Confirm | None:
        p = target(a["path"], ext)
        return Confirm("Timpa file yang sudah ada?", f"{p}\nVersi lama dipindahkan ke Recycle Bin.") if p.exists() else None

    return risk


def _clear(p: Path) -> None:
    from .files import _trash

    p.parent.mkdir(parents=True, exist_ok=True)
    if p.exists():
        _trash(p)


# tabel
def parse_table(text: str) -> tuple[list[str], list[list[str]]]:
    """Baris pertama adalah judul kolom. Pemisahnya |, tab, atau titik koma. Garis pembatas gaya markdown dilewati."""
    lines = [ln.strip() for ln in text.replace("\\n", "\n").splitlines() if ln.strip()]
    lines = [ln for ln in lines if not re.fullmatch(r"[|\s:+-]+", ln)]
    if len(lines) < 2:
        raise ToolError("Tabelnya butuh satu baris judul kolom dan minimal satu baris isi, dipisah tanda |")
    sep = "|" if "|" in lines[0] else "\t" if "\t" in lines[0] else ";" if ";" in lines[0] else ","
    if sep == ",":
        rows = list(csv.reader(io.StringIO("\n".join(lines)), skipinitialspace=True))
    else:
        rows = [[c.strip() for c in (ln.strip().strip("|") if sep == "|" else ln).split(sep)] for ln in lines]
    head = [c.strip().strip("*") or f"Kolom {i}" for i, c in enumerate(rows[0], 1)]
    return head, [[*r, *[""] * len(head)][:len(head)] for r in rows[1:]]


def typed(head: list[str], rows: list[list]) -> tuple[list[list], list[str]]:
    """Kolom dianggap angka hanya kalau semua isinya angka, supaya nomor telepon dan kode tidak rusak."""
    kinds, cols = [], []
    for i in range(len(head)):
        raw = [r[i] for r in rows]
        got = [(None, "") if str(v).strip() in ("", "-") else number(v) for v in raw]
        full = [g for g, v in zip(got, raw, strict=True) if str(v).strip() not in ("", "-")]
        if full and all(g[0] is not None for g in full):
            tag = next((g[1] for g in full if g[1]), "")
            money = re.search(r"harga|biaya|jumlah \(rp|rupiah|total|gaji|pengeluaran|pemasukan|nominal|budget|anggaran|\brp\b", head[i], re.I)
            kinds.append(tag or ("rp" if money and max(abs(g[0]) for g in full) >= 1000 else "angka"))
            cols.append([g[0] for g in got])
        else:
            kinds.append("teks")
            cols.append([str(v).strip() for v in raw])
    return [list(r) for r in zip(*cols, strict=True)], kinds


_FORMAT = {"rp": '"Rp"#,##0', "usd": '"$"#,##0.00', "%": "0.0%", "angka": "#,##0.##"}


def write_sheet(p: Path, title: str, head: list[str], rows: list[list], kinds: list[str], total: str, chart: str) -> dict:
    from openpyxl import Workbook
    from openpyxl.chart import BarChart, LineChart, PieChart, Reference
    from openpyxl.chart.shapes import GraphicalProperties
    from openpyxl.drawing.line import LineProperties
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.properties import PageSetupProperties

    wb = Workbook()
    ws = wb.active
    ws.title = re.sub(r"[\[\]:*?/\\]", " ", title)[:31].strip() or "Data"
    line = Side(style="thin", color="D9D3E3")
    ws.append(head)
    for r in rows:
        # Teks yang diawali tanda sama dengan ditulis sebagai teks biasa, supaya isi dari internet tidak bisa menjadi rumus.
        ws.append([None if v is None else v for v in r])
    for c in ws[1]:
        c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="4B3A78")
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    n, sums = len(rows), {}
    for i, kind in enumerate(kinds, 1):
        col = get_column_letter(i)
        for (c,) in ws.iter_rows(min_row=2, max_row=n + 1, min_col=i, max_col=i):
            c.border = Border(bottom=line)
            if kind == "teks":
                c.data_type = "s"
                c.alignment = Alignment(wrap_text=True, vertical="center")
            else:
                c.alignment = Alignment(vertical="center")
                c.number_format = "#,##0" if kind == "angka" and isinstance(c.value, int) else _FORMAT[kind]
        shown = [len(str(v)) for v in [head[i - 1], *[r[i - 1] for r in rows[:200]]]]
        ws.column_dimensions[col].width = min(60, max(11, max(shown) * 1.15 + (6 if kind == "rp" else 3)))
        if total and kind != "teks" and i > 1 and not re.search(r"^(no|nomor|tahun|year|rank|peringkat)\b", head[i - 1], re.I):
            vals = [r[i - 1] for r in rows if r[i - 1] is not None]
            c = ws.cell(n + 2, i, f"={'SUM' if total == 'jumlah' else 'AVERAGE'}({col}2:{col}{n + 1})")
            c.number_format = _FORMAT[kind] if kind != "angka" or total != "jumlah" else "#,##0.##"
            sums[head[i - 1]] = round(sum(vals) / (1 if total == "jumlah" else len(vals) or 1), 2)
    if sums:
        ws.cell(n + 2, 1, "Total" if total == "jumlah" else "Rata-rata")
        for c in ws[n + 2]:
            c.font, c.fill = Font(bold=True), PatternFill("solid", fgColor="EDE7F6")
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(head))}{n + 1}"
    ws.page_setup.orientation, ws.page_setup.fitToHeight = "landscape", 0
    ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
    nums = [i for i, k in enumerate(kinds, 1) if k != "teks" and i > 1]
    nums = [i for i in nums if kinds[i - 1] == kinds[nums[0] - 1]]  # rupiah dan persen tidak dicampur dalam satu grafik
    if chart and nums:
        ch = {"batang": BarChart, "garis": LineChart, "lingkaran": PieChart}[chart]()
        ch.title, ch.height, ch.width = title, 9, 17
        ch.title.overlay = False
        shown = nums[:1] if chart == "lingkaran" else nums[:4]
        for i in shown:
            ch.add_data(Reference(ws, min_col=i, min_row=1, max_row=min(n, 40) + 1), titles_from_data=True)
        ch.set_categories(Reference(ws, min_col=1, min_row=2, max_row=min(n, 40) + 1))
        if chart != "lingkaran":
            ch.x_axis.delete = ch.y_axis.delete = False
            ch.y_axis.majorGridlines.spPr = GraphicalProperties(ln=LineProperties(solidFill="E3DEEC"))
            for sr, color in zip(ch.series, ("7A5CC0", "F07FA8", "4FB39A", "E5A93D"), strict=False):
                sr.graphicalProperties.line.solidFill = color
                if chart == "batang":
                    sr.graphicalProperties.solidFill = color
            if len(shown) == 1:
                ch.legend = None
        ws.add_chart(ch, f"{get_column_letter(len(head) + 2)}2")
    _clear(p)
    wb.save(p)
    out = {"file": str(p), "baris": n, "kolom": head}
    if sums:
        out["total" if total == "jumlah" else "rata_rata"] = sums
    return out


_TOTAL = S("Baris hitungan di bawah tabel", enum=["tanpa", "jumlah", "rata-rata"])
_CHART = S("Grafik di samping tabel", enum=["tanpa", "batang", "garis", "lingkaran"])


@tool("create_spreadsheet", "Membuat file Excel (.xlsx) rapi dari sebuah tabel, bisa dengan total dan grafik. Tanpa folder berarti di Documents.",
      {"path": S("Lokasi dan nama file .xlsx"), "table": S("Isi tabel. Baris pertama judul kolom, sel dipisah |, satu baris data per baris. Contoh: Kategori|Biaya\\nMakan|500000"),
       "total": _TOTAL, "chart": _CHART}, ["path", "table"],
      label=lambda a: f"Membuat Excel {Path(a['path']).name}", risk=replace_risk(".xlsx"))
async def create_spreadsheet(ctx: Ctx, path: str, table: str, total: str = "tanpa", chart: str = "tanpa"):
    p = target(path, ".xlsx")
    head, raw = parse_table(table)
    rows, kinds = typed(head, raw)
    return await asyncio.to_thread(write_sheet, p, p.stem, head, rows, kinds, total.replace("tanpa", ""), chart.replace("tanpa", ""))


def read_table(p: Path) -> tuple[list[str], list[list]]:
    if p.suffix.lower() in (".xlsx", ".xlsm"):
        from openpyxl import load_workbook

        wb = load_workbook(p, read_only=True, data_only=True)
        try:
            rows = [["" if v is None else v for v in r] for r in wb.worksheets[0].iter_rows(max_row=MAX_ROWS, values_only=True) if any(v not in (None, "") for v in r)]
        finally:
            wb.close()
    elif p.suffix.lower() in (".csv", ".tsv", ".txt"):
        data = p.read_bytes()
        text = next(t for t in (_try(data, e) for e in ("utf-8-sig", "utf-16", "cp1252", "latin-1")) if t is not None)
        first = text.split("\n", 1)[0]
        sep = max(";,\t|", key=first.count)
        rows = [r for r in csv.reader(io.StringIO(text), delimiter=sep) if any(c.strip() for c in r)][:MAX_ROWS]
    else:
        raise ToolError("Sumbernya harus Excel (.xlsx) atau CSV")
    if len(rows) < 2:
        raise ToolError("File itu tidak berisi tabel")
    head = [str(c).strip() or f"Kolom {i}" for i, c in enumerate(rows[0], 1)]
    return head, [[*r, *[""] * len(head)][:len(head)] for r in rows[1:]]


def _try(data: bytes, enc: str) -> str | None:
    try:
        return data.decode(enc)
    except UnicodeError:
        return None


def _find(head: list[str], name: str) -> int:
    k = key(name)
    for test in (lambda h: h == k, lambda h: k and (k in h or h in k)):
        for i, h in enumerate(head):
            if test(key(h)):
                return i
    raise ToolError(f"Kolom '{name}' tidak ada. Kolomnya: {', '.join(head)}")


@tool("process_table", "Mengolah tabel langsung dari file Excel atau CSV dalam satu langkah: menambah kolom hitungan (rata-rata, total), menyaring, mengelompokkan, mengurutkan, lalu menyimpannya sebagai Excel baru. Tidak perlu calculate.",
      {"source": S("Lokasi file Excel atau CSV asal, bukan isinya. Contoh: Documents/nilai.csv"), "path": S("Nama file Excel hasil"),
       "new_columns": S("Kolom hitungan, satu per baris. Contoh: Rata-rata = rata(Matematika, Bahasa) atau Total = Harga * Jumlah"),
       "filter": S("Syarat baris yang diambil. Contoh: Harga > 50000 and Kota = \"Bandung\""),
       "group_by": S("Nama kolom untuk mengelompokkan, angkanya dijumlahkan per kelompok"), "sort_by": S("Kolom untuk mengurutkan"),
       "descending": B("true untuk dari yang terbesar"), "total": _TOTAL, "chart": _CHART}, ["source", "path"],
      label=lambda a: f"Mengolah {Path(a['source']).name}", risk=replace_risk(".xlsx"), taints=True)
async def process_table(ctx: Ctx, source: str, path: str, new_columns: str = "", filter: str = "", group_by: str = "", sort_by: str = "",
                        descending: bool = False, total: str = "tanpa", chart: str = "tanpa"):
    if "|" in source or "\n" in source:
        raise ToolError("source harus lokasi file, misalnya Documents/nilai.csv. Kalau tabelnya ditulis sendiri, pakai create_spreadsheet")
    src, p = guard_content(resolve(source)), target(path, ".xlsx")
    if not src.is_file():
        raise ToolError(f"File tidak ditemukan: {pretty(src)}")

    def work():
        head, raw = read_table(src)
        rows, kinds = typed(head, raw)

        def names(r):
            return {key(h): (v if v is not None else 0 if k != "teks" else "") for h, v, k in zip(head, r, kinds, strict=True)}

        for ln in filter_lines(new_columns):
            name, _, expr = ln.partition("=")
            if not expr.strip():
                raise ToolError("Kolom hitungan harus berbentuk: Nama = rumus")
            made = [evaluate(expr, names(r)) for r in rows]
            made = [round(v, 2) if isinstance(v, float) else v for v in made]
            numeric = all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in made)
            used = [k for h, k in zip(head, kinds, strict=True) if re.search(rf"\b{re.escape(key(h))}\b", key(expr))]
            head.append(name.strip())
            kinds.append(("rp" if "rp" in used else "angka") if numeric else "teks")
            for r, v in zip(rows, made, strict=True):
                r.append(v if numeric else str(v))
        if filter.strip():
            rows = [r for r in rows if evaluate(filter, names(r))]
            if not rows:
                raise ToolError("Tidak ada baris yang memenuhi syarat itu")
        if group_by.strip():
            g = _find(head, group_by)
            keep = [i for i, k in enumerate(kinds) if k != "teks" and i != g]
            groups: dict = {}
            for r in rows:
                acc = groups.setdefault(r[g], [0, *[0] * len(keep)])
                acc[0] += 1
                for j, i in enumerate(keep, 1):
                    acc[j] += r[i] or 0
            rows = [[k, *v] for k, v in groups.items()]
            head, kinds = [head[g], "Banyak data", *[head[i] for i in keep]], [kinds[g], "angka", *[kinds[i] for i in keep]]
        numbers = [i for i, k in enumerate(kinds) if k != "teks"]
        if sort_by.strip() or (descending and numbers):  # "dari yang tertinggi" tanpa nama kolom berarti kolom hitungan terakhir
            s = _find(head, sort_by) if sort_by.strip() else numbers[-1]
            rows.sort(key=lambda r: (r[s] is None, r[s] if r[s] is not None else 0) if kinds[s] != "teks" else (False, str(r[s]).lower()), reverse=descending)
        out = write_sheet(p, p.stem, head, rows, kinds, total.replace("tanpa", ""), chart.replace("tanpa", ""))
        out["baris_teratas"] = [dict(zip(head, r, strict=True)) for r in rows[:5]]
        return out

    return await asyncio.to_thread(work)


def filter_lines(text: str) -> list[str]:
    return [x.strip(" -") for x in re.split(r"\n|\\n|;", text) if x.strip(" -")]


@tool("calculate", "Menghitung dengan tepat. Pakai ini untuk semua hitungan yang tidak sepele.", {"expression": S("Contoh: (125000 * 3 + 40000) * 11%")}, ["expression"],
      label="Menghitung")
async def calculate(ctx: Ctx, expression: str):
    v = evaluate(expression)
    return {"hasil": round(v, 10) if isinstance(v, float) else v}


# presentasi
_THEMES = [("1F1B3A", "FF7EB6", "FBF9FF", "2A2440"), ("12343B", "E9B44C", "FBFAF5", "1D3A40"), ("3B1F2B", "F2A65A", "FFF9F4", "3B2430"),
           ("14213D", "5BC0EB", "F7FAFD", "1C2A48"), ("22332A", "8FD694", "F8FBF7", "24382C")]


def parse_slides(text: str) -> list[dict]:
    """'# Judul' memulai slide baru, '- ' menjadi poin, dan '> ' menjadi catatan pembicara."""
    slides: list[dict] = []
    for ln in text.replace("\\n", "\n").splitlines():
        s = ln.strip()
        if not s or re.fullmatch(r"[-=_]{3,}", s):
            continue
        if m := re.match(r"^(#+|slide\s*\d+\s*[:.-])\s*(.+)$", s, re.I):
            slides.append({"judul": re.sub(r"^slide\s*\d+\s*[:.-]\s*", "", m[2], flags=re.I).strip("* "), "poin": [], "catatan": []})
        elif not slides:
            slides.append({"judul": s.strip("* "), "poin": [], "catatan": []})
        elif s.startswith(">"):
            slides[-1]["catatan"].append(s.lstrip("> "))
        else:
            slides[-1]["poin"].append(re.sub(r"^([-*•]|\d+[.)])\s+", "", s).replace("**", ""))
    return slides


def write_slides(p: Path, title: str, subtitle: str, slides: list[dict]) -> dict:
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.enum.text import MSO_ANCHOR
    from pptx.util import Emu, Inches, Pt

    dark, accent, paper, ink = (RGBColor.from_string(c) for c in _THEMES[zlib.crc32(title.lower().encode()) % len(_THEMES)])
    white = RGBColor(255, 255, 255)
    deck = Presentation()
    deck.slide_width, deck.slide_height = Inches(13.333), Inches(7.5)

    def fill(shape, color):
        shape.fill.solid()
        shape.fill.fore_color.rgb = color
        shape.line.fill.background()

    def write(shape, text, size, color, bold=False, anchor=MSO_ANCHOR.TOP):
        tf = shape.text_frame
        tf.word_wrap, tf.vertical_anchor = True, anchor
        tf.margin_left = tf.margin_right = Emu(0)
        para = tf.paragraphs[0]
        run = para.add_run()
        run.text = text
        run.font.size, run.font.bold, run.font.name, run.font.color.rgb = Pt(size), bold, "Segoe UI", color

    def page(back):
        s = deck.slides.add_slide(deck.slide_layouts[5])
        s.background.fill.solid()
        s.background.fill.fore_color.rgb = back
        return s

    def place(shape, x, y, w, h):
        shape.left, shape.top, shape.width, shape.height = Inches(x), Inches(y), Inches(w), Inches(h)
        return shape

    s = page(dark)
    fill(s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.9), Inches(4.75), Inches(1.6), Inches(0.09)), accent)
    write(place(s.shapes.title, 0.9, 1.7, 11.2, 2.8), title, 46 if len(title) < 45 else 36, white, True, MSO_ANCHOR.BOTTOM)
    s.shapes.title.text_frame.paragraphs[0].alignment = 1
    if subtitle:
        write(s.shapes.add_textbox(Inches(0.9), Inches(5.05), Inches(11), Inches(1)), subtitle, 20, accent)
    for n, d in enumerate(slides, 2):
        s = page(paper)
        fill(s.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, Inches(0.28), deck.slide_height), dark)
        write(place(s.shapes.title, 0.9, 0.5, 11.5, 1.15), d["judul"], 32 if len(d["judul"]) < 48 else 26, ink, True, MSO_ANCHOR.MIDDLE)
        s.shapes.title.text_frame.paragraphs[0].alignment = 1
        fill(s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.9), Inches(1.72), Inches(0.9), Inches(0.06)), accent)
        points = d["poin"][:8]
        if 2 <= len(points) <= 4 and max(map(len, points)) <= 170:
            gap, w = 0.35, (11.5 - 0.35 * (len(points) - 1)) / len(points)
            for i, t in enumerate(points):
                x = 0.9 + i * (w + gap)
                card = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(2.25), Inches(w), Inches(4.3))
                fill(card, white)
                card.adjustments[0] = 0.05
                head, sep, rest = t.partition(": ")
                split = bool(sep) and len(head) <= 40
                write(s.shapes.add_textbox(Inches(x + 0.3), Inches(2.5), Inches(w - 0.6), Inches(0.8)), str(i + 1), 34, accent, True)
                if split:
                    write(s.shapes.add_textbox(Inches(x + 0.3), Inches(3.3), Inches(w - 0.6), Inches(0.95)), head, 19, ink, True)
                write(s.shapes.add_textbox(Inches(x + 0.3), Inches(4.25 if split else 3.35), Inches(w - 0.6), Inches(2.1 if split else 3.0)),
                      rest if split else t, 16 if max(map(len, points)) > 100 or len(points) == 4 else 18, ink)
        else:
            size = 20 if len(points) <= 5 and sum(map(len, points)) < 520 else 17
            box = s.shapes.add_textbox(Inches(0.9), Inches(2.1), Inches(11.4), Inches(4.7))
            tf = box.text_frame
            tf.word_wrap = True
            for i, t in enumerate(points):
                para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
                para.space_after = Pt(12)
                for text, color, bold in (("●  ", accent, True), (t, ink, False)):
                    r = para.add_run()
                    r.text = text
                    r.font.size, r.font.name, r.font.bold, r.font.color.rgb = Pt(size), "Segoe UI", bold, color
        write(s.shapes.add_textbox(Inches(12.2), Inches(6.9), Inches(0.8), Inches(0.4)), str(n), 11, ink)
        if d["catatan"]:
            s.notes_slide.notes_text_frame.text = "\n".join(d["catatan"])
    _clear(p)
    deck.save(str(p))
    return {"file": str(p), "jumlah_slide": len(slides) + 1, "judul_slide": [title, *[d["judul"] for d in slides]]}


@tool("create_presentation", "Membuat file PowerPoint (.pptx) yang rapi. Slide judul dibuat otomatis. Tanpa folder berarti di Documents.",
      {"path": S("Lokasi dan nama file .pptx"), "title": S("Judul presentasi"), "subtitle": S("Kalimat kecil di bawah judul"),
       "slides": S("Isi slide. Tiap slide diawali baris '# Judul slide', lalu 3 sampai 5 baris poin '- kalimat singkat yang berisi', dan boleh '> catatan pembicara'")},
      ["path", "title", "slides"], label=lambda a: f"Membuat PowerPoint {Path(a['path']).name}", risk=replace_risk(".pptx"))
async def create_presentation(ctx: Ctx, path: str, title: str, slides: str, subtitle: str = ""):
    p, parsed = target(path, ".pptx"), parse_slides(slides)
    if parsed and (re.match(r"(judul|title|cover|sampul|halaman judul)\b", parsed[0]["judul"], re.I) or (key(parsed[0]["judul"]) == key(title) and len(parsed[0]["poin"]) < 3)):
        subtitle = subtitle or next((x for x in parsed[0]["poin"] if key(x) != key(title)), "")[:90]
        parsed = parsed[1:]  # slide judul sudah dibuat sendiri
    if not parsed or not any(d["poin"] for d in parsed):
        raise ToolError("Isi slide belum ada. Tulis '# Judul slide' lalu poin-poinnya diawali '- '")
    return await asyncio.to_thread(write_slides, p, title, subtitle, parsed[:40])


# Word
def _inline(par, text: str) -> None:
    for part in re.split(r"(\*\*[^*]+\*\*|\*[^*\s][^*]*\*|`[^`]+`)", text):
        if not part:
            continue
        run = par.add_run(part.strip("*`") if part[0] in "*`" and part[-1] in "*`" and len(part) > 2 else part)
        run.bold = part.startswith("**") or None
        run.italic = (part.startswith("*") and not part.startswith("**")) or None
        if part.startswith("`"):
            run.font.name = "Consolas"


def write_docx(p: Path, content: str, append: bool) -> None:
    from docx import Document
    from docx.shared import Pt, RGBColor

    old = append and p.exists()
    doc = Document(str(p)) if old else Document()
    if not old:
        doc.styles["Normal"].font.name, doc.styles["Normal"].font.size = "Calibri", Pt(11)
        doc.styles["Normal"].paragraph_format.space_after = Pt(6)
        for lv, size in ((0, 24), (1, 17), (2, 14), (3, 12)):
            st = doc.styles["Title" if lv == 0 else f"Heading {lv}"]
            st.font.name, st.font.size, st.font.color.rgb = "Calibri", Pt(size), RGBColor(0x3B, 0x2F, 0x63)
    lines, i, first = content.replace("\r", "").split("\n"), 0, not old
    while i < len(lines):
        ln = lines[i].rstrip()
        b = ln.strip()
        i += 1
        if not b or re.fullmatch(r"[-*_]{3,}", b):
            continue
        if b.startswith("|") and i < len(lines) and re.fullmatch(r"[|\s:-]+", lines[i].strip() or "x"):
            block = [b]
            while i < len(lines) and lines[i].strip().startswith("|"):
                block.append(lines[i].strip())
                i += 1
            if len(block) > 2:
                head, rows = parse_table("\n".join(block))
                t = doc.add_table(rows=1, cols=len(head), style="Light Grid Accent 4")
                for c, h in zip(t.rows[0].cells, head, strict=True):
                    _inline(c.paragraphs[0], h)
                for r in rows:
                    for c, v in zip(t.add_row().cells, r, strict=True):
                        _inline(c.paragraphs[0], v)
                doc.add_paragraph()
            continue
        if m := re.match(r"^(#{1,6})\s*(.+)$", b):
            level = len(m[1])
            doc.add_heading(m[2].strip("* "), level=0 if first and level == 1 else min(3, level))
        elif m := re.match(r"^[-*•]\s+(.+)$", b):
            _inline(doc.add_paragraph(style="List Bullet 2" if len(ln) - len(ln.lstrip()) >= 2 else "List Bullet"), m[1])
        elif re.match(r"^\d+[.)]\s+", b):
            p2 = doc.add_paragraph()  # nomor ditulis apa adanya supaya tiap daftar mulai dari angkanya sendiri
            p2.paragraph_format.left_indent = Pt(18)
            _inline(p2, b)
        else:
            _inline(doc.add_paragraph(), b)
        first = False
    if p.exists() and not append:
        from .files import _trash

        _trash(p)
    doc.save(str(p))


# PDF
def _to_pdf(src: Path, dst: Path) -> None:
    import pythoncom
    import win32com.client as com

    pythoncom.CoInitialize()
    try:
        # DispatchEx selalu membuka Office yang baru dan tersembunyi, jadi dokumen yang sedang dikerjakan pengguna tidak tersentuh.
        if src.suffix.lower() in (".xlsx", ".csv"):
            app = com.DispatchEx("Excel.Application")
            try:
                app.DisplayAlerts, app.AutomationSecurity = False, 3
                book = app.Workbooks.Open(str(src), 0, True)
                book.ExportAsFixedFormat(0, str(dst))
                book.Close(False)
            finally:
                app.Quit()
        else:
            app = com.DispatchEx("Word.Application")
            try:
                app.DisplayAlerts, app.AutomationSecurity = 0, 3
                doc = app.Documents.Open(str(src), False, True, False)
                doc.SaveAs2(str(dst), 17)
                doc.Close(0)
            finally:
                app.Quit()
    finally:
        pythoncom.CoUninitialize()


def _pdf_target(a: dict) -> Path:
    src = guard_read(resolve(a["source"]))
    return target(a.get("path") or str(src.with_suffix(".pdf")), ".pdf")


@tool("export_pdf", "Mengubah dokumen Word, Excel, atau teks menjadi PDF.", {"source": S("File asal"), "path": S("Nama file PDF, boleh kosong")}, ["source"],
      label=lambda a: f"Membuat PDF dari {Path(a['source']).name}", timeout=120,
      risk=lambda ctx, a: Confirm("Timpa file yang sudah ada?", f"{_pdf_target(a)}\nVersi lama dipindahkan ke Recycle Bin.") if _pdf_target(a).exists() else None)
async def export_pdf(ctx: Ctx, source: str, path: str = ""):
    src, dst = guard_content(resolve(source)), _pdf_target({"source": source, "path": path})
    if not src.is_file():
        raise ToolError(f"File tidak ditemukan: {pretty(src)}")
    if src.suffix.lower() not in (".docx", ".doc", ".rtf", ".txt", ".xlsx", ".csv"):
        raise ToolError("Yang bisa dijadikan PDF: Word, Excel, dan teks")
    _clear(dst)
    try:
        await asyncio.to_thread(_to_pdf, src, dst)
    except Exception as e:
        raise ToolError("Microsoft Office tidak bisa dipakai untuk membuat PDF") from e
    return {"file": str(dst)}
