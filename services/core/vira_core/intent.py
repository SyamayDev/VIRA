"""Menebak alat yang kemungkinan dibutuhkan dari kata-kata pengguna.

Model kecil kadang menjawab "oke, aku buka" tanpa memanggil alat, atau mengarang isi layar. Petunjuk ini membuat
kejadian itu ketahuan. Hasilnya hanya petunjuk: model tetap yang memilih alat dan isiannya.
"""

from __future__ import annotations

import re

_LINK = r"(in|kan|i)?\b"
_RULES: list[tuple[str, tuple[str, ...]]] = [
    (r"\b(ingetin|ingatin|ingatkan|ingetkan|remind me)\b", ("set_reminder",)),
    (r"\b(ingat|inget)\s+(ya|yah|kalau|kalo|bahwa|baik-baik)\b|\bcatat\s+(ya|kalau|kalo|bahwa)\b|\bjangan lupa (ya )?(kalau|kalo|bahwa)\b|\bremember that\b", ("remember",)),
    (r"\b(lupain|lupakan|hapus" + _LINK + r"\s+(ingatan|memori))\b(?!\s*(aja|saja)\W*$)|\bforget (about|that)\b", ("forget",)),
    (r"\b(screenshot|tangkap(an)? layar|ss layar)\b", ("take_screenshot",)),
    (r"\b(kecerahan|brightness)\b|\b(terang|redup)" + _LINK + r".*\blayar", ("set_brightness",)),
    (r"\b(di|lihat|liat|cek|baca|periksa|apa isi)\s*(isi\s+)?layar(ku|nya| aku| ini| saya)?\b|\b(on|at) (my|the) screen\b", ("look_at_screen",)),
    (r"\b(aku|gue|gua|saya)\s+((lagi|sedang|tadi|barusan|abis|habis)\s+)?(buka|bukain|pakai|pake|ngapain|make)\b(?!\s+puasa).*(apa|berapa|\?)|\baplikasi apa\b.*\b(buka|dibuka|terbuka|pakai|pake)", ("what_is_open", "list_windows")),
    (r"\bvolume\b|\b(keras|kecil|gede|besar)" + _LINK + r"\s+suara(nya)?\b", ("set_volume", "system_info")),
    (r"\b(baterai|batre|batere|ram|vram|penyimpanan|ruang disk)\b.*(\?|berapa|sisa|masih|cek)|\b(cek|sisa|berapa)\b.*\b(baterai|batre|batere|ram|vram|disk)\b", ("system_info",)),
    (r"\b(bikin|buat|gambar|generate)" + _LINK + r"(\s+(aku|dong|sebuah|satu))*\s+(gambar|ilustrasi|lukisan|poster|wallpaper|logo|foto)\b|\bgambarin\b", ("create_image",)),
    (r"\b(bikin|buat)" + _LINK + r".*\bfolder\b", ("create_folder",)),
    (r"\blagu\s+apa\b|\bjudul\s+lagu|\bapa\s+judul(nya)?\b.*\b(lagu|video)\b|\bwhat\s+song\b", ("now_playing",)),
    (r"\b(putar|puter|setel|play|mainin|nyalain)" + _LINK + r".*(\blagu\b|\bmusik\b|\bvideo\b|youtube)|^\W*(tolong\W+)?(putar|puter|play)" + _LINK, ("play_youtube",)),
    (r"\b(cari|cariin|carikan|temukan|find)\b.*\b(file|dokumen|folder|berkas)\b", ("find_files",)),
    (r"\b(cariin|carikan|googling|browsing|search)\b|^\W*((tolong|coba)\W+)?cari\b|\b(berita|kabar|info|teknologi)\b.*\bterbaru\b", ("search_web",)),
    (r"\bhapus" + _LINK + r".*(\bfile\b|\bfolder\b|\.\w{2,4}\b)", ("delete_file",)),
    (r"\b(cek|periksa|baca|review|rangkum|ringkas)" + _LINK + r".*(\bfile\b|\bkode\b|\bdokumen\b|\w\.(py|js|ts|txt|md|pdf|docx|html|css|json|java|c|cpp)\b)", ("read_file",)),
    (r"\b(buka|bukain|bukakan|open)\b(?!\s+(puasa|hati|usaha|jam))", ("open_app", "open_website", "open_path")),
    (r"\b(tutup|tutupin|close)\b.*\b(aplikasi|jendela|chrome|notepad|word|excel|spotify|vs ?code)\b", ("close_app",)),
]
def without_name(text: str, name: str = "") -> str:
    """Membuang panggilan di depan, misalnya "Hai Aiko, ", supaya perintahnya dikenali siapa pun nama asistennya."""
    names = "|".join(re.escape(n) for n in {name, "vira"} if n)
    return re.sub(rf"^\W*((hai|halo|hei|hey|hi|eh|oke|ok)\W+)?({names})\b\W*", "", text, flags=re.I) or text


_ASK_HOW = re.compile(r"\b(cara|caranya|gimana cara|bagaimana cara|how (to|do|can) (i|you)?|kenapa|mengapa|apa itu)\b", re.I)


def hint(text: str, name: str = "") -> tuple[str, ...]:
    """Nama alat yang kemungkinan dibutuhkan, atau kosong kalau ini cuma obrolan. name adalah nama asistennya."""
    text = without_name(text, name)
    if _ASK_HOW.search(text):
        return ()
    return next((names for pattern, names in _RULES if re.search(pattern, text, re.IGNORECASE)), ())


_DO = (r"(buat|bikin|cari|carikan|cariin|rangkum|ringkas|simpan|buka|pindah|hapus|kirim|susun|rapi|urut|hitung|banding|tulis|catat|jadiin|jadikan|ubah|ganti|unduh|download|putar|setel|"
       r"kecil|besar|cek|baca|kumpul|kelompok|ingetin|ingatkan|pasang|tutup|salin|copy|analisis|riset|tambah|isi|kasih tau|kasih tahu|total|atur|matiin|nyalain)")
_THEN = re.compile(r"\b(terus|trus|lalu|habis itu|abis itu|setelah itu|kemudian|sekalian|sambil|abis tu|sama|dan|then|and)\s+(\w+\s+){0,3}?(di|me\w{0,3})?" + _DO, re.I)
_BIG = re.compile(r"\b(riset|laporan(?!\.\w)|makalah|proposal|presentasi|powerpoint|ppt|slide|perbandingan|bandingin|bandingkan|jadwal (belajar|kerja|mingguan)|itinerary|rencana (perjalanan|belajar|usaha)|"
                  r"rekap|website|web sederhana|landing page)\b", re.I)


def is_complex(text: str) -> bool:
    """Permintaan yang butuh beberapa langkah, jadi perlu rencana dan diawasi sampai selesai."""
    if len(text.split()) < 5:
        return False
    if re.search(r"\b(buat|bikin)\w*\s+gambar\b", text, re.I):  # gambar memang langsung tersimpan, jadi "terus simpan di ..." bukan langkah baru
        text = re.sub(r"\b(terus|trus|lalu|dan|kemudian)\s+(\w+\s+)?(di)?simpan\w*", "", text, flags=re.I)
    steps = len(_THEN.findall(text)) + len(re.findall(r",\s*(\w+\s+)?" + _DO, text, re.I))
    makes = re.search(r"\b" + _DO, text, re.I) is not None
    if _ASK_HOW.search(text) and not re.search(r"\b(bikinin|bikinkan|buatin|buatkan|simpan|tuliskan|tulisin)", text, re.I):
        return False
    return makes and (steps >= 1 or bool(_BIG.search(text)))
