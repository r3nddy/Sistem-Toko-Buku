"""Bentuk respons pembayaran: terjemahan status DB → kosakata API.

Modul ini murni (tanpa klien database), sehingga `status_view` dan pembentukan
`PaymentRead` dapat diuji tanpa mock apa pun. Satu-satunya tempat pemetaan
status tinggal di sini — skema (`app/schemas/payment.py`) hanya merujuk ke nama
ini, tidak menyalin aturannya.
"""

from __future__ import annotations

from typing import Any

from app.schemas.payment import PaymentProofRead, PaymentRead, PaymentStatusView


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
