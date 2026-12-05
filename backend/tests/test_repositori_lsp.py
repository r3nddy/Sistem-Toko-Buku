"""Kontrak LSP untuk `RepositoriTabel` — repository bisa ditukar tanpa kejutan.

Sebelumnya `RepositoriKategori.ambil` memakai `.single()` sehingga ID yang tidak
ada melempar `APIError` PostgREST, sementara `RepositoriPromo.ambil`
mengembalikan `None`. Pemanggil (`SupabaseTableService.get_by_id`) tidak tahu
mana yang akan dipakai, jadi perilakunya bergantung pada implementasi — inilah
pelanggaran *Liskov Substitution Principle*.

Tes ini mengunci postcondition setelah perbaikan: untuk **setiap** implementasi,
ID yang tidak ada → `None`, dan kegagalan lain tetap dilempar apa adanya.
"""

from __future__ import annotations

import inspect
from unittest.mock import MagicMock

import pytest
from postgrest.exceptions import APIError

from app.schemas.category import CategoryUpdate
from app.services.base import SupabaseTableService
from app.services.category_service import CategoryService
from app.services.kesalahan_katalog import EntriTidakDitemukan
from app.services.kontrak_tabel import LayananTabel
from app.services.promo_service import PromoService
from app.services.repositori_tabel import (
    RepositoriKategori,
    RepositoriPromo,
    RepositoriSupabase,
)

#: PGRST116 — `single()` mendapat selain tepat satu baris.
TIDAK_ADA = APIError({"code": "PGRST116", "message": "JSON object requested, multiple (or no) rows returned"})


@pytest.fixture(params=[RepositoriSupabase, RepositoriKategori, RepositoriPromo], ids=lambda cls: cls.__name__)
def repositori(request) -> RepositoriSupabase:
    tabel = MagicMock()
    tabel.return_value.select.return_value.eq.return_value.single.return_value.execute.side_effect = TIDAK_ADA
    return request.param(tabel)


def test_missing_row_is_none_for_every_repository(repositori: RepositoriSupabase) -> None:
    assert repositori.ambil("id", "kosong") is None


def test_other_errors_are_not_swallowed(repositori: RepositoriSupabase) -> None:
    """Hanya "tidak ada" yang diterjemahkan; kegagalan nyata harus tetap terlihat."""
    kegagalan = APIError({"code": "42501", "message": "permission denied"})
    repositori._tabel.return_value.select.return_value.eq.return_value.single.return_value.execute.side_effect = kegagalan

    with pytest.raises(APIError):
        repositori.ambil("id", "x")


def test_services_treat_missing_row_the_same() -> None:
    """Titik pemakaian: kedua service memanggil `ambil` dengan cara identik."""
    for layanan in (CategoryService, PromoService):
        repo = MagicMock()
        repo.ambil.return_value = None
        assert layanan(repositori=repo).get_by_id("kosong") is None
        repo.ambil.assert_called_once_with(layanan.COLUMNS, "kosong")


@pytest.mark.parametrize("layanan", [CategoryService, PromoService], ids=lambda cls: cls.__name__)
@pytest.mark.parametrize("operasi", ["update", "delete"])
def test_missing_row_write_raises_the_same_for_every_service(layanan, operasi) -> None:
    """Kontrak `LayananTabel`: ID tidak ada -> `EntriTidakDitemukan`, tanpa tulisan.

    Dulu `CategoryService.update` melempar `IndexError` (data kosong) dan
    `CategoryService.delete` sukses diam-diam, sedangkan `PromoService`
    melempar `PromoNotFound`. Pemanggil yang memegang `LayananTabel` mendapat
    perilaku berbeda tergantung implementasi.
    """
    repo = MagicMock()
    repo.ambil.return_value = None
    service = layanan(repositori=repo)
    args = ("kosong", MagicMock()) if operasi == "update" else ("kosong",)

    with pytest.raises(EntriTidakDitemukan) as exc:
        getattr(service, operasi)(*args)

    assert exc.value.status_code == 404
    repo.ubah.assert_not_called()
    repo.hapus.assert_not_called()


def test_empty_category_patch_returns_current_row_without_writing() -> None:
    """Sama dengan promo: patch kosong mengembalikan baris lama, bukan query `UPDATE {}`."""
    repo = MagicMock()
    repo.ambil.return_value = {"id": "c-1", "name": "Fiksi"}

    hasil = CategoryService(repositori=repo).update("c-1", CategoryUpdate())

    assert hasil == {"id": "c-1", "name": "Fiksi"}
    repo.ubah.assert_not_called()


@pytest.mark.parametrize("layanan", [CategoryService, PromoService], ids=lambda cls: cls.__name__)
@pytest.mark.parametrize("operasi", ["update", "delete"])
def test_signature_matches_the_contract(layanan, operasi) -> None:
    """Substitusi by-keyword harus bekerja untuk implementasi mana pun (LSP).

    Dulu parameter penulis ID bernama `row_id`/`category_id`/`promo_id`
    tergantung class, sehingga `service.update(identitas=...)` gagal di
    sebagian implementasi meski tipenya sama.
    """
    milik_kontrak = inspect.signature(getattr(LayananTabel, operasi))
    milik_layanan = inspect.signature(getattr(layanan, operasi))

    assert list(milik_layanan.parameters) == list(milik_kontrak.parameters)


@pytest.mark.parametrize("layanan", [CategoryService, PromoService], ids=lambda cls: cls.__name__)
def test_update_accepts_the_identifier_by_keyword(layanan) -> None:
    repo = MagicMock()
    repo.ambil.return_value = None

    with pytest.raises(EntriTidakDitemukan):
        layanan(repositori=repo).update(identitas="kosong", payload=MagicMock())


def test_get_by_id_is_inherited_not_overridden() -> None:
    """`get_by_id` punya satu implementasi di induk — bukti kontrak tidak bisa bercabang."""
    assert "get_by_id" not in CategoryService.__dict__
    assert "get_by_id" not in PromoService.__dict__
    assert SupabaseTableService.get_by_id is CategoryService.get_by_id
    assert SupabaseTableService.get_by_id is PromoService.get_by_id
