"""Bentuk respons pesanan: baris `orders` (JSONB) → dict kontrak API.

Dipisahkan dari `OrderService` (SRP): pemetaan data tidak perlu tahu cara
menyimpan pesanan, dan `PaymentService` memakainya tanpa ikut menarik logika
stok/nomor pesanan. Modul ini tetap murni — satu-satunya ketergantungan luar
adalah lookup judul/penulis/cover dari tabel `books`.
"""

from __future__ import annotations

from typing import Any

from app.core.supabase import supabase_admin
from app.schemas.order import OrderCreate


def shipping_address_json(payload: OrderCreate) -> dict[str, Any]:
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


def decode_shipping_address(raw: Any) -> tuple[dict[str, Any], str]:
    """Kembalikan (jsonb, teks alamat) dari nilai JSONB yang mungkin berbentuk apa saja."""
    if isinstance(raw, dict):
        return raw, str(raw.get("full_address") or "")
    if isinstance(raw, str):
        return {}, raw
    return {}, ""


def serialize_items(
    rows: list[dict[str, Any]], client: Any | None = None
) -> list[dict[str, Any]]:
    """Petakan baris `order_items` (skema live) ke `OrderItemResponse`.

    Skema live hanya menyimpan `book_id`, `title_snapshot`, `quantity`, `price`,
    dan `weight_gram`; `author`/`cover_url` diambil dari tabel `books`.
    """
    if not rows:
        return []

    book_ids = list({row["book_id"] for row in rows if row.get("book_id")})
    books: dict[str, dict[str, Any]] = {}
    if book_ids:
        table_client = client or supabase_admin
        res = table_client.table("books").select("id, author, cover_url").in_("id", book_ids).execute()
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


def serialize_order(
    row: dict[str, Any],
    items: list[dict[str, Any]] | None = None,
    payment: dict[str, Any] | None = None,
    *,
    client: Any | None = None,
) -> dict[str, Any]:
    """Petakan satu baris `orders` (skema live) ke bentuk respons API."""
    address, address_text = decode_shipping_address(row.get("shipping_address"))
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
        "items": serialize_items(
            items if items is not None else row.get("items") or [], client
        ),
    }
