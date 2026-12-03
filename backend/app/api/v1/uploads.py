"""Unggah berkas ke Supabase Storage. Khusus admin.

Router hanya menerjemahkan HTTP ↔ `UploadService`; validasi isi berkas dan
akses bucket ada di `app/services/upload_service.py`.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, File, UploadFile

from app.api.deps import service_http
from app.core.security import UserPayload, require_admin
from app.core.service_error import ServiceError
from app.schemas.common import ApiResponse
from app.services.upload_service import UploadService, upload_service

router = APIRouter(prefix="/uploads", tags=["Unggah Berkas"])


def get_upload_service() -> UploadService:
    return upload_service


UploadSvc = Annotated[UploadService, Depends(get_upload_service)]


@router.post("/product-image", response_model=ApiResponse[dict])
async def upload_product_cover(
    file: Annotated[UploadFile, File()],
    service: UploadSvc,
    current_user: Annotated[UserPayload, Depends(require_admin)] = None,
):
    file_bytes = await file.read()
    try:
        data = service.store_product_image(file_bytes, file.content_type)
    except ServiceError as exc:
        raise service_http(exc) from None
    return ApiResponse(
        sukses=True,
        pesan="Gambar sampul produk berhasil diunggah.",
        data=data,
    )
