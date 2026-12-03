"""Kontrak penyimpanan baris untuk kategori dan promo."""

from abc import ABC, abstractmethod
from collections.abc import Callable
from typing import Any

Baris = dict[str, Any]


class RepositoriTabel(ABC):
    """Operasi persistence tanpa DTO atau aturan bisnis."""

    @abstractmethod
    def daftar(self, kolom: str, urutan: str, menurun: bool) -> list[Baris]:
        """Baca baris sesuai urutan."""

    @abstractmethod
    def ambil(self, kolom: str, identitas: str) -> Baris | None:
        """Baca detail sesuai semantik tabel."""

    @abstractmethod
    def tambah(self, data: Baris) -> list[Baris]:
        """Simpan dan kembalikan baris hasil insert."""

    @abstractmethod
    def ubah(self, identitas: str, data: Baris) -> Baris:
        """Simpan perubahan parsial."""

    @abstractmethod
    def hapus(self, identitas: str) -> None:
        """Hapus berdasarkan ID."""


class RepositoriSupabase(RepositoriTabel):
    """Operasi PostgREST bersama; pembacaan detail ditentukan per tabel."""

    def __init__(self, tabel: Callable[[], Any]) -> None:
        self._tabel = tabel

    def daftar(self, kolom: str, urutan: str, menurun: bool) -> list[Baris]:
        return self._tabel().select(kolom).order(urutan, desc=menurun).execute().data or []

    def tambah(self, data: Baris) -> list[Baris]:
        return self._tabel().insert(data).execute().data or []

    def ubah(self, identitas: str, data: Baris) -> Baris:
        return self._tabel().update(data).eq("id", identitas).execute().data[0]

    def hapus(self, identitas: str) -> None:
        self._tabel().delete().eq("id", identitas).execute()


class RepositoriKategori(RepositoriSupabase):
    def ambil(self, kolom: str, identitas: str) -> Baris | None:
        """Pertahankan error PostgREST bila single tidak menemukan satu baris."""
        return self._tabel().select(kolom).eq("id", identitas).single().execute().data


class RepositoriPromo(RepositoriSupabase):
    def ambil(self, kolom: str, identitas: str) -> Baris | None:
        """Kembalikan None bila promo tidak ditemukan."""
        rows = self._tabel().select(kolom).eq("id", identitas).execute().data
        return rows[0] if rows else None
