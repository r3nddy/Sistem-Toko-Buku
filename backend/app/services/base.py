"""Kontrak dasar service — rumah bagi *abstraction* dan *inheritance*.

Modul ini sengaja ada supaya pilar OOP "abstraction" dan "inheritance" punya
tempat mendarat yang eksplisit, bukan hanya "kesamaan nama method". Isinya
kumpulan *abstract base class* (ABC) yang benar-benar dipakai implementasi
konkret, jadi ABC di sini bukan wadah kosong:

1. **State bersama** — nama tabel disimpan sebagai atribut instance **private**
   (name-mangled). Karena ada state, method di sini adalah *instance method*
   yang benar-benar memakai `self`, bukan `@staticmethod` yang hanya kebetulan
   berkelompok.
2. **Kerangka CRUD bersama** — `get_all`/`create`/`update`/`delete`/`get_by_id`
   ditulis **satu kali**. Sebelumnya method itu digandakan antara
   `category_service.py` dan `promo_service.py`.
3. **Tiga method abstract** — `_client`, `_order_clause`, dan `_serialize`.
   Ketiganya *harus* berbeda per tabel, sehingga subclass **wajib** mengisinya;
   Python menolak meng-instansiasi subclass yang belum melengkapinya.
   `get_by_id` **tidak** abstract: kontraknya sama untuk semua tabel
   (`None` bila tidak ada), jadi menuliskannya di induk mencegah subclass
   diam-diam mengubah perilaku (LSP).

Alasan desain yang perlu disebut saat presentasi: kita **tidak** memaksakan
seluruh service masuk ke hierarki ini. `OrderService`, `CartService`,
`DashboardService`, dan `InventoryService` sengaja tetap class mandiri karena
mereka bukan CRUD satu tabel — memaksakannya menuntut `get_all`/`delete` yang
tidak bermakna (lihat `app/services/__init__.py`).

Kontrak lain di modul ini mengikuti pembagian yang sama:

- `BookRepository` — baca katalog buku, dua implementasi (ORM + PostgREST).
- `BacaSumberMarketplace` / `KelolaSumberMarketplace` — sumber harga marketplace
  (dibaca pembanding, dikelola endpoint admin), satu implementasi ORM.
- `MarketplacePriceRepository` — riwayat harga marketplace: `BacaSnapshotHarga`
  (baca) + `TambahSnapshotHarga` (tambah, append-only).
- `ReportService` — agregasi lintas tabel untuk dashboard.
"""

from abc import ABC, abstractmethod
from collections.abc import Callable
from typing import Any, Protocol
from uuid import UUID

from app.services.repositori_tabel import RepositoriTabel


