"""Kategori produk (`categories`).

CRUD sederhana tanpa aturan bisnis tambahan: validasi bentuk payload dilakukan
schema Pydantic (`app.schemas.category`), dan pembatasan peran admin dilakukan
di layer API (`require_admin`). Service ini hanya menerjemahkan DTO ke operasi
tabel.

Service ini mewarisi `SupabaseTableService` (`app/services/base.py`), jadi
`get_all`/`create`/`update`/`delete`/`get_by_id` tidak ditulis ulang di sini —
hanya dua implementasi yang memang khas `categories` yang diisi: urutan
(`name`) dan bentuk respons (baris apa adanya). Semantik "tidak ada" sama
dengan semua tabel: `get_by_id` mengembalikan `None`.
"""

from typing import Any

from app.core.supabase import supabase_admin
from app.schemas.category import CategoryCreate, CategoryUpdate
from app.services.base import SupabaseTableService
from app.services.kesalahan_katalog import EntriTidakDitemukan
from app.services.kontrak_tabel import LayananKategori
from app.services.repositori_tabel import RepositoriKategori


class CategoryService(SupabaseTableService, LayananKategori[CategoryCreate, CategoryUpdate]):
    """Akses tabel `categories`. Mewarisi kerangka CRUD dari `SupabaseTableService`."""

    jenis_repositori = RepositoriKategori
    TABLE = "categories"

    # --- Implementasi kontrak abstract -------------------------------

    def _client(self) -> Any:
        """Klien PostgREST, dibaca dari global modul ini **tiap kali dipanggil**.

        Harus lookup modul, bukan disalin ke atribut instance saat `__init__`:
        pengujian mengganti `app.services.category_service.supabase_admin`, dan
        singleton `category_service` sudah terbentuk sebelum penggantian itu.
        """
        return supabase_admin

    def _order_clause(self) -> tuple[str, bool]:
        """Kategori diurutkan menurut nama, menaik."""
        return ("name", False)

    def _serialize(self, row: dict[str, Any]) -> dict[str, Any]:
        """Baris kategori dikembalikan apa adanya — tidak ada nilai turunan."""
        return row

    def update(self, identitas: str, payload: CategoryUpdate) -> dict[str, Any]:
        """Perubahan parsial: field yang bernilai `None` tidak ikut dikirim.

        Sengaja di-override (bukan memakai kerangka induk yang memakai
        `exclude_unset`) karena kontrak API kategori selama ini memperlakukan
        `null` sebagai "jangan ubah".

        LSP: postcondition sama dengan `PromoService.update` (kontrak
        `LayananTabel`). ID tidak ada memunculkan `EntriTidakDitemukan` sebelum
        menulis, dan patch kosong mengembalikan baris lama tanpa query tulis.
        """
        current = self._pastikan_ada(identitas)
        update_data = {k: v for k, v in payload.model_dump().items() if v is not None}
        if not update_data:
            return current
        return self._serialize(self._repositori.ubah(identitas, update_data))

    def _before_delete(self, identitas: str) -> None:
        """Hook induk: kategori yang tidak ada tidak boleh "berhasil" dihapus (LSP)."""
        self._pastikan_ada(identitas)

    # --- Aturan "kategori harus ada" — satu tempat, bukan salinan per router --

    def _pastikan_ada(self, category_id: str) -> dict[str, Any]:
        """Baris kategori, atau `EntriTidakDitemukan` (diterjemahkan 404 oleh `main.py`)."""
        row = self.get_by_id(category_id)
        if not row:
            raise EntriTidakDitemukan(f"Kategori dengan ID {category_id} tidak ditemukan.")
        return row

    def update_checked(self, category_id: str, payload: CategoryUpdate) -> dict[str, Any]:
        """Alias `update`; pemeriksaan 404 kini milik `update` sendiri (LSP)."""
        return self.update(category_id, payload)

    def delete_checked(self, category_id: str) -> dict[str, Any]:
        """Seperti `delete`, tetapi 404 bila tidak ada; kembalikan baris yang dihapus.

        Baris lama dikembalikan karena respons router menyebut nama kategori
        yang dihapus.
        """
        existing = self._pastikan_ada(category_id)
        # Langsung ke repositori: `delete()` akan memanggil `_before_delete`,
        # yang membaca baris yang sama sekali lagi.
        self._repositori.hapus(category_id)
        return existing


category_service = CategoryService()


# Impor `CategoryCreate` dipertahankan sebagai bagian kontrak modul, meski
# pembuatan baris kini dilayani kerangka induk (`SupabaseTableService.create`).
__all__ = ["CategoryCreate", "CategoryService", "category_service"]
