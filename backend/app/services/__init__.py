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
   berbeda per tabel (`_client`, `_order_clause`, `_serialize`) ditegakkan
   lewat `@abstractmethod`; yang sama untuk semua tabel (`get_by_id` → `None`)
   ditulis sekali di induk juga (LSP).

2. **Service orkestrasi lintas-tabel** — `OrderService`, `CartService`,
   `InventoryService`, `DashboardService`. Semuanya **instance method** yang
   membaca ketergantungannya dari state instance (`_client`, `_stock`,
   `_rewards`, `_repositori`), bukan `@staticmethod` yang mengambil global
   modul. `DashboardService` tidak memegang klien sama sekali: datanya datang
   lewat kontrak `RepositoriLaporan` (`app/domain/laporan.py`) dan objek
   konkretnya dirakit di `app/container.py` (DIP). Pola `client=`/
   `client_factory=` di service lain menjaga kompatibilitas pengujian lama yang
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

Modul tampilan (`order_views`, `payment_views`, `stok_views`) berisi pemetaan
murni tanpa akses database, dipakai bersama service lain agar tidak ada
duplikasi. `stok_views` khususnya menyimpan strategy per jenis pergerakan stok
(OCP): jenis baru tidak mengubah `InventoryService.adjust_stock`.
"""
