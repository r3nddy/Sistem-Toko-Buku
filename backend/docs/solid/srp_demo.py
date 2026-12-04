"""Demo SRP berorientasi objek: SEBELUM vs SESUDAH, bisa dijalankan.

    python srp_demo.py            # jalankan semua skenario
    python srp_demo.py --trace    # + daftar "file" yang tersentuh tiap metode

Tidak butuh database, FastAPI, atau jaringan.

Tiga kasus, masing-masing dua versi:

  1. Unggah gambar produk
     SEBELUM : UploadHandler memegang HTTP + validasi + storage + respons
     SESUDAH : Controller → UploadService → ProductImageStorage (pola yang sama
               dengan api/v1/uploads.py → services/upload_service.py)

  2. Pemetaan respons pesanan
     SEBELUM : PaymentService memakai fungsi privat OrderService._serialize_order
     SESUDAH : OrderView & PaymentView murni; dua service bergantung padanya
               (pola yang sama dengan services/order_views.py & payment_views.py)

  3. Poin reward
     SEBELUM : satu class RewardsService memegang enam fitur
     SESUDAH : state kecil (RewardsCore) + mixin per fitur + facade
               (pola yang sama dengan services/rewards/)
"""

from __future__ import annotations

import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

TRACE = "--trace" in sys.argv

#: "File" yang tersentuh; hanya dicetak dengan --trace.
touched: list[str] = []


def hit(file: str) -> None:
    if TRACE:
        touched.append(file)


def report(judul: str) -> None:
    if TRACE:
        print(f"   [trace] {judul}: {sorted(set(touched))}")
    touched.clear()


MAX_FILE_SIZE = 5 * 1024 * 1024
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


