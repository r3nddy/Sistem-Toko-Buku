"""Penyimpanan gambar produk (bucket publik Supabase Storage).

Router unggah hanya menerjemahkan HTTP ↔ service ini. Batas ukuran/format tetap
berasal dari `app.core.uploads`, sehingga aturan yang sama dipakai bukti
pembayaran.

Klien dibaca **saat dipanggil** dari modul ini (bukan disalin di `__init__`),
supaya pengujian dapat mengganti `app.services.upload_service.supabase_admin`.
"""

from __future__ import annotations

import uuid
from http import HTTPStatus
from typing import Any

from app.core import uploads
from app.core.config import settings
from app.core.service_error import ServiceError
from app.core.supabase import supabase_admin


class UploadError(ServiceError):
    """Kegagalan unggah dengan status HTTP yang sesuai."""


class ProductImageStorage:
    """Bucket gambar produk: unggah + URL publik."""

    def __init__(self, client: Any | None = None) -> None:
        self._client_override = client

    @property
    def _bucket(self) -> Any:
        client = self._client_override or supabase_admin
        return client.storage.from_(settings.STORAGE_BUCKET_PRODUCTS)

    def upload(self, path: str, file_bytes: bytes, content_type: str) -> str:
        """Simpan berkas dan kembalikan URL publiknya."""
        bucket = self._bucket
        bucket.upload(
            path=path,
            file=file_bytes,
            file_options={"content-type": content_type, "upsert": "false"},
        )
        return bucket.get_public_url(path)


class UploadService:
    """Validasi isi berkas lalu simpan sebagai gambar produk."""

    def __init__(self, storage: ProductImageStorage | None = None) -> None:
        self._storage = storage or ProductImageStorage()

    def store_product_image(
        self, file_bytes: bytes, declared_content_type: str | None
    ) -> dict[str, str]:
        try:
            content_type, extension = uploads.validate_image(
                file_bytes, declared_content_type
            )
        except ValueError as exc:
            code = (
                HTTPStatus.REQUEST_ENTITY_TOO_LARGE
                if "terlalu besar" in str(exc)
                else HTTPStatus.UNSUPPORTED_MEDIA_TYPE
            )
            raise UploadError(code, str(exc)) from None

        path = f"covers/{uuid.uuid4().hex}.{extension}"
        try:
            url = self._storage.upload(path, file_bytes, content_type)
        except Exception as exc:
            raise UploadError(
                HTTPStatus.BAD_REQUEST,
                f"Gagal mengunggah gambar ke Supabase Storage: {exc!s}",
            ) from exc
        return {"path": path, "url": url}


upload_service = UploadService()
