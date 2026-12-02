"""Kesalahan domain yang dipetakan ke status HTTP.

Layer service tidak mengimpor FastAPI; ia melempar error berkode status, dan
layer API menerjemahkannya menjadi `HTTPException`. Dulu setiap domain punya
class sendiri dengan atribut yang sama (`status_code`, `detail`) dan helper
persis sama di `app/api/deps.py`. Basis bersama ini menghapus duplikasi itu.

Turunan dipertahankan per domain supaya `except` di router tetap sempit:
`except ReviewError` tidak menangkap kesalahan komunitas, dan sebaliknya.
"""

from __future__ import annotations


class ServiceError(Exception):
    """Kesalahan domain dengan status HTTP dan pesan siap tampil ke pengguna."""

    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message

    @property
    def detail(self) -> str:
        return self.message
