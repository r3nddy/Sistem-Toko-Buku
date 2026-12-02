"""Kesalahan domain ulasan buku.

Dulu `review_service` melempar `CommunityError` — tipe milik ruang lingkup yang
berbeda. Akibatnya router ulasan juga menangkap kesalahan komunitas, dan
perubahan aturan grup bisa diam-diam mengubah perilaku ulasan. Tipe sendiri
membuat `except ReviewError` di router tepat sasaran.
"""

from __future__ import annotations

from app.core.service_error import ServiceError


class ReviewError(ServiceError):
    """Kesalahan ulasan yang sudah dipetakan ke status HTTP."""


def conflict(message: str) -> ReviewError:
    """Konflik aturan bisnis (409)."""
    return ReviewError(409, message)


__all__ = ["ReviewError", "conflict"]
