# ISP pada kontrak marketplace: sumber & snapshot harga

Dokumen ini terdiri dari dua bagian:

1. **Konsep dan masalah** — konsep ISP, kontrak `MarketplaceSourceRepository` /
   `MarketplacePriceRepository` sebelum refactor
   (lihat `git show HEAD:backend/app/services/base.py`), dan kenapa satu ABC
   lebar memaksa pemanggil menyediakan operasi yang tidak pernah ia pakai.
2. **Solusi refactoring** — kontrak sempit per operasi sesudah refactor
   (OOP, `ABC` + `@abstractmethod`), dependency FastAPI per kontrak, dan tes
   yang mengunci batasnya.

---

## 1. Konsep dan masalah: sebelum refactoring

**I — Interface Segregation Principle:** pemanggil tidak boleh dipaksa
bergantung pada method yang tidak ia pakai. Kontrak yang lebar membuat setiap
implementasi (termasuk fake di tes) menulis method yang bukan urusannya, dan
membuat dua pemakai dengan kebutuhan berbeda — pembanding harga yang cuma
membaca, dan endpoint admin yang menulis — bergantung pada satu janji yang sama.

Titik ujinya sederhana: *berapa banyak method yang harus ditulis ulang oleh
implementasi palsu yang hanya memakai satu operasi?*

Sebelum refactor, [`app/services/base.py`](../../app/services/base.py) memuat dua
ABC lebar (versi lamanya: `git show HEAD:backend/app/services/base.py`). Yang
pertama mencampur baca dan tulis sumber:

```python
class MarketplaceSourceRepository(ABC):
    """Kontrak penyimpanan *sumber* harga marketplace (tabel `marketplace_sources`)."""

    @abstractmethod
    async def list_for_book(self, book_id: UUID, *, only_active: bool = False) -> list[Any]:
        """Semua sumber milik satu buku; `only_active` menyaring yang dimatikan admin."""
        raise NotImplementedError

    @abstractmethod
    async def get(self, source_id: UUID) -> Any | None:
        """Satu sumber; `None` bila tidak ada."""
        raise NotImplementedError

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
        """Sisipkan sumber yang belum ada; kembalikan hanya yang baru dibuat."""
        raise NotImplementedError

    @abstractmethod
    async def delete(self, source_id: UUID) -> bool:
        """Hapus satu sumber; `False` bila tidak ada yang terhapus."""
        raise NotImplementedError
```

Yang kedua menggabungkan baca riwayat dengan dua cara menulis snapshot:

```python
class MarketplacePriceRepository(ABC):
    """Kontrak penyimpanan *hasil* harga marketplace (tabel `marketplace_prices`)."""

    @abstractmethod
    async def latest_for_book(self, book_id: UUID) -> list[Any]: ...

    @abstractmethod
    async def history_for_book(self, book_id: UUID, *, limit: int = 60) -> list[Any]: ...

    @abstractmethod
    async def add_snapshot(self, payload: Any) -> Any: ...

    @abstractmethod
    async def add_snapshots(self, payloads: list[Any]) -> list[Any]: ...
```

