"""Kontrak OCP untuk jenis pergerakan stok.

Dulu `InventoryService.adjust_stock` memilih rumus dengan `if/elif` dan `else`
sebagai "Penyesuaian". Tes ini menjaga bentuk barunya:

- setiap jenis adalah strategy yang memenuhi kontrak `AturanPergerakanStok`;
- daftar jenis di skema Pydantic dan di strategy tidak boleh berbeda;
- jenis asing **ditolak**, bukan diam-diam dianggap "stok diatur ulang";
- jenis baru dapat ditambahkan tanpa mengubah `adjust_stock`.
"""

from __future__ import annotations

from typing import get_args

from app.schemas.inventory import StockAdjustmentRequest, StockMovementType
from app.services.inventory_errors import (
    PergerakanStokTidakDikenal,
    ProdukTidakDitemukan,
    StokTidakMencukupi,
)
from app.services.inventory_repository import RepositoriBuku
from app.services.inventory_service import (
    BacaRiwayatStok,
    BacaStokKritis,
    InventoryServiceGabungan,
    PenyesuaianStokService,
    PergerakanStokService,
    SesuaikanStok,
    StokKritisService,
)
from app.services.inventory_stok import StokProduk
from app.services.stok_views import (
    ATURAN_PERGERAKAN,
    JENIS_PERGERAKAN,
    JenisPergerakanTidakDikenal,
    aturan_untuk,
)

# --- Daftar jenis: satu sumber, dua tempat harus sepakat ----------------------

def test_schema_literal_and_strategy_catalog_list_the_same_types():
    assert set(get_args(StockMovementType)) == set(JENIS_PERGERAKAN)
    assert set(ATURAN_PERGERAKAN) == set(JENIS_PERGERAKAN)


# --- Rumus per jenis ----------------------------------------------------------

def test_amount_based_types_use_absolute_quantity():
    """Tanda `quantity` diabaikan; arah ditentukan jenis, bukan klien."""
    for jenis, harapan in (("Restok", 15), ("Retur", 15), ("Penjualan", 5)):
        assert aturan_untuk(jenis).stok_akhir(10, 5) == harapan
        assert aturan_untuk(jenis).stok_akhir(10, -5) == harapan


def test_adjustment_uses_quantity_as_the_new_stock():
    assert aturan_untuk("Penyesuaian").stok_akhir(10, 42) == 42


def test_unknown_type_is_rejected_instead_of_falling_back_to_adjustment():
    try:
        aturan_untuk("KoreksiOpname")
    except JenisPergerakanTidakDikenal as exc:
        assert "KoreksiOpname" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("jenis asing harus ditolak")


# --- Service: titik ekstensi tanpa menyentuh `adjust_stock` -------------------

class _Client:
    """Klien PostgREST minimal: satu baris `books` dengan stok 10."""

    def __init__(self) -> None:
        self.updates: list[dict] = []

    def table(self, name: str):
        return _Table(self, name)


class _Table:
    def __init__(self, client: _Client, name: str) -> None:
        self._client = client
        self._name = name
        self._action = "select"

    def select(self, *_args, **_kwargs):
        return self

    def eq(self, *_args):
        return self

    def update(self, values: dict):
        self._action = "update"
        self._client.updates.append(values)
        return self

    def single(self):
        return self

    def execute(self):
        if self._action == "update":
            return type("R", (), {"data": []})()
        return type("R", (), {"data": {"stock": 10, "title": "Bumi Manusia"}})()


def _payload(jenis: str, quantity: int) -> StockAdjustmentRequest:
    """Lewat `model_construct` agar bisa mengirim jenis yang belum ada di skema."""
    return StockAdjustmentRequest.model_construct(
        product_id="book-1", quantity=quantity, type=jenis, reason="uji"
    )


