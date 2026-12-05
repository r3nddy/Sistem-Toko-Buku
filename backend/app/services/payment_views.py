"""Bentuk respons pembayaran: terjemahan status DB → kosakata API.

Modul ini murni (tanpa klien database), sehingga `status_view` dan pembentukan
`PaymentRead` dapat diuji tanpa mock apa pun. Satu-satunya tempat pemetaan
status tinggal di sini — skema (`app/schemas/payment.py`) hanya merujuk ke nama
ini, tidak menyalin aturannya.
"""

from __future__ import annotations

from typing import Any

from app.schemas.order import OrderResponse
from app.schemas.payment import (
    PaymentAdminListItem,
    PaymentDetailRead,
    PaymentProofRead,
    PaymentRead,
    PaymentStatusView,
)
from app.services.order_views import serialize_order


def status_view(
    payment: dict[str, Any], proof_status: str | None = None
) -> PaymentStatusView:
    """Terjemahkan status kolom + status bukti aktif ke kosakata UI."""
    raw = payment.get("status") or "pending"
    if raw == "pending":
        return "under_review" if proof_status == "pending" else "pending"
    if raw == "success":
        return "paid"
    if raw == "failed":
        return "rejected"
    if raw == "refunded":
        return "refunded"
    return "expired"


def proof_read(row: dict[str, Any], url: str | None) -> PaymentProofRead:
    return PaymentProofRead(
        id=row["id"],
        storage_path=row["storage_path"],
        original_filename=row.get("original_filename"),
        content_type=row.get("content_type") or "application/octet-stream",
        file_size=int(row.get("file_size") or 0),
        status=row.get("status") or "pending",
        uploaded_at=row.get("uploaded_at"),
        reviewed_at=row.get("reviewed_at"),
        review_note=row.get("review_note"),
        url=url,
    )


def current_proof(
    payment: dict[str, Any], proofs: list[dict[str, Any]]
) -> dict[str, Any] | None:
    """Bukti yang menjadi konteks pembayaran ini.

    Pointer `current_proof_id` dipakai bila ada. Data lama (sebelum migrasi) atau
    pointer basi jatuh ke bukti terbaru — konteks yang paling masuk akal.
    """
    current_id = payment.get("current_proof_id")
    if current_id:
        for row in proofs:
            if row["id"] == current_id:
                return row
    return proofs[0] if proofs else None


class PaymentPresenter:
    """Ubah baris database menjadi skema respons admin. Tanpa query, tanpa aturan bisnis."""

    def admin_list_item(
        self, row: dict[str, Any], proofs: list[dict[str, Any]]
    ) -> PaymentAdminListItem:
        """Satu baris `payments` (+ relasi `order`) menjadi item daftar admin."""
        order = row.get("order") or {}
        current = current_proof(row, proofs)
        address = order.get("shipping_address") or {}
        customer = address.get("customer") if isinstance(address, dict) else {}
        return PaymentAdminListItem(
            id=row["id"],
            order_id=row["order_id"],
            order_number=order.get("order_number"),
            customer_name=(customer or {}).get("name") or address.get("recipient_name"),
            order_created_at=order.get("created_at"),
            amount=float(row.get("amount") or 0),
            payment_method=row.get("method"),
            status=status_view(row, current.get("status") if current else None),
            order_status=order.get("status") or "pending",
            proof_uploaded_at=current.get("uploaded_at") if current else None,
        )

    def admin_list_items(
        self,
        rows: list[dict[str, Any]],
        proofs_by_payment: dict[str, list[dict[str, Any]]],
        status_filter: PaymentStatusView | None,
    ) -> list[PaymentAdminListItem]:
        """Item daftar admin; status turunan disaring di sini, bukan di database."""
        items = [
            self.admin_list_item(row, proofs_by_payment.get(row["id"], []))
            for row in rows
        ]
        if status_filter:
            items = [item for item in items if item.status == status_filter]
        return items

    def payment(
        self,
        payment: dict[str, Any],
        proofs: list[dict[str, Any]],
        urls: dict[str, str | None],
    ) -> PaymentRead:
        """Pembayaran + bukti untuk pembeli maupun admin."""
        return serialize_payment(payment, proofs, urls)

    def payment_detail(
        self,
        payment: dict[str, Any],
        order: dict[str, Any],
        proofs: list[dict[str, Any]],
        urls: dict[str, str | None],
        *,
        client: Any | None = None,
    ) -> PaymentDetailRead:
        """Detail admin: pembayaran + ringkasan pesanan + data pembeli."""
        order_payments = order.get("payments") or [payment]
        serialized = serialize_order(
            order, order.get("items") or [], order_payments[0], client=client
        )
        return PaymentDetailRead(
            payment=serialize_payment(payment, proofs, urls),
            order=OrderResponse(**serialized),
            order_status=order.get("status") or "pending",
            buyer={
                "name": serialized.get("customer_name"),
                "email": serialized.get("customer_email"),
                "phone": serialized.get("customer_phone"),
            },
        )


def serialize_payment(
    payment: dict[str, Any],
    proofs: list[dict[str, Any]],
    urls: dict[str, str | None],
) -> PaymentRead:
    current = current_proof(payment, proofs)
    view = status_view(payment, current.get("status") if current else None)
    return PaymentRead(
        id=payment["id"],
        order_id=payment["order_id"],
        amount=float(payment.get("amount") or 0),
        payment_method=payment.get("method"),
        status=view,
        rejection_reason=payment.get("rejection_reason"),
        verified_at=payment.get("verified_at"),
        current_proof=(
            proof_read(current, urls.get(current["storage_path"])) if current else None
        ),
        history=[proof_read(row, urls.get(row["storage_path"])) for row in proofs],
        can_submit=view in ("pending", "rejected"),
    )
