"""Inventori dan pergerakan stok.

Tabel `stock_movements` dan view `low_stock_products` tidak ada di database
live, jadi:

- Riwayat pergerakan **diturunkan** dari `order_items` (setiap item memotong
  stok saat pesanan dibuat).
- Produk stok kritis dibaca langsung dari `books` dengan ambang `stock <= 5`.

Penyesuaian manual menulis ke `books.stock`; pemotongan karena penjualan dan
pengembaliannya dikelola `OrderService`.

Bentuk OOP (SRP + OCP + LSP + ISP + DIP):

- Kontrak abstrak per operasi (`ABC`): `BacaRiwayatStok`, `SesuaikanStok`,
  `BacaStokKritis`. Implementasi hanya memenuhi kontrak yang didukungnya —
  tidak ada `NotImplementedError` (LSP).
- `PergerakanStokService` — riwayat pergerakan (`get_movements`).
- `PenyesuaianStokService` — `adjust_stock`; rumus per jenis lewat katalog
  `stok_views` (OCP: jenis baru cukup menambah subclass `AturanPergerakanStok`).
- `StokKritisService` — produk dengan `stock <= 5` (`get_low_stock_products`).
- `InventoryServiceGabungan` — facade yang memenuhi ketiga kontrak dan
  meneruskan ke tiga service di atas; instance modul `inventory_service`
  memakai class ini.

Pemisahan tanggung jawab lain:

- `stok_views.py` — rumus stok akhir per jenis pergerakan (strategy, murni).
- `inventory_errors.py` — kesalahan domain inventori.
- `inventory_stok.py` — entitas `StokProduk` (stok sebelum/sesudah, aturan negatif).
- `inventory_repository.py` — akses tabel `books` (`RepositoriBuku`).
"""

from abc import ABC, abstractmethod
from typing import Any

from app.core.supabase import supabase_admin
from app.schemas.inventory import StockAdjustmentRequest
from app.services.inventory_errors import (
    PergerakanStokTidakDikenal,
    ProdukTidakDitemukan,
)
from app.services.inventory_repository import RepositoriBuku, RepositoriBukuSupabase
from app.services.inventory_stok import StokProduk
from app.services.stok_views import JenisPergerakanTidakDikenal, aturan_untuk

# ---------------------------------------------------------------------------
# Kontrak per operasi (ISP)
# ---------------------------------------------------------------------------
#
# Dulu ada satu ABC `InventoryService` berisi tiga method, lalu setiap
# subclass menulis `raise NotImplementedError` untuk dua method yang bukan
# urusannya. Itu pelanggaran LSP: `PergerakanStokService` tidak bisa dipakai
# di tempat yang mengharapkan `InventoryService`, karena `adjust_stock`-nya
# melempar alih-alih menjalankan kontrak. Sekarang kontraknya dipisah per
# operasi: setiap class hanya mengimplementasikan kontrak yang benar-benar
# didukungnya, sehingga **setiap** implementasi dapat menggantikan kontraknya
# tanpa kejutan.


class LayananStok(ABC):
    """Dasar semua kontrak inventori: pemegang klien PostgREST.

    `None` berarti "baca `supabase_admin` saat dipanggil": singleton sudah
    terbentuk sebelum tes mengganti global modul.
    """

    def __init__(self, client: Any | None = None) -> None:
        self._client_override = client

    @property
    def _client(self) -> Any:
        return self._client_override or supabase_admin