class HTTPError(Exception):
    def __init__(self, status: int, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.detail = detail


class FakeBucket:
    """Pengganti Supabase Storage."""

    def __init__(self) -> None:
        self.saved: list[tuple[str, str]] = []

    def upload(self, path: str, data: bytes, content_type: str) -> str:
        self.saved.append((path, content_type))
        return f"https://cdn.example/{path}"


# ===========================================================================
# KASUS 1 — UNGGAH GAMBAR PRODUK
# ===========================================================================

print("\n== KASUS 1: unggah gambar produk ==")


# ---------------------------------------------------------------------------
# SEBELUM (OOP, tapi tanpa SRP): satu class, satu method, lima tanggung jawab.
# Padanan kode asli: backend/app/api/v1/uploads.py @ e35cc55^
# ---------------------------------------------------------------------------

class UploadHandlerV1:
    """Class OOP — tetapi satu method masih memegang lima alasan berubah.

    Ketergantungannya global: satu-satunya cara mengganti storage adalah
    menukar `UploadHandlerV1.bucket` saat tes.
    """

    bucket = FakeBucket()

    def upload_product_image(self, file_bytes: bytes, declared: str | None) -> dict:
        hit("api/uploads.py")
        # 1. validasi (aturan bisnis)
        if len(file_bytes) > MAX_FILE_SIZE:
            raise HTTPError(413, "terlalu besar")
        if not file_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
            raise HTTPError(415, "bukan PNG")

        # 2. penamaan path (detail storage)
        import uuid
        path = f"covers/{uuid.uuid4().hex}.png"

        # 3. penyimpanan (I/O, global)
        try:
            url = self.bucket.upload(path, file_bytes, "image/png")
        except Exception as exc:
            # 4. pemetaan error → HTTP
            raise HTTPError(400, f"gagal unggah: {exc}") from exc

        # 5. bentuk respons HTTP
        return {"path": path, "url": url}


def skenario_1_v1() -> None:
    asli = UploadHandlerV1.bucket
    palsu = FakeBucket()
    UploadHandlerV1.bucket = palsu          # ← tukar state class
    try:
        data = UploadHandlerV1().upload_product_image(PNG, "image/png")
    finally:
        UploadHandlerV1.bucket = asli
    assert data["url"].startswith("https://cdn.example/covers/")
    assert len(palsu.saved) == 1
    print("   SEBELUM: 1 class, 1 method = 5 tanggung jawab; storage = atribut class")


# ---------------------------------------------------------------------------
# SESUDAH (dengan SRP): tiga class, satu alasan berubah masing-masing.
# Padanan kode asli: uploads.py (router) + upload_service.py + core/uploads.py
# ---------------------------------------------------------------------------

class UploadError(Exception):
    """Error domain: tidak kenal FastAPI, hanya membawa status yang pantas."""

    def __init__(self, status: int, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.detail = detail


class ImageValidator:
    """Tanggung jawab: aturan isi berkas. Murni — tanpa I/O, tanpa HTTP."""

    def __init__(self, max_size: int = MAX_FILE_SIZE) -> None:
        self._max_size = max_size

    def validate(self, data: bytes, declared: str | None) -> tuple[str, str]:
        """Kembalikan (content_type, extension); melempar `ValueError`."""
        if len(data) > self._max_size:
            raise ValueError("terlalu besar")
        if not data.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError("bukan PNG")
        return "image/png", "png"


class ProductImageStorage:
    """Tanggung jawab: bicara ke bucket. Tidak tahu validasi maupun HTTP."""

    def __init__(self, bucket: FakeBucket) -> None:
        self._bucket = bucket

    def upload(self, path: str, data: bytes, content_type: str) -> str:
        hit("services/upload_service.py::ProductImageStorage")
        return self._bucket.upload(path, data, content_type)


class UploadService:
    """Tanggung jawab: orkestrasi validasi → path → simpan. Tanpa HTTP."""

    def __init__(self, validator: ImageValidator, storage: ProductImageStorage) -> None:
        self._validator = validator
        self._storage = storage

    def store_product_image(self, data: bytes, declared: str | None) -> dict[str, str]:
        hit("services/upload_service.py::UploadService")
        try:
            content_type, extension = self._validator.validate(data, declared)
        except ValueError as exc:
            raise UploadError(415, str(exc)) from None

        import uuid
        path = f"covers/{uuid.uuid4().hex}.{extension}"
        try:
            url = self._storage.upload(path, data, content_type)
        except Exception as exc:
            raise UploadError(400, f"gagal unggah: {exc}") from exc
        return {"path": path, "url": url}


class UploadController:
    """Tanggung jawab: HTTP saja. Padanan router FastAPI."""

    def __init__(self, service: UploadService) -> None:
        self._service = service

    def handle_upload(self, data: bytes, declared: str | None) -> dict:
        hit("api/v1/uploads.py")
        try:
            return {"ok": True, "data": self._service.store_product_image(data, declared)}
        except UploadError as exc:
            raise HTTPError(exc.status, exc.detail) from None


def skenario_1_v2() -> None:
    bucket = FakeBucket()
    controller = UploadController(
        UploadService(ImageValidator(), ProductImageStorage(bucket))
    )
    out = controller.handle_upload(PNG, "image/png")
    assert out["ok"] is True
    assert len(bucket.saved) == 1
    print("   SESUDAH: Controller → UploadService → Validator/Storage; kolaborator disuntik")


def skenario_1_v2_reject() -> None:
    """Tes yang mustahil di versi SEBELUM: storage tidak boleh disentuh."""

    class _Terlarang:
        def upload(self, *_args, **_kwargs):
            raise AssertionError("storage tidak boleh disentuh")

    service = UploadService(ImageValidator(), _Terlarang())  # type: ignore[arg-type]
    try:
        service.store_product_image(b"<html>", "image/png")
    except UploadError as exc:
        assert exc.status == 415
    else:
        raise AssertionError("seharusnya ditolak")
    print("   SESUDAH: berkas invalid ditolak TANPA menyentuh storage")


skenario_1_v1()
report("kasus 1 SEBELUM")
skenario_1_v2()
report("kasus 1 SESUDAH")
skenario_1_v2_reject()
touched.clear()


# ===========================================================================
# KASUS 2 — PEMETAAN RESPONS PESANAN
# ===========================================================================

print("\n== KASUS 2: pemetaan respons pesanan ==")

ORDER_ROW = {
    "id": "o-1",
    "order_number": "INV-001",
    "subtotal": 100_000,
    "shipping_cost": 15_000,
    "total": 110_000,
    "shipping_address": {"recipient_name": "Rani", "full_address": "Jl. A"},
    "items": [{"id": "i-1", "order_id": "o-1", "book_id": "b-1",
               "title_snapshot": "Bumi Manusia", "price": 100_000, "quantity": 1}],
}


# ---------------------------------------------------------------------------
# SEBELUM (OOP, tapi tanpa SRP): pemetaan adalah method privat OrderService;
# PaymentService memanggilnya — dua domain terkunci satu class.
# Padanan kode asli: order_service.py & payment_service.py @ e35cc55^
# ---------------------------------------------------------------------------

class OrderServiceV1:
    def __init__(self, row: dict) -> None:
        self._row = row

    def _serialize_order(self, payment: dict | None = None) -> dict:
        """Method privat — tetapi dipakai class lain."""
        hit("services/order_service.py")
        row = self._row
        return {
            "id": row["id"],
            "order_number": row.get("order_number"),
            "payment_status": (payment or {}).get("status") or "pending",
            "total_amount": float(row.get("total") or 0),
            "items": [{"title": i["title_snapshot"], "price": float(i["price"])}
                      for i in row.get("items") or []],
        }


class PaymentServiceV1:
    def __init__(self, orders: OrderServiceV1) -> None:
        self._orders = orders

    def detail(self, payment: dict) -> dict:
        hit("services/payment_service.py")
        order = self._orders._serialize_order(payment)   # ← melanggar enkapsulasi
        return {"order": order, "can_submit": order["payment_status"] in ("pending", "failed")}


def skenario_2_v1() -> None:
    out = PaymentServiceV1(OrderServiceV1(ORDER_ROW)).detail({"status": "pending"})
    assert out["order"]["order_number"] == "INV-001"
    print("   SEBELUM: PaymentService bergantung pada method privat OrderService")


# ---------------------------------------------------------------------------
# SESUDAH (dengan SRP): pemetaan menjadi class murni yang berdiri sendiri.
# Padanan kode asli: order_views.py, payment_views.py
# ---------------------------------------------------------------------------

class OrderView:
    """Tanggung jawab: baris `orders` → bentuk respons. Tanpa DB, tanpa HTTP."""

    def serialize(self, row: dict, payment: dict | None = None) -> dict:
        hit("services/order_views.py")
        items = [
            {"title": i["title_snapshot"], "price": float(i["price"]) * i["quantity"]}
            for i in row.get("items") or []
        ]
        subtotal = float(row.get("subtotal") or 0)
        shipping = float(row.get("shipping_cost") or 0)
        total = float(row.get("total") or 0)
        return {
            "id": row["id"],
            "order_number": row.get("order_number"),
            "payment_status": (payment or {}).get("status") or "pending",
            "subtotal": subtotal,
            "shipping_fee": shipping,
            "discount_amount": max(0.0, subtotal + shipping - total),
            "total_amount": total,
            "items": items,
        }


class PaymentView:
    """Tanggung jawab: bentuk detail pembayaran. Memakai `OrderView`, bukan OrderService."""

    def __init__(self, orders: OrderView) -> None:
        self._orders = orders

    def detail(self, payment: dict, row: dict) -> dict:
        hit("services/payment_views.py")
        order = self._orders.serialize(row, payment)
        return {"order": order, "can_submit": order["payment_status"] in ("pending", "failed")}


class OrderServiceV2:
    """Service pesanan kini bergantung pada view, bukan sebaliknya."""

    def __init__(self, view: OrderView, db: "FakeDbClient") -> None:
        self._view = view
        self._db = db

    def get(self, row: dict) -> dict:
        hit("services/order_service.py")
        return self._view.serialize(row)


class FakeDbClient:
    """Melempar bila dipakai — membuktikan pemetaan tidak menyentuh DB."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    def __getattr__(self, name: str):
        if name.startswith("__"):
            raise AttributeError(name)
        self.calls.append(name)
        return self

    def __call__(self, *args, **kwargs):
        raise AssertionError(f"DB tidak seharusnya dipanggil: {args or kwargs}")


def skenario_2_v2() -> None:
    db = FakeDbClient()
    orders = OrderView()
    out = PaymentView(orders).detail({"status": "pending"}, ORDER_ROW)
    assert out["order"]["discount_amount"] == 5_000
    assert OrderServiceV2(orders, db).get(ORDER_ROW)["total_amount"] == 110_000
    assert db.calls == [], db.calls
    print("   SESUDAH: OrderView & PaymentView murni; dua service bergantung padanya")
    print("            (diskon dihitung: subtotal + ongkir − total = 5.000)")


skenario_2_v1()
report("kasus 2 SEBELUM")
skenario_2_v2()
report("kasus 2 SESUDAH")


# ===========================================================================
# KASUS 3 — POIN REWARD
# ===========================================================================

print("\n== KASUS 3: poin reward ==")


# ---------------------------------------------------------------------------
# SEBELUM (OOP, tapi tanpa SRP): enam fitur dalam satu class.
# Padanan kode asli: rewards/service.py @ 27e8c75^ (876 baris)
# ---------------------------------------------------------------------------

class RewardsServiceV1:
    def __init__(self) -> None:
        self.ledger: list[tuple[str, int]] = []

    # --- pembelian ---
    def reward_order(self, order_id: str, total: int) -> None:
        hit("rewards/service.py")
        self.ledger.append((f"order:{order_id}", total // 10_000))

    # --- konten ---
    def reward_review(self, review_id: str) -> None:
        hit("rewards/service.py")
        self.ledger.append((f"review:{review_id}", 5))

    # --- admin ---
    def adjust_points(self, user_id: str, delta: int) -> None:
        hit("rewards/service.py")
        self.ledger.append((f"admin:{user_id}", delta))

    # --- billing advisor ---
    def advisor_message_cost(self) -> int:
        hit("rewards/service.py")
        return 3

    def charge_advisor_message(self, user_id: str) -> None:
        hit("rewards/service.py")
        self.ledger.append((f"advisor:{user_id}", -self.advisor_message_cost()))

    # --- generasi AI ---
    def generate_ai_review(self, book_id: str) -> None:
        hit("rewards/service.py")
        self.ledger.append((f"generation:{book_id}", -10))


def skenario_3_v1() -> None:
    svc = RewardsServiceV1()
    svc.charge_advisor_message("u-1")
    svc.reward_order("o-1", 120_000)
    assert ("advisor:u-1", -3) in svc.ledger
    print("   SEBELUM: 1 class = 6 fitur; ubah billing → file pembelian ikut terbuka")


# ---------------------------------------------------------------------------
# SESUDAH (dengan SRP): state kecil + mixin per fitur + facade.
# Padanan kode asli: rewards/core.py, purchase.py, billing.py, service.py
# ---------------------------------------------------------------------------

class RewardsCore:
    """Tanggung jawab: state bersama + satu-satunya jalur perubahan saldo."""

    def __init__(self) -> None:
        self._ledger: list[tuple[str, int]] = []

    def _apply(self, key: str, delta: int) -> None:
        hit("rewards/core.py")
        self._ledger.append((key, delta))

    @property
    def ledger(self) -> list[tuple[str, int]]:
        return list(self._ledger)


class PurchaseRewards:
    """Tanggung jawab: reward pembelian."""

    def reward_order(self, order_id: str, total: int) -> None:
        hit("rewards/purchase.py")
        self._apply(f"order:{order_id}", total // 10_000)  # type: ignore[attr-defined]


class ContentRewards:
    """Tanggung jawab: reward konten (ulasan, kontribusi)."""

    def reward_review(self, review_id: str) -> None:
        hit("rewards/content.py")
        self._apply(f"review:{review_id}", 5)  # type: ignore[attr-defined]


class AdminRewards:
    """Tanggung jawab: penyesuaian manual oleh admin."""

    def adjust_points(self, user_id: str, delta: int) -> None:
        hit("rewards/admin.py")
        self._apply(f"admin:{user_id}", delta)  # type: ignore[attr-defined]


class AdvisorBilling:
    """Tanggung jawab: biaya/potong pesan advisor."""

    @property
    def cost(self) -> int:
        hit("rewards/billing.py")
        return 3

    def charge_advisor_message(self, user_id: str) -> None:
        hit("rewards/billing.py")
        self._apply(f"advisor:{user_id}", -self.cost)  # type: ignore[attr-defined]


class AiReviewGeneration:
    """Tanggung jawab: siklus generasi ulasan AI."""

    def generate_ai_review(self, book_id: str) -> None:
        hit("rewards/generation.py")
        self._apply(f"generation:{book_id}", -10)  # type: ignore[attr-defined]


class RewardsServiceV2(
    RewardsCore,
    PurchaseRewards,
    ContentRewards,
    AdminRewards,
    AdvisorBilling,
    AiReviewGeneration,
):
    """Facade: pemanggil tetap satu objek, state tetap satu, alasan berubah per file."""


def skenario_3_v2() -> None:
    svc = RewardsServiceV2()
    svc.charge_advisor_message("u-1")
    svc.reward_order("o-1", 120_000)
    svc.reward_review("r-1")
    svc.adjust_points("u-1", 7)
    svc.generate_ai_review("b-1")
    assert svc.ledger == [
        ("advisor:u-1", -3),
        ("order:o-1", 12),
        ("review:r-1", 5),
        ("admin:u-1", 7),
        ("generation:b-1", -10),
    ]
    assert isinstance(svc, RewardsCore)          # state & _apply tetap satu
    print("   SESUDAH: state kecil + mixin per fitur + facade; state & _apply tetap satu")


skenario_3_v1()
report("kasus 3 SEBELUM")
skenario_3_v2()
report("kasus 3 SESUDAH")


print("\nSemua skenario lulus.")
print("Bandingkan dengan kode asli: git show e35cc55^:backend/app/api/v1/uploads.py")
