"""Aturan pesanan murni: harga, ongkir, dan transisi status.

Tidak ada database di sini. Yang dijaga adalah aturan yang paling mahal bila
salah: harga tidak pernah dari klien, ongkir dari server, dan `completed` hanya
setelah pembayaran terkonfirmasi.
"""

from __future__ import annotations

import pytest

from app.schemas.order import OrderCreate
from app.services import order_rules


def payload(**overrides) -> OrderCreate:
    base = {
        "items": [{"book_id": "b1", "quantity": 2}],
        "customer_name": "Budi",
        "customer_email": "budi@example.test",
        "customer_phone": "0812",
        "shipping_address": "Jl. Merdeka 1",
        "shipping_option_id": next(iter(__import__("app.core.shipping", fromlist=["SHIPPING_OPTIONS"]).SHIPPING_OPTIONS)),
        "payment_method": "transfer",
    }
    base.update(overrides)
    return OrderCreate(**base)


def books(**overrides) -> dict[str, dict]:
    row = {"id": "b1", "title": "Clean Code", "price": "100000", "stock": 5, "weight_gram": 400}
    row.update(overrides)
    return {"b1": row}


# --- harga dan ongkir -------------------------------------------------------

def test_subtotal_uses_server_price_not_payload():
    plan = order_rules.plan_order(payload(), books())

    assert plan.subtotal == 200000.0
    assert plan.items[0]["price"] == 100000.0


def test_shipping_cost_comes_from_the_server_option_list():
    plan = order_rules.plan_order(payload(), books())

    assert plan.total == plan.subtotal + plan.shipping_cost
    assert plan.courier and plan.courier_service


def test_duplicate_book_ids_are_summed_before_the_stock_check():
    """Dua baris buku yang sama tidak boleh lolos cek stok masing-masing."""
    plan = order_rules.plan_order(
        payload(items=[{"book_id": "b1", "quantity": 3}, {"book_id": "b1", "quantity": 3}]),
        books(stock=10),
    )

    assert plan.items[0]["quantity"] == 6


def test_insufficient_stock_is_rejected():
    with pytest.raises(ValueError, match="tidak mencukupi"):
        order_rules.plan_order(payload(items=[{"book_id": "b1", "quantity": 9}]), books())


def test_unknown_book_is_rejected():
    with pytest.raises(ValueError, match="tidak ditemukan"):
        order_rules.plan_order(payload(items=[{"book_id": "zzz", "quantity": 1}]), books())


@pytest.mark.parametrize(
    "overrides",
    [{"shipping_fee": 10000}, {"discount_amount": 5000}, {"promo_code": "GRATIS"}],
)
def test_client_supplied_amounts_are_rejected(overrides):
    with pytest.raises(ValueError):
        order_rules.plan_order(payload(**overrides), books())


# --- transisi status --------------------------------------------------------

def test_completed_requires_confirmed_payment():
    with pytest.raises(order_rules.OrderTransitionError):
        order_rules.assert_transition("pending", "completed", "pending")


def test_completed_is_allowed_after_payment_success():
    order_rules.assert_transition("pending", "completed", "success")


@pytest.mark.parametrize("terminal", sorted(order_rules.TERMINAL_STATUSES))
def test_terminal_status_cannot_be_revived(terminal):
    with pytest.raises(order_rules.OrderTransitionError):
        order_rules.assert_transition(terminal, "completed", "success")


def test_same_status_is_a_no_op():
    order_rules.assert_transition("pending", "pending", "pending")