class SupabaseTableService(ABC):
    """Kerangka CRUD generik untuk satu tabel Supabase lewat PostgREST.

    Subclass menyediakan nama tabel plus tiga implementasi yang khas tabelnya
    (`_client`, `_order_clause`, `_serialize`). Sisanya diwarisi apa adanya.
    """

    #: Nama tabel di Supabase. Wajib diisi subclass.
    TABLE: str = ""

    #: Kolom yang dipilih pada operasi baca. `"*"` berarti seluruh kolom.
    COLUMNS: str = "*"

    #: Pesan `ValueError` ketika `create` tidak mengembalikan baris apa pun.
    CREATE_FAILED_MESSAGE: str = "Data gagal dibuat."

    jenis_repositori: Callable[[Callable[[], Any]], RepositoriTabel]

    def __init__(self, repositori: RepositoriTabel | None = None) -> None:
        # State instance — inilah alasan method di class ini bukan @staticmethod.
        # Disimpan *private* (name-mangled jadi `_SupabaseTableService__table_name`)
        # supaya subclass tidak bisa menimpanya diam-diam dan merusak invariant
        # "satu service = satu tabel".
        self.__table_name = self.TABLE
        self._repositori = repositori if repositori is not None else self.jenis_repositori(self._table)

    @property
    def table_name(self) -> str:
        """Nama tabel yang dilayani service ini (read-only).

        Satu-satunya pintu membaca `__table_name` yang private. Tanpa setter,
        jadi pihak luar tidak bisa memindahkan service ke tabel lain.
        """
        return self.__table_name

    # ------------------------------------------------------------------
    # Method abstract — implementasinya WAJIB berbeda per tabel.
    # ------------------------------------------------------------------

    @abstractmethod
    def _client(self) -> Any:
        """Klien PostgREST yang dipakai service ini.

        Wajib abstract, dan **bukan** cukup disimpan sekali di `__init__`:
        masing-masing modul service mengimpor `supabase_admin` ke namespace-nya
        sendiri, dan pengujian mengganti nilai itu per modul
        (`patch("app.services.promo_service.supabase_admin")`). Karena itu
        tiap subclass harus membacanya dari modulnya sendiri **saat dipanggil**.
        """
        raise NotImplementedError

    @abstractmethod
    def _order_clause(self) -> tuple[str, bool]:
        """Urutan `get_all` sebagai `(nama_kolom, menurun?)`.

        Wajib abstract karena tiap tabel punya urutan alami sendiri:
        `categories` menurut `name`, `promos` menurut `created_at` menurun.
        Tidak ada default yang masuk akal untuk keduanya.
        """
        raise NotImplementedError

    @abstractmethod
    def _serialize(self, row: dict[str, Any]) -> dict[str, Any]:
        """Ubah satu baris mentah PostgREST menjadi bentuk respons.

        Wajib abstract karena `promos` perlu mengubah numeric-as-string menjadi
        angka **dan** menambahkan `status` turunan, sedangkan `categories`
        mengembalikan baris apa adanya.
        """
        raise NotImplementedError

    def get_by_id(self, identitas: str) -> dict[str, Any] | None:
        """Ambil satu baris; `None` bila tidak ada, untuk **semua** subclass.

        Dulu abstract karena `categories` melempar error dan `promos`
        mengembalikan `None`. Kontrak repo sekarang seragam (`ambil` →
        `None`), sehingga kerangka ini bisa ditulis sekali tanpa
        memaksa subclass menawarkan perilaku yang berbeda.
        """
        row = self._repositori.ambil(self.COLUMNS, identitas)
        return self._serialize(row) if row is not None else None

    # ------------------------------------------------------------------
    # Method konkret — diwarisi apa adanya oleh subclass.
    # ------------------------------------------------------------------

    def _table(self) -> Any:
        """Query builder PostgREST untuk tabel ini (protected).

        Pintu tunggal ke tabel: semua operasi lewat sini, bukan memanggil
        `supabase_admin.table(...)` berulang-ulang.
        """
        return self._client().table(self.table_name)

    def get_all(self) -> list[dict[str, Any]]:
        """Daftar seluruh baris, terurut dan terserialisasi sesuai subclass."""
        column, desc = self._order_clause()
        rows = self._repositori.daftar(self.COLUMNS, column, desc)
        return [self._serialize(row) for row in rows]

    def create(self, payload: Any) -> dict[str, Any]:
        """Sisipkan satu baris dari payload Pydantic, kembalikan baris terserialisasi."""
        rows = self._repositori.tambah(payload.model_dump(mode="json"))
        if not rows:
            raise ValueError(self.CREATE_FAILED_MESSAGE)
        return self._serialize(rows[0])

    def update(self, identitas: str, payload: Any) -> dict[str, Any]:
        """Terapkan perubahan parsial, kembalikan baris baru.

        Subclass boleh meng-override dan memanggil `super().update(...)` untuk
        menambah validasi — lihat `PromoService.update`.

        Nama parameter `identitas` disamakan dengan kontrak `LayananTabel`
        (LSP): pemanggil yang memegang kontrak bisa memakai keyword di
        implementasi mana pun.
        """
        changes = payload.model_dump(mode="json", exclude_unset=True)
        return self._serialize(self._repositori.ubah(identitas, changes))

    def delete(self, identitas: str) -> None:
        """Hapus satu baris, setelah menjalankan hook `_before_delete()`.

        Ini *template method*: kerangka hapus ada di induk, sementara langkah
        tambahan dititipkan lewat hook — lihat `PromoService._before_delete`.
        """
        self._before_delete(identitas)
        self._repositori.hapus(identitas)

    # ------------------------------------------------------------------
    # Hook (protected, default no-op) — titik ekstensi tanpa mengubah kerangka.
    # ------------------------------------------------------------------

    def _before_delete(self, identitas: str) -> None:
        """Dijalankan `delete()` sebelum baris dihapus. Default: tidak melakukan apa-apa."""
        return


