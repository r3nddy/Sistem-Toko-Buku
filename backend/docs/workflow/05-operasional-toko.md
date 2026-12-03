# 05 · Operasional toko

**Apakah setiap aksi admin mengubah data?** Bandingkan tiga tujuan berikut.

- **Membaca ringkasan.** [get_dashboard_summary](../../app/api/v1/dashboard.py) memerlukan `require_admin`, lalu [get_summary](../../app/services/dashboard_service.py) menyediakan data `DashboardKpi`. Membaca ringkasan tidak menyesuaikan stok.
- **Melihat riwayat stok.** [list_stock_movements](../../app/api/v1/inventory.py) meneruskan filter produk dan paginasi ke [get_movements](../../app/services/inventory_service.py). Respons membawa daftar pergerakan dan metadata halaman. Penyesuaian stok punya endpoint sendiri.
- **Mengunggah sampul.** [upload_product_cover](../../app/api/v1/uploads.py) membaca byte, lalu [UploadService.store_product_image](../../app/services/upload_service.py) memeriksa isi dan ukuran, membuat path unik, dan menyimpan berkas ke bucket produk. Respons memuat path dan URL publik, bukan record buku baru. Terlalu besar menghasilkan 413; format yang ditolak menghasilkan 415.

**Bukti:** [test dashboard](../../tests/test_dashboard.py). Untuk demo upload, tunjukkan urutan validasi sebelum storage; tidak perlu menulis ke bucket nyata.

**Ringkasan lisan:** “Dashboard menyajikan angka, inventaris mencatat perubahan barang, sedangkan upload menyimpan berkas. Ketiganya untuk admin, tetapi efeknya berbeda.”

**Uji:** apakah URL sampul membuktikan buku sudah dibuat? Tidak; hasil upload hanya menunjukkan lokasi berkas.

[Kembali ke panduan](README.md)

## Referensi endpoint

| Method dan path | Handler |
|---|---|
| `GET /api/v1/inventory/movements` | [`list_stock_movements`](../../app/api/v1/inventory.py) |
| `GET /api/v1/inventory/low-stock` | [`get_low_stock_products`](../../app/api/v1/inventory.py) |
| `POST /api/v1/inventory/adjust` | [`adjust_stock`](../../app/api/v1/inventory.py) |
| `GET /api/v1/dashboard/summary` | [`get_dashboard_summary`](../../app/api/v1/dashboard.py) |
| `GET /api/v1/dashboard/sales-chart` | [`get_sales_chart`](../../app/api/v1/dashboard.py) |
| `GET /api/v1/dashboard/categories-chart` | [`get_category_chart`](../../app/api/v1/dashboard.py) |
| `GET /api/v1/dashboard/reports/monthly` | [`get_monthly_reports`](../../app/api/v1/dashboard.py) |
| `POST /api/v1/uploads/product-image` | [`upload_product_cover`](../../app/api/v1/uploads.py) |
