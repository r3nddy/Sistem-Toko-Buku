"""Provider dependency dan penerjemah error domain untuk layer API.

Satu tempat untuk seluruh singleton service supaya router tidak mengimpor
instance konkret. Efeknya dua: router hanya bergantung pada `Depends`, dan
pengujian dapat menukar service lewat `app.dependency_overrides` tanpa
mem-patch atribut modul.

Provider di sini sengaja tipis — satu baris per service, tanpa interface baru.
Service yang memerlukan sesi database (`get_db`) tetap menyusun provider-nya
sendiri di router masing-masing karena ketergantungannya per-permintaan.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, HTTPException, status

from app.core.service_error import ServiceError
from app.schemas.category import CategoryCreate, CategoryUpdate
from app.schemas.promo import PromoCreate, PromoUpdate
from app.services.cart_service import CartService, cart_service
from app.services.category_service import category_service
from app.services.community.errors import CommunityError
from app.container import dashboard_service
from app.services.dashboard_service import DashboardService
from app.services.inventory_service import (
    BacaRiwayatStok,
    BacaStokKritis,
    InventoryServiceGabungan,
    SesuaikanStok,
    inventory_service,
)
from app.services.kontrak_tabel import LayananKategori, LayananTabel
from app.services.order_service import OrderService, order_service
from app.services.payment_service import PaymentService, payment_service
from app.services.promo_service import promo_service
from app.services.review_errors import ReviewError
from app.services.rewards.errors import RewardsError
from app.services.rewards.service import RewardsService, rewards_service

# ---------------------------------------------------------------------------
# Provider
# ---------------------------------------------------------------------------

def get_rewards_service() -> RewardsService:
    """Service Book Rewards; dapat diganti tes dengan ledger/repository palsu."""
    return rewards_service

def get_payment_service() -> PaymentService:
    return payment_service

def get_order_service() -> OrderService:
    return order_service

def get_cart_service() -> CartService:
    return cart_service

def get_category_service() -> LayananKategori[CategoryCreate, CategoryUpdate]:
    return category_service

def get_promo_service() -> LayananTabel[PromoCreate, PromoUpdate]:
    return promo_service

def get_dashboard_service() -> DashboardService:
    return dashboard_service

def get_inventory_service() -> InventoryServiceGabungan:
    return inventory_service

# ---------------------------------------------------------------------------
# Alias anotasi
# ---------------------------------------------------------------------------

RewardsSvc = Annotated[RewardsService, Depends(get_rewards_service)]
PaymentSvc = Annotated[PaymentService, Depends(get_payment_service)]
OrderSvc = Annotated[OrderService, Depends(get_order_service)]
CartSvc = Annotated[CartService, Depends(get_cart_service)]
CategorySvc = Annotated[LayananKategori[CategoryCreate, CategoryUpdate], Depends(get_category_service)]
PromoSvc = Annotated[LayananTabel[PromoCreate, PromoUpdate], Depends(get_promo_service)]
DashboardSvc = Annotated[DashboardService, Depends(get_dashboard_service)]
# ISP: setiap router hanya bergantung pada operasi yang ia panggil, bukan pada
# facade konkret. `InventoryServiceGabungan` memenuhi ketiganya, jadi satu
# provider cukup untuk ketiga anotasi.
InventorySvc = Annotated[SesuaikanStok, Depends(get_inventory_service)]
RiwayatStokSvc = Annotated[BacaRiwayatStok, Depends(get_inventory_service)]
StokKritisSvc = Annotated[BacaStokKritis, Depends(get_inventory_service)]

# ---------------------------------------------------------------------------
# Error domain → HTTPException
# ---------------------------------------------------------------------------

def service_http(exc: ServiceError, *, retry_after: bool = False) -> HTTPException:
    """Terjemahkan error domain menjadi `HTTPException`.

    `retry_after` hanya untuk 429 yang memang jeda singkat (pembatas kirim
    pesan). Kuota harian ulasan memanggil tanpa itu: menyarankan "coba lagi
    5 detik" untuk batas harian justru menyesatkan klien.
    """
    headers = (
        {"Retry-After": "5"}
        if retry_after and exc.status_code == status.HTTP_429_TOO_MANY_REQUESTS
        else None
    )
    return HTTPException(status_code=exc.status_code, detail=exc.detail, headers=headers)


def rewards_http(exc: RewardsError) -> HTTPException:
    """Detail memuat kode mesin (`INSUFFICIENT_POINTS: ...`) agar UI bisa bereaksi."""
    return service_http(exc)


def community_http(exc: CommunityError, *, retry_after: bool = True) -> HTTPException:
    return service_http(exc, retry_after=retry_after)


def review_http(exc: ReviewError) -> HTTPException:
    return service_http(exc)
