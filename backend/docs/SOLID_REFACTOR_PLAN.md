# Rencana Perbaikan Prinsip SOLID — Layer Service Backend

Status: **rencana, belum ada kode yang diubah.**
Disusun dari peninjauan statis `app/services/**` dan `app/services/base.py` pada 2026-11-25.

> Konvensi dokumen ini
> - **[Fakta]** — dapat diverifikasi langsung dari kode (path + baris).
> - **[Evaluasi]** — penilaian reviewer.
> - **[Rencana]** — usulan perubahan; butuh persetujuan sebelum dikerjakan.
> - Path file relatif terhadap `backend/`.
> - Tidak ada perubahan pada live DB, `.env`, auth/RLS, atau migrasi dalam
>   rencana ini. Semua item di bawah murni refactor kode Python.

Tujuan: menutup celah SOLID yang paling berdampak sambil menjaga perilaku
publik API dan tes yang sudah ada tetap hijau.

---

## 0. Ringkasan status

| # | Prinsip | Lokasi | Tingkat | Prioritas |
|---|---------|--------|---------|-----------|
| 1 | LSP | `app/services/base.py:170`, `app/services/book_service.py:70` | Tinggi | P0 |
| 2 | DIP | `app/services/marketplace/service.py:106` | Sedang | P1 |
| 3 | DIP / OCP | `app/services/marketplace/ai_price_validator.py:70`, `decision_engine.py:43` | Sedang | P1 |
| 4 | SRP | `app/services/rewards/service.py:99` | Tinggi | P2 |
| 5 | DIP (debatable) | `order_service.py`, `cart_service.py`, `dashboard_service.py`, `inventory_service.py` | Rendah | P3 |
| 6 | ISP (debatable) | `community/message_service.py:113`, `community/member_service.py:62` | Rendah | P3 |
| 7 | Dokumentasi | `marketplace/service.py:101` | — | P0 (cukup dokumentasi) |

**Yang sudah baik dan tidak perlu diubah:** `MarketplaceAdapter`
(template method di `marketplace/base.py:344`), `registry.py`, rangkaian
`Protocol` di `services/advisor/*` (`AdvisorCatalog`, `AdvisorSessionStore`,
`ModelClient`), dan pemisahan `filtering.py`/`decision_engine.py`/
`deterministic_validator.py`. Pola DI di `advisor` adalah **rujukan** untuk
item 2 dan 3.

---

## 1. [P0] LSP — Kontrak `BookRepository` tidak dipatuhi implementasi

### Fakta

- `app/services/base.py:170` — `BookRepository(ABC)` mendokumentasikan
  "bentuk hasilnya (dict) disepakati kedua implementasi".
- `app/services/book_service.py:70` — `OrmBookRepository.list_page`
  mengembalikan **objek ORM**, bukan `dict`.
- `app/services/book_service.py:116` — `RestBookRepository.list_page`
  mengembalikan `list[dict]`.
- `get` di kedua jalur mengembalikan dict. Ketidaksesuaian hanya di
  `list_page` (dan `get` di jalur ORM perlu dicek ulang saat implementasi).

### Evaluasi

Substitusi antar implementasi tidak aman: pemanggil yang memakai kontrak
berbasis dict (`row["title"]`) akan gagal saat jalur ORM dipakai, dan
sebaliknya. Dokumen kelas mengakui perbedaan ini, tetapi kontrak tetap
"berbohong" — itu inti pelanggaran LSP.

### Rencana

1. Tetapkan bentuk netral: **`dict`** (paling murah; `BookRead` sudah
   memakai `from_attributes` dan `RestBookRepository` sudah dict).
2. Tambahkan helper di `BookRepository`, mis. `_row_to_dict(row)`, yang
   memetakan objek ORM ke dict kolom yang sama dengan `_BOOK_COLUMNS`.
3. `OrmBookRepository.get` dan `list_page` memanggil helper tersebut.
4. Perbarui docstring `base.py:170` agar menyebut normalisasi ini.
5. Tes: pastikan penambahan `test` baru yang membandingkan bentuk hasil
   kedua jalur untuk kasus yang sama.

### Risiko

Rendah. Satu-satunya pemanggil jalur ORM adalah layer API; verifikasi mereka
tidak memakai attribute access (`row.title`) sebelum merge.

---

## 2. [P1] DIP — `MarketplaceComparisonService` bergantung pada `Any`

### Fakta

- `app/services/marketplace/service.py:106` —
  `source_repo: Any, price_repo: Any`.
- ABC yang seharusnya dipakai sudah ada:
  `MarketplaceSourceRepository` dan `MarketplacePriceRepository` di
  `app/services/base.py:237` dan `:290`.

### Evaluasi

