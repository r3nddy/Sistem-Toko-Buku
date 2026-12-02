"""Pesanan: pembuatan, pembacaan, perubahan status, dan pemulihan stok.

Modul ini memegang aturan bisnis paling penting di toko:

- **Harga, judul, dan berat item berasal dari tabel `books`**, bukan dari
  payload klien (`create` menimpanya).
- **Ongkir ditentukan server** lewat `app.core.shipping`; klien hanya memilih
  `shipping_option_id`.
- **Stok dipotong di sini** — satu-satunya jalur yang memotong — dan
  dikembalikan saat pesanan dibatalkan atau kedaluwarsa.

Catatan transaksi: operasi lintas tabel dijalankan sebagai beberapa panggilan
PostgREST berurutan dengan kompensasi manual, bukan satu transaksi database.
Lihat komentar pada `StockLedger.adjust` untuk batasannya.
"""

import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from app.core.supabase import supabase_admin
from app.schemas.order import OrderCreate, OrderStatusUpdate
from app.services import order_rules
from app.services.order_rules import (
    OrderTransitionError,  # noqa: F401 — re-export untuk router
)
from app.services.order_stock import StockLedger
from app.services.rewards.service import rewards_service

logger = logging.getLogger(__name__)

def _shipping_address_json(payload: OrderCreate) -> dict[str, Any]:
    """Bentuk `orders.shipping_address` (JSONB) dari payload lama maupun kanonik."""
    addr = payload.address
    data: dict[str, Any] = {
        "recipient_name": (addr.recipient_name if addr else payload.customer_name) or "",
        "phone": (addr.phone if addr else payload.customer_phone) or "",
        "full_address": (addr.full_address if addr else payload.shipping_address) or "",
    }
    if addr:
        data["city"] = addr.city
        data["province"] = addr.province
        data["postal_code"] = addr.postal_code

    customer = payload.customer
    data["customer"] = {
        "name": (customer.name if customer else payload.customer_name) or data["recipient_name"],
        "email": (customer.email if customer else payload.customer_email) or "",
        "phone": (customer.phone if customer else payload.customer_phone) or data["phone"],
    }
    # Tabel `orders` tidak punya kolom catatan; instruksi pengiriman disimpan
    # bersama alamatnya.
    if payload.notes:
        data["notes"] = payload.notes
    return data


def _decode_shipping_address(raw: Any) -> tuple[dict[str, Any], str]:
    """Kembalikan (jsonb, teks alamat) dari nilai JSONB yang mungkin berbentuk apa saja."""
    if isinstance(raw, dict):
        return raw, str(raw.get("full_address") or "")
    if isinstance(raw, str):
        return {}, raw
    return {}, ""


