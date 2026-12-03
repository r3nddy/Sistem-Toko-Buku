# 08 · Peta kode dan pengujian

**Gunakan indeks ini saat menemui file baru, bukan sebagai urutan presentasi.** Mulai dari handler, ikuti fungsi yang benar-benar dipanggil, lalu buka test dengan nama fitur yang sama.

`api` menangani HTTP; `services` memuat keputusan dan akses data; `core` memuat konfigurasi serta keamanan. `schemas` menentukan bentuk data API, bukan tabel. `models` dan `db` dipakai pada jalur ORM. Migrasi, script pemeliharaan, dan test tidak berjalan pada setiap request. Daftar file bukan bukti bahwa semua modul aktif saat runtime.

**Latihan lokal:** dari `backend/` dengan environment test siap, jalankan `python -m pytest -q tests/test_health.py tests/test_kontrak_tabel.py`. Yang pertama menguji batas HTTP; yang kedua memeriksa service dengan repository pengganti. Untuk suite lengkap gunakan `python -m pytest -q`. Jangan menjalankan migrasi atau smoke test bucket untuk demo ini.

**Ringkasan lisan:** “Route memberi titik awal, pemanggilan fungsi menjelaskan pekerjaan, test menunjukkan perilaku yang diharapkan.” **Uji:** di mana membuktikan router benar-benar dipasang? Lihat registrasinya di [app/main.py](../../app/main.py).

[Mulai](README.md)

## `app`

- [__init__.py](../../app/__init__.py) — Aplikasi backend Sistem Toko Buku.


## `app/api`

- [__init__.py](../../app/api/__init__.py) — Lapisan HTTP API.
- [deps.py](../../app/api/deps.py) — Provider dependency dan penerjemah error domain untuk layer API.


## `app/api/v1`

- [__init__.py](../../app/api/v1/__init__.py) — Endpoint versi 1 (`/api/v1`).
- [admin_rewards.py](../../app/api/v1/admin_rewards.py) — Endpoint admin Book Rewards.
- [ai.py](../../app/api/v1/ai.py) — Endpoint AI Book Review berbayar (Book Rewards).
- [auth.py](../../app/api/v1/auth.py) — Login, registrasi, dan profil pengguna.
- [book_advisor.py](../../app/api/v1/book_advisor.py) — Endpoint AI Book Advisor.
- [books.py](../../app/api/v1/books.py) — Endpoint katalog buku.
- [cart.py](../../app/api/v1/cart.py) — Keranjang pelanggan. Semua endpoint memerlukan role `user`.
- [categories.py](../../app/api/v1/categories.py) — Kategori produk. Baca bersifat publik, tulis khusus admin.
- [community.py](../../app/api/v1/community.py) — Endpoint Book Community (grup diskusi + chat).
- [dashboard.py](../../app/api/v1/dashboard.py) — KPI, grafik, dan laporan untuk dashboard admin. Khusus admin.
- [inventory.py](../../app/api/v1/inventory.py) — Inventori dan penyesuaian stok. Seluruh endpoint khusus admin.
- [marketplaces.py](../../app/api/v1/marketplaces.py) — Perbandingan harga buku lintas marketplace, dan pengelolaan sumbernya.
- [orders.py](../../app/api/v1/orders.py) — Pesanan dan layanan pengiriman.
- [payments.py](../../app/api/v1/payments.py) — Pembayaran manual: instruksi, bukti transfer, dan verifikasi admin.
- [promos.py](../../app/api/v1/promos.py) — Voucher dan diskon. Seluruh endpoint khusus admin.
- [reviews.py](../../app/api/v1/reviews.py) — Endpoint ulasan buku.
- [rewards.py](../../app/api/v1/rewards.py) — Endpoint Book Rewards untuk pelanggan.
- [uploads.py](../../app/api/v1/uploads.py) — Unggah berkas ke Supabase Storage. Khusus admin.


## `app/core`

