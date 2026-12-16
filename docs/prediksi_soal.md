# Prediksi Soal UAS — Readr Backend (Python / FastAPI)

Ujian terdiri dari **25 soal** (20 pilihan ganda dan 5 esai singkat) yang disusun langsung dari kode backend Python di `backend/app`. Kunci jawaban dan penjelasan berada di bawah tiap pertanyaan.

---

## Bagian A — Pilihan Ganda (20 soal)

### 1. Pada implementasi CORS di `app/main.py`, kapan pola regex origin dev LAN (`_DEV_LAN_ORIGIN_REGEX`) ikut dipakai?

A. Selalu, di semua environment
B. Hanya saat `settings.ENVIRONMENT == "development"` (lewat properti `dev_lan_origins_trusted`)
C. Hanya saat `ENVIRONMENT == "production"`
D. Hanya bila `FRONTEND_ORIGINS` kosong

**Kunci: B**
`_origin_regexes` hanya memasukkan `_DEV_LAN_ORIGIN_REGEX` bila `settings.dev_lan_origins_trusted` bernilai `True`. Properti itu `True` hanya ketika `ENVIRONMENT == "development"`; di production regex LAN tidak dipakai dan hanya daftar eksplisit `FRONTEND_ORIGINS` (plus regex Vercel) yang berlaku.

---

### 2. Apa kegunaan `@contextlib.asynccontextmanager` `lifespan` di `app/main.py`?

A. Menyediakan session database per request
B. Menutup klien HTTP Gemini bersama (`await close_gemini_client()`) saat aplikasi berhenti, di event loop yang sama
C. Menjalankan migrasi database saat startup
D. Memuat ulang `.env` saat runtime

**Kunci: B**
Docstring menjelaskan `atexit` sengaja tidak dipakai karena saat proses berhenti event loop sudah tertutup sehingga `aclose()` gagal. `lifespan` menjalankan `yield` lalu menutup klien Gemini di loop yang sama.

---

### 3. `KesalahanKatalog` (di `services/kesalahan_katalog.py`) ditangani oleh exception handler global di `main.py`. Respons apa yang dikeluarkan?

A. `{"error": str(exc)}` dengan status 500
B. `{"detail": str(exc)}` dengan status `exc.status_code` (400 untuk `KesalahanKatalog`, 404 untuk `EntriTidakDitemukan`)
C. `{"message": str(exc)}` dengan status 200
D. Tidak ada handler; FastAPI mengembalikan 422

**Kunci: B**
Handler `tangani_kesalahan_katalog` mengembalikan `JSONResponse(status_code=exc.status_code, content={"detail": str(exc)})`. Bila ada `__cause__`, kegagalan dicatat sebagai warning dengan nama tipe exception penyebab.

---

### 4. Di `domain/laporan.py`, mengapa modul ini disebut penerapan Dependency Inversion Principle?

A. Karena mengimpor langsung `supabase_admin`
B. Karena hanya berisi dataclass dan abstract class (`RepositoriLaporan`) tanpa impor pustaka infrastruktur; service dan implementasi repositori sama-sama bergantung padanya
C. Karena memakai `@staticmethod` pada semua method
D. Karena menjadi tempat merakit objek konkret

**Kunci: B**
`domain/laporan.py` adalah lapisan domain murni: `ItemPenjualan`, `PesananPenjualan`, dan kontrak abstrak `RepositoriLaporan`. `DashboardService` (kebijakan) dan `RepositoriLaporanSupabase` (detail) keduanya bergantung pada kontrak ini. Perakitan objek konkret dilakukan di `app/container.py` (composition root).

---

### 5. Method abstrak di `RepositoriLaporan` sengaja dinamai menurut maksud laporan. Manakah yang BUKAN bagian kontrak tersebut?

A. `ambil_pesanan()`
B. `penjualan_sejak(since)`
C. `hitung_buku_stok_maks(batas)`
D. `execute_postgrest_query()`

**Kunci: D**
`RepositoriLaporan` berisi `ambil_pesanan`, `penjualan_sejak`, `hitung_buku_stok_maks`, `hitung_pelanggan_berperan`, dan `item_berkategori`. Tidak ada method yang membocorkan detail PostgREST — implementasi bebas memakai PostgREST, SQL, atau data memori.

