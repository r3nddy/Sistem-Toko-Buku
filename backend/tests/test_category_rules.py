"""Kontrak OCP untuk aturan "kategori harus ada" (update/hapus).

Sebelumnya router `PUT`/`DELETE /categories/{id}` masing-masing memanggil
`get_by_id`, memeriksa `None`, lalu melempar pesan yang sama persis. Sekarang
aturan itu tinggal di `CategoryService._pastikan_ada`, dan kedua operasi
memakainya lewat `update_checked`/`delete_checked`; router cukup memanggil satu
method dan handler global menerjemahkan 404.

Tes ini menjaga:
- kontrak `LayananKategori` memuat kedua method ber-aturan;
- perilaku 404 tidak berubah (termasuk tidak dibungkus menjadi 400);
- aturan berlaku untuk operasi apa pun yang ditambahkan kelak.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.core.security import UserPayload, get_current_user, require_admin
from app.main import app
from app.services.category_service import CategoryService
from app.services.kesalahan_katalog import EntriTidakDitemukan
from app.services.kontrak_tabel import LayananKategori

ADMIN = UserPayload(id="admin-1", role="admin")


def _service_with(row: dict | None) -> CategoryService:
    repositori = MagicMock()
    repositori.ambil.return_value = row
    return CategoryService(repositori=repositori)


# --- Service: satu aturan untuk kedua operasi --------------------------------

def test_update_checked_rejects_missing_category_before_writing():
    service = _service_with(None)

    with pytest.raises(EntriTidakDitemukan) as exc:
        service.update_checked("c-1", MagicMock())

    assert exc.value.status_code == 404
    service._repositori.ubah.assert_not_called()


def test_delete_checked_rejects_missing_category_before_deleting():
    service = _service_with(None)

    with pytest.raises(EntriTidakDitemukan):
        service.delete_checked("c-1")

    service._repositori.hapus.assert_not_called()


def test_delete_checked_returns_the_removed_row():
    service = _service_with({"id": "c-1", "name": "Fiksi"})

    removed = service.delete_checked("c-1")

    assert removed == {"id": "c-1", "name": "Fiksi"}
    service._repositori.hapus.assert_called_once_with("c-1")


def test_contract_declares_the_checked_operations():
    assert hasattr(LayananKategori, "update_checked")
    assert hasattr(LayananKategori, "delete_checked")


# --- Router: 404 tetap 404, tidak berubah menjadi 400 -------------------------

@pytest.fixture
def admin_overrides():
    app.dependency_overrides[get_current_user] = lambda: ADMIN
    app.dependency_overrides[require_admin] = lambda: ADMIN
    yield
    app.dependency_overrides.clear()


def test_delete_missing_category_is_still_404(admin_overrides):
    with patch(
        "app.services.category_service.category_service.get_by_id", return_value=None
    ):
        response = TestClient(app).delete("/api/v1/categories/c-1")

    assert response.status_code == 404
    assert response.json()["detail"] == "Kategori dengan ID c-1 tidak ditemukan."


def test_service_still_wraps_unexpected_write_failures_as_400(admin_overrides):
    """`EntriTidakDitemukan` lolos apa adanya; kegagalan lain tetap "Gagal ..." 400."""
    with (
        patch(
            "app.services.category_service.category_service.get_by_id",
            return_value={"id": "c-1", "name": "Fiksi"},
        ),
        patch(
            "app.services.category_service.category_service.update_checked",
            side_effect=RuntimeError("koneksi putus"),
        ),
    ):
        response = TestClient(app).put(
            "/api/v1/categories/c-1", json={"name": "Baru", "slug": "baru"}
        )

    assert response.status_code == 400
    assert response.json()["detail"].startswith("Gagal memperbarui kategori: ")


def test_update_missing_category_is_still_404(admin_overrides):
    with patch(
        "app.services.category_service.category_service.get_by_id", return_value=None
    ):
        response = TestClient(app).put(
            "/api/v1/categories/c-1", json={"name": "Baru", "slug": "baru"}
        )

    assert response.status_code == 404
