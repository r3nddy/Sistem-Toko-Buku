"""Login, registrasi, dan profil pengguna.

Router ini hanya menerjemahkan HTTP ↔ `AuthService`. Seluruh aturan akun
(klien anon untuk Auth, klien admin untuk membaca `profiles`, dan pesan error)
ada di `app/services/auth_service.py`.

Login/registrasi **tidak** memakai `require_admin`/`require_user` dependency:
keduanya endpoint publik. Nomor telepon dari registrasi ikut dikirim sebagai
metadata akun tetapi tidak disimpan di `profiles` (kolomnya tidak ada di skema
live).
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from app.core.security import UserPayload, get_current_user
from app.core.service_error import ServiceError
from app.core.supabase import supabase_admin, supabase_anon
from app.schemas.auth import (
    LoginRequest,
    RegisterRequest,
    TokenResponse,
    UserProfileResponse,
)
from app.schemas.common import ApiResponse
from app.services.auth_service import AuthService

router = APIRouter(prefix="/auth", tags=["Autentikasi"])


def get_auth_service() -> AuthService:
    """Service per permintaan dengan klien dari modul ini (mudah diganti tes)."""
    return AuthService(admin=supabase_admin, anon=supabase_anon)


AuthSvc = Annotated[AuthService, Depends(get_auth_service)]


def _http(exc: ServiceError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.detail)


@router.post("/login", response_model=ApiResponse[TokenResponse])
async def login(payload: LoginRequest, service: AuthSvc):
    try:
        token = service.login(payload)
    except ServiceError as exc:
        raise _http(exc) from None
    return ApiResponse(sukses=True, pesan="Login berhasil", data=token)


@router.post("/register", response_model=ApiResponse[UserProfileResponse])
async def register(payload: RegisterRequest, service: AuthSvc):
    try:
        profile = service.register(payload)
    except ServiceError as exc:
        raise _http(exc) from None
    return ApiResponse(sukses=True, pesan="Registrasi akun berhasil.", data=profile)


@router.get("/me", response_model=ApiResponse[UserProfileResponse])
async def get_my_profile(
    current_user: Annotated[UserPayload, Depends(get_current_user)],
    service: AuthSvc,
):
    return ApiResponse(
        sukses=True,
        pesan="Data profil berhasil dimuat.",
        data=service.get_profile(current_user),
    )
