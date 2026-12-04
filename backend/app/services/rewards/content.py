"""Reward konten: ulasan buku, kontribusi komunitas, dan jawaban membantu.

Ketiganya memakai ledger yang sama tetapi aturan kelayakannya berbeda, dan
itulah satu-satunya alasan modul ini berubah.
"""

from __future__ import annotations

from uuid import UUID

from app.services.rewards.core import LedgerResult, _now_iso
from app.services.rewards.errors import RewardsError


class ContentRewards:
    def reward_review(
        self,
        *,
        review_id: UUID | str,
        user_id: UUID | str | None = None,
        book_id: UUID | str | None = None,
        reviewer: UUID | str | None = None,
    ) -> LedgerResult | None:
        """Beri poin untuk ulasan yang baru disetujui.

        Maksimal sekali per pengguna per buku: key ledger memakai `book_id`
        (selaras index `uq_point_tx_review_per_book`), bukan `review_id`,
        sehingga ulasan yang dihapus lalu ditulis ulang tidak menghasilkan poin
        kedua. Bila `user_id`/`book_id` tidak diberikan (hook router hanya punya
        `ReviewRead`), keduanya dibaca ulang dari tabel `reviews`.
        """
        if user_id is None or book_id is None:
            stored = self._sumber.get_review(review_id)
            if stored is None:
                raise RewardsError(404, "REVIEW_NOT_FOUND", "Ulasan tidak ditemukan.")
            user_id = user_id or stored["user_id"]
            book_id = book_id or stored["book_id"]

        points = self.rules().get("review_points", 0)
        result: LedgerResult | None = None
        if points > 0:
            result = self._apply(
                user_id=user_id,
                delta=points,
                transaction_type="review_reward",
                source_type="review",
                source_id=str(review_id),
                idempotency_key=f"review:{user_id}:{book_id}",
                created_by=reviewer,
                book_id=book_id,
                metadata={"review_id": str(review_id)},
            )
        self._sumber.mark_review_rewarded(review_id)
        self._aktivitas.upsert_activity(
            user_id=user_id,
            activity_type="review",
            source_type="review",
            source_id=review_id,
            status="rewarded",
            points_awarded=result.points_delta if result else 0,
            reviewed_by=reviewer,
            reviewed_at=_now_iso(),
            approved_at=_now_iso(),
        )
        return result

    # ------------------------------------------------------------------
    # Komunitas
    # ------------------------------------------------------------------
    def reward_contribution(
        self, *, message_id: UUID | str, author_id: UUID | str, reviewer: UUID | str | None = None
    ) -> LedgerResult | None:
        """Poin kontribusi setelah moderator menyetujui pesan (cap harian).

        Cap ditegakkan RPC (`p_daily_cap` + `p_cap_type`) memakai zona
        Asia/Jakarta, sehingga dua request paralel tidak bisa melewatinya.
        """
        rules = self.rules()
        points = rules.get("community_contribution_points", 0)
        if points <= 0:
            return None
        result = self._apply(
            user_id=author_id,
            delta=points,
            transaction_type="community_reward",
            source_type="chat_message",
            source_id=str(message_id),
            idempotency_key=f"community:{message_id}:contribution",
            created_by=reviewer,
            daily_cap=rules.get("community_contribution_daily_cap"),
            cap_type="community_reward",
            metadata={"kind": "contribution"},
        )
        self._mark_activity(
            user_id=author_id,
            activity_type="community_contribution",
            source_id=message_id,
            result=result,
            reviewer=reviewer,
        )
        return result

    def reward_helpful_answer(self, *, message_id: UUID | str) -> LedgerResult | None:
        """Poin penulis balasan setelah jumlah penanda "membantu" cukup.

        Idempotensi ganda: key ledger per pesan dan index unik
        `uq_point_tx_community (user_id, source_type, source_id)`.
        """
        message = self._sumber.get_message(message_id)
        if message is None or message.get("deleted_at") or not message.get("parent_message_id"):
            return None
        rules = self.rules()
        minimum = rules.get("helpful_answer_min_marks", 0)
        if minimum <= 0 or self._sumber.count_helpful_marks(message_id) < minimum:
            return None
        points = rules.get("helpful_answer_points", 0)
        if points <= 0:
            return None
        result = self._apply(
            user_id=message["sender_id"],
            delta=points,
            transaction_type="community_reward",
            source_type="chat_message",
            source_id=str(message_id),
            idempotency_key=f"community:{message_id}:helpful",
            daily_cap=rules.get("helpful_answer_daily_cap"),
            cap_type="community_reward",
            metadata={"kind": "helpful_answer"},
        )
        self._mark_activity(
            user_id=message["sender_id"],
            activity_type="helpful_answer",
            source_id=message_id,
            result=result,
        )
        return result

    def _mark_activity(
        self,
        *,
        user_id: UUID | str,
        activity_type: str,
        source_id: UUID | str,
        result: LedgerResult | None,
        reviewer: UUID | str | None = None,
    ) -> None:
        """Catat baris `rewarded` di `reward_activities` untuk audit admin.

        Ditulis **setelah** ledger sukses; bila proses mati di antara keduanya,
        ledger sudah idempoten dan backfill menuliskan baris yang tertinggal.
        """
        if result is None:
            return
        now = _now_iso()
        self._aktivitas.upsert_activity(
            user_id=user_id,
            activity_type=activity_type,
            source_type="chat_message",
            source_id=source_id,
            status="rewarded",
            points_awarded=result.points_delta,
            reviewed_by=reviewer,
            reviewed_at=now,
            approved_at=now,
        )