class BacaRiwayatStok(LayananStok):
    """Kontrak operasi "baca riwayat pergerakan stok"."""

    @abstractmethod
    def get_movements(
        self,
        page: int = 1,
        limit: int = 10,
        product_id: str | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        """Satu halaman riwayat pergerakan beserta total baris."""
        ...


class SesuaikanStok(LayananStok):
    """Kontrak operasi "ubah stok produk"."""

    @abstractmethod
    def adjust_stock(self, payload: StockAdjustmentRequest) -> dict[str, Any]:
        """Terapkan satu pergerakan stok; mengembalikan stok sebelum/sesudah."""
        ...


class BacaStokKritis(LayananStok):
    """Kontrak operasi "baca produk dengan stok kritis"."""

    @abstractmethod
    def get_low_stock_products(self) -> list[dict[str, Any]]:
        """Produk dengan stok kritis (`stock <= 5`)."""
        ...


# ---------------------------------------------------------------------------
# Implementasi per operasi — masing-masing hanya memenuhi satu kontrak
# ---------------------------------------------------------------------------


class PergerakanStokService(BacaRiwayatStok):
    """Riwayat pergerakan stok, diturunkan dari `order_items`."""

    def get_movements(
        self,
        page: int = 1,
        limit: int = 10,
        product_id: str | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        # Tabel `stock_movements` tidak ada di database live; jejak pergerakan
        # diturunkan dari `order_items` buku (setiap item memotong stok saat
        # pesanan dibuat, lihat `OrderService.create`).
        offset = (page - 1) * limit
        query = self._client.table("order_items").select(
            "id, book_id, title_snapshot, quantity, price, order_id, created_at:orders(created_at), books(title)",
            count="exact",
        )

        if product_id:
            query = query.eq("book_id", product_id)

        query = query.order("id", desc=True).range(offset, offset + limit - 1)
        res = query.execute()

        rows = res.data or []
        movements = [
            {
                "id": row["id"],
                "product_id": row.get("book_id"),
                "product_title": (row.get("books") or {}).get("title") or row.get("title_snapshot"),
                "type": "Penjualan",
                "quantity": row.get("quantity"),
                "stock_before": None,
                "stock_after": None,
                "reason": f"Penjualan pesanan {row.get('order_id')}",
                "reference_id": row.get("order_id"),
                "created_by": None,
                "created_at": (row.get("orders") or {}).get("created_at"),
            }
            for row in rows
        ]

        total = res.count if res.count is not None else len(movements)
        return movements, total


class PenyesuaianStokService(SesuaikanStok):
    """Penyesuaian stok manual; rumus per jenis berasal dari katalog `stok_views`."""

    def __init__(
        self,
        client: Any | None = None,
        repositori: RepositoriBuku | None = None,
    ) -> None:
        super().__init__(client)
        # `repositori` adalah jalur utama (dependency injection untuk tes);
        # `client` tetap diterima untuk kompatibilitas pemanggil lama.
        self._repositori = repositori or RepositoriBukuSupabase(client)

    def adjust_stock(self, payload: StockAdjustmentRequest) -> dict[str, Any]:
        """Sesuaikan stok langsung di tabel `books` (RPC `adjust_stock` tidak ada
        di database live). Penyesuaian manual lewat jalur ini; pemotongan karena
        penjualan dilakukan `OrderService.create`, dan pengembaliannya dilakukan
        `OrderService.update_status` saat pesanan dibatalkan.

        Orkestrasi saja: aturan dipilih dari katalog (OCP), data lewat
        `RepositoriBuku`, dan aturan stok milik entitas `StokProduk`.
        """
        try:
            aturan = aturan_untuk(payload.type)
        except JenisPergerakanTidakDikenal as exc:
            raise PergerakanStokTidakDikenal(exc) from exc

        buku = self._repositori.cari_stok(payload.product_id)
        if not buku:
            raise ProdukTidakDitemukan(payload.product_id)

        stok = StokProduk.terapkan(
            product_id=payload.product_id,
            title=buku.get("title"),
            stok_sebelum=int(buku.get("stock") or 0),
            jumlah=payload.quantity,
            aturan=aturan,
        )
        self._repositori.simpan_stok(stok.product_id, stok.stok_sesudah)
        return stok.ke_dict()


class StokKritisService(BacaStokKritis):
    """Produk dengan stok kritis (`stock <= 5`)."""

    #: Ambang stok kritis; selaras `DashboardService`.
    AMBANG_STOK_KRITIS = 5

    def get_low_stock_products(self) -> list[dict[str, Any]]:
        # View `low_stock_products` tidak ada di database live.
        res = (
            self._client.table("books")
            .select("id, title, author, stock, cover_url")
            .lte("stock", self.AMBANG_STOK_KRITIS)
            .execute()
        )
        return res.data or []


class InventoryServiceGabungan(BacaRiwayatStok, SesuaikanStok, BacaStokKritis):
    """Facade: satu objek untuk layer API, meneruskan ke service per operasi.

    Facade *memenuhi ketiga kontrak* karena memang meneruskan ke implementasi
    yang sah untuk masing-masing; jadi ia tetap aman dipakai di mana pun
    `BacaRiwayatStok`/`SesuaikanStok`/`BacaStokKritis` diminta (LSP tanpa
    `NotImplementedError`). Menambah operasi baru = kontrak baru + method
    delegasi di sini.
    """

    def __init__(
        self,
        client: Any | None = None,
        repositori: RepositoriBuku | None = None,
        pergerakan: BacaRiwayatStok | None = None,
        penyesuaian: SesuaikanStok | None = None,
        stok_kritis: BacaStokKritis | None = None,
    ) -> None:
        super().__init__(client)
        self._pergerakan = pergerakan or PergerakanStokService(client)
        self._penyesuaian = penyesuaian or PenyesuaianStokService(client, repositori)
        self._stok_kritis = stok_kritis or StokKritisService(client)

    def get_movements(
        self,
        page: int = 1,
        limit: int = 10,
        product_id: str | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        return self._pergerakan.get_movements(page=page, limit=limit, product_id=product_id)

    def adjust_stock(self, payload: StockAdjustmentRequest) -> dict[str, Any]:
        return self._penyesuaian.adjust_stock(payload)

    def get_low_stock_products(self) -> list[dict[str, Any]]:
        return self._stok_kritis.get_low_stock_products()


inventory_service = InventoryServiceGabungan()


__all__ = [
    "BacaRiwayatStok",
    "BacaStokKritis",
    "InventoryServiceGabungan",
    "LayananStok",
    "PenyesuaianStokService",
    "PergerakanStokService",
    "SesuaikanStok",
    "StokKritisService",
    "inventory_service",
]
