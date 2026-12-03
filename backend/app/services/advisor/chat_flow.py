"""Alur berbayar satu pesan AI Book Advisor: biaya → potong → jawab → refund.

Sebelumnya seluruh orkestrasi ini hidup di router (`app/api/v1/book_advisor.py`):
router membaca aturan harga, memotong ledger, memanggil service, lalu memutuskan
refund. Itu business logic di layer HTTP — tepat pelanggaran SRP yang ingin
dihindari. Modul ini memindahkannya ke satu class yang dapat diuji tanpa HTTP.

Kebijakan tetap sama, seluruhnya diputuskan backend:

1. Biaya dibaca dari `reward_rules` dan **dipotong dulu** lewat RPC atomik
   sebelum provider dipanggil. Saldo kurang → `RewardsError` 400; provider
   tidak pernah dipanggil dan saldo tidak berubah.
2. Provider gagal / katalog tak terjangkau → poin dikembalikan
   (`advisor:<message_id>:refund`), idempoten.
3. Key idempotensi memakai `message_id`, jadi retry tidak memotong dua kali.
4. Tidak ada transaksi database terbuka selama menunggu provider: RPC ledger
   selesai sebelum model dipanggil.

Modul ini **tidak** mengimpor FastAPI; kegagalan katalog dilempar sebagai
`ServiceError(503)` dan diterjemahkan router.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from http import HTTPStatus
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy.exc import SQLAlchemyError

from app.core.security import UserPayload
from app.core.service_error import ServiceError
from app.schemas.book_advisor import (
    AdvisorChatRequest,
    AdvisorChatResponse,
    AdvisorOutcome,
)
from app.services.advisor.service import BookAdvisorService
from app.services.rewards.errors import RewardsError
from app.services.rewards.service import RewardsService

logger = logging.getLogger(__name__)

#: Kegagalan baca katalog yang bukan bug pemrograman (DB tidak terjangkau).
CATALOG_UNREACHABLE = (SQLAlchemyError, OSError)


class CatalogUnavailable(ServiceError):
    """Katalog tidak dapat dibaca saat memproses pesan."""

    def __init__(self) -> None:
        super().__init__(
            HTTPStatus.SERVICE_UNAVAILABLE,
            "Katalog buku sedang tidak dapat diakses. Coba lagi beberapa saat lagi.",
        )


class AdvisorChatFlow:
    """Satu unit kerja berbayar untuk satu pesan advisor."""

    def __init__(
        self,
        rewards: RewardsService,
        *,
        to_thread: Callable[..., Awaitable[Any]] = asyncio.to_thread,
    ) -> None:
        self._rewards = rewards
        # Disuntikkan agar pengujian tidak perlu thread sungguhan.
        self._to_thread = to_thread

    async def pricing(self, user: UserPayload) -> dict[str, int]:
        """Biaya per pesan dan saldo pengguna, untuk ditampilkan sebelum kirim."""
        cost = await self._to_thread(self._rewards.advisor_message_cost)
        balance = await self._to_thread(self._rewards.get_balance, user)
        return {"points_cost": cost, "points_balance": balance}

    async def run(
        self,
        user: UserPayload,
        payload: AdvisorChatRequest,
        service: BookAdvisorService,
    ) -> AdvisorChatResponse:
        """Jalankan satu giliran percakapan beserta tagihannya."""
        message_id = payload.message_id or uuid4()

        cost = 0
        if service.ai_enabled:
            cost = await self._to_thread(self._rewards.advisor_message_cost)
            if cost > 0:
                # Reservasi: dipotong sebelum AI dipanggil. Bila saldo kurang,
                # RPC menolak dan tidak ada yang berubah — provider tidak
                # pernah dipanggil.
                await self._to_thread(
                    self._rewards.charge_advisor_message,
                    user,
                    message_id=message_id,
                    cost=cost,
                )

        try:
            result = await service.chat(user.id, payload)
        except CATALOG_UNREACHABLE:
            logger.exception("Katalog buku tidak dapat dibaca saat memproses book advisor")
            # Poin sudah dipotong tetapi provider tidak pernah dipanggil: kembalikan.
            await self._refund(user, message_id, cost, "catalog_unreachable")
            raise CatalogUnavailable() from None

        refunded = 0
        if result.outcome is AdvisorOutcome.PROVIDER_FAILED and cost > 0:
            refunded = await self._refund(user, message_id, cost, "provider_failed")
        elif result.outcome is AdvisorOutcome.UNCONFIGURED and cost > 0:
            # Perkiraan `ai_enabled` salah: tidak ada panggilan AI, tidaklah pantas ditagih.
            refunded = await self._refund(user, message_id, cost, "ai_not_invoked")

        return result.model_copy(
            update={
                "message_id": message_id,
                "points_cost": cost,
                "points_charged": max(0, cost - refunded),
                "points_refunded": refunded,
                "points_balance": await self._to_thread(self._rewards.get_balance, user),
            }
        )

    async def _refund(
        self, user: UserPayload, message_id: UUID, charged: int, reason: str
    ) -> int:
        """Refund idempoten; mengembalikan jumlah poin yang dikembalikan (0 bila gagal)."""
        if charged <= 0:
            return 0
        try:
            await self._to_thread(
                self._rewards.refund_advisor_message,
                user,
                message_id=message_id,
                charged=charged,
                reason=reason,
            )
        except RewardsError:
            # Refund yang gagal tidak boleh menghapus balasan; ledger tetap
            # konsisten dan admin dapat menyesuaikan secara manual.
            logger.exception("Refund pesan advisor %s gagal", message_id)
            return 0
        return charged
