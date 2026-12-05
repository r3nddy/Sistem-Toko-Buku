"""Agregasi data dashboard dan laporan admin.

RPC `dashboard_summary`, `sales_timeseries`, dan view rekap tidak ada di
database live, jadi seluruh agregasi dihitung di Python dari data yang
disediakan `RepositoriLaporan`.

Dependency Inversion Principle (DIP):

- `DashboardService` adalah kebijakan tingkat tinggi (aturan laporan: pesanan
  batal tidak dihitung, `growth` tidak dikarang, persentase kategori, ambang
  stok kritis, peran pelanggan aktif). Ia **tidak** mengenal PostgREST maupun
  dataclass penyedia data selain kontrak di `app.domain.laporan`.
- Detail (PostgREST, in-memory) berada di luar modul ini dan masuk lewat
  konstruktor. Perakitan objek konkret ada di `app.container`.
"""

from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

from app.core.clock import store_today
from app.domain.laporan import PesananPenjualan, RepositoriLaporan
from app.services.base import ReportService

# Nama bulan Indonesia; sengaja tidak bergantung pada locale sistem.
_MONTH_NAMES_ID = (
    "Januari", "Februari", "Maret", "April", "Mei", "Juni",
    "Juli", "Agustus", "September", "Oktober", "November", "Desember",
)


class DashboardService(ReportService):
    """Agregasi KPI, tren penjualan, proporsi kategori, dan rekap bulanan.

    Hanya berisi aturan laporan; data datang dari `RepositoriLaporan`. Semua
    method tetap *instance method* karena memakai `self._repositori` dan
    `self._hari_ini`.
    """

    #: Ambang stok kritis, selaras `StokKritisService`.
    _LOW_STOCK_THRESHOLD = 5

    #: Peran profil yang dihitung sebagai pelanggan aktif.
    _PERAN_PELANGGAN = "user"

    def __init__(
        self,
        repositori: RepositoriLaporan,
        hari_ini: Callable[[], date] = store_today,
    ) -> None:
        # Repositori wajib: tidak ada fallback konkret di service tingkat tinggi.
        self._repositori = repositori
        self._hari_ini = hari_ini

    @staticmethod
    def _dihitung(pesanan: PesananPenjualan) -> bool:
        """Apakah pesanan ikut dihitung sebagai penjualan (bukan batal)."""
        return pesanan.status != ReportService.EXCLUDED_STATUS

    def get_summary(self) -> dict[str, Any]:
        # RPC `dashboard_summary` tidak ada di database live, jadi agregasi
        # dihitung dari pesanan beserta itemnya.
        pesanan = self._repositori.ambil_pesanan()
        aktif = [row for row in pesanan if self._dihitung(row)]

        return {
            "total_omset": sum(row.total for row in aktif),
            "total_orders": len(aktif),
            "total_books_sold": sum(item.jumlah for row in aktif for item in row.item),
            "active_customers": self._repositori.hitung_pelanggan_berperan(self._PERAN_PELANGGAN),
            "low_stock_count": self._repositori.hitung_buku_stok_maks(self._LOW_STOCK_THRESHOLD),
        }

    def get_sales_timeseries(self, days: int = 30) -> list[dict[str, Any]]:
        # RPC `sales_timeseries` tidak ada di database live.
        hari_ini = self._hari_ini()
        since = (hari_ini - timedelta(days=days - 1)).isoformat()
        pesanan = self._repositori.penjualan_sejak(since)

        per_day: dict[str, float] = {}
        for row in pesanan:
            if not self._dihitung(row):
                continue
            label = row.tanggal[:10]
            per_day[label] = per_day.get(label, 0.0) + sum(
                item.harga * item.jumlah for item in row.item
            )

        series = []
        for offset in range(days):
            day = hari_ini - timedelta(days=days - 1 - offset)
            amount = per_day.get(day.isoformat(), 0.0)
            series.append({
                "date_label": day.strftime("%d %b"),
                # Skema live tidak menandai jenis produk per item; seluruh
                # penjualan dilaporkan pada kolom buku.
                "buku_amount": amount,
                "non_buku_amount": 0.0,
                "total_amount": amount,
            })
        return series

    def get_category_breakdown(self) -> list[dict[str, Any]]:
        """Proporsi penjualan per kategori, diurutkan dari pendapatan terbesar."""
        data = self._repositori.item_berkategori()
        cat_map: dict[str, dict[str, Any]] = {}
        total_rev = 0.0

        for row in data:
            cat_name = row.kategori
            qty = row.jumlah
            rev = row.harga * qty
            total_rev += rev

            if cat_name not in cat_map:
                cat_map[cat_name] = {"category_name": cat_name, "sales_count": 0, "revenue": 0.0}

            cat_map[cat_name]["sales_count"] += qty
            cat_map[cat_name]["revenue"] += rev

        result = []
        for cat_name, val in cat_map.items():
            pct = round((val["revenue"] / total_rev * 100), 2) if total_rev > 0 else 0
            result.append({
                "category_name": cat_name,
                "sales_count": val["sales_count"],
                "revenue": val["revenue"],
                "percentage": pct,
            })

        result.sort(key=lambda x: x["revenue"], reverse=True)
        return result

    def get_monthly_reports(self, months: int = 4) -> list[dict[str, Any]]:
        """Rekap penjualan per bulan dari pesanan beserta itemnya.

        Satu bulan tambahan sebelum rentang ikut diambil supaya bulan tertua
        yang ditampilkan tetap punya pembanding untuk kolom `growth`. Bila
        pembandingnya tidak ada atau nol, `growth` dikosongkan ("-") alih-alih
        mengarang angka.
        """
        today = self._hari_ini()

        def month_start(offset: int) -> date:
            """Awal bulan `offset` bulan sebelum bulan berjalan (0 = bulan ini)."""
            index = (today.year * 12 + today.month - 1) - offset
            return date(index // 12, index % 12 + 1, 1)

        rows = self._repositori.penjualan_sejak(month_start(months).isoformat())

        order_counts: dict[str, int] = {}
        revenue: dict[str, float] = {}
        category_revenue: dict[str, dict[str, float]] = {}

        for row in rows:
            # Pesanan batal tidak pernah dihitung sebagai penjualan.
            if not self._dihitung(row):
                continue
            created = row.tanggal
            if len(created) < 7:
                continue

            key = created[:7]  # YYYY-MM
            order_counts[key] = order_counts.get(key, 0) + 1
            revenue[key] = revenue.get(key, 0.0) + row.total

            per_category = category_revenue.setdefault(key, {})
            for item in row.item:
                category = item.kategori or "Lainnya"
                amount = item.harga * item.jumlah
                per_category[category] = per_category.get(category, 0.0) + amount

        reports: list[dict[str, Any]] = []
        for offset in range(months - 1, -1, -1):
            start = month_start(offset)
            key = start.strftime("%Y-%m")
            current = revenue.get(key, 0.0)
            previous = revenue.get(month_start(offset + 1).strftime("%Y-%m"), 0.0)

            if previous > 0:
                growth_label = f"{(current - previous) / previous * 100:+.1f}%"
            else:
                growth_label = "-"

            per_category = category_revenue.get(key) or {}
            reports.append({
                "month": f"{_MONTH_NAMES_ID[start.month - 1]} {start.year}",
                "orders": order_counts.get(key, 0),
                "revenue": round(current, 2),
                "best_category": max(per_category, key=per_category.get) if per_category else "-",
                "growth": growth_label,
            })

        return reports


__all__ = ["DashboardService"]
