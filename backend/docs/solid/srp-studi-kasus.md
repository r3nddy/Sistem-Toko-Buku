# SRP pada class `CategoryService`

## 1. Konsep dan masalah: sebelum refactoring

Berikut isi lengkap `category_service.py` dari revisi `e35cc55^`. Perhatikan dua method terakhir: `get_by_id()` menyusun query detail, sedangkan `update()` memilih field yang boleh berubah **dan** menjalankan query pembaruan. Akibatnya, perubahan cara SDK Supabase menyimpan data ikut memaksa class kategori berubah.

```python
"""Kategori produk (`categories`).

CRUD sederhana tanpa aturan bisnis tambahan: validasi bentuk payload dilakukan
schema Pydantic (`app.schemas.category`), dan pembatasan peran admin dilakukan
di layer API (`require_admin`). Service ini hanya menerjemahkan DTO ke operasi
tabel.

Service ini mewarisi `SupabaseTableService` (`app/services/base.py`), jadi
`get_all`/`create`/`update`/`delete` tidak ditulis ulang di sini — hanya tiga
implementasi yang memang khas `categories` yang diisi: urutan (`name`), bentuk
respons (baris apa adanya), dan semantik "tidak ada" (`.single()` melempar error).
"""

from typing import Any

from app.core.supabase import supabase_admin
from app.schemas.category import CategoryCreate, CategoryUpdate
from app.services.base import SupabaseTableService


class CategoryService(SupabaseTableService):
    """Akses tabel `categories`. Mewarisi kerangka CRUD dari `SupabaseTableService`."""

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

    def get_by_id(self, category_id: str) -> dict[str, Any] | None:
        """Satu kategori; `None` bila tidak ada.

        Memakai `.single()` sehingga PostgREST melempar error ketika barisnya
        kosong — perilaku ini dipertahankan persis seperti sebelumnya.
        """
        res = self._table().select(self.COLUMNS).eq("id", category_id).single().execute()
        return res.data

    def update(self, category_id: str, payload: CategoryUpdate) -> dict[str, Any]:
        """Perubahan parsial: field yang bernilai `None` tidak ikut dikirim.

        Sengaja di-override (bukan memakai kerangka induk yang memakai
        `exclude_unset`) karena kontrak API kategori selama ini memperlakukan
        `null` sebagai "jangan ubah".
        """
        update_data = {k: v for k, v in payload.model_dump().items() if v is not None}
        res = self._table().update(update_data).eq("id", category_id).execute()
        return res.data[0]


category_service = CategoryService()


# Impor `CategoryCreate` dipertahankan sebagai bagian kontrak modul, meski
# pembuatan baris kini dilayani kerangka induk (`SupabaseTableService.create`).
__all__ = ["CategoryCreate", "CategoryService", "category_service"]
```

## 2. Solusi refactoring: sesudah SRP

Berikut isi lengkap [`category_service.py`](../../app/services/category_service.py) sekarang. Bandingkan `get_by_id()` dan `update()` dengan versi sebelumnya: aturan kategori tetap di service, operasi baca dan tulis baris didelegasikan ke objek `self._repositori`.

```python
"""Kategori produk (`categories`).

CRUD sederhana tanpa aturan bisnis tambahan: validasi bentuk payload dilakukan
schema Pydantic (`app.schemas.category`), dan pembatasan peran admin dilakukan
di layer API (`require_admin`). Service ini hanya menerjemahkan DTO ke operasi
tabel.

Service ini mewarisi `SupabaseTableService` (`app/services/base.py`), jadi
`get_all`/`create`/`update`/`delete` tidak ditulis ulang di sini — hanya tiga
implementasi yang memang khas `categories` yang diisi: urutan (`name`), bentuk
respons (baris apa adanya), dan semantik "tidak ada" (`.single()` melempar error).
"""

from typing import Any

from app.core.supabase import supabase_admin
from app.schemas.category import CategoryCreate, CategoryUpdate
from app.services.base import SupabaseTableService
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

    def get_by_id(self, category_id: str) -> dict[str, Any] | None:
        """Satu kategori; `None` bila tidak ada.

        Memakai `.single()` sehingga PostgREST melempar error ketika barisnya
        kosong — perilaku ini dipertahankan persis seperti sebelumnya.
        """
        return self._repositori.ambil(self.COLUMNS, category_id)

    def update(self, category_id: str, payload: CategoryUpdate) -> dict[str, Any]:
        """Perubahan parsial: field yang bernilai `None` tidak ikut dikirim.

        Sengaja di-override (bukan memakai kerangka induk yang memakai
        `exclude_unset`) karena kontrak API kategori selama ini memperlakukan
        `null` sebagai "jangan ubah".
        """
        update_data = {k: v for k, v in payload.model_dump().items() if v is not None}
        return self._repositori.ubah(category_id, update_data)


category_service = CategoryService()


# Impor `CategoryCreate` dipertahankan sebagai bagian kontrak modul, meski
# pembuatan baris kini dilayani kerangka induk (`SupabaseTableService.create`).
__all__ = ["CategoryCreate", "CategoryService", "category_service"]
```

**Ke mana query berpindah?** Berikut kedua class implementasi dari [`repositori_tabel.py`](../../app/services/repositori_tabel.py). `RepositoriKategori` mendefinisikan `ambil()` dan mewarisi `ubah()` dari `RepositoriSupabase`.

```python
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
```

| Permintaan perubahan | Sebelum | Sesudah |
|---|---|---|
| Ubah aturan `null` saat kategori diperbarui | `CategoryService.update()` | Tetap `CategoryService.update()` |
| Ubah cara query pembaruan dijalankan | `CategoryService.update()` | `RepositoriSupabase.ubah()` |

Contoh: untuk `{"name": "Novel", "description": null}`, kedua versi hanya mengirim `name` ke database. **Service menentukan apa yang diubah; repository menangani cara menyimpannya.**

## Ringkasan studi kasus

1. **Konsep dan masalah.** SRP berarti satu class punya satu alasan utama untuk berubah. Sebelumnya, `CategoryService.update()` mengatur arti `null` sekaligus menyusun query Supabase. Akibatnya, perubahan aturan kategori dan perubahan cara menjalankan query sama-sama mengharuskan kita mengedit `CategoryService`.
2. **Solusi refactoring.** `CategoryService.update()` tetap mengabaikan field bernilai `None`, lalu memanggil `self._repositori.ubah(...)`. `RepositoriKategori` mewarisi method `ubah()` dari `RepositoriSupabase` untuk menyimpan data. Jika cara menjalankan query berubah, cukup ubah method repository tersebut; aturan `null` di service tetap sama.
