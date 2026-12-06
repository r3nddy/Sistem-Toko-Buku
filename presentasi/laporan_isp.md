# Laporan Singkat — ISP pada Kontrak Marketplace

## 1. Bagian yang berubah (sebelum → sesudah)

| Aspek | Sebelum (`844dcd0^`) | Sesudah |
|---|---|---|
| Kontrak sumber | `MarketplaceSourceRepository`, 6 method abstract | `BacaSumberMarketplace` (1 method) + `KelolaSumberMarketplace` (baca + 4 tulis) |
| `get` di kontrak sumber | `@abstractmethod` — memaksa semua implementasi & fake menulisnya | tetap ada di `OrmMarketplaceSourceRepository.get` (`marketplace_repository.py:67`), tetapi bukan anggota kontrak |
| Kontrak harga | `MarketplacePriceRepository`, 4 method termasuk `add_snapshot` | `BacaSnapshotHarga` + `TambahSnapshotHarga`; `MarketplacePriceRepository` jadi gabungan |
| `add_snapshot` | abstract di kontrak + implementasi ORM + fake tes | dihapus (nol pemanggil produksi) |
| Tipe konstruktor service | `source_repo: Any`, `price_repo: Any` | `BacaSumberMarketplace`, `MarketplacePriceRepository` |
| `MarketplaceComparisonService.sources` | properti publik, jalur tulis untuk router admin | dihapus |
| Dependency router admin | `comparison_service` (service pembanding) | `sumber_marketplace` → `KelolaSumberMarketplace` |
| Fake tes | `FakePriceRepository.add_snapshot` + `add_snapshots` | hanya `add_snapshots` (`test_marketplaces.py:187`) |

Tes terverifikasi (2026-12-06):
- `uv run --project backend python -m pytest backend/tests/test_isp_kontrak_marketplace.py -q` → **4 passed**.
- Seluruh suite `backend/tests` → **578 passed, 2 failed** (keduanya `tests/test_orders.py`, di luar marketplace).

## 2. Bagian bertanda [PERLU DICEK]

Dokumen `ISP_MARKETPLACE_SOURCE_PRICE.md` punya beberapa klaim yang tidak cocok dengan kode saat ini:

1. **§2.5 dan §2.7 menulis "Lima endpoint sumber (`seed`, `list`, `create`, `update`, `delete`) memakai `sumber: SumberMarketplace`".** Tidak benar untuk `list`: `list_marketplace_sources` (`marketplaces.py:212`) memakai `SumberBaca`, bukan `SumberMarketplace`. Yang benar: **empat** endpoint memakai `SumberMarketplace` (baris 176, 231, 260, 279), dan **satu** memakai `SumberBaca` (baris 212) — dan itu justru bukti ISP yang lebih kuat daripada klaim dokumennya.
2. **§2.9 menulis `sumber_marketplace` ada di L82 dan alias `SumberMarketplace` di L92.** Benar, tetapi `SumberBaca` (L94) tidak disebut padahal itu bagian dari solusi ISP di layer API.
3. **§2.2 mengutip pemisahan kontrak sebagai hasil commit `2b456df`.** Pemisahan ABC di `app/services/base.py` sebenarnya dilakukan commit **`844dcd0`** (`git show 844dcd0 -- backend/app/services/base.py` menunjukkan `-class MarketplaceSourceRepository` → `+class BacaSumberMarketplace` + `+class KelolaSumberMarketplace`). Commit `2b456df` yang menangani sisi lain ISP: dependency router, tipe konstruktor, dan penghapusan properti `sources`. `2b456df` tidak menyentuh `app/services/base.py` sama sekali.
4. **§1 mengutip kode lama dari `git show HEAD:backend/app/services/base.py`.** `HEAD` sekarang sudah berisi versi **baru**, jadi perintah itu menampilkan kode sesudah refactor, bukan sebelum. Yang benar: `git show 844dcd0^:backend/app/services/base.py`.
5. **§2.8 menulis "570 lulus, 6 gagal di test_marketplaces.py".** Basi: sekarang **578 lulus, 2 gagal**, dan kegagalannya di `test_orders.py`, bukan `test_marketplaces.py`. `test_marketplaces.py` sendiri lulus.

## 3. Class lain yang masih melanggar ISP

| Lokasi | Pelanggaran |
|---|---|
| `LayananTabel` (`kontrak_tabel.py:11`) | `get_all` + `create` + `update` + `delete` dalam satu ABC. Pemakai yang hanya membaca (`list_categories`) tetap mewarisi janji tulis. `LayananKategori` sudah memecah sebagian (menambah `get_by_id`), tetapi kontrak dasarnya masih lebar. |
| `MarketplaceAdapter` (`marketplace/base.py:343`) | `build_search_url` masih `@abstractmethod`, sehingga adapter yang hanya punya URL produk tetap wajib menyediakannya. `parse` dan `pick_best` sudah punya default konkret (bukan abstract), jadi bagian itu tidak melanggar. |
| `AiReviewService` provider | `ReviewProvider.generate` mengembalikan `None` untuk "lewati". Itu kontrak sempit yang sah; tidak ada pelanggaran. Dicatat hanya agar tidak dikira terlewat. |

`BookRepository` (`base.py:223`) **bukan** pelanggaran: docstring-nya menyebut class itu hanya rumah util `_search_term()`, bukan kontrak substitusi. Kontraknya ada di `BookReader`/`BookFallbackReader` (Protocol).
