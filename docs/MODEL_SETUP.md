# Model yang dipakai VIRA

Semua model berjalan di laptop. Angka di halaman ini diukur pada 23 Desember 2026 di laptop dengan RTX 5070 Ti Laptop 12 GB, Ryzen 9 8940HX, dan RAM 32 GB.

| Bagian | Model | Ukuran | Berjalan di | Lisensi |
|---|---|---|---|---|
| Otak dan pemahaman layar | `gemma4:12b` lewat Ollama | 8,0 GB | GPU | Apache-2.0 |
| Otak cadangan | `qwen3.5:9b` lewat Ollama | 6,6 GB | GPU | Apache-2.0 |
| Pendengaran | Whisper large-v3-turbo (faster-whisper) | 1,6 GB | GPU, pindah ke CPU kalau VRAM sempit | MIT |
| Suara | Libra-TTS, suara bawaan Mayla | 0,9 GB (unduhannya 1,8 GB) | CPU | Apache-2.0 |
| Suara cadangan | Supertonic 3, suara F2 | 0,4 GB | CPU | OpenRAIL-M |
| Suara dari rekaman (diunduh hanya kalau dipakai) | Chatterbox Turbo dan HT-Demucs | 1,5 GB (unduhannya 0,85 GB) | CPU | MIT |
| Pembuat gambar | FLUX.2 klein 4B lewat stable-diffusion.cpp | 5,1 GB | GPU | Apache-2.0 |
| Karakter | 23 model VRM | 345 MB | GPU | per model, lihat [daftar lisensi](../assets/licenses/README.md) |

`scripts\setup.ps1` mengunduh semuanya, kecuali otak dan suara dari rekaman yang diunduh dari dalam VIRA saat dipilih. Daftar alamat dan checksum ada di [assets/models.json](../assets/models.json). Unduhan yang terputus dilanjutkan dengan menjalankan skrip itu lagi, atau hanya sebagian:

```powershell
.venv\Scripts\python.exe scripts\download_models.py karakter suara tts stt gambar
```

## Pembagian VRAM

| Keadaan | VRAM terpakai |
|---|---|
| Windows dan aplikasi lain | sekitar 0,7 GB |
| Ditambah pendengaran | 1,7 GB |
| Ditambah otak | 10,7 GB |
| Saat melihat layar | 10,8 GB |
| Saat membuat gambar | 4,3 GB, karena otak dan pendengaran dilepas dulu |

Setelah gambar selesai, otak dan pendengaran dimuat lagi secara otomatis. Percakapan pertama sesudahnya butuh sekitar 10 detik lebih lama.

### Saat kartu grafisnya dipakai program lain

Kalau sisa VRAM kurang dari sekitar 0,6 GB, Windows memindahkan isi kartu grafis bolak-balik ke RAM. Dengan emulator Android terbuka (diukur 25 Desember 2026), `gemma4:12b` hanya membaca 105 token per detik, padahal biasanya 1.700. Karena itu VIRA melihat sisa VRAM sebelum memuat model, lalu memilih pengaturan yang muat:

| Sisa VRAM untuk `gemma4:12b` | Yang dilakukan VIRA | Membaca | Menulis |
|---|---|---|---|
| 10 GB ke atas | pengaturan biasa | 1.670 token per detik | 69 token per detik |
| 9,4 sampai 10 GB | tanpa model penebak kata, hemat 0,6 GB | 1.720 | 49 |
| di bawah itu | beberapa lapisan dihitung prosesor, dengan inti yang dibatasi supaya suara VIRA tidak terputus | 1.410 | 17 sampai 33 |

Kalau program lain baru dibuka belakangan, VIRA memeriksanya lagi sebelum menjawab dan memuat ulang modelnya kalau perlu, sekitar 10 detik. Kebutuhan tiap model tercatat di `services/core/vira_core/vram.py`.

Saat VIRA hanya berdiri di layar, prosesor terpakai sekitar 1%, GPU sekitar 5%, dan RAM sekitar 3,5 GB di luar Ollama. Dari dibuka sampai siap butuh sekitar 16 detik kalau otaknya sudah dimuat, dan lebih lama kalau belum.

## Otak

Dua model dibandingkan dengan percakapan dan permintaan yang sama (`tests/live/compare_brains.py` dan `tests/live/choose_tools.py`):

| | gemma4:12b | qwen3.5:9b |
|---|---|---|
| Memilih alat yang benar | 17 dari 17 | 17 dari 17 |
| Bahasa Indonesia santai | wajar | sering kaku, kadang memakai kata yang tidak ada |
| Teks pertama muncul | 0,7 detik | 0,6 detik |
| VRAM | sekitar 9 GB | sekitar 7 GB |

Gemma 4 dipilih karena bahasanya. Kekurangannya: Gemma kadang mengulang blok pikiran kosong tanpa henti sehingga jawabannya tidak keluar. VIRA mengenali putaran itu lalu mengulang dengan jawaban yang sudah dibuka, biasanya hanya menambah sekitar setengah detik (`services/core/vira_core/llm.py`).