---

### 6. Berapa ambang stok kritis (`_LOW_STOCK_THRESHOLD`) yang dipakai `DashboardService`?

A. 0
B. 3
C. 5
D. 10

**Kunci: C**
`DashboardService._LOW_STOCK_THRESHOLD = 5`, selaras dengan `StokKritisService`. Nilai ini dikirim ke `hitung_buku_stok_maks(5)` yang menghitung buku dengan `stock <= 5`.

---

### 7. Pada `DashboardService.get_sales_timeseries(days=30)`, rentang tanggal yang diambil dimulai dari…

A. `hari_ini - timedelta(days=30)`
B. `hari_ini - timedelta(days=days - 1)`
C. Awal bulan berjalan
D. Awal tahun berjalan

**Kunci: B**
`since = (hari_ini - timedelta(days=days - 1)).isoformat()`, sehingga seri mencakup `days` hari termasuk hari ini (`offset` 0..`days-1`). Tanggal dihitung memakai `_hari_ini()` (default `store_today`).

---

### 8. Pada `get_monthly_reports`, mengapa satu bulan tambahan sebelum rentang ikut diambil?

A. Untuk menghitung pajak
B. Supaya bulan tertua yang ditampilkan punya pembanding kolom `growth`
C. Untuk menghitung stok kritis
D. Untuk mengelompokkan kategori

**Kunci: B**
Docstring: "Satu bulan tambahan sebelum rentang ikut diambil supaya bulan tertua yang ditampilkan tetap punya pembanding untuk kolom `growth`." Bila pembanding tidak ada atau nol, `growth` dikosongkan (`"-"`) alih-alih mengarang angka.

---

### 9. Apa fungsi `store_today()` di `app/core/clock.py`, dan mengapa tidak memakai `date.today()`?

A. Mengembalikan tanggal UTC; karena server tidak punya zona waktu
B. Mengembalikan tanggal menurut zona WIB (UTC+7); server produksi berjalan di UTC sehingga `date.today()` membuat promo/laporan bergeser sehari
C. Mengembalikan waktu epoch untuk rate limiter
D. Mengembalikan tanggal dari database

**Kunci: B**
`STORE_TZ = timezone(timedelta(hours=7))`. Offset ditulis tetap (bukan `zoneinfo`) karena image server Windows belum tentu punya tzdata. Semua tanggal bisnis (promo, laporan harian) memakai helper ini.

---

### 10. Pada OCP untuk `adjust_stock` (`stok_views.py`), bagaimana cara menambahkan jenis pergerakan stok baru?

A. Menambah `elif` baru di `adjust_stock`
B. Menambah class subclass `AturanPergerakanStok` lalu mendaftarkannya di `ATURAN_PERGERAKAN`; `adjust_stock` tidak disentuh
C. Mengubah nilai `else` di `InventoryService`
D. Menambah kolom di tabel database

**Kunci: B**
Setiap jenis adalah subclass `AturanPergerakanStok` dengan method `stok_akhir`. `ATURAN_PERGERAKAN` memetakan `jenis` → instance, dan `aturan_untuk(jenis)` melempar `JenisPergerakanTidakDikenal` bila tidak ada. `JENIS_PERGERAKAN` diturunkan dari katalog sehingga tidak ada dua daftar.

---

### 11. Apa perilaku `aturan_untuk(jenis)` untuk jenis yang tidak dikenal (setelah refactor OCP)?

A. Jatuh ke `else` sebagai "Penyesuaian" (mengatur ulang stok)
B. Mengembalikan `None` dan mengabaikan permintaan
C. Melempar `JenisPergerakanTidakDikenal` sehingga stok tidak diubah
D. Mengembalikan stok 0

**Kunci: C**
Sebelumnya cabang `else` berarti "Penyesuaian" — salah ketik jenis apa pun diam-diam mengatur ulang stok. Sekarang `JenisPergerakanTidakDikenal` (subclass `ValueError`) dilempar, dan tes mengunci bahwa salah ketik tidak pernah mengubah stok.

---

