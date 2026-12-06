# Laporan Singkat — OCP pada `adjust_stock`

## 1. Bagian yang berubah (sebelum → sesudah)

| Bagian `adjust_stock` lama (`86fc5e6^`, 111 baris) | Menjadi | File |
|---|---|---|
| `if/elif/else` pemilihan rumus (baris 85–89) | `AturanPergerakanStok` + `Restok`, `Retur`, `Penjualan`, `Penyesuaian` | `stok_views.py:24,52,61,70,79` |
| Titik pemilihan jenis | `ATURAN_PERGERAKAN` + `aturan_untuk()` | `stok_views.py:90,99` |
| `raise ValueError(...)` | `InventoryError` + 3 subclass | `inventory_errors.py` |
| `stock_before`/`stock_after`/cek negatif/dict hasil | `StokProduk.terapkan()` + `ke_dict()` | `inventory_stok.py:18` |
| `.table("books").select(...)`/`.update(...)` | `RepositoriBuku` + `RepositoriBukuSupabase` | `inventory_repository.py:18,32` |
| `InventoryService` satu class, 3 method | 3 kontrak ABC + 3 service + facade | `inventory_service.py:61–253` |

Ukuran: `inventory_service.py` 111 → 269 baris, tetapi tanggung jawabnya dibagi ke 5 modul (total 560 baris). Pertambahan ada di abstraksi (kontrak, error, entitas, repository), bukan di logika bisnis.

**Bukti hilangnya cabang:** `grep -n "if payload.type\|elif" backend/app/services/inventory_service.py` → tidak ada hasil. Perbandingan versi lama ada di baris 85–89 (`git show 86fc5e6^:backend/app/services/inventory_service.py`).

## 2. Bagian bertanda [PERLU DICEK]

- Tidak ada klaim yang mengandalkan pola tebakan: kode lama diambil langsung dari `git show 86fc5e6^:backend/app/services/inventory_service.py`, kode baru dari file saat ini.
- **Tes sudah dijalankan** (2026-12-06): `uv run --project backend python -m pytest backend/tests/test_inventory.py -q` → **16 passed**. Seluruh suite `backend/tests` → **578 passed, 2 failed**, keduanya di `tests/test_orders.py` (di luar inventori). Dokumen `backend/docs/solid/OCP_INVENTORY_STOCK_MOVEMENT.md` menyebut "555 lulus, 6 gagal di test_marketplaces.py" — angka itu **basi**; kondisi sekarang 2 gagal di `test_orders.py`. [PERLU DICEK] bila dokumen itu dipakai lagi.
- `test_new_type_can_be_registered_without_touching_adjust_stock` memakai `monkeypatch.setitem` pada `ATURAN_PERGERAKAN`, bukan mendaftarkan class sungguhan. Itu bukti yang sah untuk OCP, tetapi bukan bukti bahwa `StockMovementType` di `app/schemas/inventory.py` sudah menerima jenis baru lewat API — jenis baru tetap perlu ditambahkan di sana.

## 3. Class lain yang masih melanggar OCP

| Lokasi | Pelanggaran |
|---|---|
| `OrderService.update_status` (`order_service.py:236–284`) | Percabangan efek samping per status: `if new_status == "cancelled" and old_status != "cancelled"` (kembalikan stok) dan `if new_status == "completed" ... elif new_status == "cancelled"` (poin reward). Status baru yang butuh efek samping berarti mengedit method ini lagi. Kandidat kuat untuk pola yang sama: satu class efek-samping per status. |
| `PaymentRepository.list_admin_page` (`payment_repository.py:154–159`) | `if status_filter in (...)` / `elif` memetakan kosakata API ke kolom DB — cabang baru per status turunan. |
| `PaymentService._decide` (`payment_service.py:365–401`) | `approve`/`reject` mengirim dict perubahan masing-masing; jenis keputusan baru (mis. `refund`) menambah method dan menyalin struktur. Belum tentu perlu dipecah — dua varian masih wajar. |
