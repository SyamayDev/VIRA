from __future__ import annotations

import asyncio
import ipaddress
import json
import logging
import os
import re
import socket
from pathlib import Path
from urllib.parse import quote, quote_plus, urljoin, urlsplit

import httpx

from .base import Blocked, Confirm, Ctx, S, ToolError, tool
from .safepath import guard_write, resolve

log = logging.getLogger("vira.web")

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0 Safari/537.36",
      "Accept-Language": "id-ID,id;q=0.9,en;q=0.7"}
SITES = {
    "youtube": "https://www.youtube.com", "google": "https://www.google.com", "gmail": "https://mail.google.com",
    "github": "https://github.com", "facebook": "https://www.facebook.com", "instagram": "https://www.instagram.com",
    "twitter": "https://x.com", "x": "https://x.com", "tiktok": "https://www.tiktok.com", "netflix": "https://www.netflix.com",
    "whatsapp web": "https://web.whatsapp.com", "google drive": "https://drive.google.com", "google maps": "https://maps.google.com",
    "maps": "https://maps.google.com", "chatgpt": "https://chatgpt.com", "claude": "https://claude.ai", "tokopedia": "https://www.tokopedia.com",
    "shopee": "https://shopee.co.id", "wikipedia": "https://id.wikipedia.org", "spotify": "https://open.spotify.com", "reddit": "https://www.reddit.com",
    "canva": "https://www.canva.com", "figma": "https://www.figma.com", "roblox": "https://www.roblox.com", "discord": "https://discord.com/app",
}


def normalize_url(text: str) -> str:
    t = text.strip().strip("\"'<>")
    key = re.sub(r"^(situs|website|web|buka)\s+", "", t.lower())
    if key in SITES:
        return SITES[key]
    if not re.match(r"^[a-z][a-z0-9+.-]*:", t, re.I) or re.match(r"^[\w.-]+:\d+(/|$)", t):
        t = "https://" + t
    u = urlsplit(t)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise Blocked("Hanya alamat http dan https yang bisa dibuka")
    if u.username or u.password:
        raise Blocked("Alamat dengan nama pengguna atau kata sandi di dalamnya tidak dibuka")
    if "." not in u.hostname and u.hostname != "localhost":
        raise ToolError(f"'{text}' bukan alamat situs yang lengkap")
    return t


def _open_risk(ctx: Ctx, a: dict) -> Confirm | None:
    """Setelah membaca isi luar, alamat yang tidak berasal dari dia atau hasil pencarian harus dikonfirmasi."""
    if a["url"] in ctx.links:
        return None
    url = normalize_url(a["url"])
    host = (urlsplit(url).hostname or "").removeprefix("www.")
    known = url in ctx.turn.seen_urls or url in SITES.values() or host in ctx.turn.user_text.lower()
    return Confirm("Buka alamat ini?", url) if ctx.turn.tainted and not known else None


@tool("open_website", "Membuka situs di browser. Bisa nama populer seperti youtube atau alamat lengkap.", {"url": S("Nama situs atau alamat")}, ["url"],
      label=lambda a: f"Membuka {_site(a)}", internet=True, risk=_open_risk)
async def open_website(ctx: Ctx, url: str):
    u = normalize_url(ctx.links.get(url, url))
    await asyncio.to_thread(os.startfile, u)
    return {"dibuka": u}


def parse_youtube(html: str) -> list[dict]:
    """Ambil video dari data awal halaman hasil pencarian, dengan cadangan berupa pencarian teks."""
    m = re.search(r"var ytInitialData\s*=\s*(\{.+?\});</script>", html, re.S)
    out: list[dict] = []
    if m:
        def walk(node):
            if isinstance(node, dict):
                v = node.get("videoRenderer")
                if isinstance(v, dict) and v.get("videoId"):
                    title = "".join(r.get("text", "") for r in v.get("title", {}).get("runs", []))
                    owner = "".join(r.get("text", "") for r in v.get("ownerText", {}).get("runs", []))
                    out.append({"id": v["videoId"], "judul": title, "kanal": owner})
                    return
                for x in node.values():
                    walk(x)
            elif isinstance(node, list):
                for x in node:
                    walk(x)
        try:
            walk(json.loads(m.group(1)))
        except ValueError:
            pass
    if not out:
        ids = dict.fromkeys(re.findall(r'"videoId":"([\w-]{11})"', html))
        out = [{"id": i, "judul": "", "kanal": ""} for i in ids]
    return out


