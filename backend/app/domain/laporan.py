"""Model dan kontrak data untuk laporan dashboard.

Modul ini adalah lapisan domain murni: hanya `dataclass` dan abstract class,
tanpa impor pustaka infrastruktur apa pun. `DashboardService` (kebijakan) dan
implementasi repositori (detail) sama-sama bergantung pada berkas ini, bukan
sebaliknya — inilah penerapan Dependency Inversion Principle.

Method abstrak sengaja dinamai menurut **maksud laporan**, bukan bentuk query,
dan mengembalikan dataclass, bukan dict bersarang. Dengan begitu service tidak
perlu tahu bentuk respons penyedia data.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class ItemPenjualan:
    """Satu baris item terjual, sudah dinormalkan ke bentuk laporan."""

    kategori: str
    harga: float
    jumlah: int


@dataclass(frozen=True)
class PesananPenjualan:
    """Satu pesanan beserta itemnya, siap dihitung service.

    `tanggal` adalah timestamp ISO apa adanya (`created_at`); service hanya
    memotong sepuluh karakter pertama (tanggal) atau tujuh (bulan).
    """

    id: str
    tanggal: str
    status: str
    total: float
    item: tuple[ItemPenjualan, ...] = ()


class RepositoriLaporan(ABC):
    """Kontrak data yang dibutuhkan laporan dashboard (DIP).

    Implementasi bebas memakai PostgREST, SQL, atau data di memori; service
    tidak peduli. Parameter aturan bisnis (ambang stok, peran pelanggan) masuk
    dari service agar repositori tidak menyimpan aturan.
    """

    @abstractmethod
    def ambil_pesanan(self) -> list[PesananPenjualan]:
        """Seluruh pesanan beserta itemnya."""
        raise NotImplementedError

    @abstractmethod
    def penjualan_sejak(self, since: str) -> list[PesananPenjualan]:
        """Pesanan sejak `since` (ISO), beserta item dan nama kategorinya.

        Dipakai tren penjualan **dan** rekap bulanan: satu bentuk data, dua
        perhitungan. `DashboardService` yang memutuskan kolom mana yang relevan.
        """
        raise NotImplementedError

    @abstractmethod
    def hitung_buku_stok_maks(self, batas: int) -> int:
        """Banyak buku dengan stok kurang dari atau sama dengan `batas`."""
        raise NotImplementedError

    @abstractmethod
    def hitung_pelanggan_berperan(self, peran: str) -> int:
        """Banyak profil yang berperan `peran`."""
        raise NotImplementedError

    @abstractmethod
    def item_berkategori(self) -> list[ItemPenjualan]:
        """Seluruh item terjual dengan nama kategori bukunya."""
        raise NotImplementedError
