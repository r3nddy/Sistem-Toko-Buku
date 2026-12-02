"""Aturan pesanan yang murni: harga, ongkir, dan transisi status.

Modul ini tidak menyentuh database maupun HTTP. Semua fungsi di sini bisa
diuji langsung dengan angka, dan itulah alasannya dipisahkan dari
`OrderService`: aturan bisnis tidak boleh terkubur di antara panggilan
PostgREST.

Batas yang dijaga (sama seperti sebelumnya):

- harga, judul, dan berat **selalu** dari baris `books`, bukan payload klien;
- ongkir ditentukan server lewat `app.core.shipping`;
- `completed` hanya boleh dicapai setelah pembayaran dikonfirmasi.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from app.core import shipping
from app.schemas.order import OrderCreate

#: Berapa kali nomor pesanan diacak ulang bila bentrok dengan UNIQUE constraint.
ORDER_NUMBER_ATTEMPTS = 5

#: Status akhir: pesanan yang sudah batal/kedaluwarsa tidak boleh dihidupkan
#: lagi — kalau boleh, pesanan batal bisa "diselesaikan" dan poin pembelian
#: diberikan untuk transaksi yang uangnya sudah dikembalikan.
TERMINAL_STATUSES = frozenset({"cancelled", "expired"})


class OrderTransitionError(ValueError):
    """Transisi status yang ditolak aturan bisnis (bukan pesanan tidak ditemukan)."""


def dedupe_items(items: list[Any]) -> dict[str, int]:
    """Gabungkan kuantitas per `book_id`.

    Payload boleh menyebut buku yang sama lebih dari sekali; kalau tidak
    digabung, tiap baris lolos cek stok sendiri dan stok bisa tembus.
    """
    totals: dict[str, int] = {}
    for item in items:
        totals[item.book_id] = totals.get(item.book_id, 0) + item.quantity
    return totals


def generate_order_number() -> str:
    return f"INV/{datetime.now(UTC).strftime('%Y%m%d')}/{random.randint(1000, 9999)}"


def is_unique_violation(error: Exception) -> bool:
    """Deteksi pelanggaran UNIQUE dari PostgREST/asyncpg tanpa bergantung librarynya."""
    code = getattr(error, "code", None)
    if code in ("23505", "PGRST23505"):
        return True
    text = str(error)
    return "23505" in text or "duplicate key" in text.lower()


def assert_transition(old_status: str, new_status: str, payment_status: str) -> None:
    """Tolak transisi yang memberi hak pembeli tanpa pembayaran terkonfirmasi.

    `completed` adalah satu-satunya status yang memberi poin pembelian dan
    membuka akses ulasan AI, jadi status itu hanya boleh dicapai setelah admin
    mengonfirmasi pembayaran (`payments.status = 'success'`).
    """
    if old_status == new_status:
        return
    if old_status in TERMINAL_STATUSES:
        raise OrderTransitionError(
            f"Pesanan berstatus '{old_status}' tidak dapat diubah lagi."
        )
    if new_status == "completed" and payment_status != "success":
        raise OrderTransitionError(
            "Pesanan hanya dapat diselesaikan setelah pembayaran dikonfirmasi."
        )


@dataclass(frozen=True)
class OrderPlan:
    """Rincian pesanan yang sudah divalidasi, siap ditulis ke database."""

    items: list[dict[str, Any]]
    subtotal: float
    shipping_cost: float
    total: float
    courier: str
    courier_service: str


def validate_client_amounts(payload: OrderCreate) -> None:
    """Tolak angka uang yang datang dari klien.

    `shipping_fee` dan `discount_amount` tidak pernah dipakai menghitung total;
    mengirimkannya berarti klien salah paham kontrak, jadi ditolak terang-terangan
    alih-alih diabaikan diam-diam.
    """
    if float(payload.shipping_fee):
        raise ValueError(
            "Ongkos kirim ditentukan server; kirim `shipping_option_id`, bukan `shipping_fee`."
        )
    if float(payload.discount_amount) or payload.promo_code:
        raise ValueError("Kode promo belum tersedia, jadi diskon tidak dapat diterapkan.")


def plan_order(payload: OrderCreate, books: dict[str, dict[str, Any]]) -> OrderPlan:
    """Susun item dan total dari baris `books` yang sudah diambil.

    `books` wajib memuat setiap buku yang dipesan; pemanggil yang memastikan
    itu (`OrderService.create`), sehingga di sini tidak ada panggilan database.
    """
    quantities = dedupe_items(payload.items)
    missing = [book_id for book_id in quantities if book_id not in books]
    if missing:
        raise ValueError(f"Buku tidak ditemukan: {', '.join(missing)}")

    items: list[dict[str, Any]] = []
    subtotal = 0.0
    for book_id, quantity in quantities.items():
        book = books[book_id]
        stock = int(book.get("stock") or 0)
        if stock < quantity:
            raise ValueError(f"Stok '{book['title']}' tidak mencukupi (sisa {stock}).")
        price = float(book["price"])
        subtotal += price * quantity
        items.append({
            "book_id": book_id,
            "title_snapshot": book["title"],
            "quantity": quantity,
            "price": price,
            "weight_gram": int(book.get("weight_gram") or 0),
        })

    validate_client_amounts(payload)
    courier, courier_service, shipping_cost = shipping.resolve(payload.shipping_option_id)
    return OrderPlan(
        items=items,
        subtotal=subtotal,
        shipping_cost=shipping_cost,
        total=max(0.0, subtotal + shipping_cost),
        courier=courier,
        courier_service=courier_service,
    )
