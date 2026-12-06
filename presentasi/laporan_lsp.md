# Laporan Singkat — LSP pada `LayananTabel`

## 1. Bagian yang berubah (sebelum → sesudah)

| Aspek | Sebelum (`844dcd0^`) | Sesudah |
|---|---|---|
| `update` dengan ID tidak ada | `CategoryService` langsung `self._repositori.ubah(...)` → `RepositoriSupabase.ubah` memakai `.data[0]` → **`IndexError`** (jadi 400 "list index out of range") | `_pastikan_ada` → `EntriTidakDitemukan` (404), tanpa menulis |
| `delete` dengan ID tidak ada | `CategoryService` tidak override `_before_delete` → `DELETE` jalan, **sukses diam-diam** | `_before_delete` → `_pastikan_ada` → 404, tanpa menghapus |
| Patch kosong | `UPDATE` dikirim dengan `{}` | baris lama dikembalikan, tanpa query tulis |
| Hasil `update` | baris mentah, `_serialize` dilewati | lewat `_serialize` |
| Nama parameter ID | `row_id` (induk), `category_id`, `promo_id` | `identitas` di semua implementasi |
| Postcondition | tidak tertulis di kontrak | docstring `LayananTabel.update`/`delete` (`kontrak_tabel.py:22–36`) |
| `get_by_id` | `RepositoriKategori.ambil` pakai `.single()` → `APIError`; `RepositoriPromo.ambil` → `None` | satu implementasi di `RepositoriSupabase.ambil`, PGRST116 → `None` |
| Router kategori | memeriksa `get_by_id` lalu melempar 404 sendiri | memanggil `update_checked`/`delete_checked`, aturan 404 di service |

Tes terverifikasi (2026-12-06):
- `uv run --project backend python -m pytest backend/tests/test_repositori_lsp.py -q` → **19 passed**.
- Gabungan 7 file yang disebut dokumen (`test_repositori_lsp`, `test_category_rules`, `test_kontrak_tabel`, `test_oop_contracts`, `test_promos`, `test_api`, `test_category_response`) → **72 passed**, cocok dengan angka di `LSP_LAYANAN_TABEL.md`.

## 2. Bagian bertanda [PERLU DICEK]

- **Klaim "Router kategori dan promo tidak diubah" di `LSP_LAYANAN_TABEL.md` §2.5 tidak akurat.** Diff `844dcd0` mengubah `backend/app/api/v1/categories.py` (+5 −11): pemeriksaan `get_by_id` di router dihapus, diganti `update_checked`/`delete_checked`. Yang benar: router berubah **sekali** di commit itu, lalu tidak berubah lagi. Slide sudah memakai kalimat yang benar.
- **Klaim "`PromoService` sudah memenuhi kontrak ini tanpa perubahan"** hanya benar untuk perilaku; commit yang sama tetap mengubah `promo_service.py` (23 baris) untuk menyeragamkan nama parameter `identitas`. [PERLU DICEK] bila kalimat itu mau dipertahankan apa adanya.
- **`IndexError` vs `APIError` untuk ID tidak ada:** pada `844dcd0^`, `get_by_id` kategori sendiri sudah melempar `APIError` PGRST116 (karena `.single()`), sedangkan `update` melempar `IndexError` (karena `.data[0]`). Dokumen menyebut `IndexError` untuk `update` — benar; tetapi pembaca bisa salah mengira `get_by_id` mengembalikan `None` di versi lama. Itu tidak benar.
- **`LSP_LAYANAN_TABEL.md` §2.7 poin ketiga keliru:** dokumen menulis "implementasi konkretnya juga mewarisi `SupabaseTableService` yang bukan subclass `LayananTabel`". Diverifikasi di runtime: `issubclass(CategoryService, LayananTabel)` dan `issubclass(PromoService, LayananTabel)` keduanya `True`. Yang benar: keduanya **adalah** subclass `LayananTabel` (lewat `LayananKategori` untuk kategori, langsung untuk promo), jadi `isinstance` bekerja — tetapi ABC tetap tidak memeriksa perilaku, hanya keberadaan method.
- **Postcondition hanya ditegakkan tes, bukan tipe.** ABC memeriksa keberadaan method, bukan perilakunya. Implementasi baru yang mewarisi `SupabaseTableService` tidak otomatis menaati janji "ID tidak ada → 404"; ia harus didaftarkan manual ke tes parametrik.
- **`ubah` masih bisa `IndexError`** bila baris dihapus di antara `_pastikan_ada` dan `ubah` (dua query terpisah). Dokumen sudah menyebut ini di §2.7; belum diperbaiki.

## 3. Class lain yang masih melanggar LSP

| Lokasi | Pelanggaran |
|---|---|
| `SupabaseTableService.get_all` / `create` / `update` (`base.py:140–166`) | `create` melempar `ValueError` bila insert kosong, `update` tidak punya postcondition 404 sendiri (hanya `CategoryService`/`PromoService` yang menambahkannya). Implementasi CRUD baru yang mewarisi kerangka ini **tidak otomatis** memenuhi janji `LayananTabel` — persis lubang yang baru ditutup untuk dua service ini. |
| `PaymentService` vs `OrderService` untuk ID tidak ada | Keduanya memakai `PaymentError`/`ValueError` masing-masing, bukan satu error domain bersama. Selama tidak dipakai lewat kontrak yang sama, ini bukan pelanggaran; begitu ada kontrak bersama, perbedaannya akan menjadi pelanggaran. [PERLU DICEK] bila kontrak seperti itu direncanakan. |
| `RepositoriTabel.ubah` (`repositori_tabel.py:81`) | Mengembalikan `Baris` (bukan `Baris \| None`) dan mengindeks `.data[0]`. Kontrak `ambil` sudah "tidak ada → `None`", tetapi `ubah` belum mengikuti semantik yang sama. |
| `ReviewProvider` di `ai_review_service.py` | `generate` boleh mengembalikan `None` (provider melewati), dan `AiReviewService` menangani itu dengan iterasi. Ini sah karena kontraknya eksplisit, tetapi implementasi yang melempar exception akan menghentikan iterasi — perilaku berbeda dari yang dijanjikan kontrak. |