def _serialize_items(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Petakan baris `order_items` (skema live) ke `OrderItemResponse`.

    Skema live hanya menyimpan `book_id`, `title_snapshot`, `quantity`, `price`,
    dan `weight_gram`; `author`/`cover_url` diambil dari tabel `books`.
    """
    if not rows:
        return []

    book_ids = list({row["book_id"] for row in rows if row.get("book_id")})
    books: dict[str, dict[str, Any]] = {}
    if book_ids:
        res = supabase_admin.table("books").select("id, author, cover_url").in_("id", book_ids).execute()
        books = {row["id"]: row for row in (res.data or [])}

    items = []
    for row in rows:
        book = books.get(row.get("book_id")) or {}
        unit_price = float(row.get("price") or 0)
        quantity = int(row.get("quantity") or 0)
        items.append({
            "id": row["id"],
            "order_id": row["order_id"],
            "book_id": row.get("book_id"),
            "title": row.get("title_snapshot"),
            "author": book.get("author"),
            "cover_url": book.get("cover_url"),
            "unit_price": unit_price,
            "quantity": quantity,
            "total_price": unit_price * quantity,
        })
    return items


def _serialize_order(row: dict[str, Any], items: list[dict[str, Any]] | None = None,
                     payment: dict[str, Any] | None = None) -> dict[str, Any]:
    """Petakan satu baris `orders` (skema live) ke bentuk respons API."""
    address, address_text = _decode_shipping_address(row.get("shipping_address"))
    customer = address.get("customer") or {}
    shipping_fee = float(row.get("shipping_cost") or 0)
    total_amount = float(row.get("total") or 0)
    subtotal = float(row.get("subtotal") or 0)
    # Skema live tidak menyimpan diskon; selisihnya dilaporkan apa adanya.
    discount_amount = max(0.0, subtotal + shipping_fee - total_amount)

    return {
        "id": row["id"],
        "order_number": row.get("order_number"),
        "user_id": row.get("user_id"),
        "customer_name": address.get("recipient_name") or customer.get("name"),
        "customer_email": customer.get("email"),
        "customer_phone": address.get("phone") or customer.get("phone"),
        "shipping_address": address_text,
        "address": address or None,
        "courier": row.get("courier"),
        "courier_service": row.get("courier_service"),
        "tracking_number": row.get("tracking_number"),
        "status": row.get("status") or "pending",
        "payment_status": (payment or {}).get("status") or "pending",
        "payment_method": (payment or {}).get("method"),
        "subtotal": subtotal,
        "shipping_fee": shipping_fee,
        "discount_amount": discount_amount,
        "total_amount": total_amount,
        "promo_code": None,
        "notes": address.get("notes"),
        "created_at": row.get("created_at"),
        "updated_at": row.get("updated_at"),
        "items": _serialize_items(items if items is not None else row.get("items") or []),
    }


class OrderService:

    def __init__(
        self, client: Any | None = None, stock: StockLedger | None = None
    ) -> None:
        # Klien disuntikkan agar tes tidak perlu mem-patch global modul. `None`
        # berarti "baca `supabase_admin` saat dipanggil": singleton sudah
        # terbentuk sebelum tes mengganti global itu.
        self._client_override = client
        # `StockLedger(client=None)` membaca `supabase_admin` **modul ini** saat
        # dipanggil, jadi tes yang mem-patch `app.services.order_service.supabase_admin`
        # tetap berlaku — termasuk saat gateway dibangun tanpa klien eksplisit.
        self._stock = stock or StockLedger(client_factory=lambda: self._client)

    @property
    def _client(self) -> Any:
        return self._client_override or supabase_admin

    def expire_overdue_orders(self) -> list[str]:
        """Batalkan pesanan `pending` yang melewati `expires_at` dan kembalikan stoknya.

        Tanpa ini, stok yang sudah dipotong saat pesanan dibuat tertahan selamanya
        oleh keranjang yang tidak pernah dibayar. Dipanggil dari endpoint job
        (`POST /orders/expire-overdue`), bukan dari jalur baca.
        """
        overdue = (
            self._client.table("orders")
            .select("id")
            .eq("status", "pending")
            .lt("expires_at", datetime.now(UTC).isoformat())
            .execute()
            .data
            or []
        )

        expired: list[str] = []
        for row in overdue:
            items_res = (
                self._client.table("order_items")
                .select("book_id, quantity")
                .eq("order_id", row["id"])
                .execute()
            )
            # Tandai dulu supaya kegagalan pengembalian stok tidak mengulang
            # pemotongan; stok dikembalikan sekali per pesanan.
            self._client.table("orders").update({"status": "expired"}).eq("id", row["id"]).execute()
            self._stock.adjust(items_res.data or [], 1)
            expired.append(row["id"])

        return expired

    def get_list(self, 
        page: int = 1,
        limit: int = 10,
        search: str | None = None,
        status: str | None = None,
        user_id: str | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        offset = (page - 1) * limit
        query = self._client.table("orders").select(
            "*, items:order_items(*), payments(*)", count="exact"
        )

        if search:
            query = query.or_(f"order_number.ilike.%{search}%")
        if status:
            query = query.eq("status", status)
        if user_id:
            query = query.eq("user_id", user_id)

        query = query.order("created_at", desc=True).range(offset, offset + limit - 1)
        res = query.execute()

        rows = res.data or []
        orders = [
            _serialize_order(row, row.get("items") or [], (row.get("payments") or [None])[0])
            for row in rows
        ]
        total = res.count if res.count is not None else len(orders)
        return orders, total

    def get_by_id(self, order_id: str) -> dict[str, Any] | None:
        res = (
            self._client.table("orders")
            .select("*, items:order_items(*), payments(*)")
            .eq("id", order_id)
            .single()
            .execute()
        )
        row = res.data
        if not row:
            return None
        return _serialize_order(row, row.get("items") or [], (row.get("payments") or [None])[0])

    def create(self, payload: OrderCreate, user_id: str | None = None) -> dict[str, Any]:
        """Buat pesanan. Harga, judul, dan berat diambil dari `books`, bukan dari client.

        Stok dipotong di sini — satu-satunya jalur yang memotong — dan hanya
        dikembalikan saat pesanan dibatalkan.
        """
        quantities = order_rules.dedupe_items(payload.items)
        books_res = (
            self._client.table("books")
            .select("id, title, price, weight_gram, stock")
            .in_("id", list(quantities))
            .execute()
        )
        books = {row["id"]: row for row in (books_res.data or [])}

        # Validasi stok, harga, ongkir, dan penolakan angka uang dari klien ada
        # di `order_rules` — modul murni yang bisa diuji tanpa database.
        plan = order_rules.plan_order(payload, books)
        items_data = plan.items
        subtotal = plan.subtotal
        shipping_cost = plan.shipping_cost
        total_amount = plan.total

        order_data = {
            "user_id": user_id,
            "status": "pending",
            "subtotal": subtotal,
            "shipping_cost": shipping_cost,
            "total": total_amount,
            "shipping_address": _shipping_address_json(payload),
            "courier": plan.courier,
            "courier_service": plan.courier_service,
            "expires_at": (datetime.now(UTC) + timedelta(days=1)).isoformat(),
        }

        # `orders.order_number` punya UNIQUE constraint di database live. Nomor
        # diacak, jadi bentrok mungkin; coba beberapa kali sebelum menyerah.
        new_order = None
        for _ in range(order_rules.ORDER_NUMBER_ATTEMPTS):
            order_data["order_number"] = order_rules.generate_order_number()
            try:
                new_order = self._client.table("orders").insert(order_data).execute().data[0]
                break
            except Exception as e:
                if not order_rules.is_unique_violation(e):
                    raise
        if new_order is None:
            raise ValueError("Gagal membuat nomor pesanan unik. Silakan coba lagi.")

        order_id = new_order["id"]

        applied: list[tuple[str, int]] = []
        try:
            for row in items_data:
                row["order_id"] = order_id
            self._client.table("order_items").insert(items_data).execute()

            # Pemrosesan pembayaran belum lengkap: baris ini hanya mencatat niat bayar,
            # tidak menandai pembayaran berhasil.
            self._client.table("payments").insert({
                "order_id": order_id,
                "provider": "manual",
                "method": payload.payment_method,
                "amount": total_amount,
                "status": "pending",
            }).execute()

            applied = self._stock.adjust(items_data, -1)
        except Exception:
            # Jangan tinggalkan pesanan tanpa item, atau stok terpotong tanpa pesanan.
            self._stock.undo(applied)
            self._client.table("order_items").delete().eq("order_id", order_id).execute()
            self._client.table("orders").delete().eq("id", order_id).execute()
            raise

        return self.get_by_id(order_id) or _serialize_order(new_order, items_data)

    def update_status(self, order_id: str, payload: OrderStatusUpdate) -> dict[str, Any]:
        # RPC `update_order_status` tidak ada di database live, jadi transisi
        # dilakukan langsung.
        current = self.get_by_id(order_id)
        if not current:
            raise ValueError(f"Pesanan dengan ID {order_id} tidak ditemukan.")

        old_status = current["status"]
        new_status = payload.status

        order_rules.assert_transition(old_status, new_status, current.get("payment_status") or "pending")

        update_data: dict[str, Any] = {"status": new_status}
        if payload.tracking_number:
            update_data["tracking_number"] = payload.tracking_number
        self._client.table("orders").update(update_data).eq("id", order_id).execute()

        # Stok dipotong saat pesanan dibuat, jadi dikembalikan saat dibatalkan dari
        # status apa pun yang belum batal. `old_status == "cancelled"` membuat ini
        # idempotent: pembatalan kedua tidak menambah stok lagi.
        if new_status == "cancelled" and old_status != "cancelled":
            items_res = self._client.table("order_items").select("book_id, quantity").eq("order_id", order_id).execute()
            self._stock.adjust(items_res.data or [], 1)

        # Book Rewards: poin pembelian hanya untuk status `completed`. Kegagalan
        # reward tidak membatalkan perubahan status pesanan; setiap panggilan
        # ledger idempoten (`order:<id>:purchase`), sehingga transisi yang sama
        # diulang tidak menggandakan poin, dan backfill dapat menyusulkan poin.
        rewards: dict[str, Any] = {}
        try:
            if new_status == "completed" and old_status != "completed":
                granted = rewards_service.reward_order(str(order_id))
                if granted is not None:
                    rewards["points_awarded"] = granted.points_delta
            elif new_status == "cancelled":
                revoked = rewards_service.reverse_order(str(order_id))
                if revoked is not None:
                    rewards["points_reversed"] = -revoked.points_delta
        except Exception:
            logger.exception("Reward poin untuk pesanan %s gagal", order_id)

        return {
            "order_id": order_id,
            "old_status": old_status,
            "new_status": new_status,
            "sukses": True,
            **({"rewards": rewards} if rewards else {}),
        }

order_service = OrderService()