- [__init__.py](../../app/core/__init__.py) — Konfigurasi, keamanan, dan utilitas bersama.
- [clock.py](../../app/core/clock.py) — Sumber tunggal "hari ini" untuk laporan dan status yang bergantung tanggal.
- [config.py](../../app/core/config.py) — Konfigurasi aplikasi dari variabel lingkungan atau berkas `.env`.
- [cooldown.py](../../app/core/cooldown.py) — Pembatas laju untuk permintaan yang memicu kerja mahal (scrape paksa).
- [errors.py](../../app/core/errors.py) — Exception yang wajar dipetakan menjadi 4xx oleh layer API.
- [security.py](../../app/core/security.py) — Otentikasi dan otorisasi berbasis token Supabase.
- [service_error.py](../../app/core/service_error.py) — Kesalahan domain yang dipetakan ke status HTTP.
- [shipping.py](../../app/core/shipping.py) — Tarif ongkir sisi server.
- [supabase.py](../../app/core/supabase.py) — Klien Supabase untuk PostgREST, Storage, dan Auth.
- [uploads.py](../../app/core/uploads.py) — Validasi berkas gambar untuk unggahan.


## `app/db`

- [__init__.py](../../app/db/__init__.py) — Lapisan database SQLAlchemy.
- [base.py](../../app/db/base.py) — Base class deklaratif SQLAlchemy.
- [session.py](../../app/db/session.py) — Engine dan sesi database SQLAlchemy.


## `app`

- [main.py](../../app/main.py) — Titik masuk aplikasi FastAPI.


## `app/models`

- [__init__.py](../../app/models/__init__.py) — Model SQLAlchemy.
- [book.py](../../app/models/book.py) — `Book`
- [community.py](../../app/models/community.py) — Model tabel Book Community: grup, keanggotaan, dan pesan.
- [marketplace.py](../../app/models/marketplace.py) — Model tabel perbandingan harga marketplace.
- [profile.py](../../app/models/profile.py) — `Profile`
- [promo.py](../../app/models/promo.py) — `Promo`
- [review.py](../../app/models/review.py) — Model ulasan buku.
- [rewards.py](../../app/models/rewards.py) — Model ledger poin, aktivitas reward, dan aturan reward.


## `app/schemas`

- [__init__.py](../../app/schemas/__init__.py) — Validasi dan bentuk data request/response (Pydantic).
- [advisor_preferences.py](../../app/schemas/advisor_preferences.py) — Skema request/response `PATCH /book-advisor/preferences`.
- [ai_review.py](../../app/schemas/ai_review.py) — `SpoilerLevel`, `AIReviewRequest`, `AIReviewResponse`
- [auth.py](../../app/schemas/auth.py) — `LoginRequest`, `RegisterRequest`, `UserProfileResponse`
- [book.py](../../app/schemas/book.py) — `normalize_isbn`, `BookCreate`, `BookUpdate`
- [book_advisor.py](../../app/schemas/book_advisor.py) — Skema AI Book Advisor: preferensi pembaca, kandidat, dan kontrak API.
- [cart.py](../../app/schemas/cart.py) — `CartItemAdd`, `CartItemUpdate`, `CartMergeItem`
- [category.py](../../app/schemas/category.py) — `CategoryBase`, `CategoryCreate`, `CategoryUpdate`
- [common.py](../../app/schemas/common.py) — `ApiResponse`, `PaginationMeta`, `PaginatedResponse`
- [community.py](../../app/schemas/community.py) — Skema Book Community: grup, keanggotaan, dan pesan.
- [dashboard.py](../../app/schemas/dashboard.py) — `DashboardKpi`, `SalesTimeseriesItem`, `CategorySalesSummary`
- [inventory.py](../../app/schemas/inventory.py) — `StockAdjustmentRequest`, `StockMovementResponse`, `LowStockBookResponse`
- [marketplace.py](../../app/schemas/marketplace.py) — Skema perbandingan harga lintas marketplace.
- [order.py](../../app/schemas/order.py) — `OrderCustomer`, `OrderAddress`, `OrderItemBase`
- [payment.py](../../app/schemas/payment.py) — Skema pembayaran manual dan bukti pembayaran.
- [price_validation.py](../../app/schemas/price_validation.py) — Skema data untuk sistem validasi harga (AI Price Validation).
- [promo.py](../../app/schemas/promo.py) — `PromoBase`, `PromoCreate`, `PromoUpdate`
- [review.py](../../app/schemas/review.py) — Kontrak API ulasan buku.
- [rewards.py](../../app/schemas/rewards.py) — Kontrak API Book Rewards.


