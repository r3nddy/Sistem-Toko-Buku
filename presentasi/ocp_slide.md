# Slide OCP — Readr

### Slide O-1 — Penerapan OCP pada `adjust_stock`

**PRINSIP UTAMA (PENERAPAN OCP: `AturanPergerakanStok`)**

**POIN 1 (KONSEP & MASALAH)**
OCP: class terbuka untuk ekstensi (class baru), tertutup untuk modifikasi (kode stabil tidak disentuh). Sebelum refactor, `InventoryService.adjust_stock` di `backend/app/services/inventory_service.py` (111 baris, commit `86fc5e6^`) memilih rumus stok lewat rantai `if payload.type in ("Restok", "Retur") / elif ... "Penjualan" / else`. Cabang `else` berarti "Penyesuaian" — yaitu stok diganti angka dari klien. Akibatnya salah ketik jenis apa pun diam-diam mengatur ulang stok, tanpa error, dan menambah jenis baru berarti mengedit method yang juga memegang query dan update tabel.

**POIN 2 (SOLUSI REFACTORING)**
Setiap jenis menjadi subclass `AturanPergerakanStok` (`stok_akhir`) di `backend/app/services/stok_views.py`: `Restok`, `Retur`, `Penjualan` mewarisi `PergerakanBerjumlah` yang hanya butuh `arah()`, sedangkan `Penyesuaian` menimpa `stok_akhir` langsung. Katalog `ATURAN_PERGERAKAN` memetakan `jenis` → instance, dan `aturan_untuk(jenis)` melempar `JenisPergerakanTidakDikenal` alih-alih jatuh ke `else`. `PenyesuaianStokService.adjust_stock` kini hanya memanggil `aturan_untuk(payload.type)` lalu `aturan.stok_akhir(...)`.

**Gambar:** `presentasi/gambar/ocp_01_kode_lama.png` (sumber: `inventory_service.py` @ `86fc5e6^`, baris 73–97) dan `presentasi/gambar/ocp_02_aturan_stok.png` (sumber: `backend/app/services/stok_views.py`, baris 24–49)

---

### Slide O-2 — Titik Ekstensi: Satu Class, Nol Cabang Baru

**POIN 1 (PEMBAGIAN PERAN)**
- `AturanPergerakanStok` (`stok_views.py`): kontrak rumus — satu method, `stok_akhir(stok_sebelum, jumlah)`. Tidak menyentuh database, tidak melempar status HTTP.
- `ATURAN_PERGERAKAN` + `aturan_untuk()` (`stok_views.py:90` dan `:99`): satu-satunya titik pemilihan jenis. `JENIS_PERGERAKAN` diturunkan dari katalog, jadi tidak ada dua daftar yang bisa berbeda.
- `PenyesuaianStokService.adjust_stock` (`inventory_service.py:172`): hanya orkestrasi — pilih aturan, baca lewat `RepositoriBuku`, hitung lewat `StokProduk.terapkan`, simpan. Tidak ada satu pun `if payload.type == ...`.

**POIN 2 (ALASAN & DAMPAK KE KODE)**
Menambah jenis baru = menambah class + satu entri di `ATURAN_PERGERAKAN`; `adjust_stock` tidak disentuh. Ini dibuktikan tes `test_new_type_can_be_registered_without_touching_adjust_stock` (`backend/tests/test_inventory.py:114`) yang menyisipkan `KoreksiOpname` ke katalog lalu memanggil `adjust_stock` yang sama. Dampak lain: `test_unknown_type_is_rejected_instead_of_falling_back_to_adjustment` (`:60`) mengunci hilangnya `else` permisif, sehingga salah ketik tidak pernah mengubah stok.

**Gambar:** `presentasi/gambar/ocp_03_katalog.png` (sumber: `backend/app/services/stok_views.py`, baris 79–96) dan `presentasi/gambar/ocp_04_adjust_stock.png` (sumber: `backend/app/services/inventory_service.py`, baris 172–198)

---

### Baris tabel SOLID

| O - Open/Closed | `AturanPergerakanStok` · `backend/app/services/stok_views.py` | Jenis pergerakan stok baru cukup ditambah sebagai subclass dan didaftarkan di `ATURAN_PERGERAKAN`, tanpa mengubah `adjust_stock`. |
