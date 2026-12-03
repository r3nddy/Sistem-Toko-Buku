"""Kategori produk. Baca bersifat publik, tulis khusus admin."""

from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.api.deps import CategorySvc
from app.services.kesalahan_katalog import EntriTidakDitemukan, operasi_katalog
from app.core.security import UserPayload, require_admin
from app.schemas.category import CategoryCreate, CategoryResponse, CategoryUpdate
from app.schemas.common import ApiResponse

router = APIRouter(prefix="/categories", tags=["Kategori"])


@router.get("", response_model=ApiResponse[list[CategoryResponse]])
async def list_categories(service: CategorySvc):
    categories = service.get_all()
    return ApiResponse(
        sukses=True,
        pesan="Daftar kategori berhasil dimuat.",
        data=categories,
    )


@router.get("/{category_id}", response_model=ApiResponse[CategoryResponse])
async def get_category(category_id: str, service: CategorySvc):
    cat = service.get_by_id(category_id)
    if not cat:
        raise EntriTidakDitemukan(f"Kategori dengan ID {category_id} tidak ditemukan.")
    return ApiResponse(
        sukses=True,
        pesan="Detail kategori berhasil dimuat.",
        data=cat,
    )


@router.post("", response_model=ApiResponse[CategoryResponse], status_code=status.HTTP_201_CREATED)
async def create_category(
    payload: CategoryCreate,
    current_user: Annotated[UserPayload, Depends(require_admin)],
    service: CategorySvc,
):
    with operasi_katalog("Gagal menambahkan kategori"):
        new_cat = service.create(payload)
        return ApiResponse(
            sukses=True,
            pesan=f"Kategori '{payload.name}' berhasil dibuat.",
            data=new_cat,
        )


@router.put("/{category_id}", response_model=ApiResponse[CategoryResponse])
async def update_category(
    category_id: str,
    payload: CategoryUpdate,
    current_user: Annotated[UserPayload, Depends(require_admin)],
    service: CategorySvc,
):
    existing = service.get_by_id(category_id)
    if not existing:
        raise EntriTidakDitemukan(f"Kategori dengan ID {category_id} tidak ditemukan.")

    with operasi_katalog("Gagal memperbarui kategori"):
        updated = service.update(category_id, payload)
        return ApiResponse(
            sukses=True,
            pesan="Kategori berhasil diperbarui.",
            data=updated,
        )


@router.delete("/{category_id}", response_model=ApiResponse[dict])
async def delete_category(
    category_id: str,
    current_user: Annotated[UserPayload, Depends(require_admin)],
    service: CategorySvc,
):
    existing = service.get_by_id(category_id)
    if not existing:
        raise EntriTidakDitemukan(f"Kategori dengan ID {category_id} tidak ditemukan.")

    with operasi_katalog("Gagal menghapus kategori (mungkin masih digunakan pada produk)"):
        service.delete(category_id)
        return ApiResponse(
            sukses=True,
            pesan=f"Kategori '{existing.get('name')}' berhasil dihapus.",
            data={"id": category_id},
        )
