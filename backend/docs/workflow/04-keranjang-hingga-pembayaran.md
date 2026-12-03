# 04 · Dari keranjang sampai pembayaran

**Ini urutan tindakan pengguna, bukan satu rantai fungsi.** Membaca keranjang tidak otomatis membuat pesanan atau memproses pembayaran.

| Tahap | Pemanggilan dan perubahan |
|---|---|
| Baca keranjang | [get_cart](../../app/api/v1/cart.py) memberikan `current_user.id` ke `service.get`. Harga dan stok terkini dibaca dari buku. Gagal memuat dengan `SERVICE_ERRORS` dipetakan ke 400. |
| Pilih ongkir | [list_shipping_options](../../app/api/v1/orders.py) menyajikan tarif dari `SHIPPING_OPTIONS`. Ini request baca, bukan pembuatan order. |
| Buat pesanan | Ikuti handler pembuatan ke [OrderService.create](../../app/services/order_service.py). Bedakan [aturan order](../../app/services/order_rules.py), [operasi stok](../../app/services/order_stock.py), dan [penyusunan respons](../../app/services/order_views.py). |
| Cek pembayaran | `GET /api/v1/orders/{order_id}/payment`: [get_order_payment](../../app/api/v1/payments.py) memberikan ID order **dan ID pemilik** ke [get_for_owner](../../app/services/payment_service.py) lewat `asyncio.to_thread`. Hasilnya instruksi, status, dan bukti terakhir; `PaymentError` diterjemahkan ke HTTP. |
| Tinjau bukti | Pelanggan mengirim bukti. Admin menyetujui atau menolak lewat request lain. [Penyimpanan bukti](../../app/services/payment_storage.py) berbeda dari keputusan `approve` atau `reject`. |

**Bukti:** [keranjang](../../tests/test_cart.py), [order](../../tests/test_orders.py), [pembayaran](../../tests/test_payments.py). Gunakan test untuk mendemonstrasikan perubahan status tanpa transaksi nyata.

**Ringkasan lisan:** “Keranjang mencatat keinginan membeli, order mencatat pesanan, dan pembayaran mencatat bukti serta keputusan.”

**Uji:** mengapa ID order saja tidak cukup untuk membaca pembayaran pelanggan? Karena layanan juga harus membatasi data menurut pemilik.

[Kembali ke panduan](README.md)

## Referensi endpoint

| Method dan path | Handler |
|---|---|
| `GET /api/v1/orders` | [`list_orders`](../../app/api/v1/orders.py) |
| `POST /api/v1/orders` | [`create_order`](../../app/api/v1/orders.py) |
| `GET /api/v1/orders/{order_id}` | [`get_order_detail`](../../app/api/v1/orders.py) |
| `POST /api/v1/orders/expire-overdue` | [`expire_overdue_orders`](../../app/api/v1/orders.py) |
| `PATCH /api/v1/orders/{order_id}/status` | [`update_order_status`](../../app/api/v1/orders.py) |
| `GET /api/v1/shipping-options` | [`list_shipping_options`](../../app/api/v1/orders.py) |
| `GET /api/v1/cart` | [`get_cart`](../../app/api/v1/cart.py) |
| `DELETE /api/v1/cart` | [`clear_cart`](../../app/api/v1/cart.py) |
| `POST /api/v1/cart/items` | [`add_cart_item`](../../app/api/v1/cart.py) |
| `PATCH /api/v1/cart/items/{item_id}` | [`update_cart_item`](../../app/api/v1/cart.py) |
| `DELETE /api/v1/cart/items/{item_id}` | [`remove_cart_item`](../../app/api/v1/cart.py) |
| `POST /api/v1/cart/merge` | [`merge_cart`](../../app/api/v1/cart.py) |
| `GET /api/v1/orders/{order_id}/payment` | [`get_order_payment`](../../app/api/v1/payments.py) |
| `GET /api/v1/orders/{order_id}/payment/proofs` | [`list_order_proofs`](../../app/api/v1/payments.py) |
| `POST /api/v1/orders/{order_id}/payment/proof` | [`submit_payment_proof`](../../app/api/v1/payments.py) |
| `GET /api/v1/admin/payments` | [`list_payments`](../../app/api/v1/payments.py) |
| `GET /api/v1/admin/payments/{payment_id}` | [`get_payment_detail`](../../app/api/v1/payments.py) |
| `POST /api/v1/admin/payments/{payment_id}/approve` | [`approve_payment`](../../app/api/v1/payments.py) |
| `POST /api/v1/admin/payments/{payment_id}/reject` | [`reject_payment`](../../app/api/v1/payments.py) |