Service orkestrasi ([`MarketplaceComparisonService`](../../app/services/marketplace/service.py#L142))
menerima keduanya bertipe `Any` dan mempublikasikan sumber sebagai properti agar
router admin bisa menulis lewat service pembanding harga:

```python
class MarketplaceComparisonService:
    def __init__(self, source_repo: Any, price_repo: Any, *, ...) -> None:
        self._sources = source_repo
        self._prices = price_repo

    @property
    def sources(self) -> Any:
        """Repository `marketplace_sources` milik permintaan ini."""
        return self._sources
```

Dan setiap endpoint admin
([`app/api/v1/marketplaces.py`](../../app/api/v1/marketplaces.py#L226)) bergantung
pada service itu, bukan pada operasi yang ia panggil:

```python
async def create_marketplace_source(
    payload: MarketplaceSourceCreate,
    current_user: Annotated[UserPayload, Depends(require_admin)],
    service: Annotated[MarketplaceComparisonService, Depends(comparison_service)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ApiResponse[MarketplaceSourceRead]:
    ...
    existing = await service.sources.list_for_book(payload.book_id)
    ...
    source = await service.sources.create(payload)
```

**Masalahnya:**

1. **Pembaca dipaksa bisa menulis.** `compare_book` hanya memanggil
   `list_for_book`, tetapi setiap implementasi sumber — termasuk
   [`FakeSourceRepository`](../../tests/test_marketplaces.py#L121) di
   `tests/test_marketplaces.py` — harus menulis `create`, `update`,
   `create_many_if_absent`, dan `delete` yang tidak pernah disentuh jalur baca.
   Kontrak lebar itu juga membuat fake "baca saja" tidak sah, padahal itulah
   yang sebenarnya diuji.
2. **Dua pemakai, satu dependency.** Pembanding harga (pelanggan) dan
   pengelolaan sumber (admin) memakai objek yang sama. Endpoint admin menembus
   `service.sources` untuk menulis, sehingga dependency `comparison_service`
   selalu menyusun `OrmMarketplacePriceRepository` yang tidak dipakai endpoint
   itu. Mengganti cara penyimpanan harga ikut menyentuh endpoint sumber.
3. **`get` adalah janji yang tidak ada pemakainya di luar ORM.** Ia hanya
   dipanggil internal `OrmMarketplaceSourceRepository.update`/`delete`. Sebagai
   method abstract, ia memaksa setiap implementasi dan fake menyediakannya,
   padahal tidak ada pemanggil yang memegang kontrak dan memakai `get`.
4. **Dua method untuk satu perilaku.** `add_snapshot` hanyalah
   `add_snapshots([payload])[0]`, dan tidak ada satu pun pemanggil produksi —
   `compare_book` selalu memakai `add_snapshots`. Setiap implementasi harga
   menulis dua method demi satu operasi. Fake di tes
   ([`FakePriceRepository`](../../tests/test_marketplaces.py#L173)) bahkan
   menyusun `add_snapshots` sebagai loop `await self.add_snapshot(...)`, jadi
   method sempit itu hanya menambah lapisan tanpa menambah perilaku.
5. **`Any` menyembunyikan pelanggaran.** Karena konstruktor dan `build_service`
   bertipe `Any`, tidak ada yang memberi tahu saat sebuah implementasi berhenti
   memenuhi operasi yang dipanggil service. Kesalahan baru terlihat sebagai
   `AttributeError` saat runtime, bukan saat tipe dibaca.

Kelas masalah yang sama sudah dikenali di modul inventori: satu ABC
`InventoryService` berisi tiga operasi membuat setiap service menulis
`raise NotImplementedError` untuk dua method yang bukan urusannya. Di sana ISP
memecahnya per operasi
([`BacaRiwayatStok`](../../app/services/inventory_service.py#L76),
[`SesuaikanStok`](../../app/services/inventory_service.py#L90),
[`BacaStokKritis`](../../app/services/inventory_service.py#L99));
di marketplace, pemecahannya per **kelompok operasi** pada dua tabel.

Catatan: [`LayananKategori`](../../app/services/kontrak_tabel.py#L39) di
`app/services/kontrak_tabel.py` sudah memakai pola ini lebih dulu — `LayananTabel`
memuat CRUD dasar, dan hanya router kategori yang meminta kontrak turunan berisi
`get_by_id`/`update_checked`/`delete_checked`. Dokumen ini menerapkan pola yang
sama pada repository marketplace.

---

## 2. Solusi refactoring: sesudah ISP

**Prinsipnya:** satu kontrak per kelompok pemakai. Pembanding harga meminta
kontrak baca; endpoint admin meminta kontrak kelola; penulis riwayat meminta
kontrak tambah-snapshot. Kontrak gabungan hanya dipakai di tempat yang benar-benar
butuh keduanya, dan tidak ada lagi method yang wajib ditulis tanpa pemanggil.

### 2.1 Langkah refactoring

Sebelum refactor, ada dua ABC lebar dan satu jalur akses tidak langsung lewat
`service.sources`. Refactor memecahnya berurutan:

| # | Bagian lama | Menjadi | Alasan dipisah |
|---|---|---|---|
| 1 | `MarketplaceSourceRepository` (6 method) | `BacaSumberMarketplace` (`list_for_book`) + `KelolaSumberMarketplace` (warisi baca + `create`, `update`, `create_many_if_absent`, `delete`) | Pembanding harga cukup baca; admin butuh tulis. |
| 2 | `get` di kontrak sumber | Tetap ada di `OrmMarketplaceSourceRepository`, tapi **bukan** anggota kontrak (tidak `@abstractmethod`) | Hanya dipakai internal `update`/`delete`; tidak ada pemanggil yang memegang kontrak lalu memakai `get`. |
| 3 | `MarketplacePriceRepository` (4 method) | `BacaSnapshotHarga` (`latest_for_book`, `history_for_book`) + `TambahSnapshotHarga` (`add_snapshots`) + `MarketplacePriceRepository` sebagai gabungan | Riwayat dibaca tanpa kemampuan menulis; penulisan tetap append-only. |
| 4 | `add_snapshot` (pembungkus satu baris) | Dihapus dari kontrak, implementasi ORM, dan fake tes | Nol pemanggil produksi; satu perilaku = satu method. |
| 5 | `service.sources` + endpoint admin lewat `comparison_service` | Dependency `sumber_marketplace` → `KelolaSumberMarketplace`, alias `SumberMarketplace` | Router admin bergantung pada operasi yang ia panggil, bukan service pembanding. |
| 6 | `source_repo: Any`, `price_repo: Any` | `BacaSumberMarketplace`, `MarketplacePriceRepository` | Tipe sekarang memaksa implementasi memenuhi operasi yang dipakai. |

Baris 5 adalah inti ISP di layer API: dulu satu dependency melayani dua peran,
sekarang ada dua dependency — `comparison_service` untuk pelanggan, dan
`sumber_marketplace` untuk admin. `compare_marketplace_prices` tetap satu-satunya
pemakai `comparison_service`.

#### Peta kontrak sesudah refactor

| Kontrak | Method | Pemakai | Implementasi |
|---|---|---|---|
| `BacaSumberMarketplace` | `list_for_book` | `MarketplaceComparisonService.compare_book` | `OrmMarketplaceSourceRepository` (via turunan) |
| `KelolaSumberMarketplace` | baca + `create`, `update`, `create_many_if_absent`, `delete` | Endpoint admin sumber | `OrmMarketplaceSourceRepository` |
| `BacaSnapshotHarga` | `latest_for_book`, `history_for_book` | `compare_book`, `_history` | `OrmMarketplacePriceRepository` (via turunan) |
| `TambahSnapshotHarga` | `add_snapshots` | `compare_book` (satu batch per perbandingan) | `OrmMarketplacePriceRepository` (via turunan) |
| `MarketplacePriceRepository` | gabungan baca + tambah | `MarketplaceComparisonService.__init__` | `OrmMarketplacePriceRepository` |

`KelolaSumberMarketplace` mewarisi `BacaSumberMarketplace` karena endpoint admin
memang menampilkan daftar sebelum mengubah, sehingga pemisahannya bukan
"baca vs tulis" yang kaku, melainkan **"operasi yang dipakai peran"**.

### 2.2 `base.py` — kontrak per operasi

Sumber: [`app/services/base.py`](../../app/services/base.py#L271)
(`BacaSumberMarketplace` L271, `KelolaSumberMarketplace` L286,
`BacaSnapshotHarga` L321, `TambahSnapshotHarga` L335,
`MarketplacePriceRepository` L352).

```python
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
```

Kontrak gabungan sengaja **tidak** dibuat untuk sumber. Dulu ada
`MarketplaceSourceRepository` yang menggabungkan semuanya; sekarang nama itu
hilang. Pemakai yang butuh tulis memakai `KelolaSumberMarketplace` (sudah
mencakup baca), dan `OrmMarketplaceSourceRepository` adalah satu-satunya
implementasinya.

### 2.3 `marketplace_repository.py` — implementasi tetap satu class

Sumber: [`app/services/marketplace_repository.py`](../../app/services/marketplace_repository.py#L52)
(`OrmMarketplaceSourceRepository` L52, `get` L67,
`OrmMarketplacePriceRepository` L129).

```python
class OrmMarketplaceSourceRepository(KelolaSumberMarketplace):
    """Sumber harga marketplace lewat `AsyncSession` milik permintaan."""
    ...
    async def get(self, source_id: UUID) -> Any | None:
        """Satu sumber berdasarkan id, atau `None`."""
        return await self._db.get(MarketplaceSource, source_id)


class OrmMarketplacePriceRepository(MarketplacePriceRepository):
    """Snapshot harga marketplace lewat `AsyncSession` milik permintaan."""
    ...
```

Implementasi tidak dipecah menjadi dua class. ISP mengatur **kontrak yang
dilihat pemanggil**, bukan jumlah class konkret: satu class boleh memenuhi
beberapa kontrak sempit, dan pemanggil tetap hanya melihat yang ia minta.

### 2.4 `service.py` — konstruktor bertipe kontrak sempit

Sumber: [`app/services/marketplace/service.py`](../../app/services/marketplace/service.py#L142)
(`MarketplaceComparisonService` L142, `__init__` L150, `build_service` L545).

```python
class MarketplaceComparisonService:
    def __init__(
        self,
        source_repo: BacaSumberMarketplace,
        price_repo: MarketplacePriceRepository,
        *,
        ...
    ) -> None:
        self._sources = source_repo
        self._prices = price_repo
```

Properti `sources` dihapus. Pembanding harga tidak punya alasan mempublikasikan
jalur tulis sumber, dan router admin kini mendapatkannya dari dependency sendiri.

```python
def build_service(
    source_repo: BacaSumberMarketplace,
    price_repo: MarketplacePriceRepository,
    **kwargs: Any,
) -> MarketplaceComparisonService:
    """Bangun service untuk satu permintaan — **titik suntik** pengujian."""
    return MarketplaceComparisonService(source_repo, price_repo, **kwargs)
```

### 2.5 `marketplaces.py` — dua dependency, dua peran

Sumber: [`app/api/v1/marketplaces.py`](../../app/api/v1/marketplaces.py#L70)
(`comparison_service` L70, `sumber_marketplace` L82, alias `SumberMarketplace`
L92, endpoint admin L171–L285).

```python
def comparison_service(db: Annotated[AsyncSession, Depends(get_db)]) -> MarketplaceComparisonService:
    """Service perbandingan harga dengan repository yang terikat sesi permintaan.

    Inilah satu-satunya tempat repository nyata disusun; pengujian meng-override
    dependency ini untuk menyuntikkan repository palsu — tanpa database.
    """
    return build_service(
        OrmMarketplaceSourceRepository(db),
        OrmMarketplacePriceRepository(db),
    )


def sumber_marketplace(db: Annotated[AsyncSession, Depends(get_db)]) -> KelolaSumberMarketplace:
    """Kontrak **kelola** sumber, terpisah dari pembanding harga (ISP).

    Pembanding harga hanya butuh membaca sumber; endpoint admin butuh
    membuat/mengubah/menghapus. Dua dependency terpisah membuat masing-masing
    pemanggil bergantung hanya pada operasi yang benar-benar dipanggilnya.
    """
    return OrmMarketplaceSourceRepository(db)


SumberMarketplace = Annotated[KelolaSumberMarketplace, Depends(sumber_marketplace)]
```

Endpoint admin sekarang memakai alias kontrak, bukan service konkret:

```python
@router.post("/marketplace-sources", status_code=status.HTTP_201_CREATED)
async def create_marketplace_source(
    payload: MarketplaceSourceCreate,
    current_user: Annotated[UserPayload, Depends(require_admin)],
    sumber: SumberMarketplace,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ApiResponse[MarketplaceSourceRead]:
    """Tambah satu sumber (link produk atau kata kunci) untuk sebuah buku."""
    await _ensure_book_exists(payload.book_id, db)
    existing = await sumber.list_for_book(payload.book_id)
    if any(source.marketplace == payload.marketplace for source in existing):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"{marketplace_label(payload.marketplace)} sudah terdaftar untuk buku ini.",
        )
    source = await sumber.create(payload)
    await db.commit()
    ...
```

Lima endpoint sumber (`seed`, `list`, `create`, `update`, `delete`) memakai
`sumber: SumberMarketplace`. `compare_marketplace_prices` tetap memakai
`service: Annotated[MarketplaceComparisonService, Depends(comparison_service)]`.

### 2.6 Alur sesudah refactor

```
GET  /api/v1/books/{id}/marketplace-prices
  └─ router: service: MarketplaceComparisonService (comparison_service)
       └─ compare_book()
            ├─ self._sources.list_for_book(...)   # BacaSumberMarketplace
            ├─ self._prices.latest_for_book(...)  # BacaSnapshotHarga
            └─ self._prices.add_snapshots(...)    # TambahSnapshotHarga

POST /api/v1/marketplace-sources
  └─ router: sumber: KelolaSumberMarketplace (sumber_marketplace)
       ├─ sumber.list_for_book(book_id)
       └─ sumber.create(payload)
```

Dua jalur tidak lagi berbagi satu dependency, dan masing-masing hanya menyentuh
kontrak yang ia butuhkan.

### 2.7 Tes yang mengunci batas kontrak

`tests/test_isp_kontrak_marketplace.py`
([sumber](../../tests/test_isp_kontrak_marketplace.py#L19)) membuktikan
pemisahannya, bukan hanya memanggilnya:

```python
def test_reader_contract_has_no_write_methods():
    """Pembanding harga tidak boleh dipaksa menyediakan `create`/`delete`."""
    baca = set(dir(BacaSumberMarketplace))
    for method in ("create", "update", "delete", "create_many_if_absent", "get"):
        assert method not in baca


def test_admin_contract_extends_reader_with_writes():
    """Admin butuh baca + tulis; keduanya ada di satu kontrak sempit."""
    assert issubclass(KelolaSumberMarketplace, BacaSumberMarketplace)
    for method in ("create", "update", "delete", "create_many_if_absent"):
        assert hasattr(KelolaSumberMarketplace, method)


def test_snapshot_read_and_append_are_separate_contracts():
    """Riwayat dibaca tanpa membawa kemampuan menulis snapshot."""
    assert not hasattr(BacaSnapshotHarga, "add_snapshots")
    assert not hasattr(TambahSnapshotHarga, "latest_for_book")
    assert issubclass(MarketplacePriceRepository, BacaSnapshotHarga)
    assert issubclass(MarketplacePriceRepository, TambahSnapshotHarga)


def test_fake_satisfies_only_the_read_contract():
    """Kelas yang hanya mengimplementasikan baca tetap sah sebagai kontraknya."""

    class FakeBaca(BacaSumberMarketplace):
        async def list_for_book(self, book_id, *, only_active=False):
            return []

    assert isinstance(FakeBaca(), BacaSumberMarketplace)
    assert not isinstance(FakeBaca(), KelolaSumberMarketplace)
```

Tes terakhir adalah bukti ISP yang paling langsung: implementasi yang hanya
menulis satu method **sah** sebagai `BacaSumberMarketplace`, dan **tidak** bisa
dipakai di tempat yang meminta `KelolaSumberMarketplace`. Sebelum refactor, fake
seperti itu tidak mungkin — enam method wajib ditulis.

Endpoint admin di `tests/test_marketplaces.py`
([`test_admin_can_create_source_and_duplicate_is_rejected`](../../tests/test_marketplaces.py#L1035))
juga di-override lewat kontrak sempitnya, bukan lewat service pembanding:

```python
app.dependency_overrides[require_admin] = lambda: UserPayload(
    id="admin-1", email="admin@example.test", role="admin"
)
# Endpoint admin bergantung pada kontrak `KelolaSumberMarketplace` (ISP),
# bukan pada pembanding harga yang hanya membaca sumber.
app.dependency_overrides[sumber_marketplace] = lambda: source_repo
app.dependency_overrides[get_db] = lambda: FakeSession()
```

Fake harga juga menyusut ke satu method tulis, sesuai kontraknya:

```python
class FakePriceRepository:
    ...
    async def add_snapshots(self, payloads):
        added = []
        for payload in payloads:
            self.added.append(payload)
            row = FakePrice(payload["marketplace"], payload["price"], NOW)
            self.rows.append(row)
            added.append(row)
        return added
```

### 2.8 Hasil pengujian

Seluruh suite saat dokumen ini ditulis: **570 lulus, 6 gagal**. Enam kegagalan
berada di `tests/test_marketplaces.py` (adapter demo) dan sudah ada sebelum
refactor ini — berasal dari perubahan marketplace yang belum selesai di working
tree, bukan dari pemisahan kontrak. `tests/test_isp_kontrak_marketplace.py`: 4
lulus. Kontrak API (`GET /books/{id}/marketplace-prices`,
`/marketplace-sources`, `POST /marketplace-sources/seed`) tidak berubah.

**Yang tertutup untuk modifikasi:** `compare_book`, `_history`, kelima endpoint
sumber, `OrmMarketplacePriceRepository`. **Yang terbuka untuk ekstensi:**
implementasi baru `BacaSumberMarketplace`/`KelolaSumberMarketplace`/
`TambahSnapshotHarga` (mis. cache sumber di memori) tanpa menyentuh pemanggil.

### 2.9 Peta file

| File | Yang dijelaskan |
|---|---|
| [`app/services/base.py`](../../app/services/base.py#L271) | `BacaSumberMarketplace` (L271), `KelolaSumberMarketplace` (L286), `BacaSnapshotHarga` (L321), `TambahSnapshotHarga` (L335), `MarketplacePriceRepository` (L352) — kontrak sempit pengganti dua ABC lebar |
| [`app/services/marketplace_repository.py`](../../app/services/marketplace_repository.py#L52) | `OrmMarketplaceSourceRepository` (L52) memenuhi `KelolaSumberMarketplace`; `get` (L67) di luar kontrak; `OrmMarketplacePriceRepository` (L129) memenuhi `MarketplacePriceRepository` |
| [`app/services/marketplace/service.py`](../../app/services/marketplace/service.py#L142) | `MarketplaceComparisonService` (L142) menerima `BacaSumberMarketplace`; properti `sources` dihapus; `build_service` (L545) bertipe kontrak |
| [`app/api/v1/marketplaces.py`](../../app/api/v1/marketplaces.py#L70) | `comparison_service` (L70) untuk pelanggan; `sumber_marketplace` (L82) + alias `SumberMarketplace` (L92) untuk admin; lima endpoint sumber (L171–L285) |
| [`tests/test_isp_kontrak_marketplace.py`](../../tests/test_isp_kontrak_marketplace.py#L19) | Empat tes yang mengunci batas kontrak (baca tanpa tulis, gabungan, fake sempit) |
| [`tests/test_marketplaces.py`](../../tests/test_marketplaces.py#L173) | `FakePriceRepository` (L173, `add_snapshots` L187) hanya satu method tulis; override `sumber_marketplace` di tes endpoint admin (L1043, L1081, L1386) |

Bandingkan dengan pola OCP di `OCP_INVENTORY_STOCK_MOVEMENT.md`: di sana titik
ekstensi adalah **katalog class** yang dipilih dari string jenis; di sini titik
ekstensinya adalah **kontrak sempit** yang bisa dipenuhi implementasi berbeda
per peran. Keduanya memakai aturan yang sama — pemanggil hanya bergantung pada
kontrak yang benar-benar dipakainya, dan penambahan tidak menyentuh kode stabil.