@tool("play_youtube", "Mencari dan langsung memutar video atau lagu di YouTube.", {"query": S("Judul lagu, video, atau topik")}, ["query"],
      label=lambda a: f"Memutar {a['query']} di YouTube", internet=True)
async def play_youtube(ctx: Ctx, query: str):
    search = "https://www.youtube.com/results?search_query=" + quote_plus(query)
    async with httpx.AsyncClient(headers=UA, timeout=12, follow_redirects=True, cookies={"SOCS": "CAI"}) as c:
        try:
            videos = parse_youtube((await c.get(search)).text)
        except httpx.HTTPError:
            videos = []
    if not videos:
        await asyncio.to_thread(os.startfile, search)
        return {"catatan": "Video tidak bisa dipilih otomatis, jadi hasil pencariannya yang dibuka"}
    v = videos[0]
    await asyncio.to_thread(os.startfile, f"https://www.youtube.com/watch?v={v['id']}")
    ctx.music.started()
    return {"diputar": v["judul"] or query, "kanal": v["kanal"]}


_NEWS = re.compile(r"\b(terbaru|terkini|berita|kabar|hari ini|minggu ini|bulan ini|barusan|latest|news|rilis)\b", re.I)


def parse_feed(xml: bytes, news: bool = False) -> list[dict]:
    """Membaca hasil RSS. Entitas luar dimatikan karena isinya dari internet."""
    from email.utils import parsedate_to_datetime

    from lxml import etree

    root = etree.fromstring(xml, etree.XMLParser(resolve_entities=False, no_network=True, recover=True))
    rows = []
    for it in root.iter("item") if root is not None else []:
        row = {"judul": (it.findtext("title") or "").strip(), "url": (it.findtext("link") or "").strip()}
        if not row["judul"] or not row["url"].startswith(("http://", "https://")):
            continue
        if news:
            row["sumber"] = (it.findtext("source") or "").strip()
            row["judul"] = row["judul"].removesuffix(f" - {row['sumber']}")
            try:
                d = parsedate_to_datetime(it.findtext("pubDate") or "")
                row["tanggal"], row["_t"] = f"{d:%d-%m-%Y}", d.timestamp()
            except ValueError:
                row["_t"] = 0
        else:
            row["ringkasan"] = re.sub(r"<[^>]+>|\s+", " ", it.findtext("description") or "").strip()[:350]
        rows.append(row)
    return rows


EXA = "https://mcp.exa.ai/mcp"  # pintu resmi Exa yang boleh dipakai tanpa akun, dengan batas gratis


def parse_exa(text: str) -> list[dict]:
    rows = []
    for block in re.split(r"\n-{3,}\n", text):
        head, _, body = block.partition("Highlights:")
        got = dict(re.findall(r"^(Title|URL|Published):\s*(.+)$", head, re.M))
        if not got.get("Title") or not got.get("URL", "").startswith(("http://", "https://")):
            continue
        body = re.sub(r"\n\s*\n+", "\n", body).strip()
        row = {"judul": got["Title"].strip()[:200], "url": got["URL"].strip(), "ringkasan": re.sub(r"\s+", " ", body)[:420], "_isi": body[:9000]}
        if m := re.match(r"(\d{4})-(\d\d)-(\d\d)", got.get("Published", "")):
            row["tanggal"] = f"{m[3]}-{m[2]}-{m[1]}"
        rows.append(row)
    return rows


async def _exa(c: httpx.AsyncClient, query: str) -> list[dict]:
    ask = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "web_search_exa", "arguments": {"query": query[:400], "numResults": 7}}}
    r = await c.post(EXA, json=ask, headers={"Accept": "application/json, text/event-stream", "User-Agent": "desktop-assistant/1.0"})
    r.raise_for_status()
    body = next((ln[5:] for ln in r.text.splitlines() if ln.startswith("data:")), r.text)
    res = json.loads(body).get("result") or {}
    return [] if res.get("isError") else parse_exa("\n---\n".join(x.get("text", "") for x in res.get("content", [])))


