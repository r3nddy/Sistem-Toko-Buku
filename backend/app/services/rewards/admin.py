"""Permukaan admin: aturan reward, penyesuaian manual, backfill, rekonsiliasi."""

from __future__ import annotations

import logging
from uuid import UUID, uuid4

from app.core.security import UserPayload
from app.schemas.rewards import (
    BackfillReport,
    ReconcileReport,
    RewardActivityPage,
    RewardActivityRead,
    RewardRuleRead,
    RewardRulesRead,
)
from app.services.rewards.core import LedgerResult
from app.services.rewards.errors import RewardsError, invalid_request
from app.services.rewards.rule_catalog import RULES_BY_KEY

logger = logging.getLogger(__name__)


class AdminRewards:
    def list_rules(self) -> RewardRulesRead:
        values = self.rules()
        return RewardRulesRead(
            rules=[
                RewardRuleRead(
                    key=definition.key,
                    value=values[definition.key],
                    default=definition.default,
                    max_value=definition.max_value,
                )
                for definition in RULES_BY_KEY.values()
            ]
        )

    def update_rules(self, admin: UserPayload, values: dict[str, int]) -> RewardRulesRead:
        """Ubah aturan lewat RPC `set_reward_rules` (UPDATE + audit satu transaksi)."""
        for key, value in values.items():
            definition = RULES_BY_KEY.get(key)
            if definition is None:
                raise invalid_request(f"Aturan tidak dikenal: {key}")
            if value < 0 or value > definition.max_value:
                raise invalid_request(
                    f"Nilai aturan {key} harus di antara 0 dan {definition.max_value}."
                )
        self._aturan.set_rules(values, actor_id=admin.id)
        return self.list_rules()

    def adjust_points(
        self, admin: UserPayload, *, user_id: UUID, delta: int, reason: str, reference: str | None
    ) -> LedgerResult:
        if delta == 0:
            raise invalid_request("Perubahan poin tidak boleh nol.")
        idem = f"admin:{admin.id}:{reference}" if reference else f"admin:{admin.id}:{uuid4()}"
        result = self._apply(
            user_id=user_id,
            delta=delta,
            transaction_type="admin_adjustment",
            source_type="admin",
            source_id=str(admin.id),
            idempotency_key=idem,
            created_by=admin.id,
            metadata={"reason": reason.strip(), "reference": reference},
        )
        if result is None:  # pragma: no cover - RPC tidak pernah mengembalikan kosong
            raise RewardsError(500, "LEDGER_UNAVAILABLE", "Ledger tidak mengembalikan transaksi.")
        return result

    # ------------------------------------------------------------------
    # Backfill dan rekonsiliasi
    # ------------------------------------------------------------------
    def backfill(self, admin: UserPayload) -> BackfillReport:
        """Beri reward susulan untuk data lama yang memenuhi syarat.

        Aman diulang: seluruh panggilan ledger memakai key deterministik, jadi
        baris yang sudah ada hanya dikembalikan, tidak ditambahkan.
        """
        orders = 0
        rewarded = 0
        total = 0
        for order in self._sumber.list_completed_orders():
            orders += 1
            result = self.reward_order(str(order["id"]))
            if result is not None:
                rewarded += 1
                total += result.points_delta

        reviews = 0
        for review in self._sumber.list_reviews(status="approved"):
            reviews += 1
            try:
                self.reward_review(
                    review_id=review["id"],
                    user_id=review["user_id"],
                    book_id=review["book_id"],
                    reviewer=admin.id,
                )
            except RewardsError as exc:
                logger.warning("Backfill ulasan %s gagal: %s", review["id"], exc)

        messages = 0
        for message in self._sumber.list_approved_messages():
            messages += 1
            activity = self._aktivitas.get_activity(
                user_id=message["sender_id"],
                activity_type="community_contribution",
                source_type="chat_message",
                source_id=message["id"],
            )
            if activity is not None and activity.get("status") == "rewarded":
                continue
            try:
                self.reward_contribution(
                    message_id=message["id"],
                    author_id=message["sender_id"],
                    reviewer=admin.id,
                )
            except RewardsError as exc:
                logger.info("Backfill kontribusi %s dilewati: %s", message["id"], exc)

        return BackfillReport(
            scanned_orders=orders,
            rewarded_orders=rewarded,
            total_points=total,
            reviewed_reviews=reviews,
            approved_messages=messages,
        )

    def reconcile(self) -> ReconcileReport:
        """Bandingkan `profiles.points` dengan jumlah ledger.

        Saldo yang berbeda **dilaporkan**, tidak diperbaiki otomatis — koreksi
        harus lewat penyesuaian admin yang tercatat.
        """
        rows = self._buku_besar.reconcile()
        return ReconcileReport(
            users_checked=self._profil.count_profiles(),
            mismatched=[
                {
                    "user_id": str(row["user_id"]),
                    "profile_points": int(row["cached_points"]),
                    "ledger_sum": int(row["ledger_points"]),
                }
                for row in rows
            ],
        )

    def list_activities(
        self, *, status: str | None, page: int, limit: int
    ) -> RewardActivityPage:
        rows, total = self._aktivitas.list_activities(status=status, page=page, limit=limit)
        return RewardActivityPage(
            items=[
                RewardActivityRead(
                    id=UUID(str(row["id"])),
                    user_id=UUID(str(row["user_id"])),
                    activity_type=row["activity_type"],
                    source_type=row["source_type"],
                    source_id=UUID(str(row["source_id"])),
                    status=row["status"],
                    points_awarded=row.get("points_awarded"),
                    reviewed_by=UUID(str(row["reviewed_by"])) if row.get("reviewed_by") else None,
                    reviewed_at=row.get("reviewed_at"),
                    approved_at=row.get("approved_at"),
                    rejection_reason=row.get("rejection_reason"),
                    created_at=row["created_at"],
                )
                for row in rows
            ],
            total=total,
            page=page,
            limit=limit,
            total_pages=(total + limit - 1) // limit if total else 1,
        )


