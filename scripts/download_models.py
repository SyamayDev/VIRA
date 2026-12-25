"""Pengunduh model VIRA: bisa dilanjutkan, memeriksa ukuran dan SHA-256.

Contoh:
    python scripts/download_models.py              # semua grup, kecuali yang pilihan
    python scripts/download_models.py karakter tts # grup tertentu
    python scripts/download_models.py --list
Mengunduh hanya memakai pustaka bawaan Python. Suara Libra lalu diringkas dengan paket Python milik VIRA.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODELS = Path(os.environ.get("VIRA_MODELS") or ROOT / "models")
MANIFEST = ROOT / "assets" / "models.json"
UA = {"User-Agent": "vira-model-downloader/1.0"}


def hf_files(spec: dict) -> list[dict]:
    rev = spec.get("revision", "main")
    api = f"https://huggingface.co/api/models/{spec['repo']}/revision/{rev}?blobs=true"
    with urllib.request.urlopen(urllib.request.Request(api, headers=UA), timeout=30) as r:
        data = json.load(r)
    out = []
    for s in data["siblings"]:
        name = s["rfilename"]
        if any(name.startswith(p) for p in spec["include"]) and not name.startswith("."):
            out.append(
                {
                    "url": f"https://huggingface.co/{spec['repo']}/resolve/{rev}/{name}",
                    "dest": f"{spec['dest']}/{name}",
                    "size": s.get("size"),
                    "sha256": (s.get("lfs") or {}).get("sha256"),
                }
            )
    return out


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1 << 22):
            h.update(chunk)
    return h.hexdigest()


def fetch(item: dict) -> None:
    dest = MODELS / item["dest"]
    if dest.exists():
        print(f"  ada       {item['dest']}")
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    for attempt in range(1, 31):
        have = part.stat().st_size if part.exists() else 0
        headers = dict(UA)
        if have:
            headers["Range"] = f"bytes={have}-"
        try:
            with urllib.request.urlopen(urllib.request.Request(item["url"], headers=headers), timeout=60) as r:
                resumed = r.status == 206
                total = int(r.headers.get("Content-Length") or 0) + (have if resumed else 0)
                last = time.time()
                with part.open("ab" if resumed else "wb") as f:
                    done = have if resumed else 0
                    while chunk := r.read(1 << 20):
                        f.write(chunk)
                        done += len(chunk)
                        if time.time() - last > 15:
                            last = time.time()
                            print(f"  {done / 1e6:8.0f}/{total / 1e6:.0f} MB  {item['dest']}", flush=True)
            if total and part.stat().st_size < total:
                raise OSError("koneksi terputus sebelum selesai")
            break
        except urllib.error.HTTPError as e:
            if e.code == 416:  # berkas .part sudah lengkap
                break
            if e.code in (401, 403, 404):
                raise
            print(f"  ulang {attempt}: {e}", flush=True)
        except OSError as e:
            print(f"  ulang {attempt}: {e}", flush=True)
        time.sleep(min(30, 2 * attempt))
    else:
        raise RuntimeError(f"gagal mengunduh {item['dest']}")
    if item.get("sha256") and sha256(part) != item["sha256"]:
        part.unlink()
        raise RuntimeError(f"SHA-256 tidak cocok: {item['dest']} (berkas dihapus, silakan ulangi)")
    part.replace(dest)
    print(f"  selesai   {item['dest']}  {dest.stat().st_size / 1e6:.0f} MB", flush=True)


def take(item: dict) -> None:
    """Karakter yang dibagikan dalam zip: hanya satu berkas yang diambil, zip-nya lalu dibuang."""
    dest = MODELS / item["dest"]
    if dest.exists():
        print(f"  ada       {item['dest']}")
        return
    box = {**item, "dest": item["dest"] + ".zip"}
    fetch(box)
    with zipfile.ZipFile(MODELS / box["dest"]) as z:
        name = next(i for i in z.namelist() if Path(i).name == item["take"])
        dest.write_bytes(z.read(name))
    (MODELS / box["dest"]).unlink()


def unzip(item: dict) -> None:
    """Hanya membuka .exe, .dll, dan .txt ke satu folder datar, jadi isi zip tidak bisa menulis ke tempat lain."""
    target = ROOT / item["unzip"]
    target.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(MODELS / item["dest"]) as z:
        for i in z.infolist():
            name = Path(i.filename).name
            if i.is_dir() or not name.lower().endswith((".exe", ".dll", ".txt")):
                continue
            out = target / name
            if not out.exists() or out.stat().st_size != i.file_size:
                out.write_bytes(z.read(i))
    print(f"  terpasang {item['unzip']}", flush=True)


def compact_libra() -> None:
    """Mengubah unduhan asli menjadi bentuk yang cepat di CPU, lalu membuang berkas asli yang sudah tidak dipakai."""
    src = MODELS / "libra" / "asli"
    print("  meringkas suara Libra, sekitar setengah menit", flush=True)
    subprocess.run([sys.executable, "-m", "vira_core.libra.convert", str(src), str(MODELS / "libra")], cwd=ROOT / "services" / "core", check=True)
    shutil.rmtree(src)


def unpack_mimic() -> None:
    """Pengubah suara dibuka dari bentuk ringkasnya. pisah.onnx dipindahkan paling akhir sebagai tanda semuanya lengkap."""
    box = MODELS / "tiru"
    subprocess.run([sys.executable, "-m", "vira_core.mimic.convert", str(box / "unduhan"), str(box)], cwd=ROOT / "services" / "core", check=True)
    (box / "unduhan" / "pisah.onnx").replace(box / "pisah.onnx")
    shutil.rmtree(box / "unduhan")


AFTER = {"libra": compact_libra, "tiru": unpack_mimic}


def main(argv: list[str]) -> int:
    groups = json.loads(MANIFEST.read_text(encoding="utf-8"))["groups"]
    if "--list" in argv:
        for k, g in groups.items():
            print(f"{k:10} {g['judul']}")
        return 0
    failed = 0
    for key in argv or [k for k, g in groups.items() if not g.get("optional")]:
        g = groups[key]
        print(f"[{key}] {g['judul']}", flush=True)
        if g.get("done") and (MODELS / g["done"]).exists():
            print("  ada       sudah terpasang")
            continue
        try:
            for item in g.get("files") or hf_files(g["hf"]):
                try:
                    (take if item.get("take") else fetch)(item)
                    if item.get("unzip"):
                        unzip(item)
                except Exception as e:
                    if not g.get("each"):
                        raise
                    failed += 1  # satu karakter yang sumbernya hilang tidak membatalkan karakter lain
                    print(f"  GAGAL {item['dest']}: {e}", flush=True)
            if g.get("after"):
                AFTER[g["after"]]()
        except Exception as e:  # satu grup gagal tidak menghentikan yang lain
            failed += 1
            print(f"  GAGAL [{key}]: {e}", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
