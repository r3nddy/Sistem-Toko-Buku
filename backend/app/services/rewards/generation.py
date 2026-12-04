"""Siklus hidup generasi ulasan AI berbayar: tagih, simpan, refund, pulihkan."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from app.core.security import UserPayload
from app.schemas.ai_review import SpoilerLevel
from app.schemas.rewards import AIReviewGenerationRead, AIReviewSummary
from app.services.rewards import access
from app.services.rewards.core import _now_iso
from app.services.rewards.errors import RewardsError

logger = logging.getLogger(__name__)

#: Generasi `pending` lebih tua dari ini dianggap mati (proses crash) dan
#: direfund oleh job pemulihan.
STALE_GENERATION_AFTER = timedelta(minutes=10)

#: Pemanggil model AI: `(book=..., spoiler_level=...) -> AIReviewResponse`.
ReviewGenerator = Callable[..., Any]


class AiReviewGeneration:
    def get_generation(self, user: UserPayload, generation_id: UUID) -> AIReviewGenerationRead:
        row = self._generasi.get_generation_by_id(generation_id)
        if row is None or str(row["user_id"]) != user.id:
            # Milik orang lain dilaporkan 404, bukan 403.
            raise RewardsError(404, "GENERATION_NOT_FOUND", "Ulasan AI tidak ditemukan.")
        return self._generation_read(row)

    def list_generations(
        self, user: UserPayload, *, page: int, limit: int
    ) -> tuple[list[AIReviewSummary], int]:
        rows, total = self._generasi.list_generations(user.id, page=page, limit=limit)
        return [self._generation_summary(row) for row in rows], total

    @staticmethod
    def _generation_summary(row: dict[str, Any]) -> AIReviewSummary:
        return AIReviewSummary(
            id=UUID(str(row["id"])),
            book_id=UUID(str(row["book_id"])),
            spoiler_level=SpoilerLevel(row["spoiler_level"]),
            access_method=row["access_method"],
            points_spent=int(row.get("points_spent") or 0),
            status=row["status"],
            provider=row.get("provider"),
            created_at=row["created_at"],
            completed_at=row.get("completed_at"),
        )

    @classmethod
    def _generation_read(cls, row: dict[str, Any]) -> AIReviewGenerationRead:
        return AIReviewGenerationRead(
            **cls._generation_summary(row).model_dump(),
            result=row.get("result"),
            failure_reason=row.get("failure_reason"),
        )

    def generate_ai_review(
        self,
        user: UserPayload,
        *,
        book_id: UUID,
        spoiler_level: SpoilerLevel,
        book: dict[str, Any],
        generator: ReviewGenerator,
        idempotency_key: str | None = None,
    ) -> tuple[AIReviewGenerationRead, bool]:
        """Siklus hidup satu generasi AI, tanpa biaya kedua.

        1. Key idempotensi sudah ada → kembalikan baris lama (`reused=True`).
        2. Level yang sama sudah pernah sukses → pakai ulang hasilnya, tanpa
           baris baru dan tanpa biaya.
        3. Hitung akses. Bila berbiaya, sisipkan baris `pending` **dulu**, lalu
           tagih ledger dengan key `ai:<generation_id>`; bila tagihan gagal,
           baris ditandai `failed`.
        4. Panggil generator. Sukses → simpan hasil. Gagal → refund otomatis.
        """
        key = idempotency_key or f"ai:{uuid4()}"
        existing = self._generasi.get_generation(user_id=user.id, idempotency_key=key)
        if existing is not None:
            return self._generation_read(existing), True

        prior = self._generasi.find_success_generation(
            user_id=user.id, book_id=book_id, spoiler_level=spoiler_level.value
        )
        if prior is not None:
            return self._generation_read(prior), True

        rules = self.rules()
        units = self._sumber.count_books_bought(user.id, book_id=book_id)
        decision = access.evaluate_access(
            level=spoiler_level.value, units_bought=units, rules=rules
        )
        generation_id = uuid4()
        created = self._generasi.create_generation(
            generation_id=generation_id,
            user_id=user.id,
            book_id=book_id,
            spoiler_level=spoiler_level.value,
            access_method=decision.method,
            points_spent=decision.cost if decision.method == access.ACCESS_POINTS else 0,
            idempotency_key=key,
        )
        if created is None:
            # Request paralel dengan key/level yang sama menang lebih dulu.
            winner = self._generasi.get_generation(user_id=user.id, idempotency_key=key)
            if winner is None:
                winner = self._generasi.get_unlocked_generation(
                    user_id=user.id, book_id=book_id, spoiler_level=spoiler_level.value
                )
            if winner is not None:
                return self._generation_read(winner), True
            raise RewardsError(
                409, "GENERATION_CONFLICT", "Permintaan ulasan AI yang sama sedang diproses."
            )

        if decision.method == access.ACCESS_POINTS:
            try:
                charge = self._apply(
                    user_id=user.id,
                    delta=-decision.cost,
                    transaction_type="ai_redemption",
                    source_type="ai_generation",
                    source_id=str(generation_id),
                    idempotency_key=f"ai:{generation_id}",
                    book_id=book_id,
                    metadata={"level": spoiler_level.value},
                )
            except RewardsError:
                self._generasi.update_generation(
                    generation_id,
                    status="failed",
                    failure_reason="charge_failed",
                    completed_at=_now_iso(),
                )
                raise
            if charge is not None:
                self._generasi.update_generation(
                    generation_id, redemption_tx_id=str(charge.transaction_id)
                )
                created["redemption_tx_id"] = str(charge.transaction_id)

        return self._finish_generation(created, book=book, generator=generator), False

    def _finish_generation(
        self,
        generation: dict[str, Any],
        *,
        book: dict[str, Any],
        generator: ReviewGenerator,
    ) -> AIReviewGenerationRead:
        """Panggil generator untuk baris `pending`; refund bila gagal."""
        generation_id = str(generation["id"])
        self._generasi.update_generation(generation_id, started_at=_now_iso())
        try:
            review = generator(
                book=book, spoiler_level=SpoilerLevel(generation["spoiler_level"])
            )
        except Exception as exc:
            logger.exception("Generasi AI review %s gagal", generation_id)
            self._refund_generation(generation, reason=f"generation_failed: {exc}")
            return self._generation_read(
                self._generasi.get_generation_by_id(generation["id"]) or generation
            )

        self._generasi.update_generation(
            generation_id,
            status="success",
            result=review.model_dump(mode="json"),
            provider="cache" if getattr(review, "cached", False) else "openrouter",
            completed_at=_now_iso(),
        )
        return self._generation_read(
            self._generasi.get_generation_by_id(generation["id"]) or generation
        )

    def _refund_generation(self, generation: dict[str, Any], *, reason: str) -> None:
        """Kembalikan poin generasi gagal, tepat sekali.

        Bila proses mati setelah tagihan tetapi sebelum `redemption_tx_id`
        tersimpan, transaksi dicari lewat ledger (`source_id = generation.id`)
        sehingga refund tetap bisa dilakukan.
        """
        if generation.get("refund_tx_id"):
            return
        redemption = None
        if generation.get("redemption_tx_id"):
            redemption = self._buku_besar.find_transaction_by_id(generation["redemption_tx_id"])
        if redemption is None:
            redemption = self._buku_besar.find_transaction(
                transaction_type="ai_redemption",
                source_type="ai_generation",
                source_id=str(generation["id"]),
            )
        if redemption is not None:
            self._apply(
                user_id=generation["user_id"],
                delta=abs(int(redemption["points_delta"])),
                transaction_type="refund",
                source_type="ai_generation",
                source_id=str(generation["id"]),
                idempotency_key=f"ai:{generation['id']}:refund",
                book_id=generation.get("book_id"),
                metadata={"reason": reason[:200]},
            )
        self._generasi.update_generation(
            generation["id"],
            status="failed",
            failure_reason=reason[:500],
            completed_at=_now_iso(),
        )

    def recover_stale_generations(
        self, *, older_than: timedelta = STALE_GENERATION_AFTER
    ) -> int:
        """Job pemulihan: generasi `pending` yang mati di tengah jalan direfund."""
        cutoff = (datetime.now(UTC) - older_than).isoformat()
        count = 0
        for generation in self._generasi.list_stale_pending(older_than=cutoff):
            self._refund_generation(generation, reason="stale_pending")
            count += 1
        return count



