"""Entitas stok: satu produk, nilai stok sebelum, dan hasil pergerakan.

Dulu `adjust_stock` memegang `stock_before`, `stock_after`, aturan "stok tidak
boleh negatif", dan pembentukan dict hasil sekaligus. Semua itu sekarang milik
objek `StokProduk`, sehingga aturannya bisa diuji tanpa service dan database.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.services.inventory_errors import StokTidakMencukupi
from app.services.stok_views import AturanPergerakanStok


@dataclass(frozen=True)
class StokProduk:
    """Stok satu produk sebelum dan sesudah satu pergerakan."""

    product_id: str
    title: str | None
    stok_sebelum: int
    stok_sesudah: int

    @classmethod
    def terapkan(
        cls,
        product_id: str,
        title: str | None,
        stok_sebelum: int,
        jumlah: int,
        aturan: AturanPergerakanStok,
    ) -> StokProduk:
        """Hitung stok baru lewat aturan jenis; tolak bila hasilnya negatif.

        Rumus berasal dari polimorfisme `aturan.stok_akhir(...)`; penolakan
        negatif tetap di sini karena pesannya menyebut judul buku.
        """
        stok_sesudah = aturan.stok_akhir(stok_sebelum, jumlah)
        if stok_sesudah < 0:
            raise StokTidakMencukupi(title, stok_sebelum)
        return cls(
            product_id=product_id,
            title=title,
            stok_sebelum=stok_sebelum,
            stok_sesudah=stok_sesudah,
        )

    def ke_dict(self) -> dict[str, Any]:
        """Bentuk respons API (kontrak lama tidak berubah)."""
        return {
            "product_id": self.product_id,
            "title": self.title,
            "stock_before": self.stok_sebelum,
            "stock_after": self.stok_sesudah,
            "sukses": True,
        }


__all__ = ["StokProduk"]
