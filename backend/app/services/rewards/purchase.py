"""Reward pembelian: poin saat pesanan selesai, ditarik saat dibatalkan."""

from __future__ import annotations

from decimal import Decimal

from app.services.rewards import access
from app.services.rewards.core import LedgerResult


class PurchaseRewards:
    def reward_order(self, order_id: str) -> LedgerResult | None:
        """Beri poin bila pesanan berstatus `completed`. Idempoten per pesanan.

        Catatan: index `uq_point_tx_purchase_per_order` membatasi satu reward
        pembelian per pesanan seumur hidup. Pesanan selesai → dibatalkan (poin
        ditarik) → selesai lagi **tidak** mendapat poin kedua; koreksi semacam
        itu dilakukan admin lewat penyesuaian manual yang tercatat.
        """
        order = self._sumber.get_order(order_id)
        if order is None or order.get("status") != "completed":
            return None
        if not order.get("user_id"):
            return None
        per_unit = self.rules().get("purchase_points_per_10000", 0)
        delta = access.purchase_points(order.get("total"), per_unit)
        if delta <= 0:
            return None
        return self._apply(
            user_id=order["user_id"],
            delta=delta,
            transaction_type="purchase_reward",
            source_type="order",
            source_id=str(order_id),
            idempotency_key=f"order:{order_id}:purchase",
            metadata={
                "total_paid": str(Decimal(str(order.get("total") or 0))),
                "per_10000": per_unit,
            },
        )

    def reverse_order(self, order_id: str) -> LedgerResult | None:
        """Tarik kembali poin pembelian saat pesanan dibatalkan.

        Keberadaan transaksi pembelian di ledger dijadikan syarat (bukan
        `old_status`), sehingga pembatalan berulang atau proses yang mati di
        tengah jalan tidak pernah menghasilkan reversal ganda — index unik
        `uq_point_tx_reversal_per_order` menjadi jaring pengaman terakhir.
        """
        purchase = self._buku_besar.find_transaction(
            transaction_type="purchase_reward", source_type="order", source_id=str(order_id)
        )
        if purchase is None:
            return None
        return self._apply(
            user_id=purchase["user_id"],
            delta=-abs(int(purchase["points_delta"])),
            transaction_type="order_reversal",
            source_type="order",
            source_id=str(order_id),
            idempotency_key=f"order:{order_id}:reversal",
            metadata={"reason": "order_cancelled", "purchase_tx": str(purchase["id"])},
        )


