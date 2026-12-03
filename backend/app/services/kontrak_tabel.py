"""Kontrak operasi tabel yang dipakai router kategori dan promo."""

from abc import ABC, abstractmethod
from typing import Any, Generic, TypeVar

Buat = TypeVar("Buat", contravariant=True)
Ubah = TypeVar("Ubah", contravariant=True)
Baris = dict[str, Any]


class LayananTabel(ABC, Generic[Buat, Ubah]):
    """DIP: router memakai kontrak CRUD tanpa mengenal Supabase."""

    @abstractmethod
    def get_all(self) -> list[Baris]:
        """Ambil daftar terurut."""

    @abstractmethod
    def create(self, payload: Buat) -> Baris:
        """Buat satu baris."""

    @abstractmethod
    def update(self, identitas: str, /, payload: Ubah) -> Baris:
        """Perbarui baris berdasarkan ID."""

    @abstractmethod
    def delete(self, identitas: str, /) -> None:
        """Hapus baris berdasarkan ID."""


class LayananKategori(LayananTabel[Buat, Ubah]):
    """ISP: hanya router kategori memerlukan pembacaan detail."""

    @abstractmethod
    def get_by_id(self, category_id: str) -> Baris | None:
        """Ambil detail satu kategori."""
