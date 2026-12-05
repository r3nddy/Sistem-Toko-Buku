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
        """Perbarui baris berdasarkan ID.

        Postcondition untuk semua implementasi (LSP): ID tidak ada memunculkan
        `EntriTidakDitemukan` sebelum ada tulisan apa pun.
        """

    @abstractmethod
    def delete(self, identitas: str, /) -> None:
        """Hapus baris berdasarkan ID.

        Postcondition untuk semua implementasi (LSP): ID tidak ada memunculkan
        `EntriTidakDitemukan`, bukan sukses diam-diam.
        """


class LayananKategori(LayananTabel[Buat, Ubah]):
    """ISP: hanya router kategori memerlukan pembacaan detail.

    `update_checked`/`delete_checked` menegakkan aturan "kategori harus ada"
    (404) di service, satu tempat untuk kedua operasi; router tidak lagi
    memanggil `get_by_id` sendiri lalu melempar error yang sama persis.
    """

    @abstractmethod
    def get_by_id(self, category_id: str) -> Baris | None:
        """Ambil detail satu kategori."""

    @abstractmethod
    def update_checked(self, category_id: str, payload: Ubah) -> Baris:
        """`update`, tetapi menolak kategori yang tidak ada."""

    @abstractmethod
    def delete_checked(self, category_id: str) -> Baris:
        """`delete`, tetapi menolak kategori yang tidak ada; kembalikan baris lama."""
