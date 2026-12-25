# Kalau ada masalah

Mulai dari Pengaturan, bagian **Kesehatan**. Kalau jendelanya tidak terbuka, jalankan `scripts\diagnose.ps1`.

| Gejala | Penyebab dan cara mengatasi |
|---|---|
| "Otakku belum nyala" | Ollama belum berjalan. Buka Ollama dari Start Menu, lalu coba lagi |
| "Ollama di laptop ini tidak lengkap" | Ollama memperbarui dirinya sendiri dan pembaruannya terputus di tengah jalan. Pasang ulang dari [ollama.com/download](https://ollama.com/download). Model yang sudah diunduh tetap ada |
| "Model otakku belum terpasang" | Buka Pengaturan, bagian Otak, lalu pilih model di menunya. VIRA mengunduhnya sendiri |
| Unduhan model berhenti | Pilih lagi model yang sama, unduhannya dilanjutkan dari yang sudah ada. Model lama tetap dipakai sampai yang baru siap |
| Model menjawab dengan huruf acak | Berkasnya rusak saat diunduh, misalnya karena laptop mati mendadak. Pilih lagi model itu di Pengaturan, bagian Otak. VIRA memeriksa berkasnya, membuang bagian yang rusak, lalu mengunduhnya ulang sendiri |
| Model baru terasa lambat atau sering salah paham | Pilih yang bertanda **paling cocok**. Model kecil memang lebih sederhana, dan model besar lambat kalau VRAM-nya tidak cukup |
| Suara dari rekaman kurang mirip | Pakai rekaman satu orang tanpa musik dan gema, 10 detik sampai 1 menit. Coba juga **Ambil dari bagian lain** |
| Suara dari rekaman terlambat terdengar | Wajar 1 sampai 3 detik. Tutup program berat, atau pakai suara bawaan |
| Karakter `.vrm` ditolak | Alasannya tertulis di jendelanya. Ekspor ulang dari VRoid Studio sebagai VRM 0.x atau 1.0 |
| Jawaban pertama lama | Otak dimuat ke VRAM saat VIRA baru dibuka atau lama tidak dipakai. Berikutnya cepat |
| Semua jawaban lambat | VRAM hampir penuh, biasanya karena game, emulator, atau render video. VIRA pindah sendiri ke pengaturan yang lebih hemat, sekitar 10 detik. Kalau masih lambat, tutup programnya atau pakai model yang lebih kecil |
| Ucapan lama dikenali | Pendengaran memakai CPU karena VRAM kosong kurang dari 1,1 GB. Tutup program berat, lalu buka ulang VIRA |
| VIRA tidak mendengar | Buka Pengaturan, bagian Suara, lalu **Coba mikrofon**. VIRA melewati mikrofon virtual dan yang hening sendiri, tapi kamu juga bisa memilihnya di sana. Kalau semuanya hening, periksa izin mikrofon di pengaturan privasi Windows |
| VIRA menyahut suaranya sendiri | Pakai headset, atau matikan **Boleh disela** di Pengaturan, bagian Suara |
| Pintasan tidak jalan | Dipakai program lain. Ganti di Pengaturan, bagian Umum |
| VIRA tidak terlihat | Klik ikon VIRA di pojok kanan bawah layar, atau pilih **Kembalikan posisi** |
| Klik tidak tembus ke jendela di belakang | Klik hanya ditangkap di badan karakter dan tombolnya. Kalau tersangkut, tekan `Ctrl + Alt + H` dua kali |
| Membuat gambar gagal karena memori | Tutup game atau program berat, lalu ulangi. VIRA melepas otaknya dari VRAM selama membuat gambar, jadi ia diam sebentar |
| Pemasangan berhenti dengan tulisan "Access is denied", "EPERM", atau "No such file or directory" pada `d3dcompiler_47.dll` | Program keamanan kadang menahan berkas resmi milik Electron itu saat ditulis lewat skrip. Ini terjadi di laptop yang memakai 360 Total Security dan McAfee. Jalankan pemasangnya sekali lagi. Kalau tetap berhenti di berkas yang sama, buka riwayat program keamanannya, izinkan kalau kamu setuju, lalu pasang lagi |
| VIRA tidak bisa mengetik atau mengaktifkan jendela lain | Ada pertanyaan keamanan Windows yang sedang terbuka. Jawab dulu pertanyaan itu, VIRA memang tidak boleh menyentuhnya |
| Gambar pertama lama | GPU menyiapkan programnya sekali di awal, bisa sampai 2 menit. Berikutnya sekitar 25 detik |
| VIRA tidak menyapa duluan | Ia diam saat mode fokus, mode tenang, layar penuh, atau aplikasi pilihanmu terbuka |

Catatan program ada di `data\vira.log`.