## `app/services`

- [__init__.py](../../app/services/__init__.py) — Business logic dan aturan bisnis.


## `app/services/advisor`

- [__init__.py](../../app/services/advisor/__init__.py) — Penasihat Buku bertenaga AI — sebagai paket, bukan satu modul besar.
- [catalog.py](../../app/services/advisor/catalog.py) — Pembacaan kandidat dari katalog aktual (`books` + `categories`).
- [chat_flow.py](../../app/services/advisor/chat_flow.py) — Alur berbayar satu pesan AI Book Advisor: biaya → potong → jawab → refund.
- [gemini.py](../../app/services/advisor/gemini.py) — Klien Google AI Studio (Gemini API) dan prompt AI Book Advisor.
- [preferences.py](../../app/services/advisor/preferences.py) — Penggabungan preferensi kumulatif dan penentuan kesiapan rekomendasi.
- [ranking.py](../../app/services/advisor/ranking.py) — Ranking kandidat buku — murni, tanpa I/O.
- [service.py](../../app/services/advisor/service.py) — Orkestrasi satu giliran percakapan AI Book Advisor.
- [session.py](../../app/services/advisor/session.py) — Penyimpanan state sesi Book Advisor.
- [validation.py](../../app/services/advisor/validation.py) — Validasi keluaran model — batas antara "kata model" dan "data backend".


## `app/services`

- [ai_review_service.py](../../app/services/ai_review_service.py) — Ulasan buku bertenaga AI dengan kontrol tingkat spoiler.
- [auth_service.py](../../app/services/auth_service.py) — Autentikasi: login, registrasi, dan pembacaan profil.
- [base.py](../../app/services/base.py) — Kontrak dasar service — rumah bagi *abstraction* dan *inheritance*.
- [book_service.py](../../app/services/book_service.py) — Repository katalog buku: dua jalur baca, masing-masing menyembunyikan detailnya.
- [cart_service.py](../../app/services/cart_service.py) — Keranjang belanja pelanggan (`carts`/`cart_items`).
- [category_service.py](../../app/services/category_service.py) — Kategori produk (`categories`).


## `app/services/community`

- [__init__.py](../../app/services/community/__init__.py) — Book Community sebagai paket, bukan router raksasa.
- [errors.py](../../app/services/community/errors.py) — Kesalahan domain Book Community.
- [group_service.py](../../app/services/community/group_service.py) — Service grup: daftar, detail, buat, ubah, hapus, gabung, keluar.
- [member_service.py](../../app/services/community/member_service.py) — Service keanggotaan: daftar, cari pengguna, tambah, keluarkan, ubah role,
- [message_service.py](../../app/services/community/message_service.py) — Service pesan: halaman riwayat (keyset), kirim idempoten, hapus (soft).
- [permissions.py](../../app/services/community/permissions.py) — Matriks izin Book Community — murni, tanpa I/O.
- [rate_limit.py](../../app/services/community/rate_limit.py) — Pembatas laju pengiriman pesan — in-memory, per proses.
- [repository.py](../../app/services/community/repository.py) — Repository ORM untuk Book Community.


## `app/services`

- [dashboard_service.py](../../app/services/dashboard_service.py) — Agregasi data dashboard dan laporan admin.
- [inventory_service.py](../../app/services/inventory_service.py) — Inventori dan pergerakan stok.
- [kesalahan_katalog.py](../../app/services/kesalahan_katalog.py) — Kesalahan operasi kategori dan promo, tanpa dependensi FastAPI.
- [kontrak_tabel.py](../../app/services/kontrak_tabel.py) — Kontrak operasi tabel yang dipakai router kategori dan promo.


## `app/services/marketplace`

