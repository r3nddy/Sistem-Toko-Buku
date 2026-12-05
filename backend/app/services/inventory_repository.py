"""Akses tabel `books` untuk inventori.

`adjust_stock` lama membaca dan menulis tabel Supabase langsung di dalam
method service. Akibatnya alur domain (rumus rumit, semua lewat OOP, akses
database) menyatu, dan tes harus meniru rantai `.table().select().eq()...`.
Repository ini memisahkan keduanya: service berbicara dengan abstract class
`RepositoriBuku`, dan tes cukup memakai subclass in-memory.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from app.core.supabase import supabase_admin


class RepositoriBuku(ABC):
    """Kontrak data produk yang dibutuhkan inventori."""

    @abstractmethod
    def cari_stok(self, produk_id: str) -> dict[str, Any] | None:
        """Baris `books` berisi `stock` dan `title`; `None` bila tidak ada."""
        ...

    @abstractmethod
    def simpan_stok(self, produk_id: str, stok: int) -> None:
        """Tulis stok baru ke satu baris `books`."""
        ...


class RepositoriBukuSupabase(RepositoriBuku):
    """Implementasi PostgREST. Klien disuntikkan agar tes tidak mem-patch global."""

    def __init__(self, client: Any | None = None) -> None:
        self._client_override = client

    @property
    def _client(self) -> Any:
        # `None` berarti "baca `supabase_admin` saat dipanggil": singleton sudah
        # terbentuk sebelum tes mengganti global modul itu.
        return self._client_override or supabase_admin

    def cari_stok(self, produk_id: str) -> dict[str, Any] | None:
        res = (
            self._client.table("books")
            .select("stock, title")
            .eq("id", produk_id)
            .single()
            .execute()
        )
        # `.single()` tanpa baris bisa mengembalikan `None` maupun dict kosong;
        # keduanya dinormalisasi menjadi `None` agar service cukup memeriksa falsy.
        return res.data or None

    def simpan_stok(self, produk_id: str, stok: int) -> None:
        self._client.table("books").update({"stock": stok}).eq("id", produk_id).execute()


__all__ = ["RepositoriBuku", "RepositoriBukuSupabase"]
