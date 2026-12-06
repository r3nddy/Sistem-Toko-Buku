# Laporan Singkat — SRP pada `PaymentService`

## 1. Tanggung jawab yang dipisahkan (sebelum → sesudah)

| Tanggung jawab | Sebelum (commit `a490243^`) | Sesudah |
|---|---|---|
| Query PostgREST `orders`/`payments`/`payment_proofs` | `PaymentService._order`, `_payment_of_order`, `_payment`, `_order_total`, `_proofs`, `_proofs_for`, `_current_pending_proof`, `_update_payment_decision` (baris 125–139, 168–196, 510–566) | `PaymentRepository` (`payment_repository.py`) |
| Penulisan audit log | `PaymentService._audit` inline `insert("payment_audit_logs")` (baris 141–164) | `PaymentAuditLog.record` (`payment_repository.py:245`) |
| Bentuk respons admin | loop `PaymentAdminListItem` di `list_for_admin` (236–257), `serialize_order` + `PaymentDetailRead` di `get_for_admin` (272–295) | `PaymentPresenter.admin_list_item` / `payment_detail` (`payment_views.py:74,119`) |
| Petakan error DB → HTTP | `_update_payment_decision` melempar `PaymentError` 503 (559–565) | `PaymentService._decide` (388–391); repository membiarkan `APIError` naik |
| Penyimpanan berkas bukti | sudah terpisah sejak awal | `PaymentProofStorage` (`payment_storage.py`) — tidak berubah |

Ukuran: `payment_service.py` 569 → 404 baris; total empat modul 918 baris (repository dan presenter dipisah, bukan ditambah).

## 2. Bagian bertanda [PERLU DICEK]

Tidak ada item yang perlu dicek untuk klaim "masalah kode awal": semua bukti berasal dari `git show a490243^:backend/app/services/payment_service.py` (569 baris), bukan dari pola yang ditebak.

Status tes (diverifikasi 2026-12-06):

- `uv run --project backend python -m pytest backend/tests/test_payments.py -q` → **22 passed**.
- Seluruh suite `backend/tests` → **578 passed, 2 failed**. Dua kegagalan ada di `tests/test_orders.py` (`test_get_order_detail_rejects_another_users_order`, `test_get_order_detail_allows_admin_to_read_any_order`) — di luar modul pembayaran. [PERLU DICEK] bila ingin diklaim "suite hijau"; untuk slide cukup sebut 22 tes pembayaran lulus.

## 3. Class lain yang masih melanggar SRP

| Lokasi | Pelanggaran |
|---|---|
| `PaymentService.list_for_admin` (`payment_service.py:187–198`) | Filter `search` + potong halaman dilakukan di memori, padahal `PaymentRepository.list_admin_page` juga memotong halaman saat tanpa `search`. Dua tempat tahu soal paginasi. |
| `PaymentService.submit_proof` (`payment_service.py:251`) | Menyusun `storage_path` (`f"orders/{order_id}/{uuid4().hex}.{ext}"`) — penamaan berkas adalah urusan `PaymentProofStorage`, bukan aturan bisnis. |
| `PaymentService` (`payment_service.py:43, 280–293, 388–391`) | Masih mengimpor `APIError` dan mencocokkan string `"42703"`/`"23505"` — layer bisnis tahu kode error PostgREST. Idealnya repository menerjemahkan ke error domain sendiri. |
| `PaymentRepository.list_admin_page` (`payment_repository.py:154–162`) | Memetakan kosakata API (`paid`, `rejected`) ke kolom DB — pemetaan status seharusnya tinggal di `payment_views.py` (komentar modul itu sendiri mengklaim begitu). |
| `ai_review_service.py` (464 baris) | Satu modul memuat `ReviewRequest`, `InMemoryReviewCache`, `RuleBasedReviewProvider`, `OpenRouterReviewProvider`, `AiReviewService`, `build_review_service`, dan `_generate_rule_based_review` — cache, provider, orkestrasi, dan factory dalam satu file. Per class masih satu peran, tetapi modulnya jelas multi-tanggung-jawab. |
| `order_service.py` — `OrderService` (285 baris) | `create`, `get_list`, `get_by_id`, `update_status`, `expire_overdue_orders` dalam satu class; akses tabel dan aturan status bercampur (bandingkan dengan pola pembayaran yang sudah dipecah). |
| `base.py` (354 baris) | Menampung `SupabaseTableService`, `BookRepository`, `ReportService`, `BacaSumberMarketplace`, `KelolaSumberMarketplace`, `BacaSnapshotHarga` — banyak kontrak berbeda dalam satu modul "base". |
