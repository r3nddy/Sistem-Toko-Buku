"""Pembatas laju untuk permintaan yang memicu kerja mahal (scrape paksa).

Sebelumnya `_LAST_FORCE_REFRESH` adalah dict global di router marketplace.
State global yang bisa berubah membuat perilaku sulit diuji dan menyembunyikan
ketergantungan. Kelas ini memindahkannya ke objek yang dapat disuntikkan dan
memakai `clock` yang bisa diganti — pola yang sama dengan `SendRateLimiter`
dan `FullAttemptCooldown`.
"""

from __future__ import annotations

import time
from collections.abc import Callable


class CooldownGuard:
    """Jeda minimum per kunci (mis. `book_id`) sebelum aksi yang sama boleh diulang."""

    def __init__(
        self,
        cooldown_seconds: float,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._cooldown = cooldown_seconds
        self._clock = clock
        self._last: dict[str, float] = {}

    @property
    def cooldown_seconds(self) -> float:
        return self._cooldown

    def remaining(self, key: str) -> int:
        """Sisa detik sebelum `key` boleh dipakai lagi; `0` bila sudah boleh."""
        last = self._last.get(key)
        if last is None:
            return 0
        elapsed = self._clock() - last
        if elapsed >= self._cooldown:
            return 0
        return int(self._cooldown - elapsed) + 1

    def touch(self, key: str) -> None:
        """Catat pemakaian sekarang."""
        self._last[key] = self._clock()

    def reset(self) -> None:
        """Lupakan seluruh catatan (dipakai pengujian)."""
        self._last.clear()
