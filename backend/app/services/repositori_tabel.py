"""Kontrak penyimpanan baris untuk kategori dan promo.

Kontrak "tidak ditemukan" sengaja diputuskan **di sini**, bukan per subclass.
Pemanggil hanya memegang `RepositoriTabel`, jadi repository mana pun yang
disuntikkan harus menjawab dengan cara yang sama: ID yang tidak ada →
`None`. Sebelumnya `RepositoriKategori` memakai `.single()` sehingga
melempar `APIError` PostgREST, sedangkan `RepositoriPromo` mengembalikan
`None` — dua implementasi kontrak yang sama dengan perilaku berbeda (pelanggaran
LSP). Lihat `docs/solid/03-liskov-substitution.md`.
"""

from abc import ABC, abstractmethod
from collections.abc import Callable
from typing import Any

from postgrest.exceptions import APIError

Baris = dict[str, Any]

#: Kode PostgREST/PGRST116: `single()`/`.maybe_single()` mendapat 0 atau >1 baris.
_KODE_TANPA_BARIS = "PGRST116"


class RepositoriTabel(ABC):
    """Operasi persistence tanpa DTO atau aturan bisnis."""

    @abstractmethod
    def daftar(self, kolom: str, urutan: str, menurun: bool) -> list[Baris]:
        """Baca baris sesuai urutan."""

    @abstractmethod
    def ambil(self, kolom: str, identitas: str) -> Baris | None:
        """Baca satu baris berdasarkan ID.

        Kontrak postcondition (berlaku untuk **semua** implementasi):

        - baris ada → kembalikan baris;
        - baris tidak ada → kembalikan `None`, jangan melempar;
        - kegagalan lain (jaringan, izin) → boleh melempar apa adanya.
        """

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
    """Operasi PostgREST bersama untuk semua tabel.

    `ambil` konkret di sini: kontrak "tidak ada → `None`" sama untuk setiap
    tabel, jadi tidak ada lagi yang perlu ditimpa subclass.
    """

    def __init__(self, tabel: Callable[[], Any]) -> None:
        self._tabel = tabel

    def ambil(self, kolom: str, identitas: str) -> Baris | None:
        try:
            return self._tabel().select(kolom).eq("id", identitas).single().execute().data
        except APIError as exc:
            # `single()` melempar PGRST116 bila tidak ada baris. Itu "tidak ada",
            # bukan kegagalan, jadi diterjemahkan ke `None` sesuai kontrak.
            if exc.code == _KODE_TANPA_BARIS:
                return None
            raise

    def daftar(self, kolom: str, urutan: str, menurun: bool) -> list[Baris]:
        return self._tabel().select(kolom).order(urutan, desc=menurun).execute().data or []

    def tambah(self, data: Baris) -> list[Baris]:
        return self._tabel().insert(data).execute().data or []

    def ubah(self, identitas: str, data: Baris) -> Baris:
        return self._tabel().update(data).eq("id", identitas).execute().data[0]

    def hapus(self, identitas: str) -> None:
        self._tabel().delete().eq("id", identitas).execute()


class RepositoriKategori(RepositoriSupabase):
    """Repository `categories` — perilaku `ambil` diwarisi dari kontrak."""


class RepositoriPromo(RepositoriSupabase):
    """Repository `promos` — perilaku `ambil` diwarisi dari kontrak."""
