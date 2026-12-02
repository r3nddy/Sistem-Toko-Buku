# 00 — Akar `backend/` dan Konfigurasi Proyek

Dokumen ini membahas berkas yang **berada langsung di `backend/`** (bukan di
dalam paket `app/`): titik masuk aplikasi, konfigurasi build/deploy, dan
dokumen proyek.

---

## 1. Posisi di arsitektur

`backend/` adalah **root proyek Python** sekaligus direktori kerja proses
`uvicorn`. Isinya dua kelompok:

1. **Kode titik masuk** — `main.py` (runner lokal `uvicorn`).
2. **Konfigurasi & dokumentasi** — `alembic.ini`, `pyproject.toml`,
   `uv.lock`, `.gitignore`, `.python-version`, `.env` / `.env.example`, dan
   berkas `*.md`.

**[Fakta]** Titik masuk aplikasi adalah `app.main:app`; tidak ada logika
aplikasi yang tinggal di akar backend. Entrypoint serverless (`api/index.py`,
`vercel.json`) dan `requirements.txt` sudah dihapus — proyek tidak lagi
mendeploy ke Vercel.

---

## 2. Tabel berkas

| Berkas | Tujuan | Isi utama |
|--------|--------|-----------|
| `main.py` | Runner lokal | `run()` memanggil `uvicorn.run("app.main:app", host=settings.HOST, port=settings.PORT, reload=True)`; dijalankan lewat blok `if __name__ == "__main__":`. |
| `alembic.ini` | Konfigurasi Alembic | Menunjuk `migrations/env.py` sebagai skrip migrasi; URL DB diambil dari kode (`settings.database_url`), bukan dari `alembic.ini`. |
| `pyproject.toml` | Metadata & alat | Dependensi runtime, konfigurasi `ruff`, `pytest` (lihat doc 12). |
| `uv.lock` | Lockfile | Hasil `uv`; sumber tunggal versi dependensi. |
| `.gitignore` | Git | Menyembunyikan `.env`, cache, `.venv`, dan folder `docs` (lihat catatan di §4). |
| `.python-version` | Versi Python | Dipakai `uv`/tooling. |
| `.env`, `.env.example` | Konfigurasi runtime | Dibaca `Settings` di `app/core/config.py`. `.env.example` mendokumentasikan **nama** variabel (mis. `SUPABASE_URL`, `DATABASE_URL`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY`, `SCRAPER_SERVICE_URL`). **Nilai aslinya tidak ditampilkan di dokumen ini.** |
| `README.md` | Ringkasan proyek | Cara menjalankan, daftar fitur. |
| `BOOK-ADVISOR.md`, `COMMUNITY.md` | Desain fitur | Latar belakang + aturan fitur Book Advisor dan Book Community. |
| `IMPLEMENTASI-4-PILAR-OOP.md` | Materi OOP | Uraian empat pilar OOP dengan contoh dari proyek ini. Melengkapi `docs/OOP_IMPLEMENTATION.md`. |
| `docs/` | Dokumentasi | `OOP_IMPLEMENTATION.md` + folder `packages/` (dokumen per paket ini). |

---

## 3. Alur startup (fakta)

```mermaid
sequenceDiagram
    participant U as "uvicorn / Vercel"
    participant M as "app.main"
    participant C as "app.core.config"
    participant S as "app.core.supabase"
    participant R as "app.api.v1.*"

    U->>M: import app.main:app
    M->>C: from app.core.config import settings
    M->>R: import semua router /api/v1
    R->>S: create_client (dieksekusi saat impor)
    M->>M: FastAPI(...) + CORSMiddleware + include_router
    U->>M: request masuk
    M-->>U: handler router memproses
    U->>M: shutdown
    M->>M: lifespan: await close_gemini_client()
```

**[Fakta]** `supabase_admin` dan `supabase_anon` dibuat **saat modul diimpor**
(`app/core/supabase.py`, baris `create_client(...)` di level modul), bukan saat
request pertama. Konsekuensinya, nilai `SUPABASE_URL` dan key-nya harus valid
saat proses start, dan pengujian mengganti objek ini lewat monkeypatch.

**[Evaluasi]** Ini pola *module singleton* yang sederhana dan cepat, tetapi
membuat inisialisasi klien sulit dikontrol per-request. Untuk tes, semua jalur
harus me-monkeypatch `supabase_admin` — hal ini memang dilakukan di `tests/`.

---

## 4. Catatan git (fakta)

**[Fakta]** `.gitignore` di root **repo** (bukan `backend/`) memuat baris `docs`,
sehingga folder `backend/docs/` — termasuk dokumen ini — **tidak dilacak git**.
Untuk memasukkannya ke commit diperlukan `git add -f backend/docs`.

---

## 5. Evaluasi & rekomendasi

**[Evaluasi]** Titik masuk tunggal `main.py` menjaga satu jalur startup — tidak
ada entrypoint serverless yang perlu dijaga paralel.

**[Rekomendasi]** Bila suatu saat deploy serverless dipakai lagi, buat
entrypoint-nya di `api/index.py` yang hanya mengekspor `app.main:app`.
