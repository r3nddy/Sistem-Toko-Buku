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
- `payment_repository.py` — seluruh akses tabel `payments`/`payment_proofs`/
  `orders` dan penulisan audit log.
- modul ini — aturan bisnis pembayaran: urutan status, kepemilikan, dan
  keputusan admin. Tidak ada rantai query PostgREST di sini.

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
from app.schemas.payment import (
    PaymentAdminListItem,
    PaymentDetailRead,
    PaymentRead,
    PaymentStatusView,
)
from app.services.payment_repository import (
    UNIQUE_VIOLATION,
    PaymentAuditLog,
    PaymentRepository,
)
from app.services.payment_storage import PaymentProofStorage
from app.services.payment_views import PaymentPresenter, status_view

logger = logging.getLogger(__name__)

__all__ = [
    "PaymentError",
    "PaymentProofStorage",
    "PaymentService",
    "payment_service",
    "status_view",
]

#: Kode pelanggaran UNIQUE PostgreSQL (dua bukti `pending` bersamaan).
_UNIQUE_VIOLATION = UNIQUE_VIOLATION


class PaymentError(ServiceError):
    """Kesalahan aturan bisnis pembayaran dengan status HTTP yang sesuai."""

    def __init__(self, detail: str, status_code: int = HTTPStatus.BAD_REQUEST) -> None:
        super().__init__(status_code, detail)


def _not_found() -> PaymentError:
    # Sama dengan kebijakan pesanan: sumber daya milik orang lain = 404.
    return PaymentError("Pembayaran tidak ditemukan.", HTTPStatus.NOT_FOUND)


def _conflict(detail: str) -> PaymentError:
    return PaymentError(detail, HTTPStatus.CONFLICT)


def _migration_missing() -> PaymentError:
    return PaymentError(
        "Kolom verifikasi pembayaran belum tersedia. Jalankan migrasi 20261024_13.",
        HTTPStatus.SERVICE_UNAVAILABLE,
    )


