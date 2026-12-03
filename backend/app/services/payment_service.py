"""Pembayaran manual: bukti transfer, verifikasi admin, dan jejak keputusan.

Alur singkat (lihat `docs/RENCANA-MANUAL-PAYMENT.md`):

    pending  --user unggah bukti-->  pending + bukti `pending`  (= under_review)
    under_review --admin approve-->  success                    (= paid)
    under_review --admin reject-->   failed + alasan             (= rejected)
    rejected --user unggah ulang-->  under_review

Aturan yang dijaga modul ini:

- **Total tagihan tidak pernah dari klien.** `payments.amount` ditulis saat
  checkout dari `orders.total`; approve hanya membandingkan keduanya.
- **Transisi memakai compare-and-set** (`UPDATE ... WHERE status = 'pending'`,
  satu bukti `pending` per pembayaran lewat unique index parsial). Dua klik
  approve bersamaan menghasilkan satu baris terupdate; yang kalah mendapat 409.
- **Status pesanan tidak diubah** oleh approve/reject. Penyelesaian pesanan
  tetap lewat `OrderService.update_status` dan aturannya sendiri.
- **Akses gambar** hanya lewat signed URL berumur pendek yang dibuat backend.
  Bucket `payment-proofs` privat dan browser tidak pernah menyentuhnya.

Pemisahan tanggung jawab (SRP):

- `payment_views.py` — bentuk respons dan pemetaan status (murni, tanpa DB).
- `payment_storage.py` — bucket Storage bukti pembayaran.
- modul ini — alur bisnis pembayaran + akses tabel `payments`/`payment_proofs`.

Modul ini **tidak** mengimpor FastAPI; kegagalan dilempar sebagai
`PaymentError` (`ServiceError`) dan diterjemahkan layer API.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime
from http import HTTPStatus
from typing import Any

from postgrest.exceptions import APIError

from app.core import uploads
from app.core.service_error import ServiceError
from app.core.supabase import supabase_admin
from app.schemas.order import OrderResponse
from app.schemas.payment import (
    PaymentAdminListItem,
    PaymentDetailRead,
    PaymentRead,
    PaymentStatusView,
)
from app.services.order_views import serialize_order
from app.services.payment_storage import PaymentProofStorage
from app.services.payment_views import (
    current_proof as _current_proof,
)
from app.services.payment_views import (
    serialize_payment as _serialize_payment,
)
from app.services.payment_views import (
    status_view,
)

logger = logging.getLogger(__name__)

__all__ = [
    "PaymentError",
    "PaymentProofStorage",
    "PaymentService",
    "payment_service",
    "status_view",
]

#: Kode pelanggaran UNIQUE PostgreSQL (dua bukti `pending` bersamaan).
_UNIQUE_VIOLATION = "23505"


class PaymentError(ServiceError):
    """Kesalahan aturan bisnis pembayaran dengan status HTTP yang sesuai."""

    def __init__(self, detail: str, status_code: int = HTTPStatus.BAD_REQUEST) -> None:
        super().__init__(status_code, detail)


def _not_found() -> PaymentError:
    # Sama dengan kebijakan pesanan: sumber daya milik orang lain = 404.
    return PaymentError("Pembayaran tidak ditemukan.", HTTPStatus.NOT_FOUND)


def _conflict(detail: str) -> PaymentError:
    return PaymentError(detail, HTTPStatus.CONFLICT)


def _is_payment_migration_missing(error: Exception) -> bool:
    """Kolom `current_proof_id` tidak ada → migrasi `20261024_13` belum ada di DB ini."""
    text = str(error)
    return "current_proof_id" in text and ("42703" in text or "does not exist" in text)




class PaymentService:

    def __init__(
        self, client: Any | None = None, storage: PaymentProofStorage | None = None
    ) -> None:
        # Klien disuntikkan agar tes tidak perlu mem-patch global modul. `None`
        # berarti "baca `supabase_admin` saat dipanggil": singleton sudah
        # terbentuk sebelum tes mengganti global itu.
        self._client_override = client
        # Storage mengikuti klien service ini, bukan global modul — dulu
        # `_signed_urls()` membuat `PaymentProofStorage()` sendiri sehingga
        # klien yang disuntikkan diabaikan.
        self._storage = storage or PaymentProofStorage(
            client_factory=lambda: self._client
        )

    @property
    def _client(self) -> Any:
        return self._client_override or supabase_admin

    def _signed_urls(self, paths: list[str]) -> dict[str, str | None]:
        return self._storage.signed_urls(paths)

    def _proofs_for(self, payment_ids: list[str]) -> dict[str, list[dict[str, Any]]]:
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

    def _audit(
        self,
        payment: dict[str, Any],
        action: str,
        actor_id: str,
        actor_role: str,
        **details: Any,
    ) -> None:
        """Catat aksi penting. Kegagalan audit tidak membatalkan aksi bisnis yang
        sudah tersimpan, tetapi selalu tercatat di log server."""
        try:
            self._client.table("payment_audit_logs").insert({
                "payment_id": payment["id"],
                "order_id": payment["order_id"],
                "proof_id": details.get("proof_id"),
                "action": action,
                "actor_id": actor_id,
                "actor_role": actor_role,
                "details": {k: v for k, v in details.items() if k != "proof_id"},
            }).execute()
        except Exception:
            logger.exception(
                "Gagal mencatat audit pembayaran %s (%s)", payment["id"], action
            )

    # ---------------------------------------------------------------- pembacaan

    def _order(self, order_id: str) -> dict[str, Any] | None:
        res = (
            self._client.table("orders")
            .select("*, items:order_items(*), payments(*)")
            .eq("id", order_id)
            .single()
            .execute()
        )
        return res.data or None

    def _payment_of_order(self, order_id: str) -> dict[str, Any] | None:
        res = (
            self._client.table("payments")
            .select("*")
            .eq("order_id", order_id)
            .order("created_at", desc=True)
            .limit(1)
            .execute()
        )
        return (res.data or [None])[0]

    def _proofs(self, payment_id: str) -> list[dict[str, Any]]:
        """Bukti satu pembayaran; DB lama tanpa migrasi diperlakukan sebagai kosong."""
        try:
            return self._proofs_for([payment_id]).get(payment_id, [])
        except Exception as exc:
            if not _is_payment_migration_missing(exc):
                raise
            return []

    def get_for_owner(self, order_id: str, user_id: str) -> PaymentRead:
        """Pembayaran milik `user_id`; pesanan orang lain dilaporkan 404."""
        order = self._order(order_id)
        if not order or order.get("user_id") != user_id:
            raise _not_found()
        payment = self._payment_of_order(order_id)
        if not payment:
            raise _not_found()
        proofs = self._proofs(payment["id"])
        urls = self._signed_urls([row["storage_path"] for row in proofs])
        return _serialize_payment(payment, proofs, urls)

    def list_for_admin(
        self, page: int, limit: int, status_filter: PaymentStatusView | None, search: str | None
    ) -> tuple[list[PaymentAdminListItem], int]:
        """Daftar pembayaran untuk dashboard admin, filter di database."""
        query = self._client.table("payments").select(
            "*, order:orders!inner(order_number, created_at, status, shipping_address, total)",
            count="exact",
        )
        # `under_review`, `rejected`, ... adalah turunan; di database cukup
        # filter kolom status lalu saring "punya bukti pending" di memori untuk
        # under_review (jumlah baris per halaman kecil).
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

        proofs = self._proofs_for([row["id"] for row in rows])
        items: list[PaymentAdminListItem] = []
        for row in rows:
            order = row.get("order") or {}
            current = _current_proof(row, proofs.get(row["id"], []))
            view = status_view(row, current.get("status") if current else None)
            if status_filter and view != status_filter:
                continue
            address = order.get("shipping_address") or {}
            customer = address.get("customer") if isinstance(address, dict) else {}
            items.append(PaymentAdminListItem(
                id=row["id"],
                order_id=row["order_id"],
                order_number=order.get("order_number"),
                customer_name=(customer or {}).get("name") or address.get("recipient_name"),
                order_created_at=order.get("created_at"),
                amount=float(row.get("amount") or 0),
                payment_method=row.get("method"),
                status=view,
                order_status=order.get("status") or "pending",
                proof_uploaded_at=current.get("uploaded_at") if current else None,
            ))

        if search:
            needle = search.lower()
            items = [
                item for item in items
                if needle in (item.order_number or "").lower()
                or needle in (item.customer_name or "").lower()
            ]
            total = len(items)
            start = (page - 1) * limit
            items = items[start:start + limit]

        return items, total

    def get_for_admin(self, payment_id: str) -> PaymentDetailRead:
        res = self._client.table("payments").select("*").eq("id", payment_id).single().execute()
        payment = res.data
        if not payment:
            raise _not_found()
        order = self._order(payment["order_id"])
        if not order:
            raise _not_found()
        proofs = self._proofs(payment["id"])
        urls = self._signed_urls([row["storage_path"] for row in proofs])
        order_payments = order.get("payments") or [payment]
        serialized = serialize_order(
            order, order.get("items") or [], order_payments[0], client=self._client
        )
        return PaymentDetailRead(
            payment=_serialize_payment(payment, proofs, urls),
            order=OrderResponse(**serialized),
            order_status=order.get("status") or "pending",
            buyer={
                "name": serialized.get("customer_name"),
                "email": serialized.get("customer_email"),
                "phone": serialized.get("customer_phone"),
            },
        )

    # ---------------------------------------------------------------- penulisan

    def submit_proof(
        self,
        order_id: str,
        user_id: str,
        file_bytes: bytes,
        filename: str | None,
        declared_content_type: str | None,
    ) -> PaymentRead:
        """Unggah (atau ganti) bukti pembayaran untuk pesanan milik `user_id`.

        Status akhirnya selalu `pending` (under_review) — tidak pernah `success`.
        """
        order = self._order(order_id)
        if not order or order.get("user_id") != user_id:
            raise _not_found()

        payment = self._payment_of_order(order_id)
        if not payment:
            raise _not_found()

        # Bukti `pending` yang masih terbuka berarti admin sedang memeriksa;
        # unggahan kedua hanya akan membuat dua bukti bersaing.
        current_view = status_view(
            payment, "pending" if self._current_pending_proof(payment) else None
        )
        if current_view == "under_review":
            raise _conflict("Bukti pembayaran sedang diperiksa admin. Tunggu keputusannya.")
        if current_view not in ("pending", "rejected"):
            raise _conflict(
                "Bukti pembayaran tidak dapat dikirim untuk pesanan yang sudah lunas atau kedaluwarsa."
            )

        try:
            content_type, extension = uploads.validate_image(file_bytes, declared_content_type)
        except ValueError as exc:
            code = (
                HTTPStatus.REQUEST_ENTITY_TOO_LARGE
                if "terlalu besar" in str(exc)
                else HTTPStatus.UNSUPPORTED_MEDIA_TYPE
            )
            raise PaymentError(str(exc), code) from None

        storage_path = f"orders/{order_id}/{uuid.uuid4().hex}.{extension}"
        storage = self._storage
        try:
            storage.upload(storage_path, file_bytes, content_type)
        except Exception as exc:
            logger.exception("Gagal mengunggah bukti pembayaran untuk %s", order_id)
            raise PaymentError(
                "Bukti pembayaran gagal disimpan. Pastikan bucket penyimpanan bukti sudah dibuat.",
                HTTPStatus.SERVICE_UNAVAILABLE,
            ) from exc

        # Bukti lama milik pembayaran yang sama digantikan; riwayat tetap utuh.
        try:
            self._client.table("payment_proofs").update({"status": "superseded"}).eq(
                "payment_id", payment["id"]
            ).eq("status", "pending").execute()
        except Exception:  # noqa: BLE001 - belum ada bukti lama = tidak ada yang diganti
            logger.debug("Tidak ada bukti pending sebelumnya untuk %s", order_id)

        was_rejected = payment.get("status") == "failed"
        try:
            new_proof = self._client.table("payment_proofs").insert({
                "payment_id": payment["id"],
                "order_id": order_id,
                "storage_path": storage_path,
                "original_filename": (filename or "bukti")[:255],
                "content_type": content_type,
                "file_size": len(file_bytes),
                "uploaded_by": user_id,
                "status": "pending",
            }).execute().data[0]
        except APIError as exc:
            if _UNIQUE_VIOLATION in str(exc):
                raise _conflict("Bukti pembayaran lain sedang diperiksa admin.") from None
            raise

        try:
            # Compare-and-set: hanya mengubah baris yang masih boleh menerima bukti.
            updated = (
                self._client.table("payments")
                .update({
                    "status": "pending",
                    "current_proof_id": new_proof["id"],
                    "verified_by": None,
                    "verified_at": None,
                    "rejection_reason": None,
                    "updated_at": datetime.now(UTC).isoformat(),
                })
                .eq("id", payment["id"])
                .in_("status", ["pending", "failed"])
                .execute()
                .data
            )
        except APIError as exc:
            if "42703" in str(exc) or "current_proof_id" in str(exc):
                raise PaymentError(
                    "Kolom verifikasi pembayaran belum tersedia. Jalankan migrasi 20261024_13.",
                    HTTPStatus.SERVICE_UNAVAILABLE,
                ) from exc
            raise
        if not updated:
            # Balapan dengan admin/penghapusan: buang berkas yatim.
            storage.remove(storage_path)
            raise _conflict("Status pembayaran berubah. Muat ulang halaman lalu coba lagi.")

        self._audit(
            payment,
            "proof_resubmitted" if was_rejected else "proof_submitted",
            user_id,
            "user",
            proof_id=new_proof["id"],
            filename=new_proof.get("original_filename"),
        )
        return self.get_for_owner(order_id, user_id)

    def approve(self, payment_id: str, admin_id: str) -> PaymentRead:
        """Konfirmasi pembayaran. Nominal wajib sama dengan total tagihan."""
        payment = self._payment(payment_id)
        order_total = self._order_total(payment["order_id"])
        if abs(float(payment.get("amount") or 0) - order_total) > 0.01:
            raise _conflict(
                "Nominal pembayaran tidak sama dengan total tagihan pesanan. Periksa ulang."
            )

        now = datetime.now(UTC).isoformat()
        return self._decide(
            payment,
            admin_id,
            payment_changes={
                "status": "success",
                "verified_by": admin_id,
                "verified_at": now,
                "rejection_reason": None,
                "paid_at": now,
                "updated_at": now,
            },
            proof_changes={"status": "approved", "reviewed_by": admin_id, "reviewed_at": now},
            audit_action="payment_approved",
            audit_details={"amount": float(payment.get("amount") or 0)},
        )

    def reject(self, payment_id: str, admin_id: str, reason: str) -> PaymentRead:
        """Tolak pembayaran. Alasan wajib dan terlihat oleh pembeli."""
        reason = reason.strip()
        if len(reason) < 10:
            raise PaymentError("Alasan penolakan minimal 10 karakter.")

        payment = self._payment(payment_id)
        now = datetime.now(UTC).isoformat()
        return self._decide(
            payment,
            admin_id,
            payment_changes={
                "status": "failed",
                "rejection_reason": reason,
                "verified_by": admin_id,
                "verified_at": now,
                "updated_at": now,
            },
            proof_changes={
                "status": "rejected",
                "reviewed_by": admin_id,
                "reviewed_at": now,
                "review_note": reason,
            },
            audit_action="payment_rejected",
            audit_details={"reason": reason},
        )

    def _decide(
        self,
        payment: dict[str, Any],
        admin_id: str,
        *,
        payment_changes: dict[str, Any],
        proof_changes: dict[str, Any],
        audit_action: str,
        audit_details: dict[str, Any],
    ) -> PaymentRead:
        """Terapkan satu keputusan admin secara compare-and-set.

        Urutannya tetap: kunci pembayaran (`WHERE status='pending'`) → tandai
        bukti → audit. Dua klik bersamaan menghasilkan satu baris terupdate;
        yang kalah mendapat 409.
        """
        payment_id = payment["id"]
        current = self._current_pending_proof(payment)
        if not current:
            raise _conflict("Tidak ada bukti pembayaran yang menunggu verifikasi.")

        if not self._update_payment_decision(payment_id, payment_changes):
            raise _conflict("Pembayaran ini sudah diproses. Muat ulang halaman.")

        decided = (
            self._client.table("payment_proofs")
            .update(proof_changes)
            .eq("id", current["id"])
            .eq("status", "pending")
            .execute()
            .data
        )
        if not decided:
            logger.warning("Bukti %s sudah berubah saat %s %s", current["id"], audit_action, payment_id)

        self._audit(payment, audit_action, admin_id, "admin", proof_id=current["id"], **audit_details)
        return self.get_for_admin(payment_id).payment

    # ------------------------------------------------------------------ helpers

    def _payment(self, payment_id: str) -> dict[str, Any]:
        res = self._client.table("payments").select("*").eq("id", payment_id).single().execute()
        if not res.data:
            raise _not_found()
        return res.data

    def _order_total(self, order_id: str) -> float:
        res = self._client.table("orders").select("total").eq("id", order_id).single().execute()
        if not res.data:
            raise _not_found()
        return float(res.data.get("total") or 0)

    def _current_pending_proof(self, payment: dict[str, Any]) -> dict[str, Any] | None:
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
            if not _is_payment_migration_missing(exc):
                raise
            return None
        return (res.data or [None])[0]

    def _update_payment_decision(self, payment_id: str, data: dict[str, Any]) -> bool:
        """Tulis keputusan admin dengan compare-and-set; `False` bila sudah diproses.

        Jika kolom `verified_*`/`rejection_reason` belum ada (migrasi belum
        dijalankan), pesan menyebut migrasinya alih-alih error 500 mentah.
        """
        try:
            updated = (
                self._client.table("payments")
                .update(data)
                .eq("id", payment_id)
                .eq("status", "pending")
                .execute()
                .data
            )
        except APIError as exc:
            if "42703" in str(exc):
                raise PaymentError(
                    "Kolom verifikasi pembayaran belum tersedia. Jalankan migrasi 20261024_13.",
                    HTTPStatus.SERVICE_UNAVAILABLE,
                ) from exc
            raise
        return bool(updated)


payment_service = PaymentService()
