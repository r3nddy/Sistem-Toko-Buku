"""Penagihan pesan AI Book Advisor: biaya, potong, refund, cek retry."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from app.core.security import UserPayload
from app.services.rewards.core import LedgerResult
from app.services.rewards.errors import RewardsError, invalid_request


class AdvisorBilling:
    def advisor_message_cost(self) -> int:
        """Biaya satu pesan advisor dari `reward_rules` (fallback 10 poin)."""
        return max(0, int(self.rules().get("advisor_message_points", 0)))

    def charge_advisor_message(
        self, user: UserPayload, *, message_id: UUID | str, cost: int
    ) -> LedgerResult:
        """Potong biaya satu pesan advisor, tepat sekali per `message_id`.

        Pemotongan dilakukan **sebelum** model dipanggil (reservasi): RPC
        mengunci baris profil dan menolak saldo negatif, sehingga dua request
        bersamaan tidak bisa menembus saldo. RPC selesai dalam satu transaksi
        singkat — tidak ada transaksi database yang terbuka selama menunggu
        provider AI. Key deterministik `advisor:<message_id>:charge` membuat
        kirim ulang request tidak memotong dua kali.
        """
        if cost <= 0:
            raise invalid_request("Biaya pesan advisor harus lebih dari nol.")
        result = self._apply(
            user_id=user.id,
            delta=-cost,
            transaction_type="ai_chat_charge",
            source_type="ai_chat",
            source_id=str(message_id),
            idempotency_key=f"advisor:{message_id}:charge",
            metadata={"kind": "advisor_chat"},
        )
        if result is None:  # pragma: no cover - RPC tidak pernah mengembalikan kosong
            raise RewardsError(503, "LEDGER_UNAVAILABLE", "Ledger tidak mengembalikan transaksi.")
        return result

    def refund_advisor_message(
        self,
        user: UserPayload,
        *,
        message_id: UUID | str,
        charged: int,
        reason: str,
    ) -> LedgerResult | None:
        """Kembalikan poin pesan yang gagal diproses provider, tepat sekali.

        Key `advisor:<message_id>:refund` menjadikan refund idempoten: retry
        atau dua request paralel tidak menambah saldo dua kali.
        """
        if charged <= 0:
            return None
        return self._apply(
            user_id=user.id,
            delta=abs(charged),
            transaction_type="refund",
            source_type="ai_chat",
            source_id=str(message_id),
            idempotency_key=f"advisor:{message_id}:refund",
            metadata={"reason": reason[:200]},
        )

    def find_advisor_charge(self, *, message_id: UUID | str) -> dict[str, Any] | None:
        """Transaksi tagihan yang sudah ada untuk pesan ini (cek retry)."""
        return self._buku_besar.find_transaction(
            transaction_type="ai_chat_charge",
            source_type="ai_chat",
            source_id=str(message_id),
        )


