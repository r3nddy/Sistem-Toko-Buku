"""Voucher dan diskon. Seluruh endpoint khusus admin.

Endpoint ini mengelola kelola promo; penerapan diskon pada checkout belum
tersedia (`OrderService.create` menolak `promo_code`).
"""

from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.api.deps import PromoSvc
from app.services.kesalahan_katalog import operasi_katalog
from app.core.security import UserPayload, require_admin
from app.schemas.common import ApiResponse
from app.schemas.promo import PromoCreate, PromoResponse, PromoUpdate

router = APIRouter(prefix="/promos", tags=["Promo"])


@router.get("", response_model=ApiResponse[list[PromoResponse]])
async def list_promos(
    current_user: Annotated[UserPayload, Depends(require_admin)],
    service: PromoSvc,
):
    """Seluruh promo (termasuk nonaktif & terjadwal) untuk halaman admin."""
    return ApiResponse(
        sukses=True,
        pesan="Daftar promo berhasil dimuat.",
        data=service.get_all(),
    )


@router.post("", response_model=ApiResponse[PromoResponse], status_code=status.HTTP_201_CREATED)
async def create_promo(
    payload: PromoCreate,
    current_user: Annotated[UserPayload, Depends(require_admin)],
    service: PromoSvc,
):
    with operasi_katalog("Gagal membuat promo"):
        promo = service.create(payload)
    return ApiResponse(sukses=True, pesan="Promo berhasil dibuat.", data=promo)


@router.patch("/{promo_id}", response_model=ApiResponse[PromoResponse])
async def update_promo(
    promo_id: str,
    payload: PromoUpdate,
    current_user: Annotated[UserPayload, Depends(require_admin)],
    service: PromoSvc,
):
    with operasi_katalog("Gagal memperbarui promo", validasi_langsung=True):
        promo = service.update(promo_id, payload)
    return ApiResponse(sukses=True, pesan="Promo berhasil diperbarui.", data=promo)


@router.delete("/{promo_id}", response_model=ApiResponse[dict])
async def delete_promo(
    promo_id: str,
    current_user: Annotated[UserPayload, Depends(require_admin)],
    service: PromoSvc,
):
    with operasi_katalog("Gagal menghapus promo"):
        service.delete(promo_id)
    return ApiResponse(sukses=True, pesan="Promo berhasil dihapus.", data={"id": promo_id})