def test_new_type_can_be_registered_without_touching_adjust_stock(monkeypatch):
    """Jenis baru = satu class + satu entri katalog; `adjust_stock` tidak berubah.

    Pada perubahan sungguhan, jenis juga ditambahkan ke `StockMovementType`
    lisensi) — di sini itu tidak bisa di-patch, jadi payload
    dibentuk dengan `model_construct`.
    """

    class KoreksiOpname:
        jenis = "KoreksiOpname"

        def stok_akhir(self, stok_sebelum: int, jumlah: int) -> int:
            return stok_sebelum + jumlah  # selisih bertanda

    monkeypatch.setitem(ATURAN_PERGERAKAN, KoreksiOpname.jenis, KoreksiOpname())
    client = _Client()

    result = InventoryServiceGabungan(client=client).adjust_stock(_payload("KoreksiOpname", -4))

    assert result["stock_after"] == 6
    assert client.updates == [{"stock": 6}]


def test_unknown_type_never_touches_the_table():
    client = _Client()

    try:
        InventoryServiceGabungan(client=client).adjust_stock(_payload("SalahKetik", 0))
    except PergerakanStokTidakDikenal as exc:
        assert exc.status_code == 400
    else:  # pragma: no cover
        raise AssertionError("jenis asing harus ditolak")

    assert client.updates == []


def test_negative_result_is_rejected_with_a_domain_error():
    client = _Client()

    try:
        InventoryServiceGabungan(client=client).adjust_stock(_payload("Penjualan", 11))
    except StokTidakMencukupi as exc:
        assert exc.status_code == 400
        assert "Bumi Manusia" in exc.detail
    else:  # pragma: no cover
        raise AssertionError("stok negatif harus ditolak")

    assert client.updates == []


def test_missing_product_is_a_domain_error():
    class Kosong(_Client):
        def table(self, name: str):
            table = super().table(name)
            table.execute = lambda: type("R", (), {"data": None})()
            return table

    try:
        InventoryServiceGabungan(client=Kosong()).adjust_stock(_payload("Restok", 1))
    except ProdukTidakDitemukan as exc:
        assert exc.status_code == 400
    else:  # pragma: no cover
        raise AssertionError("produk tidak ada harus ditolak")


# --- OOP: entitas `StokProduk` dan `RepositoriBuku` tanpa database -----------

class RepositoriBukuMemori(RepositoriBuku):
    """Subclass in-memory; membuktikan service bergantung pada abstract class."""

    def __init__(self, stok: dict[str, int | None] | None = None) -> None:
        self._stok = {"book-1": 10} if stok is None else dict(stok)
        self.tersimpan: list[tuple[str, int]] = []

    def cari_stok(self, produk_id: str) -> dict | None:
        if produk_id not in self._stok:
            return None
        return {"stock": self._stok[produk_id], "title": "Bumi Manusia"}

    def simpan_stok(self, produk_id: str, stok: int) -> None:
        self._stok[produk_id] = stok
        self.tersimpan.append((produk_id, stok))


def test_stok_produk_terapkan_menggunakan_polimorfisme_aturan():
    stok = StokProduk.terapkan("p", "Buku", 10, 5, aturan_untuk("Penjualan"))

    assert (stok.stok_sebelum, stok.stok_sesudah) == (10, 5)


def test_stok_produk_menolak_hasil_negatif():
    try:
        StokProduk.terapkan("p", "Buku", 10, 11, aturan_untuk("Penjualan"))
    except StokTidakMencukupi as exc:
        assert "Buku" in exc.detail
    else:  # pragma: no cover
        raise AssertionError("stok negatif harus ditolak")


def test_adjust_stock_memakai_repositori_tanpa_database():
    repositori = RepositoriBukuMemori()

    hasil = InventoryServiceGabungan(repositori=repositori).adjust_stock(_payload("Restok", 5))

    assert hasil["stock_after"] == 15
    assert repositori.tersimpan == [("book-1", 15)]


def test_adjust_stock_tidak_menulis_bila_produk_tidak_ada():
    repositori = RepositoriBukuMemori(stok={})

    try:
        InventoryServiceGabungan(repositori=repositori).adjust_stock(_payload("Restok", 5))
    except ProdukTidakDitemukan:
        pass
    else:  # pragma: no cover
        raise AssertionError("produk tidak ada harus ditolak")

    assert repositori.tersimpan == []


