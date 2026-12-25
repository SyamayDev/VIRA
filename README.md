<div align="center">

# VIRA

**Virtual Intelligent Room Assistant**

Teman sekaligus asisten berwujud karakter anime 3D yang tinggal di desktop Windows 11.
Bisa diajak ngobrol dengan suara bahasa Indonesia, punya ekspresi, dan bisa mengerjakan tugas di laptop.
Otaknya berjalan di laptopmu sendiri, tanpa langganan.

Dibuat oleh **Syahril Maimubdy**

[![Tonton video perkenalan VIRA](https://raw.githubusercontent.com/SyamayDev/VIRA/gh-pages/poster.jpg)](https://syamaydev.github.io/VIRA/)

[▶ Tonton videonya](https://syamaydev.github.io/VIRA/)

### [⬇ Unduh VIRA (zip)](https://github.com/SyamayDev/VIRA/archive/refs/heads/main.zip)

Gratis. Untuk Windows 11. Berkas zip-nya kecil, model AI-nya diunduh saat pemasangan.

</div>

## Apa yang VIRA bisa

- **Ngobrol langsung.** Tekan `Ctrl + Alt + V`, bicara, dan VIRA menjawab dengan suara.
- **Mengendalikan komputer.** "Buka YouTube", "Buatin Excel pengeluaran bulan ini", "Rapiin folder Downloads".
- **Jalan tanpa internet.** Otak, pendengaran, suara, dan pembuat gambarnya ada di laptopmu.
- **Menjaga rahasia.** Percakapan tidak dikirim ke mana-mana. Mikrofon mati sampai kamu menekannya.
- **Selalu minta izin.** Menghapus, menimpa, dan menjalankan perintah menunggu tombol **Ya, lanjutkan**.
- **Jadikan milikmu.** Beri nama sendiri, pilih dari 23 karakter atau masukkan karakter 3D `.vrm` buatanmu.
- **Suara sendiri.** Beri rekaman suaramu, dan VIRA belajar bicara bahasa Indonesia dengan suara itu. Semuanya diproses di laptopmu.
- **Pilih model AI-nya.** VIRA membaca spesifikasi laptopmu dan menandai model yang paling cocok.

## Laptop yang dibutuhkan

| | Paling sedikit | Disarankan |
|---|---|---|
| Windows | 11, 64-bit | 11, 64-bit |
| RAM | 16 GB | 32 GB |
| Kartu grafis | boleh tanpa NVIDIA, tapi jawabannya lambat | NVIDIA dengan VRAM 8 GB ke atas |
| Ruang kosong | 12 GB | 25 GB |
| Internet | hanya saat memasang, sekitar 8 sampai 18 GB | |

VIRA dikembangkan dan diuji di laptop dengan RTX 5070 Ti 12 GB dan RAM 32 GB. Untuk laptop yang lebih kecil ada model AI yang lebih ringan, tetapi kecepatannya di sana belum diukur.

## Cara memasang

1. **[Unduh zip-nya](https://github.com/SyamayDev/VIRA/archive/refs/heads/main.zip).**
2. Klik kanan berkas zip itu, pilih **Extract All**, dan ekstrak ke tempat yang pendek, misalnya `C:\VIRA`. Jangan di OneDrive.
3. Buka folder hasilnya, lalu klik dua kali **Pasang VIRA.bat**.
4. Pemasang memeriksa laptopmu dan menampilkan apa saja yang akan diunduh. Ketik `Y` untuk lanjut.
5. Tunggu sampai muncul **Selesai**. Kalau internet terputus, jalankan `Pasang VIRA.bat` lagi. Unduhannya dilanjutkan.
6. Buka VIRA lewat pintasan di desktop. Panduan awalnya mengajakmu memilih nama, karakter, suara, model AI, dan mikrofon.
7. Model AI diunduh di langkah itu, 3 sampai 8 GB. Sambil menunggu, panduannya bisa dilanjutkan. Setelah laptop menyala, VIRA butuh sampai satu dua menit untuk siap, sesudah itu jawabannya cepat.

**Windows menampilkan peringatan biru?** Itu wajar untuk program baru dari pembuat perorangan, karena berkasnya belum memakai sertifikat berbayar. Kalau kamu percaya dan mengunduhnya dari halaman ini, klik **More info**, lalu **Run anyway**. Semua isinya bisa dibaca dulu di halaman ini. Kalau ragu, tidak usah dilanjutkan.

## Cara memakai

| Yang ingin dilakukan | Caranya |
|---|---|
| Bicara | `Ctrl + Alt + V`, bicara, lalu tekan sekali lagi |
| Ngobrol tanpa menekan tombol | Tombol mode ngobrol di dekat VIRA |
| Mengetik | Klik dua kali badan VIRA |
| Memindahkan | Tekan dan seret badan VIRA |
| Menyembunyikan | `Ctrl + Alt + H`, atau klik ikon VIRA di pojok kanan bawah layar |
| Pengaturan, mode fokus, dan keluar | Klik kanan ikon VIRA di pojok kanan bawah layar |

Contoh yang bisa dicoba: "Cariin teknologi AI terbaru", "Di layarku ada error apa?", "Bikinin presentasi 5 slide tentang sejarah kopi", "Buatin gambar rumah modern", "Ingetin aku 10 menit lagi", "Ingat ya, aku suka kopi susu".

## Karakter dan suara sendiri

- **Karakter:** Pengaturan, bagian Karakter, lalu **Tambah** atau seret berkas `.vrm`. Belum punya? Buat gratis di [VRoid Studio](https://vroid.com/en/studio).
- **Suara:** Pengaturan, bagian Suara, lalu **Tambah dari rekaman**. Paling bagus satu orang bicara dengan jelas selama 10 detik sampai 1 menit. Pertama kali dipakai, VIRA mengunduh alat bantunya sekitar 850 MB.

Pakai hanya karakter dan suara milikmu, atau yang izinnya kamu punya. Jangan memakai suara orang lain untuk menipu atau mengaku sebagai orang itu.

## Kalau ada masalah

Buka Pengaturan, bagian **Kesehatan**, atau lihat [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md). Kalau masih buntu, tulis di [Issues](https://github.com/SyamayDev/VIRA/issues) dan sertakan hasil pemeriksaan ini:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\diagnose.ps1
```

## Menghapus VIRA

1. Di Pengaturan, matikan **Buka VIRA saat laptop menyala**, lalu keluar dari VIRA.
2. Hapus folder VIRA serta pintasannya di desktop dan Start Menu. Catatan dan pengaturanmu ada di dalam folder itu, jadi ikut terhapus.
3. Kalau Ollama tidak dipakai program lain, hapus juga lewat Settings, Apps.

## Bagaimana VIRA dibuat

| Bagian | Yang dipakai |
|---|---|
| Otak | Gemma 4 atau Qwen 3.5, lewat Ollama |
| Telinga | Whisper large-v3-turbo |
| Suara | Libra-TTS, cadangannya Supertonic 3. Suara dari rekaman memakai Chatterbox Turbo dan HT-Demucs |
| Tubuh | VRM dan three.js di dalam Electron |
| Gambar | FLUX.2 klein lewat stable-diffusion.cpp |
| Tangan | layanan Python dengan puluhan alat untuk Windows |

Susunannya dijelaskan di [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), modelnya di [docs/MODEL_SETUP.md](docs/MODEL_SETUP.md), dan urusan data di [docs/PRIVACY.md](docs/PRIVACY.md).

## Lisensi dan terima kasih

Kode VIRA © 2026 Syahril Maimubdy, bebas diunduh dan dipakai untuk keperluan pribadi. Model, karakter, dan pustaka lain tetap memakai lisensi pembuatnya, daftarnya ada di [assets/licenses/README.md](assets/licenses/README.md). Karakter tidak ikut dibagikan di sini, melainkan diunduh dari sumber aslinya saat pemasangan.

Musik video perkenalan: "Shining Star" oleh Maou Damashii. Karakter utama: Aone oleh kazakago.
