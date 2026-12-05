# DIP pada `DashboardService`: laporan sebagai kebijakan, PostgREST sebagai detail

Dokumen ini terdiri dari dua bagian:

1. **Konsep dan masalah** — konsep DIP, kode `DashboardService` sebelum
   refactor, dan kenapa aturan laporan tidak boleh bergantung pada rantai
   `.table().select()`.
2. **Solusi refactoring** — kontrak `RepositoriLaporan`, adapter PostgREST,
   `DashboardService` yang hanya memegang aturan, dan tes in-memory yang
   membuktikan detail bisa diganti.

---

## 1. Konsep dan masalah: sebelum refactoring

**D — Dependency Inversion Principle:** modul kebijakan (aturan bisnis) tidak
boleh bergantung pada modul detail (database, HTTP, filesystem). Keduanya harus
bergantung pada **abstraksi**, dan abstraksi itu tidak boleh dimiliki modul
detail. Titik ujinya sederhana: *untuk menguji aturan bisnis, berapa banyak
detail infrastruktur yang harus ditiru?*

`DashboardService` (`backend/app/services/dashboard_service.py`, lihat
`git show HEAD:backend/app/services/dashboard_service.py`) adalah modul
kebijakan: ia tahu bahwa pesanan `cancelled` bukan penjualan, bahwa `growth`
tidak boleh dikarang saat bulan pembanding kosong, dan bahwa persentase kategori
dihitung dari pendapatan. Tetapi seluruh method-nya menulis rantai PostgREST
sendiri. Berikut constructor dan `get_summary` versi lama:

```python
class DashboardService(ReportService):
    """Agregasi KPI, tren penjualan, proporsi kategori, dan rekap bulanan."""

    def __init__(self, client: Any | None = None) -> None:
        # Klien disuntikkan agar tes tidak perlu mem-patch global modul. `None`
        # berarti "baca `supabase_admin` saat dipanggil": singleton sudah
        # terbentuk sebelum tes mengganti global itu.
        self._client_override = client

    @property
    def _client(self) -> Any:
        return self._client_override or supabase_admin

    def get_summary(self) -> dict[str, Any]:
        # RPC `dashboard_summary` tidak ada di database live, jadi agregasi
        # dihitung dari `orders` + `order_items` + `books`.
        orders = self._client.table("orders").select("id, status, total").execute().data or []
        items = self._client.table("order_items").select("order_id, quantity, price").execute().data or []
        low_stock = (
            self._client.table("books").select("id").lte("stock", _LOW_STOCK_THRESHOLD).execute().data or []
        )
        customers = self._client.table("profiles").select("id").eq("role", "user").execute().data or []

        # Aturan «pesanan batal bukan penjualan» diwarisi dari `ReportService`,
        # jadi hanya ada di satu tempat (lihat `_is_revenue_order`).
        active_orders = [row for row in orders if ReportService._is_revenue_order(row)]
        active_ids = {row["id"] for row in active_orders}
        sold_items = [item for item in items if item.get("order_id") in active_ids]

        return {
            "total_omset": sum(float(row.get("total") or 0) for row in active_orders),
            "total_orders": len(active_orders),
            "total_books_sold": sum(int(item.get("quantity") or 0) for item in sold_items),
            "active_customers": len(customers),
            "low_stock_count": len(low_stock),
        }
```

Tiga method lainnya mengulang pola yang sama:

```python
    def get_sales_timeseries(self, days: int = 30) -> list[dict[str, Any]]:
        since = (store_today() - timedelta(days=days - 1)).isoformat()
        orders = (
            self._client.table("orders")
            .select("created_at, status, items:order_items(quantity, price)")
            .gte("created_at", since)
            .execute()
            .data
            or []
        )
        for row in orders:
            if row.get("status") == "cancelled":
                continue
            ...

    def get_category_breakdown(self) -> list[dict[str, Any]]:
        res = (
            self._client.table("order_items")
            .select("quantity, price, books(category_id, categories(name))")
            .execute()
        )
        data = res.data or []
        ...

    def get_monthly_reports(self, months: int = 4) -> list[dict[str, Any]]:
        rows = (
            self._client.table("orders")
            .select(
                "created_at, status, total, "
                "items:order_items(quantity, price, books(categories(name)))"
            )
            .gte("created_at", month_start(months).isoformat())
            .execute()
            .data
            or []
        )
        ...
```

**Masalahnya:**

1. **Arah dependensi terbalik.** Modul kebijakan mengimpor detail:
   `from app.core.supabase import supabase_admin` dan menulis nama tabel,
   kolom, serta bentuk relasi PostgREST. DIP meminta sebaliknya — kebijakan
   mendefinisikan kontrak, detail menyesuaikan diri pada kontrak itu.
