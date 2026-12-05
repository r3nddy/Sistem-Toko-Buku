"""Implementasi PostgREST untuk kontrak laporan dashboard.

Seluruh penerjemahan bentuk respons Supabase (dict bersarang `items`,
`books`, `categories`) menjadi dataclass domain terjadi di sini. Klien wajib
disuntikkan lewat konstruktor; kelas ini tidak membaca global apa pun.
"""

from typing import Any

from app.domain.laporan import ItemPenjualan, PesananPenjualan, RepositoriLaporan


def _nama_kategori(item: dict[str, Any]) -> str:
    """Nama kategori dari bentuk bersarang `books.categories.name`."""
    buku = item.get("books") or {}
    kategori = buku.get("categories") or {}
    return kategori.get("name") or "Lainnya"


def _ke_item(item: dict[str, Any]) -> ItemPenjualan:
    return ItemPenjualan(
        kategori=_nama_kategori(item),
        harga=float(item.get("price") or 0),
        jumlah=int(item.get("quantity") or 0),
    )


def _ke_pesanan(row: dict[str, Any]) -> PesananPenjualan:
    return PesananPenjualan(
        id=str(row.get("id") or ""),
        tanggal=str(row.get("created_at") or ""),
        status=str(row.get("status") or ""),
        total=float(row.get("total") or 0),
        item=tuple(_ke_item(item) for item in (row.get("items") or [])),
    )


class RepositoriLaporanSupabase(RepositoriLaporan):
    """Implementasi PostgREST. Klien disuntikkan agar tes tidak memakai global."""

    #: Kolom pesanan beserta item dan nama kategorinya.
    _KOLOM_PESANAN = "id, created_at, status, total, items:order_items(quantity, price, books(categories(name)))"

    def __init__(self, client: Any) -> None:
        self._client = client

    def ambil_pesanan(self) -> list[PesananPenjualan]:
        rows = (
            self._client.table("orders")
            .select(self._KOLOM_PESANAN)
            .execute()
            .data
            or []
        )
        return [_ke_pesanan(row) for row in rows]

    def penjualan_sejak(self, since: str) -> list[PesananPenjualan]:
        rows = (
            self._client.table("orders")
            .select(self._KOLOM_PESANAN)
            .gte("created_at", since)
            .execute()
            .data
            or []
        )
        return [_ke_pesanan(row) for row in rows]

    def hitung_buku_stok_maks(self, batas: int) -> int:
        hasil = (
            self._client.table("books")
            .select("id", count="exact")
            .lte("stock", batas)
            .execute()
        )
        return hasil.count or 0

    def hitung_pelanggan_berperan(self, peran: str) -> int:
        hasil = (
            self._client.table("profiles")
            .select("id", count="exact")
            .eq("role", peran)
            .execute()
        )
        return hasil.count or 0

    def item_berkategori(self) -> list[ItemPenjualan]:
        rows = (
            self._client.table("order_items")
            .select("quantity, price, books(categories(name))")
            .execute()
            .data
            or []
        )
        return [_ke_item(row) for row in rows]
