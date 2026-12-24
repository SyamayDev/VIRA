# Privasi

## Yang tetap di laptop

| Data | Diproses oleh | Disimpan? |
|---|---|---|
| Suara dari mikrofon | Whisper di laptop | Tidak |
| Isi obrolan | Ollama di laptop | Tidak, kecuali **Simpan riwayat obrolan** dinyalakan (paling banyak 400 pesan) |
| Tangkapan layar untuk "lihat layarku" | Ollama di laptop, selalu lokal | Tidak |
| Fakta yang kamu minta diingat | SQLite di `data\` | Ya, sampai dihapus |
| Ringkasan obrolan | SQLite di `data\` | Mati sampai dinyalakan |
| Nama aplikasi dan judul jendela yang sedang dibuka | VIRA di laptop | Tidak. Hanya diingat selama VIRA menyala |
| Kapan laptop mati, tidur, dan menyala | Dibaca dari catatan Windows | Tidak |
| Pengaturan dan posisi jendela | `data\` | Ya |

Mikrofon mati sampai kamu menekan tombol bicara. Selama menyala, tandanya terlihat di dekat karakter. Kamera tidak dipakai.

Catatan program di `data\vira.log` berisi kejadian teknis, bukan isi obrolan.

## Tahu aplikasi yang sedang kamu buka

VIRA membaca nama aplikasi dan judul jendela paling depan, supaya bisa menjawab "aku lagi buka apa?" dan sesekali berkomentar. Yang tidak pernah dibaca: isi layar, ketikan, dan riwayat browser. Judul jendela penyamaran, pengelola kata sandi, dan bank dibuang. Kalau otak online dipakai, judulnya tidak ikut dikirim. Matikan di Pengaturan, bagian **Kendali dan privasi**.

## Yang keluar dari laptop

Hanya terjadi saat online dan saat kamu memintanya:

- **Mencari di web dan riset**: kata kuncinya dikirim ke Exa, mesin pencari yang bisa dipakai tanpa akun, dan ke Google Berita kalau yang dicari hal terbaru. Kalau Exa tidak menjawab, kata kuncinya dikirim ke Bing. Riset juga membuka beberapa halaman hasilnya.
- **Menyiapkan pesan**: VIRA hanya membuka WhatsApp Web, Gmail, atau aplikasi email dengan isi yang sudah tertulis. Yang menekan kirim tetap kamu.
- **Memutar YouTube atau membuka situs**: alamatnya dibuka di browser kamu.
- **Membaca halaman web dan mengunduh**: situs yang dituju menerima permintaan dari laptopmu.
- **Memeriksa internet**: setiap 6 sampai 24 detik VIRA mencoba membuka sambungan ke 1.1.1.1 (cadangannya 8.8.8.8 dan server pemeriksa milik Windows), tanpa mengirim data apa pun.

Mati sampai kamu menyalakannya sendiri di pengaturan:

- **Suara Microsoft Gadis**: kalimat VIRA dikirim ke Microsoft.
- **Otak online**: isi obrolan dikirim ke layanan yang kamu isi. Kunci API disimpan di Windows Credential Manager.

## Melihat dan menghapus

- Memori: Pengaturan, bagian **Memori**. Bisa diubah, dihapus satu per satu, atau semuanya.
- Obrolan: Pengaturan, bagian **Kendali dan privasi**, tombol **Bersihkan obrolan**.
- Semuanya: keluar dari VIRA, lalu hapus folder `data`.

Kata sandi, PIN, token, dan nomor kartu ditolak saat diminta diingat. Penyaringnya memakai pola kata, jadi tetap hindari menyebutkannya.
