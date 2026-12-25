# Susunan VIRA

VIRA terdiri dari dua proses di laptop yang sama.

```text
VIRA.exe (Electron)                          python -m vira_core
├─ jendela transparan: karakter 3D, balon    ├─ server.py   WebSocket di 127.0.0.1
├─ jendela pengaturan dan panduan awal   ◄──►├─ core.py     mengatur giliran, suara, izin, pengingat
├─ mikrofon (rekam) dan speaker (putar)      ├─ brain.py    percakapan, memilih alat
└─ ikon pojok layar dan pintasan             ├─ stt.py, tts.py, companion.py, activity.py, memory.py
                                             └─ tools/      kendali komputer
                                                  │
                         Ollama (otak) ◄──────────┴──────► sd-cli.exe (pembuat gambar)
```

## Sambungan

`VIRA.exe` menjalankan layanan inti, memberinya token acak lewat variabel lingkungan, lalu membaca port yang dipilih. Halaman menyambung ke `ws://127.0.0.1:<port>/ws` dan mengirim token di pesan pertama. Asal halaman ikut diperiksa. Kalau layanan inti mati, `core-process.ts` menyalakannya lagi dengan token baru. Kalau `VIRA.exe` hilang, layanan inti berhenti sendiri.

Suara mikrofon dikirim sebagai PCM 16 kHz. Suara VIRA dikirim balik sebagai potongan WAV pendek yang disambung tanpa jeda, jadi ia mulai bicara selagi kalimatnya masih dibuat.

## Satu giliran percakapan

1. `stt.py` memotong ucapan dengan Silero VAD, lalu Whisper mengubahnya menjadi teks. Suara VIRA sendiri yang tertangkap mikrofon dibuang.
2. `intent.py` menebak alat yang mungkin dibutuhkan. Hasilnya cuma petunjuk untuk model.
3. `brain.py` mengirim persona, memori, dan riwayat ke model. Kalau model berjanji bertindak tanpa memanggil alat, kalimatnya ditahan dan model diminta memanggil alatnya atau menjawab jujur.
4. `tools/base.py` memeriksa argumen, internet, dan risiko, meminta izin kalau perlu, lalu menjalankan alat.
5. `textnorm.py` membuang emoji dan mengubahnya menjadi ekspresi wajah, memotong kalimat, dan mengeja angka. `tts.py` mengucapkannya. Kalimat berikutnya sudah mulai dibuat selagi kalimat ini diselesaikan, paling banyak dua sekaligus.

`models.py` membaca kemampuan laptop, menyarankan model, mengunduhnya lewat Ollama, dan mencobanya. `llm.py` menangani perbedaan tiap model, seperti yang tidak bisa memakai alat atau yang menuliskan panggilan alatnya sebagai teks.

`mimic/` menangani suara dari rekaman: `isolate.py` memisahkan musik, `sample.py` memilih bagian terbaik, `studio.py` menyimpan hasilnya, dan `engine.py` mengubah warna suara Libra saat VIRA bicara. Rekaman dikirim dari jendela pengaturan sepotong-sepotong lewat sambungan yang sama.

Keadaan VIRA (diam, mendengar, berpikir, bicara) diatur oleh `companion.py`. Aturan kapan ia boleh bicara duluan juga hanya ada di sana. `activity.py` menyediakan faktanya: aplikasi yang dibuka, lama pemakaian, dan lama laptop mati menurut catatan Windows. Kalau faktanya tidak ada, VIRA tidak menyebutnya.

Gerak karakter ada di `src/avatar`: `motion.ts` berisi gaya berdiri, reaksi, dan pegas tiap tulang; `arms.ts` menghitung sudut lengan untuk tubuh setiap karakter supaya tangannya sampai ke sasaran.

## Pengaman kendali komputer

- Tindakan berisiko menunggu tombol di layar. Izin berlaku untuk satu tindakan dan batal setelah dua menit.
- Folder Windows, Program Files, AppData, folder pengguna lain, dan folder VIRA tidak bisa diubah, juga dengan izin.
- File kunci dan catatan kata sandi tidak dibaca. VIRA tidak mengetik di kolom kata sandi.
- Perintah PowerShell selalu ditampilkan utuh sebelum dijalankan. Perintah yang merusak sistem ditolak.
- Setelah VIRA membaca web, file, atau layar, tindakan lanjutan yang bisa disalahgunakan ikut meminta izin, supaya perintah yang diselipkan di sana tidak dituruti.
- Penghapusan masuk ke Recycle Bin.

## Pengaman jendela

Halaman berjalan dengan `contextIsolation`, `sandbox`, tanpa Node.js, dan CSP ketat. Halaman hanya dimuat dari `app://vira/`. Preload hanya membuka fungsi tertentu, dan proses utama memeriksa pengirimnya. Izin media hanya untuk mikrofon.
