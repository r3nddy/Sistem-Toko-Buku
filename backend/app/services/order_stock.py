"""Perubahan stok buku: satu-satunya tempat `books.stock` diubah untuk pesanan.

Dipisahkan dari `OrderService` karena tanggung jawabnya berbeda: di sini hanya
read-modify-write stok plus kompensasi. Service pesanan yang memutuskan *kapan*
memanggilnya.

Klien boleh diberikan dua cara:

- `client=` — objek klien konkret (dipakai tes yang menyuntikkan fake);
- `client_factory=` — fungsi yang dipanggil **setiap kali** klien dibutuhkan.
  Ini yang dipakai `OrderService`: tes mem-patch `supabase_admin` di modul
  service, dan klien baru terbaca pada panggilan, bukan saat konstruksi.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from app.core.supabase import supabase_admin


class StockLedger:
    """Pemotongan dan pengembalian stok per buku."""

    def __init__(
        self,
        client: Any | None = None,
        *,
        client_factory: Callable[[], Any] | None = None,
    ) -> None:
        self._client_override = client
        self._client_factory = client_factory

    @property
    def _client(self) -> Any:
        if self._client_override is not None:
            return self._client_override
        if self._client_factory is not None:
            return self._client_factory()
        return supabase_admin

    def adjust(self, items: list[dict[str, Any]], sign: int) -> list[tuple[str, int]]:
        """Ubah stok per item; kembalikan perubahan yang berhasil (`book_id`, delta)."""
        applied: list[tuple[str, int]] = []
        for item in items:
            book_id = item.get("book_id")
            if not book_id:
                continue
            res = (
                self._client.table("books")
                .select("stock")
                .eq("id", book_id)
                .single()
                .execute()
            )
            if not res.data:
                continue
            before = int(res.data.get("stock") or 0)
            after = max(0, before + sign * int(item.get("quantity") or 0))
            self._client.table("books").update({"stock": after}).eq("id", book_id).execute()
            applied.append((book_id, after - before))
        # ponytail: read-modify-write per buku, bukan satu transaksi DB — dua
        # checkout bersamaan masih bisa lolos cek stok yang sama. Ganti dengan RPC
        # `adjust_stock(book_id, delta)` (satu UPDATE ... WHERE stock + delta >= 0)
        # begitu oversell nyata mulai terjadi.
        return applied

    def undo(self, applied: list[tuple[str, int]]) -> None:
        """Balikkan perubahan stok yang sudah terjadi (kompensasi saat insert gagal)."""
        for book_id, delta in applied:
            res = (
                self._client.table("books")
                .select("stock")
                .eq("id", book_id)
                .single()
                .execute()
            )
            if not res.data:
                continue
            stock = int(res.data.get("stock") or 0) - delta
            self._client.table("books").update({"stock": stock}).eq("id", book_id).execute()
