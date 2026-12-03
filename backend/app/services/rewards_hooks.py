"""Hook Book Rewards yang dipicu aksi domain lain (moderasi ulasan & komunitas).

Sebelumnya ketiga fungsi ini hidup di router (`app/api/v1/community.py`,
`app/api/v1/reviews.py`), padahal keputusan "kapan memberi poin" adalah aturan
bisnis, bukan HTTP. Sekarang router hanya menyusun objek ini dan meneruskan
metodenya sebagai callback.

Kebijakan yang dijaga sama seperti sebelumnya:

- Kegagalan reward **tidak** menggagalkan aksi utamanya (moderasi pesan tetap
  tersimpan; poinnya saja yang tertinggal dan bisa disusulkan backfill admin).
- Pengecualiannya ulasan: hook dipanggil **sebelum** commit moderasi sehingga
  kegagalan ledger membatalkan keputusan — tidak ada ulasan "approved" tanpa
  poin.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import Any
from uuid import UUID

from app.core.security import UserPayload
from app.schemas.community import MessageModeration
from app.schemas.review import ReviewRead
from app.services.rewards.service import RewardsService

logger = logging.getLogger(__name__)


class RewardHooks:
    """Callback reward untuk fitur lain; ledger berjalan di thread terpisah.

    `to_thread` disuntikkan agar pengujian tidak butuh thread sungguhan.
    """

    def __init__(
        self,
        rewards: RewardsService,
        *,
        to_thread: Callable[..., Awaitable[Any]] = asyncio.to_thread,
    ) -> None:
        self._rewards = rewards
        self._to_thread = to_thread

    # ------------------------------------------------------------------ ulasan
    async def review_approved(self, admin: UserPayload, review: ReviewRead) -> None:
        """Poin ulasan yang baru disetujui. Dipanggil **sebelum** commit moderasi.

        Ledger berjalan di koneksi PostgREST terpisah (sinkron) karena RPC hanya
        tersedia untuk `service_role`; idempotensinya per (pengguna, buku)
        membuat pemanggilan ulang aman.
        """
        await self._to_thread(
            self._rewards.reward_review, review_id=review.id, reviewer=admin.id
        )

    # --------------------------------------------------------------- komunitas
    async def contribution_approved(
        self,
        moderator: UserPayload,
        message_id: UUID,
        author_id: UUID,
        payload: MessageModeration,
    ) -> None:
        """Poin kontribusi untuk pesan yang disetujui; kegagalan hanya dicatat."""
        try:
            await self._to_thread(
                self._rewards.reward_contribution,
                message_id=message_id,
                author_id=author_id,
                reviewer=moderator.id,
            )
        except Exception:
            logger.exception("Reward kontribusi %s gagal", message_id)

    async def answer_helpful(self, message_id: UUID) -> None:
        """Poin penulis jawaban setelah tanda "membantu" cukup."""
        try:
            await self._to_thread(self._rewards.reward_helpful_answer, message_id=message_id)
        except Exception:
            logger.exception("Reward jawaban membantu %s gagal", message_id)
