"""Ringkasan poin, riwayat transaksi, dan saldo milik satu pengguna.

Hanya membaca: tidak ada satu pun jalur di sini yang mengubah saldo.
"""

from __future__ import annotations

from uuid import UUID

from app.core.security import UserPayload
from app.schemas.ai_review import SpoilerLevel
from app.schemas.rewards import (
    PointTransactionPage,
    PointTransactionRead,
    RewardsMe,
    SpoilerAccessRead,
)
from app.services.rewards import access
from app.services.rewards.errors import RewardsError

#: Jumlah baris "reward terbaru" di ringkasan `me`.
RECENT_REWARDS_LIMIT = 5

_REWARD_TYPES = (
    "purchase_reward",
    "review_reward",
    "community_reward",
    "admin_adjustment",
)


class AccountRewards:
    def get_me(self, user: UserPayload, *, book_id: UUID | None = None) -> RewardsMe:
        profile = self._profil.get_profile(user.id)
        if profile is None:
            raise RewardsError(404, "PROFILE_NOT_FOUND", "Profil tidak ditemukan.")
        rules = self.rules()
        total_units = self._sumber.count_books_bought(user.id)
        units = (
            self._sumber.count_books_bought(user.id, book_id=book_id)
            if book_id is not None
            else total_units
        )
        levels: dict[str, SpoilerAccessRead] = {}
        for level in ("no_spoiler", "low", *access.PAID_LEVELS):
            decision = access.evaluate_access(level=level, units_bought=units, rules=rules)
            unlocked = decision.granted
            if not unlocked and book_id is not None:
                unlocked = (
                    self._generasi.find_success_generation(
                        user_id=user.id, book_id=book_id, spoiler_level=level
                    )
                    is not None
                )
            levels[level] = SpoilerAccessRead(
                level=SpoilerLevel(level),
                method=decision.method,
                cost=decision.cost,
                units_bought=units,
                min_units=decision.min_units,
                unlocked=unlocked,
            )

        recent, _ = self._buku_besar.list_transactions(user.id, page=1, limit=50)
        rewards = [
            row
            for row in recent
            if row.get("transaction_type") in _REWARD_TYPES
            and int(row.get("points_delta") or 0) > 0
        ][:RECENT_REWARDS_LIMIT]
        return RewardsMe(
            points=int(profile.get("points") or 0),
            total_books_bought=total_units,
            spoiler_access=levels,
            recent_rewards=[
                {
                    "transaction_type": row["transaction_type"],
                    "points_delta": int(row["points_delta"]),
                    "created_at": row["created_at"],
                }
                for row in rewards
            ],
        )

    def list_transactions(
        self, user: UserPayload, *, page: int, limit: int
    ) -> PointTransactionPage:
        rows, total = self._buku_besar.list_transactions(user.id, page=page, limit=limit)
        return PointTransactionPage(
            items=[
                PointTransactionRead(
                    id=UUID(str(row["id"])),
                    points_delta=int(row["points_delta"]),
                    balance_after=int(row["balance_after"]),
                    transaction_type=row["transaction_type"],
                    source_type=row["source_type"],
                    source_id=row["source_id"],
                    book_id=UUID(str(row["book_id"])) if row.get("book_id") else None,
                    metadata=dict(row.get("metadata") or {}),
                    created_at=row["created_at"],
                )
                for row in rows
            ],
            total=total,
            page=page,
            limit=limit,
            total_pages=(total + limit - 1) // limit if total else 1,
        )

    def spoiler_access(
        self, user: UserPayload, book_id: UUID
    ) -> dict[str, SpoilerAccessRead]:
        return self.get_me(user, book_id=book_id).spoiler_access

    def get_balance(self, user: UserPayload) -> int:
        """Saldo terkini dari `profiles.points`; `PROFILE_NOT_FOUND` bila tak ada."""
        profile = self._profil.get_profile(user.id)
        if profile is None:
            raise RewardsError(404, "PROFILE_NOT_FOUND", "Profil tidak ditemukan.")
        return int(profile.get("points") or 0)

