# Dokumentasi Backend FastAPI: OOP & Prinsip SOLID

**Daftar isi** · [1. Ringkasan](#s1) · [2. Arsitektur](#s2) · [3. Endpoint](#s3) · [4. OOP](#s4) · [5. SOLID](#s5) · [6. Dependency injection](#s6) · [7. Model & schema](#s7) · [8. Exception](#s8) · [9. Koleksi & generik](#s9) · [10. Diagram class](#s10) · [11. Pengujian](#s11) · [12. Evaluasi](#s12)

<a id="s1"></a>
## 1. Ringkasan Proyek

Backend Readr melayani katalog dan transaksi toko buku, dari pencarian buku dan perbandingan harga sampai keranjang, pesanan, serta verifikasi pembayaran. Aplikasi yang sama menyediakan komunitas, ulasan, rewards, dan penasihat buku; daftar router yang benar-benar dirangkai ada di `backend/app/main.py:97–125` (`app.include_router`, `app.add_api_route`). Cakupan dokumen adalah aplikasi `backend/app/main.py:49` (`app`), bukan API internal proses crawler.

| Komponen | Pilihan dan sumber |
|---|---|
| Runtime dan HTTP | Python ≥3.12, FastAPI ≥0.141.1, Uvicorn ≥0.54.0, HTTPX ≥0.28.1 (`backend/pyproject.toml:6–20`, batas bawah, bukan versi runtime terukur). |
| Validasi dan konfigurasi | Pydantic v2 dan pydantic-settings; `backend/app/core/config.py:17–24`, `Settings.model_config`; schema katalog di `backend/app/schemas/book.py` (`BookCreate`, `BookRead`). |
| Persistence | PostgreSQL di Supabase; SQLAlchemy asyncio ≥2.1.1, asyncpg, Alembic dan klien Supabase. Contoh dua cara membaca tabel yang sama: `backend/app/services/book_service.py`, `OrmBookRepository` dan `RestBookRepository`. |
| Pengembangan | `uv` dengan `backend/uv.lock`; pytest, pytest-asyncio dan Ruff di `backend/pyproject.toml:26–38`. |

**Menjalankan lokal (PowerShell, dari root repo).** Instal Python ≥3.12 dan `uv`, lalu:

```powershell
cd backend
uv sync
Copy-Item .env.example .env   # instalasi baru; jangan timpa konfigurasi yang ada
```

Isi `.env` dengan koneksi PostgreSQL (`DATABASE_URL`) serta konfigurasi Supabase Auth, PostgREST, dan Storage milik environment pengembangan. Jangan gunakan placeholder atau kredensial produksi. Lihat `backend/.env.example` dan `backend/app/core/config.py:17` (`Settings`); `GEMINI_API_KEY` opsional untuk fallback berbasis aturan. Pada terminal di `backend/`:

```powershell
uv run main.py       # server; hentikan dengan Ctrl+C
uv run pytest -q    # suite backend
```

Entry point: `backend/main.py` (`run`); konfigurasi default `HOST`/`PORT` di `Settings`, baris 32–33. Periksa `http://localhost:8000/health` dan `/docs`. Health melaporkan status proses dan environment, **tidak** menguji koneksi database (`backend/app/main.py:129–136`, `health_check`).

<a id="s2"></a>
## 2. Struktur Folder & Arsitektur Berlapis

```text
backend/
├── main.py                    # run: runner Uvicorn lokal
├── pyproject.toml, uv.lock    # dependensi dan resolusi versi
├── .env.example               # template konfigurasi, bukan kredensial runtime
├── app/
│   ├── main.py                # app, lifespan, CORS, handler, pemasangan router
│   ├── api/deps.py            # provider service dan penerjemah error ke HTTP
│   ├── api/v1/                # router per fitur; inventaris fungsi pada bagian 3
│   ├── core/                  # config.py, security.py, supabase.py: setting, auth, klien
│   ├── db/                    # base.py dan session.py: fondasi ORM dan lifecycle sesi
│   ├── models/                # antara lain book.py, profile.py, rewards.py: mapping tabel
│   ├── schemas/               # book.py, order.py, payment.py, dll.: kontrak data API
│   └── services/              # use case dan repository, bukan dua folder layer terpisah
│       ├── book_service.py    # baca/tulis katalog dan repository buku
│       ├── kontrak_tabel.py   # kontrak akses data tabel
│       ├── repositori_tabel.py # implementasi akses tabel
│       ├── community/         # grup, anggota, pesan, izin dan repository
│       ├── rewards/           # aturan, akses, pembelian, billing dan repository
│       ├── advisor/           # percakapan, preferensi dan ranking buku
│       └── marketplace/       # adapter, registry dan validasi harga
├── migrations/versions/       # revisi skema Alembic
└── tests/                     # fixture bersama di conftest.py dan test per fitur/kontrak
```

**Contoh alur nyata: detail buku.** Panah menyatakan kebutuhan data/panggilan, bukan urutan eksekusi middleware. FastAPI menyelesaikan `Depends(get_db)` sebelum menjalankan handler. Pada detail buku, service mencoba REST bila ORM gagal **atau** mengembalikan `None`; 404 baru diberikan bila pembaca cadangan juga tidak menemukan buku (`backend/app/api/v1/books.py:62–103`, `_RestBooks`, `load_book_for_read`; `backend/app/services/book_service.py`, `BookReadService.get`).

```mermaid
flowchart LR
    C[Client] --> R[GET detail buku]
    R --> D[Depends get_db]
    D --> H[read_book]
    H --> S[load_book_for_read / BookReadService]
    S --> O[OrmBookRepository]
    S -->|cadangan| F[RestBookRepository]
    O -->|AsyncSession| DB[(PostgreSQL)]
    F -->|PostgREST| DB
```

| Layer | Folder/file dan simbol contoh | Tanggung jawab | Boleh bergantung pada (batas desain) |
|---|---|---|---|
| HTTP | `backend/app/api/v1/books.py:111`, `list_books` | Parameter query, response model, status | Schema, dependency dan service; **pengecualian aktual:** handler ini langsung memanggil repository serta memilih fallback. |
| Dependency | `backend/app/api/v1/books.py:106`, `get_book_writer` | Menyusun service dari sesi request | Provider sesi dan implementasi konkret. |
| Service | `backend/app/services/book_service.py`, `BookReadService.get` | Memilih jalur baca, membedakan tidak ditemukan dari kegagalan ORM | Reader/repository; detail dependensi konkret dibahas di bagian 5. |
| Repository | `backend/app/services/book_service.py:82–101`, `OrmBookRepository.get`, `get_model`, `list_page` | Query, paginasi, mapping hasil | Model ORM, sesi atau klien PostgREST; bukan router. |
| Model dan schema | `backend/app/models/book.py`, `Book`; `backend/app/schemas/book.py`, `BookRead` | Representasi penyimpanan vs kontrak HTTP | Tipe kolom SQLAlchemy vs tipe validasi Pydantic. |

<a id="s3"></a>
## 3. Daftar Endpoint

99 operasi aplikasi, termasuk alias `/api/v1/me`. Path memakai nilai bawaan `backend/app/core/config.py:27` (`API_V1_PREFIX`); mount dan alias ada di `backend/app/main.py:97–125`. Kolom request mencatat **body**, bukan path/query/header; `—` berarti tanpa body. Status adalah respons sukses utama; lihat §8 untuk kegagalan. Swagger UI `/docs`, ReDoc `/redoc` dan spesifikasi `/api/v1/openapi.json` dikonfigurasi di `backend/app/main.py:49–55` dan tidak dihitung sebagai operasi aplikasi. Endpoint crawler (`crawler-harga-buku/src/api.py`) berada di aplikasi terpisah.

| Method | Path | Router/File dan handler | Schema request | Schema response | Service / akses langsung | Status |
|---|---|---|---|---|---|---|
| `GET` | `/health` | `backend/app/main.py:117 health_check` | `—` | `dict (tanpa response_model)` | `—` | `200` |
| `GET` | `/api/v1/me` | `backend/app/main.py:108 add_api_route → auth.get_my_profile` | `—` | `ApiResponse[UserProfileResponse] (hasil handler; tanpa response_model)` | `tabel profiles (Supabase)` | `200` |
| `GET` | `/api/v1/admin/rewards/rules` | `backend/app/api/v1/admin_rewards.py:41 list_rules` | `—` | `ApiResponse[RewardRulesRead]` | `RewardsService` | `200` |
| `PATCH` | `/api/v1/admin/rewards/rules` | `backend/app/api/v1/admin_rewards.py:47 update_rules` | `RewardRulesUpdate` | `ApiResponse[RewardRulesRead]` | `RewardsService` | `200` |
| `POST` | `/api/v1/admin/rewards/adjustments` | `backend/app/api/v1/admin_rewards.py:58 adjust_points` | `AdminAdjustmentRequest` | `ApiResponse[dict]` | `RewardsService` | `200` |
| `POST` | `/api/v1/admin/rewards/backfill` | `backend/app/api/v1/admin_rewards.py:85 backfill` | `—` | `ApiResponse[BackfillReport]` | `RewardsService` | `200` |
| `GET` | `/api/v1/admin/rewards/reconcile` | `backend/app/api/v1/admin_rewards.py:92 reconcile` | `—` | `ApiResponse[ReconcileReport]` | `RewardsService` | `200` |
| `GET` | `/api/v1/admin/rewards/activities` | `backend/app/api/v1/admin_rewards.py:99 list_activities` | `—` | `ApiResponse[RewardActivityPage]` | `RewardsService` | `200` |
| `POST` | `/api/v1/admin/rewards/ai/recover` | `backend/app/api/v1/admin_rewards.py:117 recover_stale_ai` | `—` | `ApiResponse[dict]` | `RewardsService` | `200` |
| `POST` | `/api/v1/ai/books/{book_id}/review` | `backend/app/api/v1/ai.py:91 generate_review` | `AIReviewGenerateRequest` | `ApiResponse[AIReviewGenerationRead]` | `RewardsService` | `201` |
| `GET` | `/api/v1/ai/books/{book_id}/access` | `backend/app/api/v1/ai.py:120 review_access` | `—` | `ApiResponse[dict]` | `RewardsService` | `200` |
| `GET` | `/api/v1/ai/reviews/{generation_id}` | `backend/app/api/v1/ai.py:138 get_review` | `—` | `ApiResponse[AIReviewGenerationRead]` | `RewardsService` | `200` |
| `GET` | `/api/v1/ai/reviews` | `backend/app/api/v1/ai.py:152 list_reviews` | `—` | `ApiResponse[list[AIReviewSummary]]` | `RewardsService` | `200` |
| `POST` | `/api/v1/auth/login` | `backend/app/api/v1/auth.py:30 login` | `LoginRequest` | `ApiResponse[TokenResponse]` | `Supabase Auth + tabel profiles` | `200` |
| `POST` | `/api/v1/auth/register` | `backend/app/api/v1/auth.py:75 register` | `RegisterRequest` | `ApiResponse[UserProfileResponse]` | `Supabase Auth` | `200` |
| `GET` | `/api/v1/auth/me` | `backend/app/api/v1/auth.py:118 get_my_profile` | `—` | `ApiResponse[UserProfileResponse]` | `tabel profiles (Supabase)` | `200` |
| `GET` | `/api/v1/book-advisor/pricing` | `backend/app/api/v1/book_advisor.py:119 advisor_pricing` | `—` | `ApiResponse[dict]` | `RewardsService` | `200` |
| `POST` | `/api/v1/book-advisor/chat` | `backend/app/api/v1/book_advisor.py:137 chat` | `AdvisorChatRequest` | `ApiResponse[AdvisorChatResponse]` | `BookAdvisorService + RewardsService` | `200` |
| `GET` | `/api/v1/book-advisor/sessions/{session_id}/messages` | `backend/app/api/v1/book_advisor.py:228 get_session_messages` | `—` | `ApiResponse[AdvisorSessionRead]` | `BookAdvisorService` | `200` |
| `GET` | `/api/v1/book-advisor/preferences` | `backend/app/api/v1/book_advisor.py:244 get_preferences` | `—` | `ApiResponse[BookPreferences]` | `BookAdvisorService` | `200` |
| `PATCH` | `/api/v1/book-advisor/preferences` | `backend/app/api/v1/book_advisor.py:262 update_preferences` | `AdvisorPreferenceUpdate` | `ApiResponse[BookPreferences]` | `BookAdvisorService` | `200` |
| `POST` | `/api/v1/book-advisor/feedback` | `backend/app/api/v1/book_advisor.py:280 submit_feedback` | `AdvisorFeedbackRequest` | `ApiResponse[AdvisorFeedbackResponse]` | `BookAdvisorService` | `200` |
| `GET` | `/api/v1/books` | `backend/app/api/v1/books.py:106 list_books` | `—` | `BookPage` | `OrmBookRepository / _list_books_from_rest` | `200` |
| `GET` | `/api/v1/books/{book_id}` | `backend/app/api/v1/books.py:128 read_book` | `—` | `BookRead` | `load_book_for_read` | `200` |
| `POST` | `/api/v1/books` | `backend/app/api/v1/books.py:137 create_book` | `BookCreate` | `BookRead` | `BookWriteService` | `201` |
| `PUT` | `/api/v1/books/{book_id}` | `backend/app/api/v1/books.py:157 update_book` | `BookUpdate` | `BookRead` | `BookWriteService` | `200` |
| `PATCH` | `/api/v1/books/{book_id}` | `backend/app/api/v1/books.py:157 update_book` | `BookUpdate` | `BookRead` | `BookWriteService` | `200` |
| `DELETE` | `/api/v1/books/{book_id}` | `backend/app/api/v1/books.py:177 delete_book` | `—` | `tanpa body` | `BookWriteService` | `204` |
| `POST` | `/api/v1/books/{book_id}/ai-review` | `backend/app/api/v1/books.py:193 get_ai_book_review` | `AIReviewRequest` | `AIReviewResponse` | `RewardsService + generate_ai_book_review` | `200` |
| `GET` | `/api/v1/cart` | `backend/app/api/v1/cart.py:28 get_cart` | `—` | `ApiResponse[CartResponse]` | `CartService` | `200` |
| `POST` | `/api/v1/cart/items` | `backend/app/api/v1/cart.py:48 add_cart_item` | `CartItemAdd` | `ApiResponse[CartResponse]` | `CartService` | `201` |
| `PATCH` | `/api/v1/cart/items/{item_id}` | `backend/app/api/v1/cart.py:66 update_cart_item` | `CartItemUpdate` | `ApiResponse[CartResponse]` | `CartService` | `200` |
| `DELETE` | `/api/v1/cart/items/{item_id}` | `backend/app/api/v1/cart.py:87 remove_cart_item` | `—` | `ApiResponse[CartResponse]` | `CartService` | `200` |
| `DELETE` | `/api/v1/cart` | `backend/app/api/v1/cart.py:105 clear_cart` | `—` | `ApiResponse[CartResponse]` | `CartService` | `200` |
| `POST` | `/api/v1/cart/merge` | `backend/app/api/v1/cart.py:121 merge_cart` | `CartMergeInput` | `ApiResponse[CartResponse]` | `CartService` | `200` |
| `GET` | `/api/v1/categories` | `backend/app/api/v1/categories.py:17 list_categories` | `—` | `ApiResponse[list[CategoryResponse]]` | `CategoryService` | `200` |
| `GET` | `/api/v1/categories/{category_id}` | `backend/app/api/v1/categories.py:27 get_category` | `—` | `ApiResponse[CategoryResponse]` | `CategoryService` | `200` |
| `POST` | `/api/v1/categories` | `backend/app/api/v1/categories.py:42 create_category` | `CategoryCreate` | `ApiResponse[CategoryResponse]` | `CategoryService` | `201` |
| `PUT` | `/api/v1/categories/{category_id}` | `backend/app/api/v1/categories.py:62 update_category` | `CategoryUpdate` | `ApiResponse[CategoryResponse]` | `CategoryService` | `200` |
| `DELETE` | `/api/v1/categories/{category_id}` | `backend/app/api/v1/categories.py:90 delete_category` | `—` | `ApiResponse[dict]` | `CategoryService` | `200` |
| `GET` | `/api/v1/community/groups` | `backend/app/api/v1/community.py:173 list_groups` | `—` | `ApiResponse[GroupPage]` | `GroupService` | `200` |
| `GET` | `/api/v1/community/groups/{group_id}` | `backend/app/api/v1/community.py:198 get_group` | `—` | `ApiResponse[GroupDetail]` | `GroupService` | `200` |
| `POST` | `/api/v1/community/groups` | `backend/app/api/v1/community.py:214 create_group` | `GroupCreate` | `ApiResponse[GroupDetail]` | `GroupService` | `201` |
| `PATCH` | `/api/v1/community/groups/{group_id}` | `backend/app/api/v1/community.py:228 update_group` | `GroupUpdate` | `ApiResponse[GroupDetail]` | `GroupService` | `200` |
| `DELETE` | `/api/v1/community/groups/{group_id}` | `backend/app/api/v1/community.py:240 delete_group` | `—` | `tanpa body` | `GroupService` | `204` |
| `POST` | `/api/v1/community/groups/{group_id}/join` | `backend/app/api/v1/community.py:252 join_group` | `—` | `ApiResponse[GroupDetail]` | `GroupService` | `200` |
| `POST` | `/api/v1/community/groups/{group_id}/leave` | `backend/app/api/v1/community.py:264 leave_group` | `—` | `tanpa body` | `GroupService` | `204` |
| `GET` | `/api/v1/community/groups/{group_id}/members` | `backend/app/api/v1/community.py:283 list_members` | `—` | `ApiResponse[list[GroupMemberRead]]` | `MemberService` | `200` |
| `GET` | `/api/v1/community/groups/{group_id}/member-candidates` | `backend/app/api/v1/community.py:298 search_member_candidates` | `—` | `ApiResponse[list[UserSearchResult]]` | `MemberService` | `200` |
| `POST` | `/api/v1/community/groups/{group_id}/members` | `backend/app/api/v1/community.py:317 add_member` | `MemberAddRequest` | `ApiResponse[GroupMemberRead]` | `MemberService` | `201` |
| `PATCH` | `/api/v1/community/groups/{group_id}/members/{user_id}` | `backend/app/api/v1/community.py:335 update_member_role` | `MemberRoleUpdate` | `ApiResponse[GroupMemberRead]` | `MemberService` | `200` |
| `DELETE` | `/api/v1/community/groups/{group_id}/members/{user_id}` | `backend/app/api/v1/community.py:353 remove_member` | `—` | `tanpa body` | `MemberService` | `204` |
| `POST` | `/api/v1/community/groups/{group_id}/transfer-owner` | `backend/app/api/v1/community.py:370 transfer_owner` | `TransferOwnerRequest` | `ApiResponse[GroupDetail]` | `MemberService` | `200` |
| `GET` | `/api/v1/community/groups/{group_id}/messages` | `backend/app/api/v1/community.py:390 list_messages` | `—` | `ApiResponse[MessagePage]` | `MessageService` | `200` |
| `POST` | `/api/v1/community/groups/{group_id}/messages` | `backend/app/api/v1/community.py:410 send_message` | `MessageCreate` | `ApiResponse[MessageRead]` | `MessageService` | `201 / 200` |
| `DELETE` | `/api/v1/community/groups/{group_id}/messages/{message_id}` | `backend/app/api/v1/community.py:431 delete_message` | `—` | `tanpa body` | `MessageService` | `204` |
| `POST` | `/api/v1/community/groups/{group_id}/messages/{message_id}/moderate` | `backend/app/api/v1/community.py:448 moderate_message` | `MessageModeration` | `ApiResponse[MessageRead]` | `MessageService` | `200` |
| `POST` | `/api/v1/community/groups/{group_id}/messages/{message_id}/helpful` | `backend/app/api/v1/community.py:470 mark_helpful` | `—` | `ApiResponse[HelpfulResult]` | `MessageService` | `200` |
| `GET` | `/api/v1/dashboard/summary` | `backend/app/api/v1/dashboard.py:24 get_dashboard_summary` | `—` | `ApiResponse[DashboardKpi]` | `DashboardService` | `200` |
| `GET` | `/api/v1/dashboard/sales-chart` | `backend/app/api/v1/dashboard.py:37 get_sales_chart` | `—` | `ApiResponse[list[SalesTimeseriesItem]]` | `DashboardService` | `200` |
| `GET` | `/api/v1/dashboard/categories-chart` | `backend/app/api/v1/dashboard.py:51 get_category_chart` | `—` | `ApiResponse[list[CategorySalesSummary]]` | `DashboardService` | `200` |
| `GET` | `/api/v1/dashboard/reports/monthly` | `backend/app/api/v1/dashboard.py:64 get_monthly_reports` | `—` | `ApiResponse[list[MonthlyReportItem]]` | `DashboardService` | `200` |
| `GET` | `/api/v1/inventory/movements` | `backend/app/api/v1/inventory.py:22 list_stock_movements` | `—` | `PaginatedResponse[StockMovementResponse]` | `InventoryService` | `200` |
| `GET` | `/api/v1/inventory/low-stock` | `backend/app/api/v1/inventory.py:50 get_low_stock_products` | `—` | `ApiResponse[list[LowStockBookResponse]]` | `InventoryService` | `200` |
| `POST` | `/api/v1/inventory/adjust` | `backend/app/api/v1/inventory.py:63 adjust_stock` | `StockAdjustmentRequest` | `ApiResponse[dict]` | `InventoryService` | `200` |
| `GET` | `/api/v1/books/{book_id}/marketplace-prices` | `backend/app/api/v1/marketplaces.py:101 compare_marketplace_prices` | `—` | `ApiResponse[MarketplaceComparisonResponse]` | `MarketplaceComparisonService` | `200` |
| `GET` | `/api/v1/marketplaces` | `backend/app/api/v1/marketplaces.py:131 list_marketplaces` | `—` | `ApiResponse[list[MarketplaceInfo]]` | `supported_marketplaces` | `200` |
| `POST` | `/api/v1/books/{book_id}/marketplace-sources/seed` | `backend/app/api/v1/marketplaces.py:149 seed_book_marketplace_sources` | `—` | `ApiResponse[list[MarketplaceSourceRead]]` | `MarketplaceComparisonService` | `200` |
| `GET` | `/api/v1/marketplace-sources` | `backend/app/api/v1/marketplaces.py:185 list_marketplace_sources` | `—` | `ApiResponse[list[MarketplaceSourceRead]]` | `MarketplaceComparisonService` | `200` |
| `POST` | `/api/v1/marketplace-sources` | `backend/app/api/v1/marketplaces.py:204 create_marketplace_source` | `MarketplaceSourceCreate` | `ApiResponse[MarketplaceSourceRead]` | `MarketplaceComparisonService` | `201` |
| `PATCH` | `/api/v1/marketplace-sources/{source_id}` | `backend/app/api/v1/marketplaces.py:232 update_marketplace_source` | `MarketplaceSourceUpdate` | `ApiResponse[MarketplaceSourceRead]` | `MarketplaceComparisonService` | `200` |
| `DELETE` | `/api/v1/marketplace-sources/{source_id}` | `backend/app/api/v1/marketplaces.py:252 delete_marketplace_source` | `—` | `tanpa body` | `MarketplaceComparisonService` | `204` |
| `GET` | `/api/v1/shipping-options` | `backend/app/api/v1/orders.py:37 list_shipping_options` | `—` | `ApiResponse[list[dict]]` | `shipping.SHIPPING_OPTIONS` | `200` |
| `GET` | `/api/v1/orders` | `backend/app/api/v1/orders.py:54 list_orders` | `—` | `PaginatedResponse[OrderResponse]` | `OrderService` | `200` |
| `GET` | `/api/v1/orders/{order_id}` | `backend/app/api/v1/orders.py:88 get_order_detail` | `—` | `ApiResponse[OrderResponse]` | `OrderService` | `200` |
| `POST` | `/api/v1/orders/expire-overdue` | `backend/app/api/v1/orders.py:117 expire_overdue_orders` | `—` | `ApiResponse[dict]` | `OrderService` | `200` |
| `POST` | `/api/v1/orders` | `backend/app/api/v1/orders.py:141 create_order` | `OrderCreate` | `ApiResponse[OrderResponse]` | `OrderService` | `201` |
| `PATCH` | `/api/v1/orders/{order_id}/status` | `backend/app/api/v1/orders.py:165 update_order_status` | `OrderStatusUpdate` | `ApiResponse[dict]` | `OrderService` | `200` |
| `GET` | `/api/v1/orders/{order_id}/payment` | `backend/app/api/v1/payments.py:41 get_order_payment` | `—` | `ApiResponse[PaymentRead]` | `PaymentService` | `200` |
| `GET` | `/api/v1/orders/{order_id}/payment/proofs` | `backend/app/api/v1/payments.py:53 list_order_proofs` | `—` | `ApiResponse[list]` | `PaymentService` | `200` |
| `POST` | `/api/v1/orders/{order_id}/payment/proof` | `backend/app/api/v1/payments.py:69 submit_payment_proof` | `multipart: UploadFile` | `ApiResponse[PaymentRead]` | `PaymentService` | `200` |
| `GET` | `/api/v1/admin/payments` | `backend/app/api/v1/payments.py:96 list_payments` | `—` | `PaginatedResponse[PaymentAdminListItem]` | `PaymentService` | `200` |
| `GET` | `/api/v1/admin/payments/{payment_id}` | `backend/app/api/v1/payments.py:121 get_payment_detail` | `—` | `ApiResponse[PaymentDetailRead]` | `PaymentService` | `200` |
| `POST` | `/api/v1/admin/payments/{payment_id}/approve` | `backend/app/api/v1/payments.py:133 approve_payment` | `—` | `ApiResponse[PaymentRead]` | `PaymentService` | `200` |
| `POST` | `/api/v1/admin/payments/{payment_id}/reject` | `backend/app/api/v1/payments.py:144 reject_payment` | `RejectPaymentRequest` | `ApiResponse[PaymentRead]` | `PaymentService` | `200` |
| `GET` | `/api/v1/promos` | `backend/app/api/v1/promos.py:22 list_promos` | `—` | `ApiResponse[list[PromoResponse]]` | `PromoService` | `200` |
| `POST` | `/api/v1/promos` | `backend/app/api/v1/promos.py:35 create_promo` | `PromoCreate` | `ApiResponse[PromoResponse]` | `PromoService` | `201` |
| `PATCH` | `/api/v1/promos/{promo_id}` | `backend/app/api/v1/promos.py:51 update_promo` | `PromoUpdate` | `ApiResponse[PromoResponse]` | `PromoService` | `200` |
| `DELETE` | `/api/v1/promos/{promo_id}` | `backend/app/api/v1/promos.py:73 delete_promo` | `—` | `ApiResponse[dict]` | `PromoService` | `200` |
| `GET` | `/api/v1/books/{book_id}/reviews` | `backend/app/api/v1/reviews.py:89 list_reviews` | `—` | `ApiResponse[ReviewPage]` | `ReviewService` | `200` |
| `POST` | `/api/v1/books/{book_id}/reviews` | `backend/app/api/v1/reviews.py:109 create_review` | `ReviewCreate` | `ApiResponse[ReviewRead]` | `ReviewService` | `201` |
| `GET` | `/api/v1/reviews/me` | `backend/app/api/v1/reviews.py:124 list_my_reviews` | `—` | `ApiResponse[list[ReviewRead]]` | `ReviewService` | `200` |
| `PATCH` | `/api/v1/reviews/{review_id}` | `backend/app/api/v1/reviews.py:136 update_review` | `ReviewUpdate` | `ApiResponse[ReviewRead]` | `ReviewService` | `200` |
| `GET` | `/api/v1/admin/reviews` | `backend/app/api/v1/reviews.py:151 list_reviews_for_moderation` | `—` | `ApiResponse[ReviewQueuePage]` | `ReviewService` | `200` |
| `POST` | `/api/v1/admin/reviews/{review_id}/moderate` | `backend/app/api/v1/reviews.py:181 moderate_review` | `ReviewModeration` | `ApiResponse[ReviewRead]` | `ReviewService` | `200` |
| `GET` | `/api/v1/rewards/me` | `backend/app/api/v1/rewards.py:31 my_rewards` | `—` | `ApiResponse[RewardsMe]` | `RewardsService` | `200` |
| `GET` | `/api/v1/rewards/transactions` | `backend/app/api/v1/rewards.py:46 my_transactions` | `—` | `ApiResponse[PointTransactionPage]` | `RewardsService` | `200` |
| `GET` | `/api/v1/rewards/spoiler-access` | `backend/app/api/v1/rewards.py:60 spoiler_access` | `—` | `ApiResponse[dict[str, SpoilerAccessRead]]` | `RewardsService` | `200` |
| `POST` | `/api/v1/uploads/product-image` | `backend/app/api/v1/uploads.py:19 upload_product_cover` | `multipart: UploadFile` | `ApiResponse[dict]` | `uploads.validate_image + Supabase Storage` | `200` |

`backend/app/api/v1/books.py:get_ai_book_review` ditandai deprecated pada decorator. `backend/app/api/v1/community.py:send_message` memilih status berdasarkan apakah pesan baru dibuat atau dikembalikan lagi.

<a id="s4"></a>
## 4. Penerapan OOP

### 4.1 Abstraksi: apa yang wajib disediakan tiap toko?

`class MarketplaceAdapter(ABC)` adalah class induk. Ia sudah menyediakan `fetch` untuk mengambil harga, tetapi tidak menentukan URL pencarian: setiap toko punya format URL sendiri. Induk menetapkan **kontrak** berikut (`backend/app/services/marketplace/base.py:343,359–362`):

```python
    @abstractmethod
    def build_search_url(self, keyword: str) -> str:
        """URL halaman pencarian untuk `keyword`."""
        raise NotImplementedError
```

Subclass harus mengimplementasikan `build_search_url` sebelum bisa dibuat instance-nya. Di sini abstraksi memakai `ABC` dan `@abstractmethod`, bukan `Protocol`. Contoh `Protocol` ada di §5 (DIP): `BookAdvisorService` membutuhkan objek yang memenuhi kontrak catalog, bukan subclass dari induk tertentu.

### 4.2 Enkapsulasi: nama tabel boleh dibaca, tetapi tidak diganti lewat property

Pada `SupabaseTableService.__init__`, instance menyimpan nama tabel dari konfigurasi subclass (`backend/app/services/base.py:64`):

```python
        self.__table_name = self.TABLE
```

Cara membacanya disediakan oleh induk (`backend/app/services/base.py:67–74`):

```python
    @property
    def table_name(self) -> str:
        """Nama tabel yang dilayani service ini (read-only).

        Satu-satunya pintu membaca `__table_name` yang private. Tanpa setter,
        jadi pihak luar tidak bisa memindahkan service ke tabel lain.
        """
        return self.__table_name
```

Contoh: `CategoryService.TABLE` bernilai `"categories"` (`backend/app/services/category_service.py:23–27`). Karena itu `category_service.table_name` menghasilkan `"categories"`. Menulis ke `category_service.table_name` menghasilkan `AttributeError`: property tidak punya setter. Ini batas antarmuka objek, bukan pembatasan akses untuk keamanan.

### 4.3 Inheritance dan polimorfisme: dua class lengkap, satu pemanggilan

**Class anak pertama — Tokopedia** (`backend/app/services/marketplace/adapters/catalog.py:43–50`):

```python
class TokopediaAdapter(MarketplaceAdapter):
    """Tokopedia — `/search?q=`."""

    slug = "tokopedia"
    label = "Tokopedia"

    def build_search_url(self, keyword: str) -> str:
        return f"https://www.tokopedia.com/search?q={_quote(keyword)}&st=product"
```

**Class anak kedua — Shopee** (`backend/app/services/marketplace/adapters/catalog.py:53–60`):

```python
class ShopeeAdapter(MarketplaceAdapter):
    """Shopee Indonesia — `/search?keyword=`."""

    slug = "shopee"
    label = "Shopee"

    def build_search_url(self, keyword: str) -> str:
        return f"https://shopee.co.id/search?keyword={_quote(keyword)}"
```

**Yang diwarisi:** `(MarketplaceAdapter)` pada deklarasi kedua class menunjuk induk yang sama. Tidak ada `fetch` di kedua class lengkap di atas: keduanya memakai `MarketplaceAdapter.fetch`. **Yang diubah:** masing-masing memberi nilai `slug` dan `label`, lalu mengimplementasikan `build_search_url` dengan format URL toko sendiri. Ini *override*, bukan *overload*.

**Di mana polimorfisme terjadi?** Di dalam `MarketplaceAdapter.fetch` (`backend/app/services/marketplace/base.py:412–413`), kode pemanggilnya sama:

```python
        target = product_url or self.build_search_url(keyword)
        source = "admin_url" if product_url else "search"
```

Untuk `keyword="buku anak"` tanpa `product_url`, Python memilih method berdasarkan objek `self`. Helper `_quote` mengubah spasi menjadi `+` (`backend/app/services/marketplace/adapters/catalog.py:38–40`).

| Objek saat `fetch` berjalan | Nilai `target` |
|---|---|
| `TokopediaAdapter()` | `https://www.tokopedia.com/search?q=buku+anak&st=product` |
| `ShopeeAdapter()` | `https://shopee.co.id/search?keyword=buku+anak` |

Jika `product_url` sudah diisi, `or` memakai URL tersebut dan **tidak** memanggil `build_search_url`. Perbedaannya: **inheritance** menjelaskan dari mana kedua objek mendapat `fetch`; **polimorfisme** menjelaskan mengapa satu baris dalam `fetch` bisa menghasilkan dua URL berbeda.

### 4.4 Komposisi: memakai objek lain tanpa menjadi turunannya

Bandingkan dengan `BookReadService.__init__` (`backend/app/services/book_service.py:277–279`):

```python
    def __init__(self, db: AsyncSession, rest: Any) -> None:
        self._db = db
        self._rest = rest
```

`TokopediaAdapter` **adalah** `MarketplaceAdapter`, sehingga mewarisi `fetch`. Sebaliknya `BookReadService` **memiliki** pembaca cadangan `rest`: ketika perlu fallback, `get` memanggil `self._rest.get(book_id)` (baris 294). Pembaca cadangan bisa diganti lewat constructor tanpa membuat subclass `BookReadService`. Batasnya: anotasi `Any` belum menyatakan method apa yang wajib disediakan pembaca itu.

<a id="s5"></a>
## 5. Prinsip SOLID

### 5.1 Tabel ringkasan

| Prinsip | Class / file terkait | Tujuan penerapan | Status |
|---|---|---|---|
| SRP | `backend/app/api/v1/books.py`, `create_book`, `load_book_for_read` | Pisahkan HTTP, kebijakan baca, dan persistence | Sebagian |
| OCP | `backend/app/services/marketplace/service.py`, `MarketplaceComparisonService._fetch_one` | Tambah adapter tanpa mengubah algoritme pembanding | Baik (pada dispatch) |
| LSP | `backend/app/services/book_service.py`, `OrmBookRepository.list_page` | Jaga bentuk hasil sesuai kontrak reader | Sebagian |
| ISP | `backend/app/services/advisor/catalog.py`, `AdvisorCatalog`; `backend/app/api/v1/book_advisor.py`, `_NoCatalog` | Berikan hanya kemampuan yang dibutuhkan | Sebagian |
| DIP | `backend/app/services/advisor/service.py`, `BookAdvisorService`; `backend/app/services/marketplace/service.py`, `MarketplaceComparisonService` | Suntik kolaborator melalui kontrak | Sebagian |

### 5.2 Detail per prinsip

**Cara membaca contoh:** kutipan bukti adalah kode saat ini; semua blok bertanda *usulan* adalah ilustrasi, bukan fitur yang sudah tersedia.

#### SRP — batas router dan kebijakan baca

**Lokasi dan bukti:** `backend/app/api/v1/books.py:147`, `create_book`, mendelegasikan penulisan dan menerjemahkan konflik bisnis ke HTTP:

```python
    try:
        return await writer.create(data)
    except BookIsbnConflict as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(exc)
        ) from exc
```

**Dampak:** perubahan transaksi pembuatan buku berada di `backend/app/services/book_service.py:187`, `BookWriteService.create`, bukan di route. Untuk detail, `backend/app/api/v1/books.py:88–103`, `load_book_for_read`, merakit pembaca dan menerjemahkan `BookNotFound` ke 404; **service** yang memutuskan kapan mencoba REST (`backend/app/services/book_service.py:281–297`, `BookReadService.get`). Hasil ORM `None` juga memicu REST, bukan hanya exception. Untuk daftar, **router** `list_books` masih memilih fallback sendiri (`backend/app/api/v1/books.py:111–130`) meski `BookReadService.list_page` sudah memuat kebijakan itu. Perbedaan pemilik keputusan ini yang perlu diperbaiki, bukan sekadar panjang fungsi.

**Sebelum** (`list_books`, baris 117):
```python
        books, total = await OrmBookRepository(db).list_page(page=page, page_size=page_size, q=q)
```
**Sesudah (usulan):** pindahkan pilihan ORM/REST ke pembaca katalog terinjeksi; pertahankan perbedaan perilaku detail dan daftar dengan tes.
```python
    books, total = await katalog.list_page(page=page, page_size=page_size, q=q)
```

#### OCP — perluasan adapter, bukan percabangan di service

**Lokasi dan bukti:** `backend/app/services/marketplace/service.py:453–460`, `MarketplaceComparisonService._fetch_one`:

```python
        adapter = get_adapter(source.marketplace)
        target_keyword = source.search_keyword or keyword or book_title
        return await adapter.fetch(
            client,
            book_title=book_title,
            keyword=target_keyword,
            product_url=source.product_url or None,
        )
```

**Dampak:** `TokopediaAdapter.build_search_url` dan `ShopeeAdapter.build_search_url` (`backend/app/services/marketplace/adapters/catalog.py:49,59`) berbeda tanpa `if` per toko di pemanggil. Implementasi baru didaftarkan di `backend/app/services/marketplace/registry.py:37`, `ADAPTER_CLASSES`. **Batas:** `backend/app/schemas/marketplace.py`, `MarketplaceSlug`, juga mencerminkan CHECK database. Menambah toko tidak otomatis mengubah kontrak API/DB. Jangan menghapus validasi ini demi OCP. Pertahankan tes kesetaraan daftar slug dengan adapter di `backend/tests/test_marketplaces.py:762`, `test_every_slug_in_the_schema_has_an_adapter`.

**Sebelum** (`backend/app/services/marketplace/registry.py:60`, pembentukan registry):
```python
_REGISTRY: dict[str, MarketplaceAdapter] = {
    adapter_class.slug: adapter_class()
    for adapter_class in (*ADAPTER_CLASSES, *DEMO_CLASSES)
}
```
**Sesudah (usulan tes):** deteksi slug ganda sebelum dict menimpa adapter lama tanpa tanda.
```python
slugs = [cls.slug for cls in (*ADAPTER_CLASSES, *DEMO_CLASSES)]
assert len(slugs) == len(set(slugs))
```

#### LSP — bentuk hasil, bukan hanya signature async

**Lokasi dan bukti:** `backend/app/services/base.py:188`, `BookReader.list_page`, menjanjikan dict:

```python
    async def list_page(
        self, page: int, page_size: int, q: str | None
    ) -> tuple[list[dict[str, Any]], int]:
        """Satu halaman buku (dict) beserta total baris."""
        ...
```

**Pelanggaran dan dampak:** `backend/app/services/book_service.py:89–102`, `OrmBookRepository.list_page`, justru mengembalikan objek `Book`. Pemanggil sesuai protocol yang membaca `items[0]["title"]` tidak memperoleh dict yang dijanjikan. `backend/tests/test_oop_contracts.py:103`, `test_orm_book_repository_matches_the_async_reader_contract`, hanya memeriksa apakah method coroutine; bukan nilai hasilnya. Pemisahan `BookFallbackReader` sinkron dari `BookReader` async sudah tepat, tetapi tidak memperbaiki postcondition ini.

**Sebelum** (`OrmBookRepository.list_page`):
```python
        books = (await self._db.execute(query)).scalars().all()
        return books, total
```
**Sesudah (usulan):** sesuaikan juga anotasi hasil dan uji hasil bukan-kosong serta total halaman.
```python
        books = (await self._db.execute(query)).scalars().all()
        return [book_to_dict(book) for book in books], total
```

#### ISP — interface kecil belum menjamin client kecil

**Lokasi dan bukti:** `backend/app/services/advisor/catalog.py:45`, `AdvisorCatalog`, hanya meminta pencarian:

```python
class AdvisorCatalog(Protocol):
    """Kontrak baca katalog untuk advisor; dipenuhi repository SQL dan fake uji."""

    async def search(self, preferences: BookPreferences, *, limit: int = MAX_CANDIDATES) -> list[CandidateBook]:
        """Kandidat yang lolos syarat wajib, sebelum ranking."""
        ...
```

**Dampak:** `backend/tests/test_book_advisor.py:64`, `FakeCatalog`, tidak perlu mengimplementasikan CRUD. **Risiko:** `backend/app/api/v1/book_advisor.py:76–90`, `_NoCatalog/_session_service`, memasok objek yang `search`-nya selalu melempar `RuntimeError` untuk endpoint sesi. Ini dependensi yang tidak dibutuhkan dan bukan pengganti katalog yang dapat dipakai.

**Sebelum** (`_session_service`):
```python
    catalog = SqlAdvisorCatalog(db) if db is not None else _NoCatalog()
    return build_service(catalog, session_store)
```
**Sesudah (usulan):** pisahkan operasi riwayat/preferensi/feedback yang hanya memerlukan sesi; pertahankan pengecekan pemilik dan TTL saat memindahkannya.
```python
    return LayananSesiAdvisor(session_store)
```

#### DIP — injection tidak sama dengan inversion

**Lokasi dan bukti:** `backend/app/services/advisor/service.py:104–115`, `BookAdvisorService.__init__`:

```python
    def __init__(
        self,
        *,
        catalog: AdvisorCatalog,
        store: AdvisorSessionStore,
        model: ModelClient,
        weights: dict[str, float] | None = None,
    ) -> None:
        self._catalog = catalog
        self._store = store
        self._model = model
        self._weights = weights
```

**Dampak:** `backend/tests/test_book_advisor.py:109,384`, `make_service/test_model_failure_falls_back_to_ranked_candidates`, mengganti kolaborator untuk memeriksa perilaku saat model gagal. Pada marketplace, `backend/app/api/v1/marketplaces.py:64`, `comparison_service`, menyusun dua repository ORM dari `Depends(get_db)`; ini constructor injection di batas HTTP. Tetapi `backend/app/services/marketplace/service.py:106`, `MarketplaceComparisonService.__init__`, tidak mengikat kedua parameter ke kontrak yang sudah tersedia; service juga memilih default konkret untuk scraper dan validator. `Any` menerima fake tetapi tidak memberi pemeriksa tipe informasi method yang dibutuhkan.

**Sebelum** (`MarketplaceComparisonService.__init__`):
```python
        source_repo: Any,
        price_repo: Any,
```
**Sesudah (usulan):** gunakan kontrak yang ada di `backend/app/services/base.py:257,310`; selaraskan pula `build_service` dan property `sources`.
```python
        source_repo: MarketplaceSourceRepository,
        price_repo: MarketplacePriceRepository,
```

<a id="s6"></a>
## 6. Dependency Injection

FastAPI menyelesaikan provider untuk request, tetapi objek yang dikembalikan tidak selalu baru. Delapan provider di `backend/app/api/deps.py` mengembalikan instance tingkat modul, bukan membuat service atau membuka sesi setiap kali dipanggil. Sebaliknya, `backend/app/db/session.py:41` (`get_db`) membuka `AsyncSession` dengan `async with`, melakukan `yield`, lalu menutup sesi saat keluar; provider ini **tidak** melakukan commit otomatis.

| Dependency dan lokasi | Lifecycle dan pemakai |
|---|---|
| `security`, `get_current_user`, `require_admin`, `require_user` — `backend/app/core/security.py:124–205` | Bearer token diperiksa per request; role admin dan pelanggan dibedakan, bukan hierarki yang memberi admin semua akses. Contoh: `backend/app/api/v1/payments.py:36–37` (`User`, `Admin`). |
| `get_optional_user` — `backend/app/core/security.py:207` | Mengembalikan `None` tanpa kredensial, tetapi tetap memvalidasi token yang dikirim. Tidak ditemukan pemakaian lewat `Depends(get_optional_user)` pada router. |
| `get_db` — `backend/app/db/session.py:41` | Dipakai router/provider ORM untuk books, marketplaces, reviews, community, AI dan book advisor; `engine` dan `AsyncSessionLocal` sendiri berada di tingkat modul. |
| `get_book_writer`; `comparison_service` — `backend/app/api/v1/books.py:100`; `backend/app/api/v1/marketplaces.py:64` | Merakit service penulisan buku dan perbandingan harga dari sesi request. |
| `get_group_service`, `get_member_service`, `get_message_service` — `backend/app/api/v1/community.py:76–98` | Provider per request: member memerlukan group; message juga memerlukan rewards. `send_limiter` pada baris 70 justru dibagi dalam satu proses. |
| `get_review_service` — `backend/app/api/v1/reviews.py:51` | Service per request, menerima sesi dan `RewardsSvc` untuk operasi ulasan. |
| `get_rewards_service`, `get_payment_service`, `get_order_service`, `get_cart_service`, `get_category_service`, `get_promo_service`, `get_dashboard_service`, `get_inventory_service` — `backend/app/api/deps.py`, alias baris 65–72 | Mengembalikan singleton masing-masing fitur. Selain router reward, provider reward dipakai provider pesan dan ulasan di atas. |

Graf berikut menampilkan dua rantai yang bertemu pada router komunitas. Panah berarti *membutuhkan*, bukan urutan request jaringan (`backend/app/api/v1/community.py`, `CurrentUser`, `MessageSvc`, `get_message_service`, `get_group_service`; `backend/app/core/security.py`, `get_current_user`).

```mermaid
flowchart LR
    R[Router komunitas] --> U[get_current_user]
    U --> B[Bearer security]
    R --> M[get_message_service]
    M --> G[get_group_service]
    M --> D[get_db]
    G --> D
    M --> W[get_rewards_service]
    D --> S[AsyncSessionLocal]
    W --> I[rewards_service tingkat modul]
```

<a id="s7"></a>
## 7. Model, Schema & Validasi

| Representasi | Lokasi | Kontrak |
|---|---|---|
| Persistence | `backend/app/models/book.py:12`, `Book(Base)` | Model SQLAlchemy untuk penyimpanan; bukan kontrak body HTTP. |
| Input pembuatan | `backend/app/schemas/book.py:23–45`, `BookCreate` | Judul, penulis, ISBN, harga wajib; harga `Decimal` nonnegatif dengan dua desimal maksimum; ISBN dinormalisasi lewat `normalize_isbn`. |
| Input perubahan | `backend/app/schemas/book.py:48–78`, `BookUpdate` | Field opsional untuk perubahan parsial; `require_change` menolak body kosong. |
| Output | `backend/app/schemas/book.py:81–104`, `BookRead`, `BookPage` | `from_attributes=True` membaca atribut ORM; output memuat UUID dan timestamp yang tidak diminta dari client saat membuat buku. `BookPage.items` bertipe `list[BookRead]`. |

Batas field dan validasi lintas-field berbeda: payload `{}` memiliki tipe objek yang benar, tetapi tidak menyatakan perubahan. Bukti `backend/app/schemas/book.py:74–78`, `BookUpdate.require_change`:

```python
    @model_validator(mode="after")
    def require_change(self):
        if not self.model_dump(exclude_unset=True):
            raise ValueError("at least one field is required")
        return self
```

Batas lain: `backend/app/schemas/cart.py`, `CartItemAdd.quantity` membatasi jumlah ke 1–99 dan `CartMergeInput.items` membatasi panjang ke 100. Anotasi bukan jaminan input bertipe ketat: `backend/tests/test_books.py:99`, `test_book_update_schema_accepts_partial_update`, mengirim string `"24.50"` yang diterima sebagai `Decimal`.

<a id="s8"></a>
## 8. Exception Handling

Tidak ada `@app.exception_handler` khusus di `backend/app/main.py` (`app`); middleware yang dipasang adalah `CORSMiddleware`. Router menerjemahkan kegagalan domain ke `HTTPException`; validasi request mengikuti handler bawaan FastAPI. Hierarki berikut fokus pada domain yang melewati `backend/app/api/deps.py`, `service_http`, `review_http`, `community_http`, `rewards_http`:

```mermaid
classDiagram
    Exception <|-- ServiceError
    ServiceError <|-- CommunityError
    ServiceError <|-- ReviewError
    Exception <|-- RewardsError
```

`ServiceError.detail` mengembalikan `message` (`backend/app/core/service_error.py:15`); `CommunityError` dan `ReviewError` mewarisinya (`backend/app/services/community/errors.py:23`, `backend/app/services/review_errors.py:14`). **`RewardsError` bukan subclass `ServiceError`**: ia menyediakan `status_code` dan `detail` sendiri dengan prefiks kode mesin (`backend/app/services/rewards/errors.py:13–24`). Karena itu `rewards_http` bekerja melalui bentuk objek saat runtime meski anotasi parameter `service_http` hanya menyebut `ServiceError`.

| Situasi | Status dan pemetaan |
|---|---|
| Grup tidak ditemukan/tersembunyi; aksi dilarang; konflik seperti nama ganda | 404, 403, 409 — `backend/app/services/community/errors.py:28–40`, `not_found_group`, `forbidden`, `conflict`; `backend/app/api/deps.py`, `community_http`. |
| ISBN duplikat / buku tidak ditemukan | `backend/app/services/book_service.py:146–150`, `BookNotFound` dan `BookIsbnConflict`, ditangkap di `backend/app/api/v1/books.py` pada operasi tulis (404/409). |
| Header autentikasi tidak ada; pengguna salah role | 401 dari `backend/app/core/security.py:124`, `get_current_user`; 403 dari `require_admin`/`require_user` (baris 174/186). |
| Input request tidak valid | 422 bawaan FastAPI, misalnya body kosong ditolak `backend/app/schemas/book.py:74`, `BookUpdate.require_change`. Berbeda dari 422 domain `backend/app/services/rewards/errors.py:63`, `invalid_request`, yang berisi string berkode. |
| Poin kurang; batas harian; benturan kunci idempotensi | 400, 429, 409 — `backend/app/services/rewards/errors.py:27–48`, `insufficient_points`, `daily_cap_reached`, `idempotency_conflict`. `backend/app/api/deps.py`, `service_http`, menambah `Retry-After: 5` hanya jika caller meminta dan statusnya 429, bukan untuk semua kuota harian. |

Contoh body HTTP 404, diturunkan dari `backend/app/services/community/errors.py:28–30` (`not_found_group`) dan `backend/app/api/deps.py` (`community_http`, `service_http`):

```json
{"detail":"Grup tidak ditemukan."}
```

Risiko diagnosis: `backend/app/core/errors.py`, `SERVICE_ERRORS`, juga memuat `TypeError` dan `RuntimeError`; bila tertangkap sebagai kegagalan pengguna, bug pemrograman atau kegagalan upstream dapat terlihat seperti 4xx. Persempit tangkapan pada batas integrasi yang mengetahui penyebabnya.

<a id="s9"></a>
## 9. Koleksi & Generik

| Bentuk | Bukti dan kegunaan |
|---|---|
| `list` dan `dict` | `backend/app/services/order_rules.py:38`, `dedupe_items(items: list[Any]) -> dict[str, int]`, menggabungkan item menurut ID sebelum perencanaan order; `plan_order` (baris 109) menerima indeks buku. |
| `set` | `backend/app/services/advisor/catalog.py:98`, `candidate_ids`, menghasilkan `set[str]` untuk keanggotaan ID tanpa duplikat. |
| Parameter tipe `T` | `backend/app/schemas/common.py:4–21`, `ApiResponse[T]`, `PaginatedResponse[T]`, memakai sintaks parameter tipe Python 3.12. Satu struktur response dapat menyatakan tipe payload berbeda; `list[T]` tetap terikat ke parameter yang sama. |
| `Protocol` | `backend/app/services/base.py:170,195`, `BookReader` dan `BookFallbackReader`, adalah kontrak struktural spesifik, bukan `Protocol[T]`; `backend/app/services/rewards/repository.py:32`, `LedgerGateway`, mengabstraksikan gateway ledger. |

Cuplikan asli `backend/app/schemas/common.py:17–21`, `PaginatedResponse`:

```python
class PaginatedResponse[T](BaseModel):
    sukses: bool = True
    pesan: str = "Data berhasil diambil"
    data: list[T]
    meta: PaginationMeta
```

`TypeVar`/`Generic[T]` eksplisit dan `BaseRepository[T]`: **Belum diterapkan** pada kontrak di atas; sintaks `[T]` sudah cukup untuk envelope. Type hint memungkinkan pemeriksaan statis tetapi `Any` menghilangkan sebagian jaminannya, misalnya `backend/app/api/v1/reviews.py:84`, `_ok(data: Any) -> ApiResponse[Any]`. Jangan menyimpulkan bahwa mypy dijalankan atau lulus dari keberadaan anotasi.

<a id="s10"></a>
## 10. Diagram class

Modul inti: perbandingan harga. `MarketplacesRouter` di diagram adalah **modul**, bukan class Python. Panah putus-putus menandai penggunaan; panah pewarisan menunjukkan subclass nyata. Service menerima dua objek repository; anotasi parameternya masih `Any`, sehingga diagram tidak mengklaim constructor menegakkan ABC (§5, DIP).

```mermaid
classDiagram
    class MarketplacesRouter {
        <<module>>
        comparison_service()
        compare_marketplace_prices()
    }
    class MarketplaceSourceRepository {
        <<abstract>>
        list_for_book()
    }
    class MarketplacePriceRepository {
        <<abstract>>
        latest_for_book()
        add_snapshot()
    }
    MarketplaceSourceRepository <|-- OrmMarketplaceSourceRepository
    MarketplacePriceRepository <|-- OrmMarketplacePriceRepository
    MarketplacesRouter ..> OrmMarketplaceSourceRepository : menyusun
    MarketplacesRouter ..> OrmMarketplacePriceRepository : menyusun
    MarketplacesRouter ..> MarketplaceComparisonService : memanggil
    MarketplaceComparisonService o-- OrmMarketplaceSourceRepository : sumber saat produksi
    MarketplaceComparisonService o-- OrmMarketplacePriceRepository : harga saat produksi
    MarketplaceComparisonService ..> MarketplaceAdapter : fetch via registry
    MarketplaceAdapter <|-- TokopediaAdapter
    MarketplaceAdapter <|-- ShopeeAdapter
```

**Sumber:** `backend/app/api/v1/marketplaces.py:64,101`, `comparison_service/compare_marketplace_prices`; `backend/app/services/base.py:257,310`, kedua ABC; `backend/app/services/marketplace_repository.py:48,122`, kedua subclass ORM; `backend/app/services/marketplace/service.py:106,445`, `MarketplaceComparisonService.__init__/_fetch_one`; `backend/app/services/marketplace/adapters/catalog.py:43,53`, `TokopediaAdapter/ShopeeAdapter`.

<a id="s11"></a>
## 11. Pengujian

Dari `backend/`, jalankan `python -m pytest tests`; untuk memeriksa pemisahan kontrak dan injection saja, `python -m pytest tests/test_oop_contracts.py tests/test_service_injection.py`. Bedakan tiga jenis bukti berikut:

| Tingkat | Contoh dan batas pembuktian |
|---|---|
| Unit/kontrak | `backend/tests/test_oop_contracts.py:65–70`, `test_abstract_base_cannot_be_instantiated` dan `test_subclass_missing_an_abstract_method_is_still_rejected`, memeriksa kewajiban implementasi ABC. `test_orm_book_repository_matches_the_async_reader_contract` dan `test_rest_book_repository_matches_the_sync_fallback_contract` (baris 103–116) memeriksa **dua kontrak berbeda**, bukan bukti kedua repository dapat saling menggantikan pada caller async yang sama. |
| Injection client | `backend/tests/test_service_injection.py:29–59`, `test_service_accepts_a_client_through_the_constructor`, `test_service_falls_back_to_the_module_client_when_none_is_given`, `test_cart_service_uses_the_injected_client`, `test_payment_storage_uses_the_injected_client`: uji membedakan client suntikan dari fallback modul; constructor menjadi titik penggantian tanpa jaringan. |
| HTTP dalam proses | `backend/tests/conftest.py:7–10`, fixture async `client`, memakai `pytest_asyncio` dan `httpx.AsyncClient(transport=ASGITransport(app=app))`, bukan server Uvicorn eksternal. Router, dependency dan serialisasi tetap dilalui; penggantian sesi tidak menguji perilaku PostgreSQL asli. |

Contoh nyata mengganti provider, lalu menguji status dan bentuk payload (`backend/tests/test_books.py:105–111`, `test_books_list_is_public`):

```python
@pytest.mark.asyncio
async def test_books_list_is_public(client):
    app.dependency_overrides[get_db] = lambda: EmptyBookSession()
    response = await client.get("/api/v1/books")

    assert response.status_code == 200
    assert response.json()["items"] == []
```

Kunci override adalah objek fungsi provider, bukan namanya sebagai string. `backend/tests/test_books.py:40` membersihkan `app.dependency_overrides`; tanpa pembersihan, state `app` dapat memengaruhi test berikutnya. Pola sama berlaku pada service: `backend/tests/test_advisor_billing.py:204–211` mengganti `get_rewards_service` dengan `lambda: rewards`, lalu membersihkan override. Assertion dan fixture di sini adalah bukti rancangan pengujian, bukan klaim seluruh suite lulus.

**Hasil verifikasi lokal:** `python -m pytest -q -p no:cacheprovider` dari `backend/`: 530 test lulus, 3 peringatan deprecation (Starlette TestClient/httpx serta parameter `timeout` dan `verify` klien Supabase).

<a id="s12"></a>
## 12. Evaluasi dan rekomendasi

Skala kualitatif: **2** = baik pada jalur yang ditinjau, **1** = diterapkan tetapi ada celah konkret, **0** = belum ada bukti. Skor bukan persentase coverage atau hasil menjalankan tes.

| Prinsip | Skor | Alasan terpenting |
|---|---:|---|
| SRP | 1/2 | `backend/app/api/v1/books.py`, `create_book` mendelegasikan penulisan, tetapi `list_books` masih memilih jalur persistence. |
| OCP | 2/2 | `backend/app/services/marketplace/service.py`, `_fetch_one` tidak perlu diubah untuk memilih subclass adapter baru. Registrasi dan kontrak slug tetap harus diperbarui. |
| LSP | 1/2 | `backend/app/services/book_service.py`, `OrmBookRepository.list_page` menghasilkan objek ORM meski `BookReader.list_page` menjanjikan dict. |
| ISP | 1/2 | `backend/app/services/advisor/catalog.py`, `AdvisorCatalog.search` sempit; `backend/app/api/v1/book_advisor.py`, `_NoCatalog`, menunjukkan client sesi masih membawa kontrak yang tidak dipakai. |
| DIP | 1/2 | `backend/app/services/advisor/service.py`, `BookAdvisorService.__init__`, memakai tiga protocol; constructor marketplace belum menyatakan kontrak repository. |

**Prioritas perbaikan (bukan perubahan yang dilakukan):**

1. **Samakan hasil paginasi ORM dengan kontrak.** Di `backend/app/services/book_service.py:89`, `OrmBookRepository.list_page`, konversi ke dict seperti `get`, lalu uji satu halaman tidak kosong. `backend/tests/test_oop_contracts.py:103` saat ini hanya memeriksa bentuk coroutine.
2. **Uji dan pisahkan kebijakan fallback katalog.** Dokumentasikan perbedaan `None` dan kegagalan koneksi pada `backend/app/api/v1/books.py:78,106`, `load_book_for_read/list_books`, sebelum memindahkannya dari router. Pastikan jalur tulis tidak ikut fallback.
3. **Hilangkan kebutuhan katalog pada operasi sesi.** Ekstrak hanya operasi sesi dari `backend/app/api/v1/book_advisor.py:76–90`, `_NoCatalog/_session_service`; uji akses lintas pengguna dan masa sesi sesudah pemisahan.
4. **Pakai kontrak repository yang sudah ada.** Ganti `Any` pada `backend/app/services/marketplace/service.py:106,129,521`, `MarketplaceComparisonService.__init__/sources` dan `build_service`; periksa fake di `backend/tests/test_marketplaces.py`, `FakeSourceRepository/FakePriceRepository`, agar kontrak tetap bisa dipakai dalam tes.
5. **Kunci integritas registry.** Tambahkan pemeriksaan slug ganda untuk `backend/app/services/marketplace/registry.py:37–63`, `ADAPTER_CLASSES/DEMO_CLASSES/_REGISTRY`, di samping tes kesesuaian schema `backend/tests/test_marketplaces.py:762`.
