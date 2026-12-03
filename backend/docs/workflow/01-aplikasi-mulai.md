# 01 · Saat aplikasi mulai

**File pertama:** [app/main.py](../../app/main.py). Cari `health_check`, bukan daftar import. Fungsi ini menunjukkan bentuk backend paling kecil: satu alamat, satu fungsi, satu respons.

| Kapan? | Apa yang terjadi? |
|---|---|
| Meluncurkan server development | [main.py](../../main.py) menjalankan `uvicorn.run("app.main:app", ...)` dengan host/port dari settings. `app.main` adalah modul; `app` adalah objek FastAPI di dalamnya. |
| Modul aplikasi dimuat | `FastAPI(...)` menerima konfigurasi; `add_middleware` memasang CORS; `include_router` mendaftarkan handler dengan prefix API. Belum ada query kategori. CORS mengatur akses lintas origin dari browser, bukan izin admin. |
| `GET /health` datang | FastAPI memilih `health_check`. Handler mengembalikan status `online`, pesan, dan environment. Tidak ada repository atau session DB. |
| Operasi katalog gagal | Handler `tangani_kesalahan_katalog` menerjemahkan `KesalahanKatalog` menjadi status dan JSON `detail`. Ini bukan handler untuk semua exception. |
| Server berhenti | Bagian setelah `yield` pada `lifespan` menutup klien Gemini bersama, bukan setiap kali request selesai. |

**Untuk demo:** buka `/docs` pada server lokal, jalankan `GET /health`, lalu bandingkan dengan [test health](../../tests/test_health.py).

**Ringkasan lisan:** “Aplikasi memasang alamat sekali. Saat dipanggil, handler health langsung menjawab. Endpoint berikutnya berbeda karena memerlukan data.”

**Uji:** apakah `online` membuktikan database dapat diakses? Tidak: handler ini tidak menjalankan query.

[Mulai](README.md) · [Lanjut: katalog](02-katalog-pertama.md)

## Referensi endpoint

| Method dan path | Handler |
|---|---|
| `GET /health` | [`health_check`](../../app/main.py) |
