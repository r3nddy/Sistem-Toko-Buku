"""Akses tabel pembayaran: `payments`, `payment_proofs`, `orders`, audit log.

Semua rantai query PostgREST pembayaran tinggal di sini. Modul ini **tidak**
tahu aturan bisnis: ia hanya membaca/menulis baris dan mengembalikan `dict`
apa adanya. Kegagalan PostgREST dibiarkan naik (`APIError`) supaya service yang
memutuskan artinya (mis. "migrasi belum dijalankan" → 503).

Klien diberikan sebagai `client_factory`, bukan objek jadi: `PaymentService`
tetap membaca `supabase_admin` saat dipanggil, sehingga pengujian yang mengganti
global modul itu tetap berlaku untuk singleton yang sudah terbentuk.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

logger = logging.getLogger(__name__)

#: Kode pelanggaran UNIQUE PostgreSQL (dua bukti `pending` bersamaan).
UNIQUE_VIOLATION = "23505"


def is_payment_migration_missing(error: Exception) -> bool:
    """Kolom `current_proof_id` tidak ada → migrasi `20261024_13` belum ada di DB ini."""
    text = str(error)
    return "current_proof_id" in text and ("42703" in text or "does not exist" in text)


class PaymentRepository:
    """Baca/tulis baris pembayaran. Tanpa aturan bisnis, tanpa status HTTP."""

    def __init__(self, client_factory: Callable[[], Any]) -> None:
        self._client_factory = client_factory

    @property
    def _client(self) -> Any:
        """Klien PostgREST, dibaca **tiap kali** dipakai."""
        return self._client_factory()

    # ------------------------------------------------------------------ baca

    def order(self, order_id: str) -> dict[str, Any] | None:
        """Satu pesanan beserta item dan pembayarannya."""
        res = (
            self._client.table("orders")
            .select("*, items:order_items(*), payments(*)")
            .eq("id", order_id)
            .single()
            .execute()
        )
        return res.data or None

    def payment_of_order(self, order_id: str) -> dict[str, Any] | None:
        """Pembayaran terbaru milik satu pesanan."""
        res = (
            self._client.table("payments")
            .select("*")
            .eq("order_id", order_id)
            .order("created_at", desc=True)
            .limit(1)
            .execute()
        )
        return (res.data or [None])[0]

    def payment(self, payment_id: str) -> dict[str, Any] | None:
        res = (
            self._client.table("payments")
            .select("*")
            .eq("id", payment_id)
            .single()
            .execute()
        )
        return res.data or None

    def order_total(self, order_id: str) -> float | None:
        """Total tagihan pesanan; `None` bila pesanan tidak ada."""
        res = (
            self._client.table("orders")
            .select("total")
            .eq("id", order_id)
            .single()
            .execute()
        )
        if not res.data:
            return None
        return float(res.data.get("total") or 0)

    def proofs_for(self, payment_ids: list[str]) -> dict[str, list[dict[str, Any]]]:
        """Bukti untuk sekumpulan pembayaran, dikelompokkan per `payment_id`."""
        if not payment_ids:
            return {}
        res = (
            self._client.table("payment_proofs")
            .select("*")
            .in_("payment_id", payment_ids)
            .order("uploaded_at", desc=True)
            .execute()
        )
        grouped: dict[str, list[dict[str, Any]]] = {}
        for row in res.data or []:
            grouped.setdefault(row["payment_id"], []).append(row)
        return grouped

    def proofs(self, payment_id: str) -> list[dict[str, Any]]:
        """Bukti satu pembayaran; DB lama tanpa migrasi diperlakukan sebagai kosong."""
        try:
            return self.proofs_for([payment_id]).get(payment_id, [])
        except Exception as exc:
            if not is_payment_migration_missing(exc):
                raise
            return []

    def current_pending_proof(self, payment: dict[str, Any]) -> dict[str, Any] | None:
        """Bukti yang menunggu review: hanya baris berstatus `pending`.

        Tidak memakai `current_proof_id` sebagai syarat — pointer bisa basi;
        unique index parsial menjamin maksimal satu baris `pending`.
        """
        try:
            res = (
                self._client.table("payment_proofs")
                .select("*")
                .eq("payment_id", payment["id"])
                .eq("status", "pending")
                .order("uploaded_at", desc=True)
                .limit(1)
                .execute()
            )
        except Exception as exc:
            if not is_payment_migration_missing(exc):
                raise
            return None
        return (res.data or [None])[0]

    def list_admin_page(
        self,
        *,
        page: int,
        limit: int,
        status_filter: str | None,
        search: str | None,
    ) -> tuple[list[dict[str, Any]], int]:
        """Satu halaman pembayaran + total, filter kolom status di database.

        `under_review`, `rejected`, ... adalah status turunan; penyaringan
        sisanya dilakukan service setelah baris dibaca.
        """
        query = self._client.table("payments").select(
            "*, order:orders!inner(order_number, created_at, status, shipping_address, total)",
            count="exact",
        )
        if status_filter in ("paid", "expired", "refunded"):
            query = query.eq("status", {"paid": "success"}.get(status_filter, status_filter))
        elif status_filter == "rejected":
            query = query.eq("status", "failed")
        elif status_filter == "pending":
            query = query.eq("status", "pending")

        query = query.order("created_at", desc=True)
        if not search:
            offset = (page - 1) * limit
            query = query.range(offset, offset + limit - 1)
        res = query.execute()
        rows = res.data or []
        total = res.count if res.count is not None else len(rows)
        return rows, total

    # ------------------------------------------------------------------ tulis

    def supersede_pending_proofs(self, payment_id: str) -> None:
        """Bukti `pending` lama digantikan; riwayatnya tetap utuh."""
        (
            self._client.table("payment_proofs")
            .update({"status": "superseded"})
            .eq("payment_id", payment_id)
            .eq("status", "pending")
            .execute()
        )

    def insert_proof(self, values: dict[str, Any]) -> dict[str, Any]:
        """Sisipkan bukti baru; pelanggaran unique dibiarkan naik ke service."""
        return self._client.table("payment_proofs").insert(values).execute().data[0]

    def mark_received(self, payment_id: str, proof_id: str, now: str) -> bool:
        """Compare-and-set: tandai pembayaran menerima bukti baru.

        `False` berarti status berubah lebih dulu (diproses admin/expired).
        """
        updated = (
            self._client.table("payments")
            .update(
                {
                    "status": "pending",
                    "current_proof_id": proof_id,
                    "verified_by": None,
                    "verified_at": None,
                    "rejection_reason": None,
                    "updated_at": now,
                }
            )
            .eq("id", payment_id)
            .in_("status", ["pending", "failed"])
            .execute()
            .data
        )
        return bool(updated)

    def update_decision(self, payment_id: str, data: dict[str, Any]) -> bool:
        """Compare-and-set keputusan admin; `False` bila pembayaran sudah diproses."""
        updated = (
            self._client.table("payments")
            .update(data)
            .eq("id", payment_id)
            .eq("status", "pending")
            .execute()
            .data
        )
        return bool(updated)

    def mark_pending_proof(self, proof_id: str, changes: dict[str, Any]) -> bool:
        """Terapkan keputusan ke bukti yang masih `pending`; `False` bila sudah berubah."""
        decided = (
            self._client.table("payment_proofs")
            .update(changes)
            .eq("id", proof_id)
            .eq("status", "pending")
            .execute()
            .data
        )
        return bool(decided)


class PaymentAuditLog:
    """Jejak keputusan pembayaran (`payment_audit_logs`).

    Kegagalan audit tidak membatalkan aksi bisnis yang sudah tersimpan, tetapi
    selalu tercatat di log server.
    """

    def __init__(self, client_factory: Callable[[], Any]) -> None:
        self._client_factory = client_factory

    def record(
        self,
        payment: dict[str, Any],
        action: str,
        actor_id: str,
        actor_role: str,
        **details: Any,
    ) -> None:
        try:
            self._client_factory().table("payment_audit_logs").insert(
                {
                    "payment_id": payment["id"],
                    "order_id": payment["order_id"],
                    "proof_id": details.get("proof_id"),
                    "action": action,
                    "actor_id": actor_id,
                    "actor_role": actor_role,
                    "details": {k: v for k, v in details.items() if k != "proof_id"},
                }
            ).execute()
        except Exception:
            logger.exception(
                "Gagal mencatat audit pembayaran %s (%s)", payment["id"], action
            )


__all__ = [
    "UNIQUE_VIOLATION",
    "PaymentAuditLog",
    "PaymentRepository",
    "is_payment_migration_missing",
]
