# 03 · Akun dan hak akses

**Login membuktikan identitas. Izin menentukan tindakan berikutnya.**

1. `POST /api/v1/auth/login`: [router](../../app/api/v1/auth.py) menerima `LoginRequest` dan meneruskannya ke [AuthService.login](../../app/services/auth_service.py).
2. Klien anonim menjalankan `sign_in_with_password`. Tanpa session, `AuthError(400, ...)` diterjemahkan ke HTTP oleh router.
3. Jika berhasil, `_profile_row` membaca `profiles` dengan klien admin. Hak klien internal ini **tidak** menjadikan pemanggil admin. Respons berisi token Bearer dan profil. Registrasi publik tidak membiarkan klien memilih role.
4. Pada request berikutnya, [dependency keamanan](../../app/core/security.py) memeriksa akses. Bandingkan `require_user` pada keranjang dengan `require_admin` pada dashboard. `GET /api/v1/me` adalah alias handler profil, bukan login kedua.

**Bukti:** [auth](../../tests/test_auth.py), [keamanan](../../tests/test_security.py). Saat presentasi, tunjukkan struktur respons, bukan nilai token asli.

**Ringkasan lisan:** “Login menukar kredensial dengan identitas. Setiap route tetap menentukan izin yang dibutuhkan.”

**Uji:** apakah token pengguna biasa cukup untuk membuka dashboard admin? Tidak; pemeriksaan peran tetap berlaku.

[Kembali ke panduan](README.md)

## Referensi endpoint

| Method dan path | Handler |
|---|---|
| `POST /api/v1/auth/login` | [`login`](../../app/api/v1/auth.py) |
| `POST /api/v1/auth/register` | [`register`](../../app/api/v1/auth.py) |
| `GET /api/v1/auth/me` | [`get_my_profile`](../../app/api/v1/auth.py) |
| `GET /api/v1/me` | [`get_my_profile`](../../app/api/v1/auth.py) |
