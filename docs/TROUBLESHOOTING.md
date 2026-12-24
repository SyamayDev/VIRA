# Kalau ada masalah

Mulai dari Pengaturan, bagian **Kesehatan**. Kalau jendelanya tidak terbuka, jalankan `scripts\diagnose.ps1`.

| Gejala | Penyebab dan cara mengatasi |
|---|---|
| "Otakku belum nyala" | Ollama belum berjalan. Buka Ollama dari Start Menu, lalu coba lagi |
| "Model otakku belum terpasang" | Jalankan `ollama pull` dengan nama model yang tertulis di Pengaturan, bagian Otak |
| Jawaban pertama lama | Otak dimuat ke VRAM saat VIRA baru dibuka atau lama tidak dipakai. Berikutnya cepat |
| Semua jawaban lambat | VRAM penuh, biasanya karena game atau render video. Tutup dulu, atau pakai model yang lebih kecil |
| Ucapan lama dikenali | Pendengaran memakai CPU karena VRAM kosong kurang dari 1,5 GB. Tutup program berat, lalu buka ulang VIRA |
| VIRA tidak mendengar | Buka Pengaturan, bagian Suara, lalu **Coba mikrofon**. VIRA melewati mikrofon virtual dan yang hening sendiri, tapi kamu juga bisa memilihnya di sana. Kalau semuanya hening, periksa izin mikrofon di pengaturan privasi Windows |
| VIRA menyahut suaranya sendiri | Pakai headset, atau matikan **Boleh disela** di Pengaturan, bagian Suara |
| Pintasan tidak jalan | Dipakai program lain. Ganti di Pengaturan, bagian Umum |
| VIRA tidak terlihat | Klik ikon VIRA di pojok kanan bawah layar, atau pilih **Kembalikan posisi** |
| Klik tidak tembus ke jendela di belakang | Klik hanya ditangkap di badan karakter dan tombolnya. Kalau tersangkut, tekan `Ctrl + Alt + H` dua kali |
| Membuat gambar gagal karena memori | Tutup game atau program berat, lalu ulangi. VIRA melepas otaknya dari VRAM selama membuat gambar, jadi ia diam sebentar |
| Pemasangan berhenti dengan tulisan "Access is denied" atau "EPERM" pada `d3dcompiler_47.dll` | Program keamanan menolak berkas resmi milik Electron itu saat ditulis lewat skrip. Ini terjadi di laptop yang memakai 360 Total Security dan McAfee. Buka riwayat program keamanannya, izinkan kalau kamu setuju, lalu jalankan `setup.ps1` lagi |
| VIRA tidak bisa mengetik atau mengaktifkan jendela lain | Ada pertanyaan keamanan Windows yang sedang terbuka. Jawab dulu pertanyaan itu, VIRA memang tidak boleh menyentuhnya |
| Gambar pertama lama | GPU menyiapkan programnya sekali di awal, bisa sampai 2 menit. Berikutnya sekitar 25 detik |
| VIRA tidak menyapa duluan | Ia diam saat mode fokus, mode tenang, layar penuh, atau aplikasi pilihanmu terbuka |

Catatan program ada di `data\vira.log`.
