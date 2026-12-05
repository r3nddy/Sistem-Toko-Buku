"""Kesalahan operasi inventori, dipetakan ke status HTTP oleh layer API."""

from http import HTTPStatus

from app.core.service_error import ServiceError
from app.services.stok_views import JenisPergerakanTidakDikenal


class InventoryError(ServiceError):
    """Kegagalan operasi inventori yang wajar terjadi (input atau data tidak ada)."""


class ProdukTidakDitemukan(InventoryError):
    """Produk yang stoknya disesuaikan tidak ada di tabel `books`."""

    def __init__(self, product_id: str) -> None:
        super().__init__(
            HTTPStatus.BAD_REQUEST,
            f"Produk dengan ID {product_id} tidak ditemukan.",
        )


class StokTidakMencukupi(InventoryError):
    """Stok akhir akan negatif; permintaan ditolak sebelum tabel diubah."""

    def __init__(self, title: str | None, stock_before: int) -> None:
        super().__init__(
            HTTPStatus.BAD_REQUEST,
            f"Stok produk {title} tidak mencukupi (sisa {stock_before}).",
        )


class PergerakanStokTidakDikenal(InventoryError):
    """Jenis pergerakan di luar pilihan; pembungkus dari `stok_views`."""

    def __init__(self, exc: JenisPergerakanTidakDikenal) -> None:
        super().__init__(HTTPStatus.BAD_REQUEST, str(exc))


__all__ = [
    "InventoryError",
    "PergerakanStokTidakDikenal",
    "ProdukTidakDitemukan",
    "StokTidakMencukupi",
]
