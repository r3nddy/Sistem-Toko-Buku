"""Repositori laporan in-memory untuk tes tanpa database."""

from app.domain.laporan import ItemPenjualan, PesananPenjualan, RepositoriLaporan


class RepositoriLaporanInMemory(RepositoriLaporan):
    """Implementasi `RepositoriLaporan` dari data yang diberikan tes.

    `penjualan_sejak` menyaring menurut timestamp, sama seperti filter
    `created_at >= since` di database.
    """

    def __init__(
        self,
        pesanan: list[PesananPenjualan] | None = None,
        item: list[ItemPenjualan] | None = None,
        *,
        stok_kritis: int = 0,
        pelanggan_aktif: int = 0,
    ) -> None:
        self._pesanan = pesanan or []
        self._item = item or []
        self._stok_kritis = stok_kritis
        self._pelanggan_aktif = pelanggan_aktif

    def ambil_pesanan(self) -> list[PesananPenjualan]:
        return list(self._pesanan)

    def penjualan_sejak(self, since: str) -> list[PesananPenjualan]:
        # `since` berupa tanggal ISO; perbandingan string sudah cukup untuk
        # meniru filter `created_at >= since` karena formatnya selalu ISO.
        return [row for row in self._pesanan if row.tanggal[:10] >= since[:10]]

    def hitung_buku_stok_maks(self, batas: int) -> int:
        return self._stok_kritis

    def hitung_pelanggan_berperan(self, peran: str) -> int:
        return self._pelanggan_aktif

    def item_berkategori(self) -> list[ItemPenjualan]:
        return list(self._item)
