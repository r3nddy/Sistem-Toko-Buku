"""Penyimpanan berkas bukti pembayaran (bucket privat Supabase Storage).

Signed URL berumur pendek dibuat di sini, bukan di router: URL adalah detail
penyimpanan, dan browser tidak boleh menyentuh bucket langsung.

Klien dapat diberikan langsung (`client=`) atau lewat `client_factory` yang
dipanggil **setiap kali** bucket dibutuhkan. Service memakai factory supaya
`supabase_admin` tetap dibaca dari modulnya sendiri saat dipanggil — pengujian
mengganti global itu, sementara singleton service sudah terbentuk.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from app.core.config import settings
from app.core.supabase import supabase_admin

logger = logging.getLogger(__name__)


class PaymentProofStorage:
    """Penyimpanan berkas bukti pembayaran (bucket privat Supabase Storage)."""

    def __init__(
        self,
        client: Any | None = None,
        *,
        client_factory: Callable[[], Any] | None = None,
    ) -> None:
        self._client_override = client
        self._client_factory = client_factory

    @property
    def _bucket(self) -> Any:
        client = self._client_override
        if client is None and self._client_factory is not None:
            client = self._client_factory()
        return (client or supabase_admin).storage.from_(
            settings.STORAGE_BUCKET_PAYMENT_PROOFS
        )

    def signed_urls(self, paths: list[str]) -> dict[str, str | None]:
        """Signed URL per path; kegagalan Storage tidak menggagalkan pembacaan data."""
        if not paths:
            return {}
        result: dict[str, str | None] = {}
        for path in paths:
            try:
                res = self._bucket.create_signed_url(
                    path, settings.PAYMENT_PROOF_SIGNED_URL_TTL
                )
                result[path] = res.get("signedURL") or res.get("signedUrl")
            except Exception:  # Storage opsional saat bucket belum dibuat
                logger.warning("Gagal membuat signed URL bukti pembayaran", exc_info=True)
                result[path] = None
        return result

    def upload(self, storage_path: str, file_bytes: bytes, content_type: str) -> None:
        self._bucket.upload(
            path=storage_path,
            file=file_bytes,
            file_options={"content-type": content_type, "upsert": "false"},
        )

    def remove(self, storage_path: str) -> None:
        """Hapus berkas yatim; kegagalan hanya dicatat (best effort)."""
        try:
            self._bucket.remove([storage_path])
        except Exception:  # noqa: BLE001 - pembersihan terbaik-usaha
            logger.warning("Bukti yatim tidak dapat dihapus: %s", storage_path)
