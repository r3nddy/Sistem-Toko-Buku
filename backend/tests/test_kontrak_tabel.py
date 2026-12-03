"""Verifikasi kontrak nominal service yang disuntikkan ke router."""

from inspect import isabstract

from app.api.deps import get_category_service, get_promo_service
from unittest.mock import create_autospec

from app.services.category_service import CategoryService
from app.services.promo_service import PromoService
from app.services.repositori_tabel import RepositoriTabel
from app.services.kontrak_tabel import LayananKategori, LayananTabel


def test_repository_dapat_diganti() -> None:
    """Kedua service membaca repository suntikan tanpa akses jaringan."""
    for layanan in (CategoryService, PromoService):
        repo = create_autospec(RepositoriTabel, instance=True, spec_set=True)
        repo.ambil.return_value = None
        assert layanan(repo).get_by_id("kosong") is None
        repo.ambil.assert_called_once_with(layanan.COLUMNS, "kosong")


def test_kontrak_provider_tabel() -> None:
    """Provider mengembalikan implementasi lengkap, bukan kelas abstrak."""
    assert isabstract(LayananTabel)
    assert isabstract(LayananKategori)
    assert isinstance(get_category_service(), LayananKategori)
    assert isinstance(get_promo_service(), LayananTabel)