def _related(row: dict, query: str) -> bool:
    """Umpan Bing kadang mengirim hasil yang sama sekali tidak nyambung, bahkan konten dewasa. Yang tidak menyebut kata kuncinya dibuang."""
    words = {w for w in re.findall(r"\w{3,}", query.lower())}
    text = f"{row['judul']} {row.get('ringkasan', '')}".lower()
    return sum(w in text for w in words) >= max(1, round(len(words) * 0.6))


async def find_on_web(query: str) -> list[dict]:
    """Exa lebih dulu karena paling nyambung, ditambah Google Berita untuk hal terbaru. Bing hanya cadangan. Semuanya tanpa akun."""
    news = bool(_NEWS.search(query))
    async with httpx.AsyncClient(headers=UA, timeout=12, follow_redirects=True) as c:
        try:
            rows = await _exa(c, query)
        except (httpx.HTTPError, ValueError, AttributeError) as e:
            log.info("Exa tidak bisa dipakai (%s), pindah ke Bing", type(e).__name__)
            rows = []
        if rows:
            fresh = await _news(c, query) if news else []
            return fresh[:4] + rows[:4 if fresh else 7]
    return await _bing(query)


async def _news(c: httpx.AsyncClient, query: str) -> list[dict]:
    topic = re.sub(r"\s+", " ", _NEWS.sub(" ", query)).strip() or query
    try:
        r = await c.get("https://news.google.com/rss/search", params={"q": f"{topic} when:30d", "hl": "id", "gl": "ID", "ceid": "ID:id"})
        return [{k: v for k, v in x.items() if k != "_t" and v} for x in parse_feed(r.content, True)] if r.status_code == 200 else []
    except httpx.HTTPError:
        return []


async def _bing(query: str) -> list[dict]:
    """Bing untuk pencarian umum, ditambah Google Berita kalau yang dicari hal terbaru. Keduanya umpan RSS terbuka tanpa akun."""
    news = bool(_NEWS.search(query))
    async with httpx.AsyncClient(headers=UA, timeout=12, follow_redirects=True) as c:
        jobs = [c.get("https://www.bing.com/search", params={"format": "rss", "cc": "id", "setlang": "id", "q": query})]
        if news:
            topic = re.sub(r"\s+", " ", _NEWS.sub(" ", query)).strip() or query
            jobs.append(c.get("https://news.google.com/rss/search", params={"q": f"{topic} when:30d", "hl": "id", "gl": "ID", "ceid": "ID:id"}))
        got = await asyncio.gather(*jobs, return_exceptions=True)
    ok = [r if isinstance(r, httpx.Response) and r.status_code == 200 else None for r in got]
    fresh = parse_feed(ok[1].content, True)[:5] if news and ok[1] else []
    rows = fresh + [r for r in (parse_feed(ok[0].content) if ok[0] else []) if _related(r, query)][:3 if fresh else 6]
    if not rows and not any(ok):
        raise ToolError("Pencarian tidak bisa dihubungi")
    return [{k: v for k, v in r.items() if k != "_t" and v} for r in rows]


@tool("search_web", "Mencari informasi atau berita terbaru di internet dan mengembalikan ringkasan hasilnya.", {"query": S("Kata kunci pencarian")}, ["query"],
      label=lambda a: f"Mencari \"{a['query']}\"", internet=True, taints=True)
async def search_web(ctx: Ctx, query: str):
    rows = await find_on_web(query)
    ctx.turn.seen_urls.update(r["url"] for r in rows)
    ctx.links = {f"hasil-{i}": r["url"] for i, r in enumerate(rows, 1)}
    rows = [{k: v for k, v in r.items() if k != "_isi"} for r in rows]
    return {"hasil": [{**r, "url": f"hasil-{i}", "situs": r.get("sumber") or urlsplit(r["url"]).hostname} for i, r in enumerate(rows, 1)] or "Tidak ada hasil",
            "catatan": "Isi url bisa dipakai untuk open_website atau read_webpage"}


@tool("show_search", "Membuka halaman hasil pencarian Google di browser supaya dia bisa melihat sendiri.", {"query": S("Kata kunci")}, ["query"],
      label=lambda a: f"Membuka pencarian {a['query']}", internet=True)
async def show_search(ctx: Ctx, query: str):
    await asyncio.to_thread(os.startfile, "https://www.google.com/search?q=" + quote(query))
    return {"dibuka": f"Pencarian Google: {query}"}


