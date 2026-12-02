"""Kesalahan domain Book Community.

Service tidak boleh mengimpor FastAPI: ia hanya melempar `CommunityError`
dengan status HTTP yang sudah ditentukan. Router menerjemahkannya menjadi
`HTTPException` dengan detail yang sama.

Pilihan status sengaja berbeda per situasi supaya tidak membocorkan eksistensi:

- **404** — grup tidak ada, grup privat yang belum diikuti, atau resource yang
  berada di grup lain. Pemanggil tidak bisa membedakan "tidak ada" dari
  "tidak untuk Anda".
- **403** — resource terlihat (grup publik / sudah diikuti) tetapi aksi ini
  tidak diizinkan untuk role pemanggil.
- **409** — konflik aturan (nama grup sudah dipakai, sudah anggota, owner ingin
  keluar tanpa memindahkan kepemilikan, dst).
"""

from __future__ import annotations

from app.core.service_error import ServiceError


class CommunityError(ServiceError):
    """Kesalahan grup/pesan. Bentuknya dari `ServiceError`; tipe ini menjaga
    `except CommunityError` di router komunitas tetap sempit."""


def not_found_group() -> CommunityError:
    """Grup tidak ada atau tidak boleh diketahui pemanggil."""
    return CommunityError(404, "Grup tidak ditemukan.")


def forbidden(message: str) -> CommunityError:
    """Aksi tidak diizinkan untuk role pemanggil."""
    return CommunityError(403, message)


def conflict(message: str) -> CommunityError:
    """Konflik aturan bisnis."""
    return CommunityError(409, message)


__all__ = [
    "CommunityError",
    "conflict",
    "forbidden",
    "not_found_group",
]