Ketergantungan yang sudah abstrak menjadi kabur: tidak ada jaring pengaman
tipe, dan kontrak pemanggilan repository tidak terlihat dari signature.

### Rencana

1. Ubah signature menjadi:
   ```python
   def __init__(
       self,
       source_repo: MarketplaceSourceRepository,
       price_repo: MarketplacePriceRepository,
       *,
       ...
   ) -> None:
   ```
2. Property `sources`/`prices` diberi anotasi tipe ABC yang sama.
3. Pastikan fake repository di `tests/` sudah memenuhi ABC; jika tidak,
   buat `FakeSourceRepository`/`FakePriceRepository` yang mewarisi ABC.
4. Perbarui docstring kelas (`service.py:101`) — hapus klaim "stateless
   seperti `OrderService`" karena service ini **menyimpan** `_validator`,
   `_scraper`, `_client_factory`, `_cache_ttl`, dan `_clock` (lihat item 7).

### Risiko

Rendah. Perubahan tipe saja; perilaku runtime tidak berubah.

---

## 3. [P1] DIP / OCP — AI Price Validator terkunci pada satu vendor

### Fakta

- `app/services/marketplace/ai_price_validator.py:70` — `AIPriceValidator`
  sendiri membuat URL, header, dan parsing respons OpenRouter (Qwen).
- `app/services/marketplace/decision_engine.py:43` — `PriceValidationEngine.__init__(ai_validator: AIPriceValidator | None)`
  bergantung pada kelas **konkret**.

### Evaluasi

Ganti provider = ubah kelas validator; pengujian engine tidak bisa diganti
dengan fake tanpa subclass. Pola yang benar sudah dicontohkan oleh
`advisor`: `ModelClient(Protocol)` di `services/advisor/service.py:89`.

### Rencana

1. Definisikan `PriceValidator(Protocol)` (di `decision_engine.py` atau modul
   baru `price_validator.py`) dengan anggota yang memang dipakai engine:
   `is_configured: bool` dan
   `async def validate(...) -> AIValidationResult` (sesuai signature
   `AIPriceValidator` saat ini).
2. `AIPriceValidator` tetap seperti sekarang, cukup dinyatakan memenuhi
   `PriceValidator`.
3. `PriceValidationEngine.__init__(ai_validator: PriceValidator | None = None)`.
4. Pisahkan, bila memungkinkan, penyusunan HTTP request OpenRouter ke adapter
   kecil (`OpenRouterClient`) di dalam `ai_price_validator.py` — supaya
   penggantian provider tidak menyentuh logika validasi.
5. Tambahkan `FakePriceValidator` di tes sebagai ganti monkeypatch.

### Risiko

Rendah–sedang. Perubahan struktur `ai_price_validator.py` perlu tes regresi
untuk jalur `disabled` / `completed` / `unavailable` / `error`.

---

## 4. [P2] SRP — `RewardsService` terlalu besar

### Fakta

- `app/services/rewards/service.py:99` — `RewardsService`, ~876 baris.
- Metode yang mencampur dua domain: saldo/transaksi
  (`get_me`, `list_transactions`, `reward_order`, `reverse_order`,
  `reward_review`, `_apply`) **dan** generasi ulasan AI + pemulihan
  (`backfill:479`, `reconcile:536`, `_refund_generation:819`,
  `recover_stale_generations:855`).

### Evaluasi

Satu kelas menangani dua alasan perubahan (aturan poin vs. siklus hidup
generasi AI). Setiap perubahan kecil menyentuh berkas yang sama — risiko
regresi tinggi. Ini pelanggaran SRP paling jelas di layer service.

### Rencana

Pecah menjadi dua koordinator yang berbagi dependency yang sama
(`RewardsRepository` + `LedgerGateway`):

| Kelas baru | Tanggung jawab | Metode pindahan |
|---|---|---|
| `RewardsService` (tetap) | Saldo, transaksi, aturan reward, reward order/ulasan/komunitas | `get_me`, `list_transactions`, `reward_order`, `reverse_order`, `reward_review`, `_apply`, `rules` |
| `AIReviewGenerationService` (baru) | Biaya generasi AI, refund, reconcile, backfill | `backfill`, `reconcile`, `_refund_generation`, `recover_stale_generations` |

Langkah aman (agar perubahan bertahap):
1. Tambahkan kelas baru yang **mendelegasikan** ke `RewardsService` untuk
   dulu (atau sebaliknya), tanpa mengubah pemanggil.
2. Pindahkan metode ke kelas baru dan re-export dari
   `rewards/__init__.py` agar import lama tetap jalan.
3. Perbarui `app/api/v1/rewards.py` dan `admin_rewards.py` untuk memakai
   kelas yang sesuai.