class PaymentService:
    """Aturan bisnis pembayaran; data dan berkas ditangani kolaborator.

    `repository`/`audit` dapat disuntikkan untuk pengujian. Tanpa argumen,
    keduanya membaca `supabase_admin` **saat dipanggil**, sehingga singleton
    tetap mengikuti global modul yang diganti tes.
    """

    def __init__(
        self,
        client: Any | None = None,
        storage: PaymentProofStorage | None = None,
        *,
        repository: PaymentRepository | None = None,
        audit: PaymentAuditLog | None = None,
        presenter: PaymentPresenter | None = None,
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
        self._repo = repository or PaymentRepository(lambda: self._client)
        self._audit_log = audit or PaymentAuditLog(lambda: self._client)
        self._presenter = presenter or PaymentPresenter()

    @property
    def _client(self) -> Any:
        return self._client_override or supabase_admin

    def _signed_urls(self, paths: list[str]) -> dict[str, str | None]:
        return self._storage.signed_urls(paths)

    def _audit(
        self,
        payment: dict[str, Any],
        action: str,
        actor_id: str,
        actor_role: str,
        **details: Any,
    ) -> None:
        """Catat aksi penting; kegagalan audit tidak membatalkan aksi bisnis."""
        self._audit_log.record(payment, action, actor_id, actor_role, **details)

    # ---------------------------------------------------------------- pembacaan

    def _require_owned_order(self, order_id: str, user_id: str) -> dict[str, Any]:
        """Pesanan milik `user_id`; pesanan orang lain dilaporkan 404."""
        order = self._repo.order(order_id)
        if not order or order.get("user_id") != user_id:
            raise _not_found()
        return order

    def _require_payment_of_order(self, order_id: str) -> dict[str, Any]:
        payment = self._repo.payment_of_order(order_id)
        if not payment:
            raise _not_found()
        return payment

    def _require_payment(self, payment_id: str) -> dict[str, Any]:
        payment = self._repo.payment(payment_id)
        if not payment:
            raise _not_found()
        return payment

    def get_for_owner(self, order_id: str, user_id: str) -> PaymentRead:
        """Pembayaran milik `user_id`; pesanan orang lain dilaporkan 404."""
        self._require_owned_order(order_id, user_id)
        payment = self._require_payment_of_order(order_id)
        proofs = self._repo.proofs(payment["id"])
        urls = self._signed_urls([row["storage_path"] for row in proofs])
        return self._presenter.payment(payment, proofs, urls)

    def list_for_admin(
        self, page: int, limit: int, status_filter: PaymentStatusView | None, search: str | None
    ) -> tuple[list[PaymentAdminListItem], int]:
        """Daftar pembayaran untuk dashboard admin, filter di database."""
        rows, total = self._repo.list_admin_page(
            page=page, limit=limit, status_filter=status_filter, search=search
        )
        proofs = self._repo.proofs_for([row["id"] for row in rows])
        items = self._presenter.admin_list_items(rows, proofs, status_filter)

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
        payment = self._require_payment(payment_id)
        order = self._repo.order(payment["order_id"])
        if not order:
            raise _not_found()
        proofs = self._repo.proofs(payment["id"])
        urls = self._signed_urls([row["storage_path"] for row in proofs])
        return self._presenter.payment_detail(
            payment, order, proofs, urls, client=self._client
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
        self._require_owned_order(order_id, user_id)
        payment = self._require_payment_of_order(order_id)

        # Bukti `pending` yang masih terbuka berarti admin sedang memeriksa;
        # unggahan kedua hanya akan membuat dua bukti bersaing.
        current_view = status_view(
            payment,
            "pending" if self._repo.current_pending_proof(payment) else None,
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
            self._repo.supersede_pending_proofs(payment["id"])
        except Exception:  # noqa: BLE001 - belum ada bukti lama = tidak ada yang diganti
            logger.debug("Tidak ada bukti pending sebelumnya untuk %s", order_id)

        was_rejected = payment.get("status") == "failed"
        try:
            new_proof = self._repo.insert_proof({
                "payment_id": payment["id"],
                "order_id": order_id,
                "storage_path": storage_path,
                "original_filename": (filename or "bukti")[:255],
                "content_type": content_type,
                "file_size": len(file_bytes),
                "uploaded_by": user_id,
                "status": "pending",
            })
        except APIError as exc:
            if _UNIQUE_VIOLATION in str(exc):
                raise _conflict("Bukti pembayaran lain sedang diperiksa admin.") from None
            raise

        try:
            # Compare-and-set: hanya mengubah baris yang masih boleh menerima bukti.
            updated = self._repo.mark_received(
                payment["id"], new_proof["id"], datetime.now(UTC).isoformat()
            )
        except APIError as exc:
            if "42703" in str(exc) or "current_proof_id" in str(exc):
                raise _migration_missing() from exc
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
        payment = self._require_payment(payment_id)
        order_total = self._repo.order_total(payment["order_id"])
        if order_total is None:
            raise _not_found()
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

        payment = self._require_payment(payment_id)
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
        current = self._repo.current_pending_proof(payment)
        if not current:
            raise _conflict("Tidak ada bukti pembayaran yang menunggu verifikasi.")

        try:
            updated = self._repo.update_decision(payment_id, payment_changes)
        except APIError as exc:
            if "42703" in str(exc):
                raise _migration_missing() from exc
            raise
        if not updated:
            raise _conflict("Pembayaran ini sudah diproses. Muat ulang halaman.")

        if not self._repo.mark_pending_proof(current["id"], proof_changes):
            logger.warning(
                "Bukti %s sudah berubah saat %s %s", current["id"], audit_action, payment_id
            )

        self._audit(payment, audit_action, admin_id, "admin", proof_id=current["id"], **audit_details)
        return self.get_for_admin(payment_id).payment


payment_service = PaymentService()
