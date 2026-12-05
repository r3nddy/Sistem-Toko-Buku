"""Regresi untuk laporan bulanan dashboard (agregasi nyata, bukan data contoh).

Tes ini tidak menyentuh database sama sekali: `RepositoriLaporanInMemory`
menggantikan implementasi PostgREST, dan jam disuntikkan lewat `hari_ini`.
Yang diuji adalah perhitungan di `DashboardService.get_monthly_reports`:
pesanan batal dikecualikan, kategori terlaris dipilih dari item nyata, dan
`growth` tidak dikarang ketika bulan pembanding tidak punya pendapatan.
"""

from datetime import date

from app.domain.laporan import ItemPenjualan, PesananPenjualan
from app.services.dashboard_service import DashboardService
from tests.fakes.repositori_laporan import RepositoriLaporanInMemory

#: Tanggal "hari ini" tetap supaya hasil tes tidak bergantung kalender.
HARI_INI = date(2026, 6, 15)


def month_start(offset: int, day: int = 10) -> str:
    """Timestamp ISO pada hari `day` di bulan `offset` bulan lalu (0 = bulan ini)."""
    index = (HARI_INI.year * 12 + HARI_INI.month - 1) - offset
    return date(index // 12, index % 12 + 1, day).isoformat() + "T09:00:00+00:00"


def order(created_at, total, status="paid", items=None) -> PesananPenjualan:
    return PesananPenjualan(
        id=created_at,
        tanggal=created_at,
        status=status,
        total=total,
        item=tuple(items or ()),
    )


def item(price, quantity, category) -> ItemPenjualan:
    return ItemPenjualan(kategori=category, harga=price, jumlah=quantity)


def service(rows) -> DashboardService:
    return DashboardService(RepositoriLaporanInMemory(rows), hari_ini=lambda: HARI_INI)


def test_monthly_reports_are_derived_from_real_orders():
    rows = [
        order(
            month_start(1),
            100000,
            items=[item(50000, 2, "Fiksi")],
        ),
        order(
            month_start(0, day=5),
            300000,
            items=[item(150000, 2, "Non-Fiksi")],
        ),
    ]

    reports = service(rows).get_monthly_reports(months=2)

    assert [r["orders"] for r in reports] == [1, 1]
    assert reports[0]["revenue"] == 100000
    assert reports[1]["revenue"] == 300000
    assert reports[1]["best_category"] == "Non-Fiksi"
    # 300000 vs 100000 sebelumnya → +200.0% (dihitung dari input, bukan hardcode).
    assert reports[1]["growth"] == "+200.0%"


def test_monthly_reports_skip_cancelled_orders():
    """Pesanan batal tidak pernah dihitung sebagai penjualan."""
    rows = [order(month_start(0, day=1), 999999, status="cancelled")]

    reports = service(rows).get_monthly_reports(months=1)

    assert reports[0]["orders"] == 0
    assert reports[0]["revenue"] == 0


def test_monthly_reports_leave_growth_blank_without_a_baseline():
    """Tanpa pendapatan bulan sebelumnya, `growth` dikosongkan, bukan dikarang."""
    rows = [order(month_start(0, day=2), 50000)]

    reports = service(rows).get_monthly_reports(months=1)

    assert reports[0]["growth"] == "-"


def test_monthly_reports_returns_one_entry_per_requested_month():
    reports = service([]).get_monthly_reports(months=3)

    assert len(reports) == 3
    assert all(r["revenue"] == 0 and r["best_category"] == "-" for r in reports)
