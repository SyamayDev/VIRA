"""Libra-TTS untuk VIRA: suara Indonesia yang bisa hangat, ceria, sedih, dan tertawa kecil. Berjalan di CPU, tanpa internet.

Model dan rancangan aslinya dari https://github.com/ekambrar100/Libra-TTS (Apache-2.0, lihat LICENSE di folder ini).
Perubahan untuk VIRA:
- `convert.py` menyusun ulang bobot asli ke graf ringkas 8-bit, sekitar tiga kali lebih cepat di CPU.
- `runtime.py` menulis ulang bagian yang dibutuhkan (prompt, pengambilan sampel, putaran utama) dan mengeluarkan suara
  sepotong-sepotong. Bagian untuk bahasa selain Indonesia dan Inggris tidak dibawa.
"""
