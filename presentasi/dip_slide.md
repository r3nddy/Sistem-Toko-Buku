# Slide DIP — Readr

### Slide D-1 — Penerapan DIP pada `DashboardService`

**PRINSIP UTAMA (PENERAPAN DIP: `RepositoriLaporan`)**

**POIN 1 (KONSEP & MASALAH)**
DIP: modul kebijakan (aturan bisnis) tidak boleh bergantung pada modul detail (database, HTTP, filesystem); keduanya bergantung pada abstraksi yang dimiliki kebijakan. Titik ujinya: untuk menguji aturan bisnis, berapa banyak detail infrastruktur yang harus ditiru? Sebelum refactor, `DashboardService` di `backend/app/services/dashboard_service.py` (218 baris, commit `ac5b75b^`) mengimpor `supabase_admin` (baris 19) dan menulis sendiri tujuh rantai `.table(...).select(...).execute()` — tabel `orders`, `order_items`, `books`, `profiles`. Constructor-nya hanya menerima `client: Any | None` dengan fallback ke global modul, jadi yang bisa diganti hanyalah kliennya, bukan sumber datanya: laporan dari cache atau ORM mustahil dipasang tanpa memalsukan seluruh API PostgREST. Tes pun harus meniru infrastruktur (`orders_table.select.return_value.gte.return_value.execute.return_value.data`).

**POIN 2 (SOLUSI REFACTORING)**
Kontrak `RepositoriLaporan` (`backend/app/domain/laporan.py:41`) lahir di lapisan domain murni — tanpa impor pustaka infrastruktur apa pun — dan berisi lima method bernama maksud laporan: `ambil_pesanan`, `penjualan_sejak`, `hitung_buku_stok_maks`, `hitung_pelanggan_berperan`, `item_berkategori`. Method mengembalikan dataclass `PesananPenjualan`/`ItemPenjualan` (`:27`, `:18`), bukan dict bersarang, sehingga service tidak tahu bentuk respons penyedia data. Detail PostgREST pindah ke `RepositoriLaporanSupabase` (`backend/app/infrastructure/supabase_repo.py:38`) yang **wajib** menerima klien lewat konstruktor. `DashboardService` kini menerima `repositori: RepositoriLaporan` tanpa fallback konkret (`dashboard_service.py:46`) dan tidak menyebut `supabase` sama sekali.

**Gambar:** `presentasi/gambar/dip_01_kode_lama.png` (sumber: `dashboard_service.py` @ `ac5b75b^`, baris 32–58) dan `presentasi/gambar/dip_02_kontrak_laporan.png` (sumber: `backend/app/domain/laporan.py`, baris 41–61)

---

### Slide D-2 — Arah Dependensi Dibalik: Satu Titik Perakitan

**POIN 1 (PEMBAGIAN PERAN)**
- `RepositoriLaporan` (`domain/laporan.py:41`): abstraksi milik kebijakan — apa yang dibutuhkan laporan, bukan bagaimana mengambilnya. Parameter aturan bisnis masuk sebagai argumen (`batas`, `peran`), jadi repositori tidak menyimpan aturan.
- `RepositoriLaporanSupabase` (`infrastructure/supabase_repo.py:38`): detail — rantai PostgREST dan penerjemahan `items`/`books`/`categories` menjadi dataclass. Tidak tahu aturan laporan.
- `DashboardService` (`dashboard_service.py:32`): kebijakan — pesanan `cancelled` tidak dihitung (`_dihitung` → `ReportService.EXCLUDED_STATUS`), `growth` tidak dikarang saat pembanding nol, persentase kategori dari pendapatan, ambang stok kritis `_LOW_STOCK_THRESHOLD` dan peran `_PERAN_PELANGGAN` tetap di sini. `hari_ini` juga disuntikkan (`:49`), jadi tanggal uji tidak bergantung kalender.
- `backend/app/container.py:11`: composition root, satu-satunya tempat `RepositoriLaporanSupabase(supabase_admin)` dirakit. Layer API mengambilnya lewat `get_dashboard_service` (`app/api/deps.py:65`), jadi router tidak tahu adapter mana yang dipakai.

**POIN 2 (ALASAN & DAMPAK KE KODE)**
Arah dependensi menjadi `DashboardService` → `RepositoriLaporan` ← `RepositoriLaporanSupabase`: kebijakan tidak mengimpor adapter, adapter mengimpor kontrak. Dampaknya terukur — `grep -n "supabase" backend/app/services/dashboard_service.py` tidak menghasilkan apa pun, dan tes `test_module_does_not_import_supabase` (`backend/tests/test_dashboard_service.py:87`) mengunci sifat itu. Aturan laporan kini diuji tanpa satu pun `MagicMock` PostgREST: `RepositoriLaporanInMemory` (`backend/tests/fakes/repositori_laporan.py:6`) dan `test_dashboard_service_uses_an_injected_report_repository` (`backend/tests/test_service_injection.py:54`) membuktikan `get_summary` berjalan dengan data di memori dan tidak memanggil operasi yang bukan urusannya. Menambah implementasi baru (ORM, cache) cukup menambah class; `DashboardService` tidak disentuh. Kontrak API `/dashboard/*` tidak berubah.

**Gambar:** `presentasi/gambar/dip_03_adapter.png` (sumber: `backend/app/infrastructure/supabase_repo.py`, baris 44–55) dan `presentasi/gambar/dip_04_service.png` (sumber: `backend/app/services/dashboard_service.py`, baris 46–72) dan `presentasi/gambar/dip_05_komposisi.png` (sumber: `backend/app/container.py`, baris 1–13)

---

### Baris tabel SOLID

| D - Dependency Inversion | `RepositoriLaporan` · `backend/app/domain/laporan.py` | `DashboardService` (kebijakan laporan) dan `RepositoriLaporanSupabase` (detail PostgREST) sama-sama bergantung pada kontrak domain; perakitan konkret hanya di `container.py`. |
