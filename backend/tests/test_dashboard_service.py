"""Aturan laporan dashboard, diuji tanpa database maupun Supabase.

`RepositoriLaporanInMemory` dan jam palsu disuntikkan lewat konstruktor, jadi
berkas ini membuktikan `DashboardService` murni kebijakan: pesanan batal tidak
dihitung, `growth` kosong saat pembanding nol, persentase kategori benar, dan
tren penjualan terisi nol pada hari tanpa transaksi.
"""

from datetime import date

from app.domain.laporan import ItemPenjualan, PesananPenjualan
from app.services.dashboard_service import DashboardService
from tests.fakes.repositori_laporan import RepositoriLaporanInMemory

HARI_INI = date(2026, 6, 15)


def pesanan(tanggal, total, status="paid", item=()) -> PesananPenjualan:
    return PesananPenjualan(
        id=f"o-{tanggal}",
        tanggal=tanggal,
        status=status,
        total=total,
        item=tuple(item),
    )


def layanan(pesanan_list=(), item_list=(), *, stok_kritis=0, pelanggan_aktif=0):
    repositori = RepositoriLaporanInMemory(
        pesanan_list,
        item_list,
        stok_kritis=stok_kritis,
        pelanggan_aktif=pelanggan_aktif,
    )
    return DashboardService(repositori, hari_ini=lambda: HARI_INI)


def test_summary_skips_cancelled_orders():
    data = [
        pesanan("2026-06-10T09:00:00+00:00", 100_000, item=[ItemPenjualan("Fiksi", 50_000, 2)]),
        pesanan("2026-06-11T09:00:00+00:00", 999_999, status="cancelled"),
    ]

    ringkasan = layanan(data, stok_kritis=3, pelanggan_aktif=7).get_summary()

    assert ringkasan == {
        "total_omset": 100_000.0,
        "total_orders": 1,
        "total_books_sold": 2,
        "active_customers": 7,
        "low_stock_count": 3,
    }


def test_monthly_growth_is_blank_when_the_baseline_is_zero():
    data = [pesanan("2026-06-05T09:00:00+00:00", 50_000)]

    laporan = layanan(data).get_monthly_reports(months=1)

    assert laporan[0]["growth"] == "-"


def test_category_breakdown_percentage_uses_revenue_share():
    item = [
        ItemPenjualan("Fiksi", 10_000, 3),      # 30.000
        ItemPenjualan("Non-Fiksi", 70_000, 1),  # 70.000
    ]

    hasil = layanan(item_list=item).get_category_breakdown()

    assert [row["category_name"] for row in hasil] == ["Non-Fiksi", "Fiksi"]
    assert [row["percentage"] for row in hasil] == [70.0, 30.0]
    assert hasil[0]["sales_count"] == 1
    assert hasil[1]["revenue"] == 30_000.0


def test_sales_timeseries_zero_fills_days_without_orders():
    data = [pesanan("2026-06-15T09:00:00+00:00", 40_000, item=[ItemPenjualan("Fiksi", 20_000, 2)])]

    seri = layanan(data).get_sales_timeseries(days=3)

    assert [row["date_label"] for row in seri] == ["13 Jun", "14 Jun", "15 Jun"]
    assert [row["total_amount"] for row in seri] == [0.0, 0.0, 40_000.0]
    assert all(row["non_buku_amount"] == 0.0 for row in seri)


def test_module_does_not_import_supabase():
    import inspect

    from app.services import dashboard_service

    source = inspect.getsource(dashboard_service)
    assert "supabase" not in source.lower()