### 12. Kelas `PergerakanBerjumlah` memakai `abs(jumlah)` pada `stok_akhir`. Mengapa?

A. Untuk membulatkan jumlah ke bilangan terdekat
B. Menjaga kontrak lama: klien yang mengirim `-5` untuk "Retur" tetap menambah stok 5, bukan mengurangi
C. Untuk menolak jumlah negatif dengan error
D. Untuk mengubah jumlah menjadi string

**Kunci: B**
`stok_akhir = stok_sebelum + self.arah() * abs(jumlah)`. `abs()` memastikan arah ditentukan oleh jenis (`arah()` = +1 untuk Restok/Retur, -1 untuk Penjualan), bukan tanda pada input klien.

---

### 13. Pada `Penyesuaian`, apa arti field `quantity`?

A. Jumlah barang masuk
B. Jumlah barang keluar
C. Stok baru hasil opname fisik (bukan selisih)
D. Persentase diskon

**Kunci: C**
`Penyesuaian.stok_akhir` mengembalikan `jumlah` langsung (`return jumlah`), berbeda dari `PergerakanBerjumlah` yang menambah/mengurangi. Stok negatif dibiarkan keluar dari `stok_akhir` agar pemanggil yang menolak.

---

### 14. Pada `order_rules.py`, apa yang dilakukan `dedupe_items` dan mengapa?

A. Menghapus item duplikat tanpa menghitung; agar payload lebih kecil
B. Menggabungkan kuantitas per `book_id`; tanpa itu tiap baris lolos cek stok sendiri sehingga stok bisa tembus
C. Mengurutkan item berdasarkan harga
D. Memvalidasi format UUID buku

**Kunci: B**
`dedupe_items` menjumlahkan `quantity` per `book_id` ke dalam dict. Bila buku yang sama disebut dua kali dan tidak digabung, tiap baris akan lolos pengecekan stok secara terpisah dan total pesanan bisa melebihi stok.

---

### 15. Kapan transisi status ke `completed` diizinkan oleh `assert_transition`?

A. Kapan saja selama `old_status != new_status`
B. Hanya setelah pembayaran dikonfirmasi (`payment_status == "success"`), dan bukan dari status terminal (`cancelled`/`expired`)
C. Hanya dari status `pending`
D. Hanya oleh user biasa

**Kunci: B**
`completed` memberi poin pembelian dan membuka akses ulasan AI, jadi hanya boleh dicapai setelah `payments.status = 'success'`. `TERMINAL_STATUSES = {"cancelled", "expired"}` juga tidak boleh dihidupkan lagi (pesanan batal tidak boleh "diselesaikan").

---

### 16. Pada `validate_client_amounts`, apa yang terjadi bila klien mengirim `shipping_fee` bernilai non-nol?

A. Diabaikan diam-diam
B. Dipakai sebagai ongkir
C. Ditolak dengan `ValueError` — ongkir ditentukan server via `shipping_option_id`
D. Ditambahkan ke diskon

**Kunci: C**
Klien mengirim `shipping_fee` atau `discount_amount`/`promo_code` ditolak terang-terangan. Ongkir selalu berasal dari `shipping.resolve(payload.shipping_option_id)` (tabel statis `SHIPPING_OPTIONS`), dan harga/judul/berat selalu dari baris `books`, bukan payload klien.

---

### 17. Pada `purchase_points(total_paid, per_unit)` dengan default `per_unit = 10`, berapa poin untuk `total_paid = 25000`?

A. 10
B. 20
C. 25
D. 0

**Kunci: B**
Rumus: `floor(total_paid / 10.000) * per_unit` = `floor(2.5) * 10` = `2 * 10` = **20**. Memakai `Decimal(str(total_paid))` agar pembulatan biner tidak membuat Rp20.000 terhitung salah. Nilai negatif/NULL → 0.

---

### 18. Pada validasi harga deterministik (`deterministic_validator.py`), harga dengan deviasi `-90%` dari median diklasifikasikan sebagai…

A. `fair`
B. `potential_outlier`
C. `extreme_low` (outlier)
D. `insufficient_data`