2. **Tes harus meniru infrastruktur.** Untuk menguji "pesanan batal tidak
   dihitung", tes menyusun rantai `MagicMock`:
   `orders_table.select.return_value.gte.return_value.execute.return_value.data`.
   Tes aturan laporan jadi tahu nama tabel dan urutan method PostgREST.
3. **Aturan yang sama ditulis dua kali.** `get_sales_timeseries` memakai
   literal `row.get("status") == "cancelled"`, sedangkan tiga method lain
   memakai `ReportService._is_revenue_order`. Dua salinan aturan yang sama
   mudah menyimpang saat status baru ditambahkan.
4. **Bentuk query hampir sama, ditulis terpisah.** Tren penjualan dan rekap
   bulanan sama-sama membaca pesanan sejak tanggal tertentu, dengan dua daftar
   kolom yang berbeda tipis. Satu perubahan bentuk data harus diubah di dua
   tempat.
5. **Klien bukan abstraksi.** `client=` menyuntikkan detail (klien Supabase),
   bukan kebijakan. Pengganti "baca laporan dari cache" atau "dari ORM" tidak
   mungkin dipasang tanpa memalsukan seluruh API PostgREST.

Kelas masalah yang sama sudah diperbaiki di modul lain: `PaymentService`
menerima `PaymentRepository`, dan `PenyesuaianStokService` menerima
`RepositoriBuku` (`app/services/inventory_repository.py`). Di inventori,
kontrak itu memisahkan aturan stok dari tabel `books`; di sini kontrak yang
sama dipakai untuk memisahkan aturan laporan dari empat tabel.

---

## 2. Solusi refactoring: sesudah DIP

**Prinsipnya:** `DashboardService` mendefinisikan apa yang ia butuhkan dari
data — bukan bagaimana data itu diambil. Kontrak `RepositoriLaporan` adalah
abstraksi milik kebijakan; `RepositoriLaporanSupabase` adalah detail yang
memenuhinya. `DashboardService` tidak tahu PostgREST, dan adapter tidak tahu
aturan laporan.

### 2.1 Langkah refactoring

| # | Bagian lama | Menjadi | Alasan |
|---|---|---|---|
| 1 | Empat method berisi rantai `.table().select()...` | `RepositoriLaporan` (ABC) dengan enam method bernama maksud laporan | Kebijakan berhenti bergantung pada bentuk query. |
| 2 | `supabase_admin` + `_client` di service | `RepositoriLaporanSupabase` (adapter) | Detail database pindah ke modul yang memang tugasnya. |
| 3 | `__init__(client=...)` | `__init__(client=None, repositori=None)` | `repositori` adalah jalur utama; `client` dipertahankan untuk pemanggil lama. |
| 4 | Dua `orders.select(...).gte(...)` terpisah | Satu `penjualan_sejak(since)` | Satu bentuk data untuk dua perhitungan. |
| 5 | `status == "cancelled"` di tren penjualan | `ReportService._is_revenue_order` | Satu aturan, satu tempat (perbaikan sampingan). |
| 6 | Tes mem-patch global + meniru rantai | Repositori in-memory | Aturan laporan diuji tanpa database. |

### 2.2 `RepositoriLaporan` — abstraksi milik kebijakan

```python
class RepositoriLaporan(ABC):
    """Kontrak data yang dibutuhkan laporan dashboard (DIP).

    Method sengaja dinamai menurut **maksud laporan**, bukan bentuk query:
    `DashboardService` meminta "penjualan sejak tanggal X", bukan "select kolom
    ini dari tabel itu". Implementasi bebas memakai PostgREST, SQL, atau data
    di memori.
    """

    @abstractmethod
    def pesanan_ringkas(self) -> list[dict[str, Any]]:
        """Seluruh pesanan berisi `id`, `status`, dan `total`."""
        ...

    @abstractmethod
    def item_ringkas(self) -> list[dict[str, Any]]:
        """Seluruh `order_items` berisi `order_id`, `quantity`, dan `price`."""
        ...

    @abstractmethod
    def jumlah_stok_kritis(self) -> int:
        """Banyak produk dengan `stock <= 5`."""
        ...

    @abstractmethod
    def jumlah_pelanggan_aktif(self) -> int:
        """Banyak profil berperan `user`."""
        ...

    @abstractmethod
    def penjualan_sejak(self, since: str) -> list[dict[str, Any]]:
        """Pesanan sejak `since` (ISO), dengan item dan nama kategorinya.

        Dipakai tren penjualan **dan** rekap bulanan: satu bentuk data, dua
        perhitungan. `DashboardService` yang memutuskan kolom mana yang relevan.
        """
        ...

    @abstractmethod
    def item_berkategori(self) -> list[dict[str, Any]]:
        """Seluruh `order_items` dengan nama kategori bukunya."""
        ...
```

