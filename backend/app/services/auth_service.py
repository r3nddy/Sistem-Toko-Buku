"""Autentikasi: login, registrasi, dan pembacaan profil.

Router tidak lagi memegang query PostgREST maupun percabangan Supabase Auth.
Service ini memakai dua klien dengan hak akses berbeda, sesuai aturan di
`app.core.supabase`:

- `supabase_anon` untuk `sign_in_with_password` / `sign_up` — Auth berjalan
  sebagai klien publik, bukan service role.
- `supabase_admin` untuk membaca `profiles`, karena kolom `role` harus tetap
  terbaca meski RLS membatasi baris.

Kedua klien dibaca **saat dipanggil** dari modul ini, bukan disalin di
`__init__`: pengujian mengganti `app.services.auth_service.supabase_admin`,
sementara singleton service sudah terbentuk lebih dulu.
"""

from __future__ import annotations

from typing import Any

from app.core.security import UserPayload
from app.core.service_error import ServiceError
from app.core.supabase import supabase_admin, supabase_anon
from app.schemas.auth import (
    LoginRequest,
    RegisterRequest,
    TokenResponse,
    UserProfileResponse,
)


class AuthError(ServiceError):
    """Kegagalan autentikasi dengan status HTTP siap pakai."""


class AuthService:
    """Alur akun pengguna; satu class, tiga operasi."""

    def __init__(self, *, admin: Any | None = None, anon: Any | None = None) -> None:
        self._admin_override = admin
        self._anon_override = anon

    @property
    def _admin(self) -> Any:
        return self._admin_override or supabase_admin

    @property
    def _anon(self) -> Any:
        return self._anon_override or supabase_anon

    def _profile_row(self, user_id: str) -> dict[str, Any]:
        res = self._admin.table("profiles").select("*").eq("id", user_id).single().execute()
        return res.data or {}

    def login(self, payload: LoginRequest) -> TokenResponse:
        """Tukar email+password menjadi token; kredensial salah = 400."""
        try:
            res = self._anon.auth.sign_in_with_password({
                "email": payload.email,
                "password": payload.password,
            })
            if not res.session:
                raise AuthError(400, "Email atau kata sandi tidak cocok.")

            user_id = res.user.id
            profile_data = self._profile_row(user_id)
            return TokenResponse(
                access_token=res.session.access_token,
                token_type="bearer",
                user=UserProfileResponse(
                    id=user_id,
                    email=res.user.email or "",
                    full_name=profile_data.get(
                        "full_name", res.user.user_metadata.get("full_name", "Pengguna")
                    ),
                    role=profile_data.get("role", "user"),
                    avatar_url=profile_data.get("avatar_url"),
                    created_at=res.user.created_at,
                ),
            )
        except AuthError:
            raise
        except Exception as exc:
            raise AuthError(400, f"Gagal melakukan login: {exc!s}") from exc

    def register(self, payload: RegisterRequest) -> UserProfileResponse:
        """Daftar akun baru; role tidak pernah datang dari klien."""
        try:
            res = self._anon.auth.sign_up({
                "email": payload.email,
                "password": payload.password,
                "options": {
                    # Tidak ada `role` di sini: registrasi publik selalu berrole
                    # `user` (default kolom `profiles.role` lewat trigger).
                    "data": {"full_name": payload.full_name, "phone": payload.phone},
                },
            })
            if not res.user:
                raise AuthError(400, "Pendaftaran akun gagal diproses.")

            return UserProfileResponse(
                id=res.user.id,
                email=res.user.email or payload.email,
                full_name=payload.full_name,
                role="user",
                avatar_url=None,
                created_at=res.user.created_at,
            )
        except AuthError:
            raise
        except Exception as exc:
            raise AuthError(400, f"Gagal registrasi: {exc!s}") from exc

    def get_profile(self, user: UserPayload) -> UserProfileResponse:
        """Profil pemilik token; `id`/`email` dari klaim, sisanya dari tabel."""
        data = self._profile_row(user.id)
        return UserProfileResponse(
            id=user.id,
            email=user.email or "",
            full_name=data.get("full_name", user.user_metadata.get("full_name", "Pengguna")),
            role=data.get("role", user.role),
            avatar_url=data.get("avatar_url"),
            created_at=data.get("created_at", ""),
        )


auth_service = AuthService()
