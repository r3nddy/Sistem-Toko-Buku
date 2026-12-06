# Slide LSP — Readr

### Slide L-1 — Penerapan LSP pada `LayananTabel`

**PRINSIP UTAMA (PENERAPAN LSP: `LayananTabel.update` / `delete`)**

**POIN 1 (KONSEP & MASALAH)**
LSP: jika kode bekerja dengan tipe induk, setiap implementasi harus bisa dipasang tanpa membuat pemanggil kaget — tidak melempar error yang tidak dijanjikan, tidak sukses diam-diam, tidak mengembalikan bentuk berbeda. Titik ujinya: kalau A ditukar dengan B, apakah pemanggil perlu `isinstance` atau `try/except` tambahan? Sebelum refactor (`844dcd0^`), `CategoryService.update` di `backend/app/services/category_service.py` langsung menulis tanpa memeriksa ID: ID yang tidak ada membuat `.data[0]` melempar `IndexError` (bukan 404), dan `delete` tidak di-override sama sekali sehingga hapus ID palsu **sukses diam-diam**. `PromoService` untuk kasus yang sama melempar `PromoNotFound` (404).

**POIN 2 (SOLUSI REFACTORING)**
Postcondition ditulis di kontrak `LayananTabel` (`kontrak_tabel.py`): ID tidak ada → `EntriTidakDitemukan`, sebelum ada tulisan apa pun. `CategoryService.update` kini memanggil `_pastikan_ada(identitas)` lebih dulu, dan `_before_delete` (hook induk, sama seperti promo) menegakkan aturan yang sama untuk `delete`. Parameter ID diseragamkan menjadi `identitas` di kedua implementasi, sehingga substitusi by-keyword juga bekerja. Router kategori ikut disederhanakan sekali di commit yang sama — pemeriksaan `get_by_id` di router pindah ke `update_checked`/`delete_checked` — sehingga router tidak lagi memegang aturan 404 sendiri.

**Gambar:** `presentasi/gambar/lsp_01_kode_lama.png` (sumber: `category_service.py` @ `844dcd0^`, baris 48–64) dan `presentasi/gambar/lsp_02_kontrak.png` (sumber: `backend/app/services/kontrak_tabel.py`, baris 22–36)

---

### Slide L-2 — Dua Implementasi, Satu Perilaku

**POIN 1 (PEMBAGIAN PERAN)**
- `LayananTabel` (`kontrak_tabel.py`): mendefinisikan *janji* `update`/`delete`, termasuk perilaku untuk ID yang tidak ada. Tidak tahu Supabase, tidak tahu HTTP.
- `CategoryService` (`category_service.py:50,67`): memenuhi janji lewat `_pastikan_ada` + hook `_before_delete`. Ia tetap berbeda detail — `None` berarti "jangan ubah", sedangkan promo memakai `exclude_unset` — tetapi janji kontraknya sama.
- `PromoService` (`promo_service.py:113,136`): sudah memenuhi janji sejak awal lewat `PromoNotFound`, subclass `EntriTidakDitemukan`, jadi tidak perlu diubah.

**POIN 2 (ALASAN & DAMPAK KE KODE)**
Kode yang memegang `LayananTabel` sekarang bisa menukar kedua implementasi tanpa `if`/`try` tambahan: ID tidak ada selalu jadi 404, `delete` tidak pernah "sukses" untuk baris yang tidak ada. Bukti paling langsung ada di tes parametrik `test_missing_row_write_raises_the_same_for_every_service` (`backend/tests/test_repositori_lsp.py:66–86`) yang menjalankan satu tes untuk `CategoryService` **dan** `PromoService` × `update`/`delete`. Ada juga tes signature (`:100–112`) yang mengunci nama parameter, karena postcondition bisa benar padahal pemanggilan by-keyword tetap gagal.

**Gambar:** `presentasi/gambar/lsp_03_category_update.png` (sumber: `backend/app/services/category_service.py`, baris 50–69) dan `presentasi/gambar/lsp_04_promo_update.png` (sumber: `backend/app/services/promo_service.py`, baris 113–137)

**Gambar bukti tes:** `presentasi/gambar/lsp_05_tes_parametrik.png` (sumber: `backend/tests/test_repositori_lsp.py`, baris 66–86)

---

### Baris tabel SOLID

| L - Liskov Substitution | `LayananTabel` · `backend/app/services/kontrak_tabel.py` | `CategoryService` dan `PromoService` bisa saling ditukar di kontrak yang sama: ID tidak ada selalu 404, tanpa tulisan dan tanpa `isinstance`. |