class BookReader(Protocol):
    """Kontrak baca katalog jalur **async** (SQLAlchemy).

    Dua jalur baca tidak bisa berbagi satu kontrak: `OrmBookRepository` memakai
    `AsyncSession` (method `async`), sedangkan `RestBookRepository` memakai klien
    `supabase` yang sinkron. Memaksakan satu signature bersama membuat typing
    salah untuk salah satunya — persis kesalahan yang dulu ada di sini, ketika
    ABC mendeklarasikan `get()` sinkron sementara implementasi ORM-nya `async`.

    Karena itu kontrak dipisah per model eksekusi. Pemanggil memilih jalur
    eksplisit (`load_book_for_read` memilih keduanya dengan urutan fallback),
    bukan menukar objek dengan tipe yang sama.
    """

    async def get(self, book_id: UUID) -> dict[str, Any] | None:
        """Satu buku sebagai dict; `None` bila barisnya tidak ada."""
        ...

    async def list_page(
        self, page: int, page_size: int, q: str | None
    ) -> tuple[list[dict[str, Any]], int]:
        """Satu halaman buku (dict) beserta total baris."""
        ...


class BookFallbackReader(Protocol):
    """Kontrak baca katalog jalur **sinkron** (PostgREST) — hanya untuk fallback."""

    def get(self, book_id: UUID) -> dict[str, Any] | None:
        """Satu buku sebagai dict; `None` bila barisnya tidak ada."""
        ...

    def list_page(
        self, page: int, page_size: int, q: str | None
    ) -> tuple[list[dict[str, Any]], int]:
        """Satu halaman buku (dict) beserta total baris."""
        ...


class BookRepository:
    """Rumah util pencarian yang dipakai kedua jalur baca.

    Bukan kontrak substitusi — lihat `BookReader`/`BookFallbackReader` untuk
    itu. Kelas ini hanya menyimpan `_search_term()` yang sebelumnya digandakan
    di kedua implementasi: satu tempat untuk aturan "kapan kata kunci dianggap
    kosong".
    """

    @staticmethod
    def _search_term(q: str | None) -> str | None:
        """Kata kunci pencarian yang sudah dirapikan, atau `None` bila kosong.

        Sebelumnya logika «kalau `q` kosong, jangan pasang filter» ini ditulis
        dua kali — sekali sebagai `_search_filters` (SQLAlchemy) dan sekali
        sebagai `if q and q.strip()` inline (PostgREST). Kini keduanya memanggil
        satu tempat ini.
        """
        if not q:
            return None
        term = q.strip()
        return term or None


class ReportService(ABC):
    """Kontrak service agregasi baca-saja (laporan).

    Berbeda dari `SupabaseTableService` yang melayani CRUD satu tabel, service
    di sini **menghitung** lintas tabel: pesanan batal tidak boleh ikut terhitung,
    dan `cancelled` adalah satu-satunya nilai status yang dikenali database live
    (`orders_status_check`). Aturan itu ditulis sekali di sini, bukan diulang di
    tiap method laporan.
    """

    #: Status pesanan yang tidak pernah dihitung sebagai penjualan.
    EXCLUDED_STATUS = "cancelled"

    @abstractmethod
    def get_summary(self) -> Any:
        """Angka KPI utama untuk kartu ringkasan dashboard."""
        raise NotImplementedError

    @staticmethod
    def _is_revenue_order(row: dict[str, Any]) -> bool:
        """Apakah satu baris pesanan ikut dihitung sebagai penjualan."""
        return row.get("status") != ReportService.EXCLUDED_STATUS