Dua method mengembalikan **angka** (`jumlah_stok_kritis`,
`jumlah_pelanggan_aktif`), bukan baris. Alasannya: kebijakan hanya memakai
jumlahnya (`len(...)`), jadi menghitung di database lebih murah dan
implementasi bebas memakai `count` tanpa mengubah kontrak.

### 2.3 `RepositoriLaporanSupabase` — adapter PostgREST

```python
class RepositoriLaporanSupabase(RepositoriLaporan):
    """Implementasi PostgREST. Klien disuntikkan agar tes tidak mem-patch global."""

    def __init__(self, client: Any | None = None) -> None:
        self._client_override = client

    @property
    def _client(self) -> Any:
        # `None` berarti "baca `supabase_admin` saat dipanggil": singleton sudah
        # terbentuk sebelum tes mengganti global modul itu.
        return self._client_override or supabase_admin

    def pesanan_ringkas(self) -> list[dict[str, Any]]:
        return (
            self._client.table("orders")
            .select("id, status, total")
            .execute()
            .data
            or []
        )

    def item_ringkas(self) -> list[dict[str, Any]]:
        return (
            self._client.table("order_items")
            .select("order_id, quantity, price")
            .execute()
            .data
            or []
        )

    def jumlah_stok_kritis(self) -> int:
        rows = (
            self._client.table("books")
            .select("id")
            .lte("stock", _LOW_STOCK_THRESHOLD)
            .execute()
            .data
            or []
        )
        return len(rows)

    def jumlah_pelanggan_aktif(self) -> int:
        rows = (
            self._client.table("profiles")
            .select("id")
            .eq("role", "user")
            .execute()
            .data
            or []
        )
        return len(rows)

    def penjualan_sejak(self, since: str) -> list[dict[str, Any]]:
        return (
            self._client.table("orders")
            .select(
                "created_at, status, total, "
                "items:order_items(quantity, price, books(categories(name)))"
            )
            .gte("created_at", since)
            .execute()
            .data
            or []
        )

    def item_berkategori(self) -> list[dict[str, Any]]:
        return (
            self._client.table("order_items")
            .select("quantity, price, books(category_id, categories(name))")
            .execute()
            .data
            or []
        )
```

`penjualan_sejak` sekarang mengirim satu bentuk baris untuk dua pemakai. Tren
penjualan mengabaikan `total` dan `books`; rekap bulanan memakai keduanya.
Tradeoff yang disengaja: satu query sedikit lebih berat untuk tren penjualan,
ditukar dengan satu tempat perubahan bentuk data.

### 2.4 `DashboardService` — hanya aturan

```python
class DashboardService(ReportService):
    """Agregasi KPI, tren penjualan, proporsi kategori, dan rekap bulanan.

    Hanya berisi aturan laporan; data datang dari `RepositoriLaporan`. Semua
    method tetap *instance method* karena memakai `self._repositori`.
    """

    def __init__(
        self,
        client: Any | None = None,
        repositori: RepositoriLaporan | None = None,
    ) -> None:
        # `repositori` adalah jalur utama (dependency injection untuk tes);
        # `client` tetap diterima untuk kompatibilitas pemanggil lama.
        self._repositori = repositori or RepositoriLaporanSupabase(client)

    def get_summary(self) -> dict[str, Any]:
        orders = self._repositori.pesanan_ringkas()
        items = self._repositori.item_ringkas()

        active_orders = [row for row in orders if ReportService._is_revenue_order(row)]
        active_ids = {row["id"] for row in active_orders}
        sold_items = [item for item in items if item.get("order_id") in active_ids]

        return {
            "total_omset": sum(float(row.get("total") or 0) for row in active_orders),
            "total_orders": len(active_orders),
            "total_books_sold": sum(int(item.get("quantity") or 0) for item in sold_items),
            "active_customers": self._repositori.jumlah_pelanggan_aktif(),
            "low_stock_count": self._repositori.jumlah_stok_kritis(),
        }

    def get_sales_timeseries(self, days: int = 30) -> list[dict[str, Any]]:
        since = (store_today() - timedelta(days=days - 1)).isoformat()
        orders = self._repositori.penjualan_sejak(since)

        per_day: dict[str, float] = {}
        for row in orders:
            if not ReportService._is_revenue_order(row):
                continue
            label = str(row.get("created_at", ""))[:10]
            amount = sum(
                float(item.get("price") or 0) * int(item.get("quantity") or 0)
                for item in (row.get("items") or [])
            )
            per_day[label] = per_day.get(label, 0.0) + amount
        ...
```