4. Hapus delegasi sementara, lalu perbarui
   `docs/packages/09-services-rewards.md`.

### Risiko

Sedang. Butuh urutan commit kecil + jalankan seluruh tes reward di tiap
langkah. Tidak menyentuh DB atau migrasi.

---

## 5. [P3, debatable] DIP — Service `@staticmethod` tanpa titik suntik

### Fakta

`OrderService`, `CartService`, `DashboardService`, `InventoryService`
seluruhnya `@staticmethod` dan memanggil `supabase_admin`/`session` langsung
(mis. `order_service.py:224` dan seterusnya).

### Evaluasi

Secara OOP pilihan ini jujur (stateless, bukan CRUD satu tabel), dan sudah
didokumentasikan di `app/services/__init__.py`. Dari sisi DIP tetap lemah:
tidak ada cara menyuntikkan repository palsu selain monkeypatch klien
Supabase. **Belum perlu diperbaiki** kecuali muncul kebutuhan pengujian
unit yang belum terpenuhi.

### Rencana (opsional, bila dibutuhkan)

Terapkan pola yang sama dengan `MarketplaceComparisonService`: repository
disuntikkan lewat konstruktor, service menjadi instance, dan router membuat
instance per-request. Jangan dikerjakan bersamaan dengan item lain berdampak
besar (4) agar diff tetap mudah ditinjau.

---

## 6. [P3, debatable] ISP — `MessageService` / `MemberService` bergantung pada `GroupService` utuh

### Fakta

- `app/services/community/message_service.py:113` — `MessageService` punya
  8 dependency, termasuk `groups: GroupService` konkret.
- `app/services/community/member_service.py:62` — `MemberService` memakai
  `GroupService` hanya untuk `load_visible`, `lock`, `commit`, `rollback`
  (lihat `member_service.py:68,129,149,151,170,182,192,194,195`).

### Evaluasi

Kedua service hanya butuh kontrak kecil ("work unit" + aturan visibility),
bukan seluruh `GroupService`. Saat ini ketergantungannya bisa diganti dengan
fake GroupService parsial — bukan pilihan terbaik, tapi tidak menyebabkan
bug.

### Rencana (opsional)

Definisikan `Protocol` kecil, mis. `GroupAccess` (`load_visible`, `lock`,
`commit`, `rollback`), di `community/__init__` atau modul `contracts.py`.
`GroupService` memenuhi Protocol itu secara struktural tanpa perubahan.
Anotasi `MessageService`/`MemberService` diganti ke Protocol tersebut.

---

## 7. [P0, dokumentasi] Klaim "stateless" pada `MarketplaceComparisonService`

### Fakta

- `app/services/marketplace/service.py:101` — docstring: "Stateless seperti
  `OrderService`/`CartService`".
- Konstruktor `__init__` di `service.py:106` mengisi `_sources`, `_prices`,
  `_cache_ttl`, `_clock`, `_client_factory`, `_scraper`, `_validator`,
  `_scrape_timeout`.

### Rencana

Ganti kalimat menjadi "**Berstate minimal**: seluruh ketergantungan masuk
lewat konstruktor sehingga bisa diuji dengan repository/adapter palsu."
Cukup satu edit docstring — dipakai sebagai padanan untuk item 2.

---

## 8. Urutan pengerjaan yang disarankan

1. **P0 — item 1 dan 7** (kontrak `BookRepository` + perbaikan docstring).
   Cepat, rendah risiko, dan memberi dasar benar untuk item 2.
2. **P1 — item 2 dan 3** (tipekan dependency marketplace; Protocol
   `PriceValidator`). Diff kecil–menengah, tidak menyentuh API publik.
3. **P2 — item 4** (pecah `RewardsService`) secara bertahap dengan commit
   kecil.
4. **P3 — item 5 dan 6** hanya bila kebutuhan pengujian/fitur memberi alasan
   nyata.

Setiap langkah: `ruff`, `tsc` (tidak relevan di sini), dan `pytest` untuk
paket yang disentuh harus tetap hijau. Gunakan `git diff --stat HEAD` untuk
verifikasi (catatan: `git status --porcelain` di repo ini bisa memberi
"clean" palsu).

---

## 9. Yang eksplisit TIDAK termasuk rencana ini

- Perubahan skema DB, migrasi Alembic, atau Supabase RLS/auth.
- Perubahan kontrak API publik (`app/api/**`) selain penyesuaian import.
- Perubahan `frontend/`, `crawler-harga-buku/`, atau konfigurasi deploy.
- Penghapusan adapter demo marketplace (`DEMO_CLASSES`) atau perubahan
  registry — keduanya sudah sesuai prinsip dan tidak menjadi temuan.
