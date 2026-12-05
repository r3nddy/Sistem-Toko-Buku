"""Composition root: satu-satunya tempat merakit objek konkret.

Service tingkat tinggi tidak mengimpor klien database. Hanya modul ini yang
menghubungkan implementasi infrastruktur ke kontrak domainnya.
"""

from app.core.supabase import supabase_admin
from app.infrastructure.supabase_repo import RepositoriLaporanSupabase
from app.services.dashboard_service import DashboardService

dashboard_service = DashboardService(RepositoriLaporanSupabase(supabase_admin))

__all__ = ["dashboard_service"]