`get_category_breakdown` dan `get_monthly_reports` hanya berubah di sumber
datanya (`self._repositori.item_berkategori()` dan
`self._repositori.penjualan_sejak(...)`); seluruh aritmetika laporan tetap
sama. Keduanya tidak lagi menyebut nama tabel, kolom, atau relasi PostgREST.

### 2.5 Alur sesudah refactor

```
GET /api/v1/dashboard/summary
  └─ router: service: DashboardSvc (alias di app/api/deps.py)
       └─ DashboardService.get_summary()          # kebijakan
            ├─ self._repositori.pesanan_ringkas()
            ├─ self._repositori.item_ringkas()
            ├─ self._repositori.jumlah_pelanggan_aktif()
            └─ self._repositori.jumlah_stok_kritis()
                 ↑ RepositoriLaporan (ABC)
                 └─ RepositoriLaporanSupabase       # detail
                      └─ supabase_admin.table(...)...
```

Arah dependensi: `DashboardService` → `RepositoriLaporan` ←
`RepositoriLaporanSupabase`. Kebijakan tidak mengimpor adapter; adapter
mengimpor kontrak. Itulah inversi.

Titik komposisi tetap satu, sama seperti sebelumnya:
`dashboard_service = DashboardService()` di akhir modul. Ia merakit adapter
default; layer API mengambilnya lewat `get_dashboard_service()` di
`app/api/deps.py`, dan tes dapat menggantinya lewat konstruktor atau
`app.dependency_overrides`.

### 2.6 Menambah implementasi baru = menambah class

Contoh: laporan dari data in-memory untuk pratinjau, atau adapter ORM saat
jalur SQLAlchemy tersedia. Tidak ada satu baris pun di `DashboardService` yang
disentuh:

```python
class RepositoriLaporanMemori(RepositoriLaporan):
    """Implementasi pengujian: data disiapkan di konstruktor."""

    def __init__(self, pesanan, item, stok_kritis=0, pelanggan=0) -> None:
        self._pesanan = pesanan
        self._item = item
        self._stok_kritis = stok_kritis
        self._pelanggan = pelanggan

    def pesanan_ringkas(self):
        return self._pesanan

    def item_ringkas(self):
        return self._item

    def jumlah_stok_kritis(self):
        return self._stok_kritis

    def jumlah_pelanggan_aktif(self):
        return self._pelanggan

    def penjualan_sejak(self, since):
        return [row for row in self._pesanan if row["created_at"] >= since]

    def item_berkategori(self):
        return self._item
```

`DashboardService(repositori=RepositoriLaporanMemori(...))` langsung bekerja.

### 2.7 Tes yang mengunci inversi

Tes lama tetap lulus tanpa diubah, karena adapter default masih membaca
`supabase_admin` **saat dipanggil** (`tests/test_dashboard.py`):

```python
with patch("app.services.dashboard_service.supabase_admin", build_admin(rows)):
    reports = dashboard_service.get_monthly_reports(months=2)
```

Jalur baru menguji aturan laporan tanpa satu pun `MagicMock` PostgREST
(`tests/test_service_injection.py`):

```python
def test_dashboard_service_uses_an_injected_report_repository():
    """DIP: kebijakan laporan tidak menyentuh PostgREST; data datang dari kontrak."""

    class _Repositori:
        def pesanan_ringkas(self):
            return [
                {"id": "o-1", "status": "paid", "total": 100_000},
                {"id": "o-2", "status": "cancelled", "total": 999_999},
            ]

        def item_ringkas(self):
            return [{"order_id": "o-1", "quantity": 2, "price": 50_000}]

        def jumlah_stok_kritis(self):
            return 3

        def jumlah_pelanggan_aktif(self):
            return 4

        def penjualan_sejak(self, since):
            raise AssertionError("get_summary tidak boleh membaca tren")

        def item_berkategori(self):
            raise AssertionError("get_summary tidak boleh membaca kategori")

    summary = DashboardService(repositori=_Repositori()).get_summary()

    assert summary == {
        "total_omset": 100_000.0,
        "total_orders": 1,
        "total_books_sold": 2,
        "active_customers": 4,
        "low_stock_count": 3,
    }
```

Tes itu membuktikan dua hal sekaligus: aturan "pesanan batal tidak dihitung"
berjalan tanpa database, dan `get_summary` tidak memanggil operasi yang bukan
urusannya. Fake yang hanya mengimplementasikan sebagian method juga sah,
karena kontraknya bisa dipenuhi per kebutuhan — sama seperti `RepositoriBuku`
di inventori.