**Kunci: C**
Ambang: `EXTREME_LOW_THRESHOLD = -85.0`, `SUSPICIOUS_LOW_THRESHOLD = -60.0`. Deviasi `-90% <= -85%` → `extreme_low`, `is_outlier=True` ("indikasi kuat jebakan harga / non-buku"). Bila `sample_size < 2` atau median tidak ada → `insufficient_data`.

---

### 19. Apa peran `CooldownGuard` di `app/core/cooldown.py`?

A. Membatasi jumlah request per menit
B. Menjeda minimum per kunci (mis. `book_id`) sebelum aksi yang sama boleh diulang, memakai clock yang bisa diinjeksi
C. Memverifikasi JWT
D. Mengatur umur signed URL

**Kunci: B**
`CooldownGuard(cooldown_seconds, clock=time.monotonic)` mencatat waktu terakhir per `key` lewat `touch()`, dan `remaining(key)` mengembalikan sisa detik (0 bila sudah boleh). `clock` dapat diinjeksi sehingga bisa diuji tanpa menunggu waktu nyata.

---

### 20. Pada `registry.py` marketplace, mengapa `ADAPTER_CLASSES` dan `DEMO_CLASSES` dipisah?

A. Agar demo adapter tidak pernah ditawarkan di dropdown admin (`supported_marketplaces`), tetapi tetap bisa dipanggil lewat `get_adapter`
B. Agar demo tidak bisa dipanggil sama sekali
C. Agar adapter tidak punya state
D. Agar slug tidak perlu diubah

**Kunci: A**
`_REGISTRY` berisi gabungan keduanya, tetapi `supported_marketplaces()` hanya mengembalikan `ADAPTER_CLASSES`. Mematikan demo cukup mengosongkan `DEMO_CLASSES`; slug tetap dikenali database sehingga riwayat lama terbaca sebagai data contoh. `get_adapter` melempar `AdapterError` (bukan `KeyError`) untuk slug tak dikenal.

---

## Bagian B — Esai Singkat (5 soal)

### 21. Jelaskan penerapan SRP pada `PaymentService` (berdasarkan `payment_views.py`, `payment_repository.py`, `payment_storage.py`).

**Kunci & penjelasan:**
`PaymentService` memegang aturan bisnis pembayaran (approve/reject, kepemilikan order). Tanggung jawab lain dipisahkan ke class sendiri:
- `PaymentRepository` (`payment_repository.py`) — akses tabel/database.
- `payment_views.py` (mis. `status_view`, `proof_read`) — menerjemahkan kolom database ke kosakata/bentuk respons UI (mis. `pending` + bukti `pending` → `under_review`; `success` → `paid`; `failed` → `rejected`). Fungsi ini murni, bisa diuji tanpa mock.
- `PaymentProofStorage` (`payment_storage.py`) — penyimpanan/unsigned signed URL berkas bukti.

Dampak: menambah kolom respons cukup mengubah `payment_views.py`; mengganti skema tabel cukup mengubah `payment_repository.py`; aturan bisnis bisa diuji dengan repository palsu tanpa meniru rantai PostgREST.

---

### 22. Jelaskan penerapan LSP pada repo/aturan di Readr (misalnya `RepositoriLaporan`/`RepositoriLaporanSupabase` atau subclass `AturanPergerakanStok`).

**Kunci & penjelasan:**
LSP: subclass harus bisa menggantikan induknya tanpa melanggar kontrak. Contoh:
- `RepositoriLaporan` (kontrak abstrak) bisa diganti implementasi apa pun (Supabase, in-memory fake di `tests/fakes/repositori_laporan.py`) dan `DashboardService` tetap bekerja — method mengembalikan dataclass yang sama dan memenuhi semantik yang sama.
- Pada `stok_views.py`, semua subclass `AturanPergerakanStok` (`Restok`, `Retur`, `Penjualan`, `Penyesuaian`) memenuhi kontrak `stok_akhir(stok_sebelum, jumlah) -> int`. `Penyesuaian` menimpa implementasi tetapi tetap mengembalikan stok akhir yang valid; tidak melempar error tak terduga atau mengubah tipe kembali.
- Pengujian kontrak (mis. `test_opo_contracts.py`/`test_solid_contracts.py`) memverifikasi setiap implementasi mematuhi perilaku yang dijanjikan.

