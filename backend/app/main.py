"""Titik masuk aplikasi FastAPI.

Merangkai seluruh router `/api/v1`, mengatur CORS dari konfigurasi, dan
menyediakan endpoint kesehatan. Jalankan lewat `uvicorn app.main:app`.
"""

import contextlib
import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1 import (
    admin_rewards,
    ai,
    auth,
    book_advisor,
    books,
    cart,
    categories,
    community,
    dashboard,
    inventory,
    marketplaces,
    orders,
    payments,
    promos,
    reviews,
    rewards,
    uploads,
)
from app.core.config import settings
from app.services.advisor.gemini import close_gemini_client
from app.services.kesalahan_katalog import KesalahanKatalog


@contextlib.asynccontextmanager
async def lifespan(_app: FastAPI):
    """Tutup klien HTTP bersama saat aplikasi berhenti, di event loop yang sama.

    `atexit` tidak dipakai: saat proses berhenti loop-nya sudah tertutup,
    sehingga `aclose()` gagal dan koneksi menggantung.
    """
    yield
    await close_gemini_client()


app = FastAPI(
    title=settings.PROJECT_NAME,
    openapi_url=f"{settings.API_V1_PREFIX}/openapi.json",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)


@app.exception_handler(KesalahanKatalog)
async def tangani_kesalahan_katalog(request: Request, exc: KesalahanKatalog) -> JSONResponse:
    """Pertahankan format detail API dan catat kegagalan operasi katalog."""
    if exc.__cause__ is not None:
        logging.getLogger(__name__).warning("Operasi katalog gagal: %s %s (%s)", request.method,
                                            request.url.path, type(exc.__cause__).__name__)
    return JSONResponse(status_code=exc.status_code, content={"detail": str(exc)})


# Hanya untuk development: dev server Next bisa dibuka lewat IP LAN mesin ini.
# Daftar eksplisit `FRONTEND_ORIGINS` tetap berlaku di semua environment.
_DEV_LAN_ORIGIN_REGEX = (
    r"^http://(?:localhost|\[::1\]|127\.0\.0\.1|10(?:\.\d{1,3}){3}|172\.(?:1[6-9]|2\d|3[01])(?:\.\d{1,3}){2}"
    r"|192\.168(?:\.\d{1,3}){2}):3000$"
)

# `CORSMiddleware` menerima satu regex saja; gabungkan pola dev LAN (bila
# aktif) dengan origin Vercel dari konfigurasi. Tanpa keduanya, `None`.
_origin_regexes = [
    pattern
    for pattern in (
        _DEV_LAN_ORIGIN_REGEX if settings.dev_lan_origins_trusted else None,
        settings.vercel_origins_regex,
    )
    if pattern
]
_ORIGIN_REGEX = "|".join(f"(?:{pattern})" for pattern in _origin_regexes) or None

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_origin_regex=_ORIGIN_REGEX,
    # Autentikasi memakai header Bearer, bukan cookie; `allow_credentials`
    # dibiarkan aktif tanpa wildcard origin agar tetap sah bila kelak ada cookie.
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"],
    allow_headers=["Authorization", "Content-Type", "Accept"],
)

app.include_router(auth.router, prefix=settings.API_V1_PREFIX)
app.include_router(books.router, prefix=settings.API_V1_PREFIX)
app.include_router(marketplaces.router, prefix=settings.API_V1_PREFIX)
app.include_router(categories.router, prefix=settings.API_V1_PREFIX)
app.include_router(orders.router, prefix=settings.API_V1_PREFIX)
app.include_router(orders.shipping_router, prefix=settings.API_V1_PREFIX)
app.include_router(cart.router, prefix=settings.API_V1_PREFIX)
app.include_router(inventory.router, prefix=settings.API_V1_PREFIX)
app.include_router(dashboard.router, prefix=settings.API_V1_PREFIX)
app.include_router(promos.router, prefix=settings.API_V1_PREFIX)
app.include_router(uploads.router, prefix=settings.API_V1_PREFIX)
app.include_router(book_advisor.router, prefix=settings.API_V1_PREFIX)
app.include_router(community.router, prefix=settings.API_V1_PREFIX)
app.include_router(reviews.router, prefix=settings.API_V1_PREFIX)
app.include_router(rewards.router, prefix=settings.API_V1_PREFIX)
app.include_router(ai.router, prefix=settings.API_V1_PREFIX)
app.include_router(admin_rewards.router, prefix=settings.API_V1_PREFIX)
app.include_router(payments.router, prefix=settings.API_V1_PREFIX)
app.include_router(payments.admin_router, prefix=settings.API_V1_PREFIX)

# Klien Gemini dibuat malas pada pemanggilan pertama dan ditutup lewat
# lifespan di atas; tanpa API key tidak ada koneksi yang dibuka.

# Alias /me untuk kompatibilitas sinkronisasi klien frontend
app.add_api_route(
    f"{settings.API_V1_PREFIX}/me",
    auth.get_my_profile,
    methods=["GET"],
    tags=["Autentikasi"],
)


@app.get("/health", tags=["Kesehatan"])
async def health_check():
    """Laporan kesiapan sederhana; dipakai pemeriksaan uptime."""
    return {
        "status": "online",
        "pesan": "Backend Toko Buku Gramedia API siap digunakan.",
        "environment": settings.ENVIRONMENT,
    }