### Memilih model AI

Di panduan awal dan di Pengaturan, bagian Otak, ada menu pilihan model. VIRA membaca VRAM, RAM, dan ruang kosong, lalu menandai satu yang paling cocok:

| Model | Unduhan | Untuk laptop | Hasil uji |
|---|---|---|---|
| `gemma4:12b` | 7,7 GB | VRAM 10 GB ke atas | paling luwes dan paling bisa diandalkan |
| `qwen3.5:9b` | 6,6 GB | VRAM 8 GB | pintar, bahasanya lebih kaku |
| `gemma4:e4b` | 6,6 GB | VRAM 8 GB. Yang masuk kartu grafis hanya sekitar 5 GB, jadi lebih lega kalau sambil main game | ramah, memakai alat, dan membaca gambar |
| `qwen3.5:4b` | 3,3 GB | VRAM 4 sampai 6 GB, atau RAM 16 GB | menjawab, memakai alat, dan membaca gambar. Kadang salah fokus |
| `qwen3.5:2b` | 2,7 GB | tanpa kartu grafis | menjawab, memakai alat, dan membaca gambar. Jawabannya sederhana dan kadang berulang |

Model lain yang sudah ada di Ollama ikut muncul di menu, dan **Model lain dari Ollama** menerima nama apa saja dari [ollama.com/library](https://ollama.com/library). Setiap kali diganti, VIRA mencoba model itu sungguhan dan menampilkan hasilnya: kecepatannya, bisa tidaknya memakai alat, dan bisa tidaknya melihat gambar. Yang juga ditangani:

- Setelah mengunduh, VIRA mencocokkan sidik jari berkasnya. Bagian yang rusak, misalnya karena laptop mati mendadak, dibuang lalu diunduh ulang.
- Model tanpa kemampuan memakai alat tetap bisa mengobrol. VIRA bilang terus terang bahwa ia tidak bisa mengerjakan tugas laptop dengan model itu.
- Model yang menuliskan panggilan alatnya sebagai teks (misalnya `qwen2.5-coder:7b`) tetap dijalankan alatnya.
- Model yang wajib berpikir dulu diberi jatah jawaban lebih panjang.
- Model kecil yang menyalin jawabannya sendiri diminta menjawab ulang sebelum jawabannya terdengar.
- Model yang hanya untuk pencarian teks tidak ditawarkan.

Kecepatan di laptop yang lebih kecil dari laptop uji belum diukur, jadi tanda "lancar" dan "lambat" di menu adalah perkiraan dari ukuran model.

Layanan online yang kompatibel dengan API OpenAI juga bisa dipakai, tapi isi percakapan akan dikirim ke layanan itu. Fitur ini mati secara bawaan.

## Suara

Suara dibandingkan dengan kalimat yang sama lewat `scripts/compare_voices.py`. Kejelasan diukur dengan mencocokkan hasil pengenalan ucapan dengan teks aslinya. "Terdengar" adalah jeda sampai suara pertama keluar.

| Suara | Kejelasan | Variasi nada | Terdengar | Waktu olah per detik suara |
|---|---|---|---|---|
| **Libra Nina** | **0,97** | **4,8** | **0,77 detik** | **0,73 detik** |
| Libra Maya | 0,97 | 4,3 | 0,75 detik | 0,71 detik |
| Libra Aliya | 0,98 | 5,2 | 0,77 detik | 0,71 detik |
| Libra Sofia | 0,98 | 5,8 | 0,76 detik | 0,72 detik |
| Supertonic F1 | 1,00 | 3,1 | 2,50 detik | 0,54 detik |
| Supertonic F2 | 0,95 | 4,1 | 2,61 detik | 0,63 detik |

Libra dipilih karena nadanya lebih hidup, terdengar lebih cepat, mengikuti perasaan di kalimatnya, dan bisa tertawa kecil. Kejelasannya setara dengan suara lama. Angka tidak bisa menilai enak tidaknya sebuah suara, jadi dengarkan dan pilih sendiri di Pengaturan, bagian Suara.

### Kenapa Mayla

Pemilik merasa Maya paling bagus, tetapi masih terkesan AI. Kealamian lalu diukur dengan UTMOS, penilai suara buatan dengan nilai 1 sampai 5, memakai empat kalimat sehari-hari per setelan. Nilainya hanya untuk membandingkan, bukan pengganti telinga.

| Setelan | Nilai |
|---|---|
| Maya, nada asli | 3,6 |
| Maya, nada dinaikkan 1 semiton (setelan pemilik sebelumnya) | 3,4 |
| Maya, nada dinaikkan 2 semiton (bawaan VIRA sebelumnya) | 2,9 |
| **Mayla: 60 persen Maya dan 40 persen Aliya, nada asli** | **3,8** |
| Mayna: 60 persen Maya dan 40 persen Nina | 3,6 |
| Malina: Maya, Aliya, dan Nina | 3,7 |
| ZONOS3-Mini, suara Sakura | 2,9 |

Penyebab utamanya adalah penaik nada, jadi sekarang bawaannya nol. Mayla, Mayna, dan Malina dibuat dari suara bawaan Libra sendiri, bukan tiruan suara orang. ZONOS3-Mini tidak dipakai karena hanya 62 sampai 74 persen kata Indonesianya dikenali, dan di CPU butuh 1,7 detik untuk tiap detik suara.

Berkas asli Libra terlalu lambat di CPU, sekitar 0,4 kali waktu nyata. `vira_core/libra/convert.py` menyusunnya ulang dan meringkas bobotnya menjadi 8 bit, sehingga jalan sekitar 1,3 sampai 1,4 kali waktu nyata. Susunan barunya, sebelum bobotnya diringkas, menghasilkan suara yang sama persis dengan program aslinya pada dua kalimat uji. `download_models.py suara` melakukan ini sendiri lalu membuang berkas aslinya.

Kalau Libra gagal, VIRA pindah ke Supertonic. Suara Edge Gadis mengirim teks yang diucapkan ke Microsoft, jadi hanya dipakai kalau dipilih.

VoxCPM2 juga mendukung bahasa Indonesia, tapi butuh sekitar 8 GB VRAM. Karena tidak muat bersama otak di 12 GB, model itu tidak dipasang dan tidak ikut diuji.

## Suara dari rekaman

VIRA mempelajari suara dari contoh rekaman tanpa melatih model baru, dan semuanya di laptop:

1. HT-Demucs memisahkan suara orang dari musik, kalau ada musiknya.
2. Bagian yang paling jernih dipilih sendiri, sekitar 7 sampai 10 detik. Bagian lain bisa dipilih lewat gelombang suaranya.
3. Saat bicara, Libra mengucapkan kalimatnya dalam bahasa Indonesia, lalu Chatterbox Turbo mengucapkan ulang bunyi yang sama dengan warna suara dari contohnya.

Diukur dengan suara buatan sendiri. Kemiripan dinilai dua penilai suara yang berbeda, dan 1 berarti sama persis:

| Contoh | Kemiripan | Kejelasan |
|---|---|---|
| Sebelum diubah | 0,30 dan 0,16 | 0,95 |
| Rekaman bersih | 0,77 dan 0,64 | 0,94 |
| Bermusik pelan, sesudah dipisahkan | 0,64 dan 0,57 | |
| Bermusik keras, sesudah dipisahkan | 0,63 dan 0,54 | |

Suara pertama terdengar 1 sampai 3 detik lebih lambat daripada suara bawaan. Kalimat berikutnya disiapkan selagi kalimat sebelumnya diucapkan: pada empat kalimat uji, hening antar kalimatnya turun dari sekitar 3 detik menjadi nol. Dengan emulator Android terbuka dan model AI ikut bekerja, suaranya baru mulai sekitar 6 detik setelah kamu bertanya, dan masih ada hening 1 sampai 3 detik di antara beberapa kalimat, tetapi tidak di tengah kalimat. Setiap kali bicara, yang dibaca ulang hanya 3 detik dari contohnya: sepertiga lebih cepat daripada 7 detik, dan kemiripannya hampir sama (0,87 dibanding 0,88 pada empat suara). Logat dan gaya bicara khas dari contohnya tidak ikut ditiru, hanya warna suaranya. Rekaman aslinya tidak disimpan.

## Pendengaran

Whisper di GPU mengenali kalimat pendek dalam 0,2 sampai 0,3 detik. Di CPU sekitar 6,6 detik. VIRA memilih GPU kalau VRAM bebasnya cukup. Pustaka CUDA yang dibutuhkan disalin sekali dari Ollama yang sudah terpasang ke `bin/cuda` (0,8 GB), jadi CUDA Toolkit tidak perlu dipasang. VIRA memakai salinan itu dan tidak pernah memegang berkas milik Ollama, supaya Ollama tetap bisa memperbarui dirinya.

## Pembuat gambar

Gambar 1216 x 832 butuh sekitar 23 detik, atau sekitar 45 detik dihitung dari permintaan sampai VIRA selesai menjawab. Gambar pertama setelah pemasangan atau setelah driver NVIDIA diperbarui bisa memakan 2 menit, karena GPU menyiapkan programnya dulu.

## Karakter

Pilih karakter di Pengaturan, bagian Karakter. Untuk memakai karakter sendiri, klik **Tambah** atau seret berkas `.vrm` ke jendela itu. VIRA memeriksa berkasnya, menampilkan pembuat dan izinnya, lalu memperlihatkan karakternya dulu sebelum disimpan. Berkasnya disalin ke `data\karakter`, dan berkas aslinya tidak disentuh.
