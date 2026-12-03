# Mulai menjelaskan backend Readr

**Mulai dari satu pertanyaan:** “Saat pembaca membuka daftar kategori, fungsi mana yang menerima permintaan, dan dari mana datanya berasal?” Jangan mulai dari semua class atau tabel sekaligus.

## Jalur baca lima menit

1. Buka [app/main.py](../../app/main.py), cari `health_check`. Ini contoh request paling pendek: handler langsung menjawab tanpa database.
2. Masih di file itu, cari `include_router(categories.router`. Baris itu mendaftarkan alamat, **bukan** mengambil kategori. Buka [list_categories](../../app/api/v1/categories.py) untuk melihat apa yang terjadi saat alamat dipanggil.
3. Ikuti `get_all()` ke [service](../../app/services/base.py), lalu `daftar` ke [repository](../../app/services/repositori_tabel.py). Kembali ke router dan tunjukkan bagaimana daftar dibungkus menjadi respons. Sekarang kamu sudah bisa menjelaskan satu alur utuh.

## Naskah presentasi sepuluh menit

| Menit | Buka | Yang bisa kamu katakan |
|---|---|---|
| 0–2 | [01 · Aplikasi mulai](01-aplikasi-mulai.md) | “Server memasang alamat saat aplikasi dimuat. Handler baru berjalan ketika ada request.” |
| 2–5 | [02 · Katalog](02-katalog-pertama.md) | “Router meminta daftar. Service memilih urutan. Repository menjalankan query. Mari ikuti hasilnya kembali sampai JSON.” |
| 5–7 | [03 · Akun dan akses](03-akun-dan-akses.md) | “Daftar kategori terbuka. Keranjang berbeda: backend harus mengenali pemiliknya.” |
| 7–9 | [04 · Keranjang hingga pembayaran](04-keranjang-hingga-pembayaran.md) | “Mengunggah bukti dan menyetujui pembayaran bukan satu tindakan. Pelaku dan request berbeda.” |
| 9–10 | [08 · Peta kode dan test](08-peta-kode-dan-pengujian.md) | “Test menunjukkan perilaku pada kondisi tertentu. Mock yang lulus tidak membuktikan koneksi produksi.” |

Untuk sesi berikutnya pilih [05 · Operasional toko](05-operasional-toko.md), [06 · Komunitas, ulasan, dan rewards](06-komunitas-ulasan-rewards.md), atau [07 · Marketplace dan AI](07-marketplace-ai-advisor.md). Untuk alasan desain class, lihat [panduan OOP](../OOP_SOLID_FASTAPI.md) dan [seri SOLID](../solid/01-single-responsibility.md).