# --- Kontrak per operasi: substitusi aman, tanpa `NotImplementedError` (LSP) --

def test_each_service_exposes_only_the_operation_it_supports():
    """Kontrak dipisah per operasi: service tidak membawa method yang cuma melempar."""
    for layanan, method_lain in (
        (PergerakanStokService(), ("adjust_stock", "get_low_stock_products")),
        (PenyesuaianStokService(), ("get_movements", "get_low_stock_products")),
        (StokKritisService(), ("get_movements", "adjust_stock")),
    ):
        for method in method_lain:
            assert not hasattr(layanan, method), f"{type(layanan).__name__} tidak boleh punya {method}"


def test_single_operation_services_substitute_their_contract():
    """Substitusi: implementasi bisa dipakai lewat kontraknya tanpa kejutan."""

    class RiwayatPalsu(BacaRiwayatStok):
        def get_movements(self, page=1, limit=10, product_id=None):
            return [{"id": "x"}], 1

    class SesuaikanPalsu(SesuaikanStok):
        def adjust_stock(self, payload):
            return {"product_id": payload.product_id}

    class StokKritisPalsu(BacaStokKritis):
        def get_low_stock_products(self):
            return [{"id": "stok-kritis"}]

    pergerakan: BacaRiwayatStok = RiwayatPalsu()
    penyesuaian: SesuaikanStok = SesuaikanPalsu()
    stok_kritis: BacaStokKritis = StokKritisPalsu()

    assert pergerakan.get_movements() == ([{"id": "x"}], 1)
    assert penyesuaian.adjust_stock(_payload("Restok", 1)) == {"product_id": "book-1"}
    assert stok_kritis.get_low_stock_products() == [{"id": "stok-kritis"}]


def test_facade_delegates_to_injected_services():
    class _Palsu:
        def get_movements(self, page=1, limit=10, product_id=None):
            return [{"id": "x"}], 1

        def adjust_stock(self, payload):
            return {"product_id": payload.product_id}

        def get_low_stock_products(self):
            return [{"id": "stok-kritis"}]

    palsu = _Palsu()
    gabungan = InventoryServiceGabungan(pergerakan=palsu, penyesuaian=palsu, stok_kritis=palsu)

    assert gabungan.get_movements() == ([{"id": "x"}], 1)
    assert gabungan.adjust_stock(_payload("Restok", 1)) == {"product_id": "book-1"}
    assert gabungan.get_low_stock_products() == [{"id": "stok-kritis"}]


# --- Router: error domain diterjemahkan, bukan ditelan `SERVICE_ERRORS` ------

def test_adjust_endpoint_translates_domain_errors_to_400():
    from fastapi.testclient import TestClient

    from app.core.security import UserPayload, get_current_user, require_admin
    from app.main import app

    admin = UserPayload(id="admin-1", role="admin")
    app.dependency_overrides[get_current_user] = lambda: admin
    app.dependency_overrides[require_admin] = lambda: admin
    try:
        response = TestClient(app).post(
            "/api/v1/inventory/adjust",
            json={"product_id": "b", "quantity": 2, "type": "SalahKetik", "reason": "uji"},
        )
    finally:
        app.dependency_overrides.clear()

    # Ditolak Pydantic di batas API sebelum service dipanggil.
    assert response.status_code == 422

    app.dependency_overrides[get_current_user] = lambda: admin
    app.dependency_overrides[require_admin] = lambda: admin
    from app.api.deps import get_inventory_service

    class _PenjualanBerlebih:
        def adjust_stock(self, _payload):
            raise StokTidakMencukupi("Bumi Manusia", 1)

    app.dependency_overrides[get_inventory_service] = lambda: _PenjualanBerlebih()
    try:
        response = TestClient(app).post(
            "/api/v1/inventory/adjust",
            json={"product_id": "b", "quantity": 2, "type": "Penjualan", "reason": "uji"},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 400
    assert "tidak mencukupi" in response.json()["detail"]
