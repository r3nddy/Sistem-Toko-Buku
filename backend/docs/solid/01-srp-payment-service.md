# SRP pada `PaymentService`

## Konsep

**SRP:** satu class hanya punya satu alasan untuk berubah.

Sebelum refactor, `PaymentService` di `app/services/payment_service.py` (570 baris) mengerjakan empat hal sekaligus:

1. aturan bisnis pembayaran (status, kepemilikan, nominal),
2. query PostgREST ke `payments`, `payment_proofs`, `orders`,
3. penulisan audit log,
4. pembentukan respons admin.

Akibatnya: tes harus meniru rantai PostgREST hanya untuk menguji satu aturan, dan perubahan skema tabel memaksa edit class aturan bisnis.

**Sesudah refactor**, tanggung jawab dipegang class masing-masing:

| Class | File | Satu alasan berubah |
|---|---|---|
| `PaymentService` | [payment_service.py](../../app/services/payment_service.py) | aturan bisnis pembayaran |
| `PaymentRepository` | [payment_repository.py](../../app/services/payment_repository.py) | query/skema tabel pembayaran |
| `PaymentAuditLog` | [payment_repository.py](../../app/services/payment_repository.py) | format jejak audit |
| `PaymentPresenter` | [payment_views.py](../../app/services/payment_views.py) | bentuk respons API |
| `PaymentProofStorage` | [payment_storage.py](../../app/services/payment_storage.py) | penyimpanan berkas bukti |

`PaymentService` menyuntikkan keempat kolaborator lewat konstruktor (default tetap `supabase_admin` saat dipanggil, jadi tes lama dan singleton `payment_service` tetap jalan). Method publiknya tidak berubah, jadi router dan `deps.py` tidak disentuh.

---

## Kode lengkap

### `PaymentService` — aturan bisnis

[`app/services/payment_service.py`](../../app/services/payment_service.py)

```python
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
```

### `PaymentRepository` dan `PaymentAuditLog` — akses data

[`app/services/payment_repository.py`](../../app/services/payment_repository.py)

```python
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
```

### `PaymentPresenter` — bentuk respons

[`app/services/payment_views.py`](../../app/services/payment_views.py)

```python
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
```

### `PaymentProofStorage` — berkas bukti

[`app/services/payment_storage.py`](../../app/services/payment_storage.py)

```python
class PaymentProofStorage:
    """Penyimpanan berkas bukti pembayaran (bucket privat Supabase Storage)."""

    def __init__(
        self,
        client: Any | None = None,
        *,
        client_factory: Callable[[], Any] | None = None,
    ) -> None:
        self._client_override = client
        self._client_factory = client_factory

    @property
    def _bucket(self) -> Any:
        client = self._client_override
        if client is None and self._client_factory is not None:
            client = self._client_factory()
        return (client or supabase_admin).storage.from_(
            settings.STORAGE_BUCKET_PAYMENT_PROOFS
        )

    def signed_urls(self, paths: list[str]) -> dict[str, str | None]:
        """Signed URL per path; kegagalan Storage tidak menggagalkan pembacaan data."""
        if not paths:
            return {}
        result: dict[str, str | None] = {}
        for path in paths:
            try:
                res = self._bucket.create_signed_url(
                    path, settings.PAYMENT_PROOF_SIGNED_URL_TTL
                )
                result[path] = res.get("signedURL") or res.get("signedUrl")
            except Exception:  # Storage opsional saat bucket belum dibuat
                logger.warning("Gagal membuat signed URL bukti pembayaran", exc_info=True)
                result[path] = None
        return result

    def upload(self, storage_path: str, file_bytes: bytes, content_type: str) -> None:
        self._bucket.upload(
            path=storage_path,
            file=file_bytes,
            file_options={"content-type": content_type, "upsert": "false"},
        )

    def remove(self, storage_path: str) -> None:
        """Hapus berkas yatim; kegagalan hanya dicatat (best effort)."""
        try:
            self._bucket.remove([storage_path])
        except Exception:  # noqa: BLE001 - pembersihan terbaik-usaha
            logger.warning("Bukti yatim tidak dapat dihapus: %s", storage_path)
```

---

## Manfaat

- **Mudah dites:** aturan bisnis cukup diuji dengan `PaymentRepository` palsu; `PaymentPresenter` dan `status_view` diuji tanpa mock.
- **Mudah dirawat:** perubahan skema hanya menyentuh `payment_repository.py`, perubahan bentuk respons hanya `payment_views.py`.
- **Aman:** jaminan compare-and-set sekarang punya nama jelas (`mark_received`, `update_decision`, `mark_pending_proof`) dan satu lokasi.
- **Tanpa perubahan perilaku:** 18 tes `tests/test_payments.py` + tes injeksi klien lulus tanpa diubah.
