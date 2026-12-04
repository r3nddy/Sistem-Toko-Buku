# Rencana Belajar Backend Readr

Panduan urutan membaca kode `backend/` supaya tidak tenggelam di 160+ file.
Tujuannya: setelah rencana ini selesai, kamu bisa membuka **fitur mana pun** di
repo ini dan tahu di mana harus mulai.

- [Cara pakai dokumen ini](#cara-pakai-dokumen-ini)
- [Aturan besi (baca dulu)](#aturan-besi-baca-dulu)
- [Peta: 3 sumbu, bukan 14 topik](#peta-3-sumbu-bukan-14-topik)
- [Hari 1 — Fondasi + alur referensi](#hari-1--fondasi--alur-referensi)
- [Hari 2 — Pola kedua: PostgREST murni](#hari-2--pola-kedua-postgrest-murni)
- [Hari 3 — Latihan mandiri](#hari-3--latihan-mandiri)
- [Setelah 3 hari: menuju fitur kompleks](#setelah-3-hari-menuju-fitur-kompleks)
- [Checklist tiga pertanyaan](#checklist-tiga-pertanyaan)
- [Progress tracker](#progress-tracker)

---

## Cara pakai dokumen ini

1. Kerjakan **satu sesi = satu blok**. Jangan lompat.
2. Setiap file yang dibaca, tutup lalu tulis 2–3 kalimat: *"file ini
   bertanggung jawab atas apa, dan siapa yang memanggilnya?"*
3. Jangan membaca file yang ditandai **SKIP dulu** — itu hanya akan memboroskan
   waktu sebelum polanya tertanam.
4. Kalau bingung, kembali ke [Aturan besi](#aturan-besi-baca-dulu) sebelum
   membuka file baru.

---

## Aturan besi (baca dulu)

Empat aturan ini berlaku untuk **seluruh** kode di `backend/app/`:

| Aturan | Artinya |
| :--- | :--- |
| **Router tidak query DB** | `app/api/v1/*.py` hanya menerima request, mengecek akses, memanggil service, dan menerjemahkan error domain → HTTP. |
| **Service tidak kenal FastAPI** | `app/services/*.py` tidak mengimpor `fastapi` dan tidak melempar `HTTPException`. Kegagalan dilempar sebagai error domain (`BookNotFound`, `ServiceError`, dst). |
| **Schema = pagar di depan** | Validasi bentuk data terjadi di `app/schemas/` sebelum business logic jalan. Input salah → 422 otomatis. |
| **Ada dua jalur data** | ORM (SQLAlchemy, butuh transaksi) atau PostgREST (`supabase_admin`, data `dict`, bypass RLS → otorisasi wajib di backend). |

---

## Peta: 3 sumbu, bukan 14 topik

Seluruh isi `app/` bisa dipahami lewat tiga sumbu. Pelajari satu per satu.

### Sumbu 1 — Layer

```
app/api/v1/        "resepsionis"  HTTP: request, auth, 404/409/403
app/api/deps.py    "staf gudang"  siapkan service lewat Depends, terjemahkan error
app/services/      "dapur"        aturan bisnis; TIDAK kenal FastAPI
app/schemas/       "formulir"     validasi input & bentuk output (Pydantic)
app/models/        "peta tabel"   SQLAlchemy; HANYA sebagian tabel punya model
app/core/          "fondasi"      config, security, supabase client, ongkir
app/db/            "sambungan DB" engine, session (get_db), base class
```

### Sumbu 2 — Cara akses data

| Jalur | Klien | Tabel contoh | Bentuk data | Model? |
| :--- | :--- | :--- | :--- | :--- |
| **SQLAlchemy ORM** | `AsyncSession` dari `get_db` | `books`, `profiles`, `community`, `reviews`, `marketplace`, `rewards` | objek ORM | ya (`app/models/`) |
| **PostgREST** | `supabase_admin` / `supabase_anon` | `categories`, `promos`, `cart`, `orders`, `inventory`, `payments`, `dashboard`, `auth` | `dict` | **tidak** |

Pertanyaan pertama saat membuka service apa pun: **"ini jalur ORM atau
PostgREST?"** Jawabannya langsung menentukan bentuk kodenya.

### Sumbu 3 — Domain bisnis

| Domain | Router | Service | Kompleksitas |
| :--- | :--- | :--- | :--- |
| Akun | `auth` | `auth_service` | **mudah** |
| Katalog + harga marketplace | `books`, `marketplaces` | `book_service`, `marketplace/` | sedang |
| Belanja | `cart`, `orders`, `payments` | `cart_service`, `order_service`, `payment_service` | sedang |
| Admin toko | `dashboard`, `inventory`, `promos`, `categories`, `uploads` | CRUD tipis | **mudah** |
| Ulasan | `reviews` | `review_service` | sedang |
| Komunitas | `community` | `community/` | sulit |
| Poin + AI review | `rewards`, `ai`, `admin_rewards` | `rewards/`, `ai_review_service` | **paling sulit** |
| AI Book Advisor | `book_advisor` | `advisor/` | **paling sulit** |

Sub-folder di `services/` (`rewards/`, `advisor/`, `community/`,
`marketplace/`) dibangun dari **layer yang sama**, hanya dipecah jadi beberapa
class agar satu class = satu tanggung jawab. Mereka **ditunda** sampai pola dasar
tertanam.

---

## Hari 1 — Fondasi + alur referensi

**Target:** paham alur lengkap `GET /api/v1/books/{id}` dan `POST /api/v1/books`,
dari URL sampai JSON.

### 1.1 Jalankan dulu (15 menit)

```powershell
cd backend
uv sync
Copy-Item .env.example .env      # isi kredensial Supabase milikmu
uv run main.py
```

Lalu buka `http://localhost:8000/docs` dan coba:

- `GET /api/v1/books` → lihat `BookPage`
- `GET /api/v1/books/{book_id}` → pakai UUID asli dari hasil di atas
- `POST /api/v1/books` tanpa token → lihat status yang keluar

Catat: endpoint mana yang **publik** dan mana yang **butuh admin**.

### 1.2 Entry point (30 menit)

| File | Baca untuk tahu |
| :--- | :--- |
| `backend/main.py` | cara server dinyalakan (Uvicorn + `HOST`/`PORT`) |
| `app/main.py` | objek `app`, CORS, `lifespan`, `include_router` semua fitur, `/health` |
| `app/core/config.py` | `Settings` = satu-satunya pembaca `.env` |
| `app/db/session.py` | `get_db` = satu sesi database per request |

### 1.3 Fondasi (30 menit)

| File | Baca untuk tahu |
| :--- | :--- |
| `app/core/supabase.py` | dua klien: `supabase_admin` (bypass RLS) vs `supabase_anon` |
| `app/core/security.py` | verifikasi token (JWKS / HS256), `resolve_user_role`, `require_admin`, `require_user` |
| `app/core/service_error.py` | `ServiceError(status_code, message)` = kontrak error domain |
| `app/api/deps.py` | pola provider + alias `XxxSvc` + `service_http` |

### 1.4 Alur referensi: books (1 jam)

Ikuti urutan request:

```
GET /api/v1/books/{id}
  → app/api/v1/books.py        read_book()          :133
  → load_book_for_read()                            :88
  → app/services/book_service.py BookReadService.get() :281
      ORM dulu → gagal koneksi? → PostgREST
  → app/models/book.py         Book (tabel)
  → app/schemas/book.py        BookRead (respons)

POST /api/v1/books
  → app/api/v1/books.py        create_book()        :142
  → Depends(require_admin)     otorisasi            app/core/security.py
  → BookCreate                 validasi input       app/schemas/book.py:23
  → BookWriteService.create()  commit + seed        app/services/book_service.py
  → BookIsbnConflict → 409
```

File wajib dibaca:

- `app/api/v1/books.py` (penuh, 264 baris)
- `app/services/book_service.py` (fokus: `OrmBookRepository`,
  `RestBookRepository`, `BookReadService`, `BookWriteService`, `DB_UNREACHABLE`)
- `app/schemas/book.py`
- `app/models/book.py`
- `app/services/base.py` — hanya `BookRepository._search_term` dan docstring
  kontrak baca

> **Catatan:** docstring di `book_service.py:20–22` menyebut kontrak baca
> ditegakkan lewat `BookRepository(ABC)`. Di kode aktual, `BookRepository`
> (`base.py:214`) **bukan** ABC — ia hanya rumah `_search_term`. Kontrak
> substitusi yang sebenarnya ada di `BookReader` / `BookFallbackReader` di file
> yang sama.

### 1.5 Baca tes sebagai dokumentasi (30 menit)

`tests/test_books.py` — perhatikan tiga tes paling instruktif:

- `test_books_list_is_public`
- `test_list_books_falls_back_to_postgrest_when_host_cannot_be_resolved`
- `test_list_books_does_not_swallow_programming_errors`

**Selesai Hari 1 kalau:** kamu bisa menulis sendiri diagram alur
`POST /api/v1/books` tanpa membuka file.

---

## Hari 2 — Pola kedua: PostgREST murni

**Target:** paham cara kerja fitur yang **tidak** memakai model ORM.

### 2.1 Cart (1 jam)

| File | Baca untuk tahu |
| :--- | :--- |
| `app/api/v1/cart.py` | router memakai `CartSvc` dari `deps.py` |
| `app/services/cart_service.py` | `self._client.table("carts")...` → data `dict` |
| `app/schemas/cart.py` | bentuk request/response keranjang |

Bandingkan dengan `books`:

- Apakah ada `commit()`? Kenapa tidak?
- Bagaimana service tahu siapa pemilik keranjang? (cek: siapa yang divalidasi
  di router, dan apakah `user_id` dari token dipakai)
- Bentuk data yang keluar dari service: objek atau `dict`?

### 2.2 Kerangka CRUD bersama (30 menit)

| File | Baca untuk tahu |
| :--- | :--- |
| `app/services/base.py` — `SupabaseTableService` | kerangka `get_all`/`create`/`update`/`delete` |
| `app/services/category_service.py` | contoh subclass yang hanya mengisi method abstract |
| `app/services/kontrak_tabel.py` + `repositori_tabel.py` | kontrak + implementasi PostgREST generik |

Pertanyaan yang harus bisa kamu jawab: *"method mana yang ditulis sekali di
induk, dan mana yang wajib diisi setiap subclass?"*

**Selesai Hari 2 kalau:** kamu bisa menyebutkan tiga perbedaan utama antara
service `books` dan service `cart` tanpa membuka file.

---

## Hari 3 — Latihan mandiri

**Target:** membuktikan bahwa polanya sudah tertanam.

Pilih **satu** fitur, lalu baca **hanya** router + service-nya:

- `promos` — paling mudah (jalur PostgREST + kerangka CRUD)
- `reviews` — sedang (jalur ORM, ada status moderasi)

Sebelum membuka file, tulis tebakan di kertas:

1. Jalur data apa? ORM atau PostgREST?
2. Error domain apa yang mungkin dilempar?
3. Siapa yang menyuntik dependensi, dan bagaimana?
4. Schema apa yang dipakai untuk input dan output?

Lalu buka dan periksa tebakanmu. Selisih tebakan vs kenyataan = materi belajar
yang paling efektif.

**Selesai Hari 3 kalau:** tebakanmu benar untuk minimal 3 dari 4 pertanyaan.

---

## Setelah 3 hari: menuju fitur kompleks

Kerjakan **hanya saat** kamu benar-benar perlu menyentuh fitur tersebut.

| Urutan | Fitur | File kunci | Catatan |
| :--- | :--- | :--- | :--- |
| 1 | Ulasan | `reviews.py`, `review_service.py` | ORM + status moderasi |
| 2 | Pesanan | `orders.py`, `order_service.py`, `order_views.py` | orkestrasi lintas tabel |
| 3 | Pembayaran | `payments.py`, `payment_service.py` | manual proof + signed URL |
| 4 | Marketplace | `marketplaces.py`, `services/marketplace/` | registry, decision engine, adapter |
| 5 | Komunitas | `community.py`, `services/community/` | permissions, rate limit, repository |
| 6 | Poin + AI review | `rewards.py`, `ai.py`, `services/rewards/` | billing, ledger, generation |
| 7 | AI Book Advisor | `book_advisor.py`, `services/advisor/` | chat flow, ranking, gemini |

**SKIP sampai dibutuhkan:** `migrations/`, `supabase/`, `scripts/`, dan teori
`docs/solid/`. Bukan bagian alur runtime.

---

## Checklist tiga pertanyaan

Saat membuka file service baru, jawab ini:

- [ ] **Jalur data?** ORM (`self._db`, `commit()`) atau PostgREST
      (`self._client.table(...)`)
- [ ] **Error domain apa?** cari `class XxxError` / `raise` di file itu;
      router untuk resource yang sama harus menerjemahkan persis error tersebut
- [ ] **Siapa yang menyuntik dependensi?** lewat `__init__(client=None, ...)`
      (mudah dites) atau singleton modul (lebih sulit diganti)

---

## Progress tracker

Centang saat selesai.

### Hari 1
- [ ] 1.1 Server jalan, `/docs` terbuka, tiga endpoint dicoba
- [ ] 1.2 `main.py`, `app/main.py`, `config.py`, `session.py` dibaca
- [ ] 1.3 `supabase.py`, `security.py`, `service_error.py`, `deps.py` dibaca
- [ ] 1.4 Alur `books` (baca + tulis) dipahami
- [ ] 1.5 `tests/test_books.py` dibaca
- [ ] Ujian: bisa menggambar alur `POST /books` dari memori

### Hari 2
- [ ] 2.1 `cart.py` + `cart_service.py` dibaca
- [ ] 2.2 `SupabaseTableService` + `category_service.py` dibaca
- [ ] Ujian: tiga perbedaan `books` vs `cart` dari memori

### Hari 3
- [ ] Satu fitur dipilih dan ditebak sebelum dibaca
- [ ] Ujian: 3 dari 4 tebakan benar

---

## Referensi lain di repo

- `docs/DOKUMENTASI_BACKEND_SOLID.md` (root repo) — gambaran arsitektur,
  OOP, SOLID, DI, peta file
- `backend/docs/workflow/01…08` — alur bisnis per fitur
- `backend/docs/solid/01…05` — teori SOLID per prinsip (baca belakangan)
- `backend/README.md` — cara menjalankan, endpoint, dua jalur akses data