- [__init__.py](../../app/services/marketplace/__init__.py) — Perbandingan harga lintas marketplace: adapter, registry, dan orkestrasinya.


## `app/services/marketplace/adapters`

- [__init__.py](../../app/services/marketplace/adapters/__init__.py) — Adapter marketplace — satu berkas, satu class per marketplace.
- [catalog.py](../../app/services/marketplace/adapters/catalog.py) — Satu adapter per marketplace; yang berbeda cukup dua hal.
- [demo.py](../../app/services/marketplace/adapters/demo.py) — Adapter **contoh** untuk demo — tidak menghubungi jaringan sama sekali.


## `app/services/marketplace`

- [ai_price_validator.py](../../app/services/marketplace/ai_price_validator.py) — Layanan validasi harga berbasis AI (AI Price Validator).
- [base.py](../../app/services/marketplace/base.py) — Kontrak adapter marketplace: satu antarmuka untuk semua sumber harga.
- [decision_engine.py](../../app/services/marketplace/decision_engine.py) — Mesin keputusan akhir (Final Decision Engine) perbandingan harga.
- [deterministic_validator.py](../../app/services/marketplace/deterministic_validator.py) — Modul validasi deterministik dan analisis statistik harga buku.
- [filtering.py](../../app/services/marketplace/filtering.py) — Penyaringan dan pemilihan penawaran hasil pencarian marketplace.
- [registry.py](../../app/services/marketplace/registry.py) — Registry marketplace: satu tempat yang tahu adapter mana yang tersedia.
- [scraper_client.py](../../app/services/marketplace/scraper_client.py) — Klien scraper: harga dari service Playwright (`crawler-harga-buku`).
- [seeding.py](../../app/services/marketplace/seeding.py) — Sumber marketplace bawaan untuk sebuah buku.
- [service.py](../../app/services/marketplace/service.py) — Orkestrasi perbandingan harga lintas marketplace.


## `app/services`

- [marketplace_repository.py](../../app/services/marketplace_repository.py) — Repository ORM untuk sumber dan hasil harga marketplace.
- [order_rules.py](../../app/services/order_rules.py) — Aturan pesanan yang murni: harga, ongkir, dan transisi status.
- [order_service.py](../../app/services/order_service.py) — Pesanan: pembuatan, pembacaan, perubahan status, dan pemulihan stok.
- [order_stock.py](../../app/services/order_stock.py) — Perubahan stok buku: satu-satunya tempat `books.stock` diubah untuk pesanan.
- [order_views.py](../../app/services/order_views.py) — Bentuk respons pesanan: baris `orders` (JSONB) → dict kontrak API.
- [payment_service.py](../../app/services/payment_service.py) — Pembayaran manual: bukti transfer, verifikasi admin, dan jejak keputusan.
- [payment_storage.py](../../app/services/payment_storage.py) — Penyimpanan berkas bukti pembayaran (bucket privat Supabase Storage).
- [payment_views.py](../../app/services/payment_views.py) — Bentuk respons pembayaran: terjemahan status DB → kosakata API.
- [promo_service.py](../../app/services/promo_service.py) — Voucher dan diskon (`promos`).
- [repositori_tabel.py](../../app/services/repositori_tabel.py) — Kontrak penyimpanan baris untuk kategori dan promo.
- [review_errors.py](../../app/services/review_errors.py) — Kesalahan domain ulasan buku.
- [review_repository.py](../../app/services/review_repository.py) — Repository ORM ulasan buku.
- [review_service.py](../../app/services/review_service.py) — Service ulasan buku: tulis, edit, moderasi, dan daftar tayang.


## `app/services/rewards`