### 2.8 Hasil pengujian

- `tests/test_dashboard.py`, `tests/test_service_injection.py`,
  `tests/test_oop_contracts.py`, `tests/test_solid_contracts.py`: **65 lulus**.
- Seluruh suite: **569 lulus, 6 gagal**. Enam kegagalan berada di
  `tests/test_marketplaces.py` (adapter demo) dan sudah ada sebelum refactor
  ini — berasal dari perubahan marketplace yang belum selesai di working tree.
- Kontrak API (`GET /api/v1/dashboard/summary`, `/sales-chart`,
  `/categories-chart`, `/reports/monthly`) tidak berubah.

**Yang terbuka:** implementasi baru `RepositoriLaporan` (ORM, cache, in-memory)
tanpa menyentuh `DashboardService`. **Yang tertutup:** empat method laporan,
aturan `cancelled`, perhitungan `growth`, dan persentase kategori.

### 2.9 Peta file

Semua tautan relatif dari `backend/docs/solid/`.

| File | Yang dijelaskan |
|---|---|
| [`app/services/dashboard_service.py`](../../app/services/dashboard_service.py#L40) | `RepositoriLaporan` (L40), `RepositoriLaporanSupabase` (L84), `DashboardService` (L159), `get_summary` (L175), `get_sales_timeseries` (L195), `get_category_breakdown` (L225), `get_monthly_reports` (L259), `dashboard_service` (L322) |
| [`app/services/base.py`](../../app/services/base.py#L247) | `ReportService` (L247) + `_is_revenue_order` (L266) — aturan "pesanan batal bukan penjualan" yang diwarisi |
| [`app/services/inventory_repository.py`](../../app/services/inventory_repository.py#L18) | `RepositoriBuku` (L18) + `RepositoriBukuSupabase` (L32) — pola DIP yang sama, dipakai sebagai pembanding |
| [`app/services/inventory_service.py`](../../app/services/inventory_service.py#L159) | `PenyesuaianStokService` (L159) menerima `RepositoriBuku`; `StokKritisService` (L201) + `AMBANG_STOK_KRITIS` (L205) — sumber konstanta ambang yang masih terpisah |
| [`app/services/payment_service.py`](../../app/services/payment_service.py#L99) | `PaymentService` (L99) — contoh lain service yang menerima repository |
| [`app/services/payment_repository.py`](../../app/services/payment_repository.py#L31) | `PaymentRepository` (L31) |
| [`app/api/deps.py`](../../app/api/deps.py#L64) | `get_dashboard_service` (L64) + alias `DashboardSvc` (L80) — titik suntik layer API |
| [`app/api/v1/dashboard.py`](../../app/api/v1/dashboard.py#L24) | Empat endpoint: `/summary` (L24), `/sales-chart` (L37), `/categories-chart` (L51), `/reports/monthly` (L64) |
| [`tests/test_service_injection.py`](../../tests/test_service_injection.py#L54) | `test_dashboard_service_uses_an_injected_report_repository` — aturan laporan tanpa PostgREST |
| [`tests/test_dashboard.py`](../../tests/test_dashboard.py#L50) | `test_monthly_reports_are_derived_from_real_orders` (L50); tes lama mem-patch `supabase_admin` (L64 dst.) dan tetap lulus lewat adapter default |

### 2.10 Yang belum ditangani

- `client=` dipertahankan demi kompatibilitas. Pemanggil baru sebaiknya
  memakai `repositori=`; `client` hanya diteruskan ke adapter.
- Ambang stok kritis masih berupa dua konstanta terpisah:
  `_LOW_STOCK_THRESHOLD` di modul ini dan `StokKritisService.AMBANG_STOK_KRITIS`
  di `app/services/inventory_service.py`. Keduanya bernilai 5; menyatukannya
  butuh kontrak bersama, di luar refactor ini.
- `penjualan_sejak` mengirim kolom superset untuk dua pemakai. Bila biaya query
  tren penjualan menjadi masalah, tambahkan method khusus di kontrak — bukan
  mengembalikan rantai query ke `DashboardService`.

Bandingkan dengan pola DIP di `PenyesuaianStokService`:
`RepositoriBuku` (`app/services/inventory_repository.py`) memisahkan aturan
stok dari tabel `books`, dan tes memakai `RepositoriBukuMemori`. Di sini pola
yang sama diterapkan pada laporan: `RepositoriLaporan` memisahkan aturan
laporan dari empat tabel, dan tes memakai repositori in-memory.
