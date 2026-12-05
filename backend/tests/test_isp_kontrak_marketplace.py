"""ISP: kontrak marketplace dipisah per operasi, bukan satu ABC lebar.

Bukti yang dijaga:

1. Pembaca sumber tidak membawa method tulis.
2. Endpoint riwayat hanya butuh kontrak baca snapshot.
3. Implementasi palsu cukup memenuhi kontrak sempitnya.
"""

from app.services.base import (
    BacaSnapshotHarga,
    BacaSumberMarketplace,
    KelolaSumberMarketplace,
    MarketplacePriceRepository,
    TambahSnapshotHarga,
)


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
