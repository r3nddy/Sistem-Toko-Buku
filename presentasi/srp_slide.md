# Slide SRP — Readr

### Slide S-1 — Penerapan SRP pada `PaymentService`

**PRINSIP UTAMA (PENERAPAN SRP: `PaymentService`)**

**POIN 1 (KONSEP & MASALAH)**
SRP: satu class hanya punya satu tanggung jawab utama dan satu alasan untuk berubah. Sebelum refactor, `PaymentService` di `backend/app/services/payment_service.py` (569 baris) mengerjakan empat hal sekaligus: aturan bisnis pembayaran, query PostgREST ke `payments`/`payment_proofs`/`orders`, penulisan audit log, dan pembentukan respons admin. Contoh nyata: `list_for_admin` (baris 236–257 versi lama) mengambil baris dari DB, menyusun `PaymentAdminListItem`, dan memetakan status dalam satu method.

**POIN 2 (SOLUSI REFACTORING)**
Tanggung jawab dipindahkan ke class masing-masing: `PaymentRepository` (`order`, `payment`, `proofs`, `update_decision`, `mark_pending_proof`) untuk akses tabel, `PaymentAuditLog.record` untuk jejak audit, `PaymentPresenter` (`admin_list_item`, `payment_detail`) untuk bentuk respons, `PaymentProofStorage` (`upload`, `signed_urls`, `remove`) untuk berkas bukti. `PaymentService` tinggal aturan bisnis: kepemilikan pesanan, urutan status, keputusan admin. Keempatnya disuntikkan lewat `__init__`, jadi method publik tidak berubah dan router tidak disentuh.

**Gambar:** `presentasi/gambar/srp_01_payment_service.png` (sumber: `backend/app/services/payment_service.py`, baris 99–100 dan 107–128; baris 101–106 dilewati, ditandai `# ...`)

---

### Slide S-2 — Pemisahan Tanggung Jawab di Backend

**POIN 1 (PEMBAGIAN PERAN)**
- `PaymentService`: fokus pada aturan bisnis pembayaran — siapa pemilik pesanan, kapan bukti boleh diunggah, kapan approve/reject sah. Ia tidak lagi menulis rantai query PostgREST.
- `PaymentRepository` + `PaymentAuditLog` (`backend/app/services/payment_repository.py`): fokus pada baca/tulis tabel dan audit. Tidak tahu aturan bisnis, tidak melempar status HTTP; `APIError` dibiarkan naik agar service memutuskan artinya.
- `PaymentPresenter` (`backend/app/services/payment_views.py`): fokus pada bentuk respons dan pemetaan status DB ke kosakata API. Tidak melakukan query dan tidak menyimpan data.

**POIN 2 (ALASAN & DAMPAK KE KODE)**
Setiap perubahan punya satu titik sentuh: menambah kolom respons cukup mengubah `payment_views.py`; mengganti nama atau tipe kolom tabel cukup mengubah `payment_repository.py`. Dampaknya: aturan bisnis bisa diuji dengan `PaymentRepository` palsu tanpa meniru rantai PostgREST, `status_view` diuji tanpa mock karena murni, dan perubahan skema tidak bisa lagi diam-diam merusak aturan approve/reject. 22 tes di `backend/tests/test_payments.py` lulus tanpa diubah karena tanda tangan method publik tetap sama.

**Gambar:** `presentasi/gambar/srp_02_payment_repository.png` (sumber: `backend/app/services/payment_repository.py`, baris 31–53) dan `presentasi/gambar/srp_03_payment_presenter.png` (sumber: `backend/app/services/payment_views.py`, baris 71–93)

**Gambar pendukung (masalah lama):** `presentasi/gambar/srp_04_kode_lama.png` (sumber: `payment_service.py` @ `a490243^`, baris 236–257)

---

### Baris tabel SOLID

| S - Single Responsibility | `PaymentService` · `backend/app/services/payment_service.py` | Memisahkan aturan bisnis pembayaran dari akses tabel, audit, bentuk respons, dan penyimpanan berkas ke class tersendiri. |
