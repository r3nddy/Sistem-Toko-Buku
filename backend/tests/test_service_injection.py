"""Kontrak injeksi klien: service menerima klien lewat konstruktor.

Sebelumnya satu-satunya cara menguji service PostgREST adalah mem-patch
`supabase_admin` di modul service. Tes ini membuktikan jalur yang lebih baik
benar-benar ada: klien palsu disuntikkan lewat konstruktor dan service memakainya
tanpa menyentuh global modul.

Yang dijaga di sini bukan perilaku bisnis (sudah diuji per fitur), melainkan
bentuk ketergantungannya — kalau seseorang mengembalikan akses ke global,
tes ini gagal.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from app.services.cart_service import CartService
from app.services.dashboard_service import DashboardService
from app.services.inventory_service import InventoryServiceGabungan
from app.services.order_service import OrderService
from app.services.payment_service import PaymentProofStorage, PaymentService

# Kontrak inventori dipisah per operasi (ABC); facade yang dipakai router
# adalah `InventoryServiceGabungan`. `DashboardService` tidak ada di sini: ia
# memegang `RepositoriLaporan`, bukan klien langsung (DIP) — lihat tes khusus
# di bawah.
SERVICES = [CartService, OrderService, PaymentService, InventoryServiceGabungan]


@pytest.mark.parametrize("service_cls", SERVICES)
def test_service_accepts_a_client_through_the_constructor(service_cls):
    client = MagicMock()

    service = service_cls(client=client)

    assert service._client is client


@pytest.mark.parametrize("service_cls", SERVICES)
def test_service_falls_back_to_the_module_client_when_none_is_given(service_cls, monkeypatch):
    """Default tetap global modul, dibaca **saat dipanggil** — bukan disalin."""
    module = __import__(service_cls.__module__, fromlist=["supabase_admin"])
    sentinel = MagicMock()
    monkeypatch.setattr(module, "supabase_admin", sentinel)

    # Instance dibuat sebelum patch (meniru singleton), patch tetap berlaku.
    service = service_cls()

    assert service._client is sentinel


def test_dashboard_service_uses_an_injected_report_repository():
    """DIP: kebijakan laporan tidak menyentuh PostgREST; data datang dari kontrak."""
    from app.domain.laporan import ItemPenjualan, PesananPenjualan
    from tests.fakes.repositori_laporan import RepositoriLaporanInMemory

    repositori = RepositoriLaporanInMemory(
        [
            PesananPenjualan(
                id="o-1",
                tanggal="2026-06-01T09:00:00+00:00",
                status="paid",
                total=100_000,
                item=(ItemPenjualan("Fiksi", 50_000, 2),),
            ),
            PesananPenjualan(
                id="o-2",
                tanggal="2026-06-01T09:00:00+00:00",
                status="cancelled",
                total=999_999,
            ),
        ],
        stok_kritis=3,
        pelanggan_aktif=4,
    )

    summary = DashboardService(repositori).get_summary()

    assert summary == {
        "total_omset": 100_000.0,
        "total_orders": 1,
        "total_books_sold": 2,
        "active_customers": 4,
        "low_stock_count": 3,
    }


def test_cart_service_uses_the_injected_client():
    client = MagicMock()
    client.table.return_value.select.return_value.eq.return_value.execute.return_value.data = []

    CartService(client=client).get("user-1")

    client.table.assert_any_call("carts")


def test_payment_storage_uses_the_injected_client():
    client = MagicMock()
    client.storage.from_.return_value.create_signed_url.return_value = {"signedURL": "https://x"}

    urls = PaymentProofStorage(client=client).signed_urls(["orders/1/a.png"])

    assert urls == {"orders/1/a.png": "https://x"}
