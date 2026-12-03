"""Business logic dan aturan bisnis.

Service adalah satu-satunya tempat aturan bisnis ditegakkan — layer API tidak
boleh mempercayai angka yang datang dari klien (harga, stok, ongkir, peran).
Token otorisasi (`require_admin`/`require_user`) tetap diperiksa di layer API,
bukan di sini.

Bentuk class di paket ini, dan alasan pembagiannya:

1. **Service CRUD satu tabel** — `CategoryService` dan `PromoService` mewarisi
   `SupabaseTableService` (`app/services/base.py`). Keduanya menyimpan state
   (nama tabel), jadi method-nya *instance method* sungguhan dan kerangka
   `get_all`/`create`/`update`/`delete` ditulis sekali di induk. Kontrak yang
   berbeda per tabel (`_client`, `_order_clause`, `_serialize`, `get_by_id`)
   ditegakkan lewat `@abstractmethod`.

2. **Service orkestrasi lintas-tabel** — `OrderService`, `CartService`,
   `InventoryService`, `DashboardService`. Semuanya **instance method** yang
   membaca ketergantungannya dari state instance (`_client`, `_stock`,
   `_rewards`), bukan `@staticmethod` yang mengambil global modul. Pola
   `client=`/`client_factory=` menjaga kompatibilitas pengujian lama yang
   mem-patch `supabase_admin` di modul service.

3. **Service ber-ketergantungan penuh** — `MarketplaceComparisonService`,
   `AdvisorChatFlow`, `RewardHooks`, `AiReviewService`, `AuthService`,
   `UploadService`. Seluruh kolaborator masuk lewat konstruktor, sehingga
   dapat diganti fake tanpa jaringan atau database.

4. **Orkestrasi baca katalog** — `BookReadService` memegang urutan
   "ORM dulu, PostgREST sebagai cadangan" yang dulu tersebar di router.

Aturan yang sama berlaku di semua bentuk: service **tidak** mengimpor FastAPI.
Kegagalan dilempar sebagai `ServiceError` (atau turunannya) dan layer API yang
menerjemahkannya menjadi `HTTPException` (`app/api/deps.py`).

Modul tampilan (`order_views`, `payment_views`) berisi pemetaan murni tanpa
akses database, dipakai bersama service lain agar tidak ada duplikasi.
"""
