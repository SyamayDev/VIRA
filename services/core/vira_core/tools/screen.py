from __future__ import annotations

import asyncio
import io

from .base import Ctx, S, ToolError, tool
from .safepath import guard_write, resolve


def grab(area: str = "layar", hwnd: int = 0):
    """Tangkap layar ke PIL.Image. Gambar hanya ada di memori kecuali dia minta disimpan."""
    import mss
    from PIL import Image

    with mss.mss() as m:
        mon = m.monitors[1]
        if hwnd:
            import win32gui

            if win32gui.IsWindow(hwnd) and not win32gui.IsIconic(hwnd):
                x1, y1, x2, y2 = win32gui.GetWindowRect(hwnd)
                cx, cy = (x1 + x2) // 2, (y1 + y2) // 2
                for c in m.monitors[1:]:
                    if c["left"] <= cx < c["left"] + c["width"] and c["top"] <= cy < c["top"] + c["height"]:
                        mon = c
                if area == "jendela":
                    left, top = max(x1, mon["left"]), max(y1, mon["top"])
                    w, h = min(x2, mon["left"] + mon["width"]) - left, min(y2, mon["top"] + mon["height"]) - top
                    if w > 80 and h > 80:
                        mon = {"left": left, "top": top, "width": w, "height": h}
        s = m.grab(mon)
        return Image.frombytes("RGB", s.size, s.bgra, "raw", "BGRX")


def to_jpeg(img, longest: int = 1568) -> bytes:
    img = img.copy()
    img.thumbnail((longest, longest))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=88)
    return buf.getvalue()


@tool("look_at_screen", "Melihat layar laptop dan menjawab pertanyaan tentang isinya, misalnya pesan error atau aplikasi yang tampil.",
      {"question": S("Yang ingin diketahui dari layar"), "area": S("Seluruh layar atau jendela yang sedang dipakai", enum=["layar", "jendela"])}, ["question"],
      label="Melihat layar", timeout=120, taints=True)
async def look_at_screen(ctx: Ctx, question: str, area: str = "layar"):
    return {"yang_terlihat": await ctx.look(question, area)}


@tool("take_screenshot", "Menyimpan tangkapan layar sebagai gambar di folder Pictures.", {"filename": S("Nama file")}, label="Menyimpan tangkapan layar")
async def take_screenshot(ctx: Ctx, filename: str = ""):
    import time

    name = (filename or time.strftime("Tangkapan %Y-%m-%d %H.%M.%S")).removesuffix(".png") + ".png"
    dest = guard_write(resolve(name if any(c in name for c in "\\/") else f"pictures/{name}"))
    if dest.exists():
        raise ToolError(f"File sudah ada: {dest}")
    img = await asyncio.to_thread(grab, "layar", ctx.last_window)
    dest.parent.mkdir(parents=True, exist_ok=True)
    await asyncio.to_thread(img.save, dest)
    return {"file": str(dest)}