---

### 23. Jelaskan penerapan ISP pada `kontrak_tabel.py` / `RepositoriLaporan` atau adapter marketplace.

**Kunci & penjelasan:**
ISP: klien tidak boleh dipaksa bergantung pada method yang tidak dipakainya. Readr memecah kontrak besar menjadi kontrak kecil yang fokus:
- `LayananTabel` (CRUD umum) dan `LayananKategori` (khusus kategori) dipakai terpisah — `category_service` hanya butuh kontrak kategori, promo hanya butuh kontrak tabel.
- `domain/laporan.py` memisahkan `RepositoriLaporan` dari kontrak lain; service hanya melihat method laporan yang relevan.
- Marketplace: `MarketplaceAdapter` adalah kontrak sempit (`slug`, `fetch`), sehingga membaca adapter (Shopee, Tokopedia, dll.) hanya perlu mengimplementasikan method tersebut tanpa bergantung pada registry atau detail lain.

---

### 24. Jelaskan penerapan DIP pada `container.py`, `DashboardService`, dan `api/deps.py`. Mengapa router tidak mengimpor instance konkret langsung dari router lain?

**Kunci & penjelasan:**
- `container.py` adalah composition root: satu-satunya tempat merakit `DashboardService(RepositoriLaporanSupabase(supabase_admin))`. Service tingkat tinggi tidak mengimpor klien database.
- `DashboardService` bergantung pada abstraksi `RepositoriLaporan` dan menerima clock `hari_ini` (default `store_today`) lewat konstruktor, sehingga bisa diuji dengan fake dan tanggal palsu.
- `api/deps.py` menjadi satu tempat provider dependency (`get_dashboard_service`, `get_inventory_service`, dll.) dengan anotasi `Annotated[..., Depends(...)]`. Router hanya bergantung pada `Depends`, dan pengujian bisa menukar service lewat `app.dependency_overrides` tanpa mem-patch atribut modul. Provider sengaja tipis; service yang butuh sesi database menyusun provider sendiri di routernya karena ketergantungannya per-permintaan.

---

### 25. Bagaimana sistem AI Book Advisor menagih pesan pengguna dan menjamin tagihan idempoten? Jelaskan alur dari `api/v1/book_advisor.py` hingga `AdvisorBilling` di `services/rewards/billing.py`.

**Kunci & penjelasan:**
- Endpoint `/chat` (dan endpoint lain Book Advisor) memakai `Depends(require_user)`, sehingga wajib Bearer token yang valid (401 bila tidak ada/tidak valid).
- `AdvisorBilling.advisor_message_cost()` membaca `advisor_message_points` dari `reward_rules` (default 10 poin).
- `charge_advisor_message(user, message_id=..., cost=...)` memotong biaya **seekali per `message_id`**. Pemotongan dilakukan **sebelum** model dipanggil (reservasi): RPC mengunci baris profil dan menolak saldo negatif, sehingga dua request bersamaan tidak bisa menggandakan pemakaian. Bila model gagal, ada mekanisme refund (lihat `billing.py`: biaya, potong, refund, cek retry).
- `RewardsError` dengan kode `IDEMPOTENCY_CONFLICT` dipakai bila `message_id` yang sama dipanggil dengan parameter berbeda.
- Sesi percakapan (`AdvisorSession`/`InMemoryAdvisorSessionStore`) menyimpan riwayat pesan per user dan mengikat `session_id` dengan `user_id` sehingga pengguna lain tidak bisa membaca sesi orang lain.
- Klien Gemini adalah `httpx.AsyncClient` bersama yang ditutup lewat `lifespan` di `main.py`.

---

## Ringkasan Cepat Kunci

| No | Kunci | No | Kunci |
|----|-------|----|-------|
| 1 | B | 11 | C |
| 2 | B | 12 | B |
| 3 | B | 13 | C |
| 4 | B | 14 | B |
| 5 | D | 15 | B |
| 6 | C | 16 | C |
| 7 | B | 17 | B |
| 8 | B | 18 | C |
| 9 | B | 19 | B |
| 10 | B | 20 | A |
