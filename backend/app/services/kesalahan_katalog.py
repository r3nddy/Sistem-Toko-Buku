"""Kesalahan operasi kategori dan promo, tanpa dependensi FastAPI."""

from collections.abc import Iterator
from contextlib import contextmanager

from app.core.errors import SERVICE_ERRORS


class KesalahanKatalog(ValueError):
    """Operasi katalog ditolak; pesannya menjadi detail respons."""

    status_code = 400


class EntriTidakDitemukan(KesalahanKatalog):
    """Kategori atau promo yang diminta tidak tersedia."""

    status_code = 404


class PromoNotFound(EntriTidakDitemukan):
    """Promo yang akan diubah atau dihapus tidak tersedia."""


@contextmanager
def operasi_katalog(pesan: str, *, validasi_langsung: bool = False) -> Iterator[None]:
    """Beri konteks pada kegagalan tulis tanpa mengubah pesan validasi lama."""
    try:
        yield
    except KesalahanKatalog:
        # Termasuk `EntriTidakDitemukan`: status 404 dan pesannya sudah final,
        # tidak boleh dibungkus menjadi "Gagal memperbarui ...: ..." berstatus 400.
        # Pemanggil menaruh `*_checked` di dalam blok ini, jadi aturan itu harus
        # berlaku di sini.
        raise
    except SERVICE_ERRORS as exc:
        detail = str(exc) if validasi_langsung and isinstance(exc, ValueError) else f"{pesan}: {exc}"
        raise KesalahanKatalog(detail) from exc
