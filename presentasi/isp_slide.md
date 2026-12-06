# Slide ISP — Readr

### Slide I-1 — Penerapan ISP pada Kontrak Marketplace

**PRINSIP UTAMA (PENERAPAN ISP: `BacaSumberMarketplace` / `KelolaSumberMarketplace`)**

**POIN 1 (KONSEP & MASALAH)**
ISP: pemanggil tidak boleh dipaksa bergantung pada method yang tidak ia pakai. Titik ujinya: berapa banyak method yang harus ditulis ulang oleh implementasi palsu yang cuma memakai satu operasi? Sebelum refactor (`844dcd0^`), `base.py` memuat `MarketplaceSourceRepository` dengan 6 method abstract (`list_for_book`, `get`, `create`, `update`, `create_many_if_absent`, `delete`) dan `MarketplacePriceRepository` dengan 4 method, termasuk `add_snapshot` yang hanya pembungkus satu baris. Akibatnya pembanding harga — yang cuma membaca `list_for_book` — tetap menuntut setiap implementasi dan fake menyediakan `create`/`update`/`delete`.

**POIN 2 (SOLUSI REFACTORING)**
Kontrak dipecah per peran. `BacaSumberMarketplace` tinggal `list_for_book`; `KelolaSumberMarketplace` mewarisinya dan menambah `create`, `update`, `create_many_if_absent`, `delete`. `get` dikeluarkan dari kontrak (hanya dipakai internal ORM). Riwayat harga dipecah jadi `BacaSnapshotHarga` (`latest_for_book`, `history_for_book`) dan `TambahSnapshotHarga` (`add_snapshots`); `add_snapshot` dihapus karena nol pemanggil produksi. Kontrak gabungan `MarketplacePriceRepository` tetap ada hanya untuk pembanding harga yang memang membaca **dan** menulis.

**Gambar:** `presentasi/gambar/isp_01_kode_lama.png` (sumber: `base.py` @ `844dcd0^`, baris 262 dan 279–297) dan `presentasi/gambar/isp_02_kode_lama_harga.png` (sumber: `base.py` @ `844dcd0^`, baris 315 dan 322–336)

---

### Slide I-2 — Satu Kontrak per Peran di Layer API

**POIN 1 (PEMBAGIAN PERAN)**
- `BacaSumberMarketplace` (`base.py:271`): hanya `list_for_book`. Dipakai `MarketplaceComparisonService.compare_book` (pelanggan) — tidak pernah menulis.
- `KelolaSumberMarketplace` (`base.py:286`): baca + empat operasi tulis. Dipakai lima endpoint admin sumber lewat alias `SumberMarketplace` (`marketplaces.py:92`).
- `BacaSnapshotHarga` / `TambahSnapshotHarga` (`base.py:321,335`): riwayat dibaca tanpa kemampuan menulis; penulisan tetap append-only, tanpa `update`.
- `OrmMarketplaceSourceRepository` / `OrmMarketplacePriceRepository` (`marketplace_repository.py:52,129`): satu class boleh memenuhi beberapa kontrak sempit — ISP mengatur kontrak yang dilihat pemanggil, bukan jumlah class konkret.

**POIN 2 (ALASAN & DAMPAK KE KODE)**
Dua dependency terpisah menggantikan satu: `comparison_service` (`marketplaces.py:70`) untuk pelanggan, `sumber_marketplace` (`:82`) untuk admin. Properti `service.sources` dihapus, jadi pembanding harga tidak lagi mempublikasikan jalur tulis. Bukti paling langsung: tes `test_fake_satisfies_only_the_read_contract` (`tests/test_isp_kontrak_marketplace.py:41`) — class yang hanya menulis `list_for_book` sah sebagai `BacaSumberMarketplace` dan **tidak** bisa dipakai di tempat yang meminta `KelolaSumberMarketplace`. Sebelum refactor, fake seperti itu mustahil karena enam method wajib ditulis.

**Gambar:** `presentasi/gambar/isp_03_kontrak_sumber.png` (sumber: `backend/app/services/base.py`, baris 271–295) dan `presentasi/gambar/isp_04_kontrak_harga.png` (sumber: `backend/app/services/base.py`, baris 335–353) dan `presentasi/gambar/isp_05_dependency.png` (sumber: `backend/app/api/v1/marketplaces.py`, baris 70–94)

---

### Baris tabel SOLID

| I - Interface Segregation | `BacaSumberMarketplace` / `KelolaSumberMarketplace` · `backend/app/services/base.py` | Pembaca sumber dan pengelola sumber bergantung pada kontrak sempit masing-masing, bukan satu ABC enam method. |