async def _public(host: str) -> None:
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except OSError as e:
        raise ToolError(f"Alamat {host} tidak ditemukan") from e
    if not all(ipaddress.ip_address(i[4][0].split("%")[0]).is_global for i in infos):
        raise Blocked("Alamat jaringan lokal tidak boleh dibaca")


async def fetch(url: str, limit: int = 4_000_000) -> tuple[str, bytes, str]:
    async with httpx.AsyncClient(headers=UA, timeout=15, trust_env=False) as c:
        for _ in range(6):
            await _public(urlsplit(url).hostname or "")
            async with c.stream("GET", url) as r:
                if r.is_redirect:
                    url = normalize_url(urljoin(url, r.headers["location"]))
                    continue
                if r.status_code >= 400:
                    raise ToolError(f"Situs menjawab {r.status_code}")
                buf = bytearray()
                async for part in r.aiter_bytes():
                    buf += part
                    if len(buf) > limit:
                        break
                return url, bytes(buf), r.headers.get("content-type", "")
    raise ToolError("Terlalu banyak pengalihan")


def _site(a: dict) -> str:
    return "hasil pencarian" if a["url"].startswith("hasil-") else a["url"].removeprefix("https://").removeprefix("http://")[:60]


def _read_risk(ctx: Ctx, a: dict) -> Confirm | None:
    return _open_risk(ctx, a)


@tool("read_webpage", "Membaca isi teks sebuah halaman web, misalnya dari hasil pencarian.", {"url": S("Alamat lengkap halaman")}, ["url"],
      label=lambda a: f"Membaca {_site(a)}", internet=True, taints=True, risk=_read_risk)
async def read_webpage(ctx: Ctx, url: str):
    import trafilatura

    final, body, ctype = await fetch(normalize_url(ctx.links.get(url, url)))
    if "html" not in ctype and "text" not in ctype:
        raise ToolError(f"Halaman itu bukan teks ({ctype})")
    text = await asyncio.to_thread(trafilatura.extract, body.decode("utf-8", "replace"), url=final, include_comments=False)
    if not text:
        raise ToolError("Isi halaman tidak bisa dibaca")
    return {"url": final, "isi": text[:5000]}


def _dl_target(a: dict) -> Path:
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", a.get("filename") or Path(urlsplit(a["url"]).path).name or "unduhan")
    return guard_write(resolve(a.get("folder") or "downloads", "downloads") / name)


def _dl_risk(ctx: Ctx, a: dict) -> Confirm:
    return Confirm("Unduh file ini?", f"Dari: {normalize_url(a['url'])}\nKe: {_dl_target(a)}")


@tool("download_file", "Mengunduh file dari alamat langsung ke folder Downloads.",
      {"url": S("Alamat langsung file"), "folder": S("Folder tujuan"), "filename": S("Nama file")}, ["url"],
      label="Mengunduh file", internet=True, risk=_dl_risk, timeout=1800)
async def download_file(ctx: Ctx, url: str, folder: str = "", filename: str = ""):
    u = normalize_url(url)
    dest = _dl_target({"url": u, "folder": folder, "filename": filename})
    if dest.exists():
        raise ToolError(f"File sudah ada: {dest}")
    part = dest.with_name(dest.name + ".unduhan")
    try:
        async with httpx.AsyncClient(headers=UA, timeout=30, trust_env=False) as c:
            for _ in range(6):
                await _public(urlsplit(u).hostname or "")
                async with c.stream("GET", u) as r:
                    if r.is_redirect:
                        u = normalize_url(urljoin(u, r.headers["location"]))
                        continue
                    if r.status_code >= 400:
                        raise ToolError(f"Situs menjawab {r.status_code}")
                    size = 0
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    with part.open("wb") as f:
                        async for b in r.aiter_bytes(1 << 18):
                            size += len(b)
                            if size > 3_000_000_000:
                                raise ToolError("File lebih besar dari 3 GB")
                            f.write(b)
                    part.replace(dest)
                    return {"file": str(dest), "ukuran_mb": round(size / 1e6, 1), "catatan": "File tidak dijalankan"}
        raise ToolError("Terlalu banyak pengalihan")
    finally:
        part.unlink(missing_ok=True)
