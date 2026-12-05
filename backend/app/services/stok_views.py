"""Jenis pergerakan stok: rumus stok akhir per jenis, tanpa I/O.

Dulu `InventoryService.adjust_stock` memilih rumus lewat rantai `if/elif`
berdasarkan string jenis pergerakan, dengan `else` sebagai "Penyesuaian". Setiap
jenis baru (mis. "KoreksiOpname") berarti mengedit method yang sama, dan salah
ketik jenis berakhir diam-diam sebagai "stok diatur ulang" — perilaku yang
paling merusak. Sekarang setiap jenis adalah subclass dari `AturanPergerakanStok`,
dan jenis baru cukup menambah satu class lalu mendaftarkannya di
`ATURAN_PERGERAKAN` (OCP).

Modul ini murni (tanpa klien database), sehingga setiap rumus dapat diuji
sendiri-sendiri tanpa mock.
"""

from __future__ import annotations

from abc import ABC, abstractmethod


class JenisPergerakanTidakDikenal(ValueError):
    """Jenis pergerakan di luar `JENIS_PERGERAKAN`; stok tidak diubah."""


class AturanPergerakanStok(ABC):
    """Kontrak satu jenis pergerakan: hitung stok akhir dari stok sebelum."""

    #: Nilai string yang dikirim klien, sekaligus kunci di `ATURAN_PERGERAKAN`.
    jenis: str

    @abstractmethod
    def stok_akhir(self, stok_sebelum: int, jumlah: int) -> int:
        """Stok setelah pergerakan. Negatif dibiarkan agar pemanggil yang menolak."""
        ...


class PergerakanBerjumlah(AturanPergerakanStok):
    """Dasar untuk jenis yang `quantity` berarti **jumlah barang** yang masuk/keluar.

    `abs()` menjaga kontrak lama: klien yang mengirim `-5` untuk "Retur" tetap
    menambah stok 5, bukan mengurangi.
    """

    @abstractmethod
    def arah(self) -> int:
        """+1 jika barang masuk, -1 jika barang keluar."""
        ...

    def stok_akhir(self, stok_sebelum: int, jumlah: int) -> int:
        return stok_sebelum + self.arah() * abs(jumlah)


class Restok(PergerakanBerjumlah):
    """Barang masuk dari pemasok: stok bertambah."""

    jenis = "Restok"

    def arah(self) -> int:
        return 1


class Retur(PergerakanBerjumlah):
    """Barang kembali dari pembeli: stok bertambah."""

    jenis = "Retur"

    def arah(self) -> int:
        return 1


class Penjualan(PergerakanBerjumlah):
    """Barang keluar karena terjual: stok berkurang."""

    jenis = "Penjualan"

    def arah(self) -> int:
        return -1


class Penyesuaian(AturanPergerakanStok):
    """Stok fisik hasil opname: `quantity` adalah **stok baru**, bukan selisih."""

    jenis = "Penyesuaian"

    def stok_akhir(self, stok_sebelum: int, jumlah: int) -> int:
        return jumlah


#: Peta jenis → strategy. Instance aman dibagi karena tidak punya state.
#: Satu-satunya daftar: `JENIS_PERGERAKAN` di bawah diturunkan dari sini.
ATURAN_PERGERAKAN: dict[str, AturanPergerakanStok] = {
    aturan.jenis: aturan for aturan in (Restok(), Penjualan(), Penyesuaian(), Retur())
}

#: Jenis pergerakan yang diterima API. Harus sama dengan `StockMovementType` di
#: `app.schemas.inventory` dan divalidasi ulang oleh tes kontrak.
JENIS_PERGERAKAN = tuple(ATURAN_PERGERAKAN)


def aturan_untuk(jenis: str) -> AturanPergerakanStok:
    """Strategy untuk `jenis`; melempar `JenisPergerakanTidakDikenal` bila asing.

    Melempar (bukan jatuh ke "Penyesuaian") supaya salah ketik tidak pernah
    mengubah stok menjadi angka yang dikirim klien.
    """
    try:
        return ATURAN_PERGERAKAN[jenis]
    except KeyError as exc:
        raise JenisPergerakanTidakDikenal(
            f"Jenis pergerakan stok '{jenis}' tidak dikenal. "
            f"Pilihan yang tersedia: {', '.join(JENIS_PERGERAKAN)}."
        ) from exc


__all__ = [
    "ATURAN_PERGERAKAN",
    "JENIS_PERGERAKAN",
    "AturanPergerakanStok",
    "JenisPergerakanTidakDikenal",
    "Penjualan",
    "Penyesuaian",
    "PergerakanBerjumlah",
    "Restok",
    "Retur",
    "aturan_untuk",
]