- [__init__.py](../../app/services/rewards/__init__.py) — Paket Book Rewards.
- [access.py](../../app/services/rewards/access.py) — Perhitungan reward dan akses — fungsi murni tanpa I/O.
- [account.py](../../app/services/rewards/account.py) — Ringkasan poin, riwayat transaksi, dan saldo milik satu pengguna.
- [admin.py](../../app/services/rewards/admin.py) — Permukaan admin: aturan reward, penyesuaian manual, backfill, rekonsiliasi.
- [billing.py](../../app/services/rewards/billing.py) — Penagihan pesan AI Book Advisor: biaya, potong, refund, cek retry.
- [content.py](../../app/services/rewards/content.py) — Reward konten: ulasan buku, kontribusi komunitas, dan jawaban membantu.
- [core.py](../../app/services/rewards/core.py) — State bersama Book Rewards: klien ledger, repository, dan pembungkus RPC.
- [errors.py](../../app/services/rewards/errors.py) — Kontrak error Book Rewards.
- [generation.py](../../app/services/rewards/generation.py) — Siklus hidup generasi ulasan AI berbayar: tagih, simpan, refund, pulihkan.
- [purchase.py](../../app/services/rewards/purchase.py) — Reward pembelian: poin saat pesanan selesai, ditarik saat dibatalkan.
- [repository.py](../../app/services/rewards/repository.py) — Akses data untuk Book Rewards.
- [rule_catalog.py](../../app/services/rewards/rule_catalog.py) — Katalog aturan reward yang boleh diubah admin.
- [service.py](../../app/services/rewards/service.py) — `RewardsService` — facade tipis di atas modul reward per tanggung jawab.


## `app/services`

- [rewards_hooks.py](../../app/services/rewards_hooks.py) — Hook Book Rewards yang dipicu aksi domain lain (moderasi ulasan & komunitas).
- [upload_service.py](../../app/services/upload_service.py) — Penyimpanan gambar produk (bucket publik Supabase Storage).


## `.`

- [main.py](../../main.py) — Menjalankan server pengembangan dengan alamat dari `.env` (`HOST`/`PORT`).


## `migrations`

- [__init__.py](../../migrations/__init__.py) — Penanda paket kosong.
- [env.py](../../migrations/env.py) — `run_migrations_offline`, `do_run_migrations`, `run_async_migrations`


## `migrations/versions`

- [20260928_01_create_profiles.py](../../migrations/versions/20260928_01_create_profiles.py) — Create profiles linked to Supabase Auth users.
- [20260928_02_create_books.py](../../migrations/versions/20260928_02_create_books.py) — Create books catalog table.
- [20260928_03_create_promos.py](../../migrations/versions/20260928_03_create_promos.py) — Create the promos table.
- [20261011_04_rbac_rls.py](../../migrations/versions/20261011_04_rbac_rls.py) — RBAC/RLS: tutup celah tulis browser, tambah policy admin, perbaiki trigger profil.
- [20261011_05_create_is_admin_function.py](../../migrations/versions/20261011_05_create_is_admin_function.py) — Buat `public.is_admin()` di jalur alembic.
- [20261011_06_add_profile_identifier_columns.py](../../migrations/versions/20261011_06_add_profile_identifier_columns.py) — Tambah kolom identifier profil: username, full_name, avatar_url.
- [20261015_07_create_marketplace_tables.py](../../migrations/versions/20261015_07_create_marketplace_tables.py) — Tambah tabel perbandingan harga marketplace.
- [20261015_08_marketplace_demo_slugs.py](../../migrations/versions/20261015_08_marketplace_demo_slugs.py) — Longgarkan CHECK constraint marketplace untuk adapter contoh dan `source='mock'`.
- [20261018_09_replace_bukalapak_with_bookstores.py](../../migrations/versions/20261018_09_replace_bukalapak_with_bookstores.py) — Ganti slug Bukalapak dengan Gramedia dan Periplus.
- [20261019_10_create_community_tables.py](../../migrations/versions/20261019_10_create_community_tables.py) — Tabel Book Community: grup diskusi, keanggotaan, dan pesan.
- [20261019_11_create_book_rewards.py](../../migrations/versions/20261019_11_create_book_rewards.py) — Book Rewards: ulasan, moderasi komunitas, ledger poin, rules, dan generasi AI.
- [20261020_12_advisor_message_cost.py](../../migrations/versions/20261020_12_advisor_message_cost.py) — Biaya poin pesan AI Book Advisor.
- [20261024_13_create_payment_verification.py](../../migrations/versions/20261024_13_create_payment_verification.py) — Verifikasi pembayaran manual: bukti transfer dan jejak keputusan admin.
- [__init__.py](../../migrations/versions/__init__.py) — Penanda paket kosong.