class BacaSumberMarketplace(ABC):
    """ISP: operasi baca yang dibutuhkan pembanding harga (tabel `marketplace_sources`).

    Pembanding harga hanya *membaca* sumber; ia tidak pernah membuat, mengubah,
    atau menghapusnya. Dulu kontraknya satu ABC berisi enam method, sehingga
    service yang cuma membaca tetap menuntut kemampuan tulis dari setiap
    implementasi dan fake.
    """

    @abstractmethod
    async def list_for_book(self, book_id: UUID, *, only_active: bool = False) -> list[Any]:
        """Semua sumber milik satu buku; `only_active` menyaring yang dimatikan admin."""
        raise NotImplementedError


class KelolaSumberMarketplace(BacaSumberMarketplace):
    """ISP: operasi tulis sumber, hanya untuk endpoint admin.

    Mewarisi `list_for_book` karena endpoint admin memang menampilkan daftar
    sebelum mengubah. Method baca-satu (`get`) tidak ada di kontrak: ia hanya
    dipakai internal implementasi ORM (`update`/`delete`), jadi bukan janji
    yang harus dipenuhi setiap implementasi.
    """

    @abstractmethod
    async def create(self, payload: Any) -> Any:
        """Simpan sumber baru dan kembalikan barisnya."""
        raise NotImplementedError

    @abstractmethod
    async def update(self, source_id: UUID, payload: Any) -> Any | None:
        """Terapkan patch parsial; `None` bila sumbernya tidak ada."""
        raise NotImplementedError

    @abstractmethod
    async def create_many_if_absent(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Sisipkan sumber yang belum ada; kembalikan hanya yang baru dibuat.

        Idempoten: pasangan `(book_id, marketplace)` yang sudah terdaftar
        dilewati lewat aturan unik database, sehingga pemanggilan berulang
        dengan payload yang sama tidak menambah baris apa pun.
        """
        raise NotImplementedError

    @abstractmethod
    async def delete(self, source_id: UUID) -> bool:
        """Hapus satu sumber; `False` bila tidak ada yang terhapus."""
        raise NotImplementedError


class BacaSnapshotHarga(ABC):
    """ISP: operasi baca riwayat harga (tabel `marketplace_prices`)."""

    @abstractmethod
    async def latest_for_book(self, book_id: UUID) -> list[Any]:
        """Snapshot terbaru per marketplace untuk satu buku."""
        raise NotImplementedError

    @abstractmethod
    async def history_for_book(self, book_id: UUID, *, limit: int = 60) -> list[Any]:
        """Riwayat harga satu buku, terbaru lebih dulu, dibatasi `limit` baris."""
        raise NotImplementedError


class TambahSnapshotHarga(ABC):
    """ISP: satu-satunya cara menulis riwayat — append, tidak pernah menimpa.

    Tidak ada `update` dengan sengaja: menimpa baris lama akan menghapus
    riwayat, padahal riwayat itulah yang membuat tren harga mungkin.
    """

    @abstractmethod
    async def add_snapshots(self, payloads: list[Any]) -> list[Any]:
        """Sisipkan banyak titik harga dalam satu round trip; urutan dipertahankan.

        Ada agar satu perbandingan tidak memicu satu perjalanan database per
        marketplace — sumber utama lambatnya modal perbandingan harga.
        """
        raise NotImplementedError


class MarketplacePriceRepository(BacaSnapshotHarga, TambahSnapshotHarga):
    """Kontrak gabungan untuk pembanding harga: ia membaca cache **dan** menulis
    snapshot baru. Pemanggil yang hanya membaca cukup meminta `BacaSnapshotHarga`."""