## `scripts`

- [smoke_payment_bucket.py](../../scripts/smoke_payment_bucket.py) — Uji bucket `payment-proofs`: privat, bisa unggah/baca via signed URL, lalu bersihkan.


## `tests`

- [__init__.py](../../tests/__init__.py) — Penanda paket kosong.
- [conftest.py](../../tests/conftest.py) — `client`
- [test_advisor_billing.py](../../tests/test_advisor_billing.py) — Pengujian tagihan poin AI Book Advisor — tanpa database, tanpa Gemini.
- [test_api.py](../../tests/test_api.py) — `test_health_check`, `test_public_categories_list`, `test_protected_create_category_without_auth`
- [test_auth.py](../../tests/test_auth.py) — `make_token`, `auth_setup`, `test_require_admin_allows_admin`
- [test_book_advisor.py](../../tests/test_book_advisor.py) — Pengujian AI Book Advisor — tanpa database dan tanpa panggilan ke Gemini.
- [test_books.py](../../tests/test_books.py) — `EmptyResult`, `EmptyBookSession`, `clear_overrides`
- [test_cart.py](../../tests/test_cart.py) — Regresi untuk keranjang server (poin 8: AUD-13 + AUD-17).
- [test_category_response.py](../../tests/test_category_response.py) — Kontrak respons kategori terhadap skema Supabase yang diverge.
- [test_community.py](../../tests/test_community.py) — Pengujian Book Community — tanpa database, tanpa jaringan.
- [test_community_moderation.py](../../tests/test_community_moderation.py) — Pengujian moderasi kontribusi & tanda "membantu" (Book Community).
- [test_cors.py](../../tests/test_cors.py) — Kebijakan CORS: origin dev eksplisit + IP LAN (hanya saat development).
- [test_dashboard.py](../../tests/test_dashboard.py) — Regresi untuk laporan bulanan dashboard (agregasi nyata, bukan data contoh).
- [test_health.py](../../tests/test_health.py) — `test_health`
- [test_kontrak_tabel.py](../../tests/test_kontrak_tabel.py) — Verifikasi kontrak nominal service yang disuntikkan ke router.
- [test_marketplaces.py](../../tests/test_marketplaces.py) — Pengujian perbandingan harga marketplace — tanpa database, tanpa jaringan.
- [test_oop_contracts.py](../../tests/test_oop_contracts.py) — Tes yang membuktikan tiap konstruksi OOP **berperilaku**, bukan sekadar ada.
- [test_order_rules.py](../../tests/test_order_rules.py) — Aturan pesanan murni: harga, ongkir, dan transisi status.
- [test_orders.py](../../tests/test_orders.py) — Audit regressions for the checkout -> order flow against the live Supabase schema.
- [test_payments.py](../../tests/test_payments.py) — Verifikasi pembayaran manual: kepemilikan, status, unggah bukti, approve/reject.
- [test_price_validation.py](../../tests/test_price_validation.py) — Pengujian komprehensif sistem AI Price Validation (Hybrid: deterministik + statistik + AI).
- [test_promos.py](../../tests/test_promos.py) — Unit tests for the promo CRUD added with the `promos` table.
- [test_reviews.py](../../tests/test_reviews.py) — Pengujian ulasan buku — tanpa database, tanpa jaringan.
- [test_rewards.py](../../tests/test_rewards.py) — Pengujian Book Rewards — tanpa database, tanpa jaringan.
- [test_security.py](../../tests/test_security.py) — `jwt_secret`, `make_token`, `mock_role`
- [test_service_injection.py](../../tests/test_service_injection.py) — Kontrak injeksi klien: service menerima klien lewat konstruktor.
- [test_solid_contracts.py](../../tests/test_solid_contracts.py) — Kontrak OOP untuk hasil refactor: substitusi, injeksi, dan pemisahan layer.

