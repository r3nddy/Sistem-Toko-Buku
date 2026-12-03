# 07 · Marketplace dan dua fitur AI

**Bedakan keluarannya dahulu:** perbandingan harga menghasilkan penawaran, AI review menghasilkan ulasan buku, dan advisor menjawab satu giliran percakapan.

| Tujuan | Alur utama dan cabang penting |
|---|---|
| Bandingkan harga | [compare_marketplace_prices](../../app/api/v1/marketplaces.py) memerlukan user, membatasi refresh paksa, lalu mencari buku. Buku hilang menghasilkan 404. [Service pembanding](../../app/services/marketplace/service.py) mempertimbangkan cache; router melakukan commit setelah perbandingan. Tidak setiap GET memicu crawler. |
| Buat ulasan AI | [generate_review](../../app/api/v1/ai.py) mencari buku, lalu menjalankan `_run_generation` lewat thread dengan level spoiler dan kunci idempotensi. Pesan respons membedakan hasil baru dan hasil yang dipakai kembali. |
| Kirim pesan advisor | [Router chat](../../app/api/v1/book_advisor.py) memakai [AdvisorChatFlow.run](../../app/services/advisor/chat_flow.py). Jika AI aktif dan biaya positif, poin dipotong sebelum provider dipanggil. Saldo kurang menghentikan proses. Pada kegagalan yang ditangani, flow mengatur refund; `message_id` mengaitkan retry dengan tagihannya. |

**Bukti:** [marketplace](../../tests/test_marketplaces.py), [advisor](../../tests/test_book_advisor.py), [penagihan](../../tests/test_advisor_billing.py). Gunakan test lokal, bukan panggilan provider berbayar.

**Ringkasan lisan:** “Cache menentukan kapan perlu mengambil harga lagi. Idempotensi mencegah satu permintaan dianggap dua tindakan. Refund menangani pekerjaan berbayar yang gagal.”

**Uji:** jika saldo tidak cukup untuk chat berbayar, apakah provider sudah dipanggil? Belum; pemotongan yang ditolak terjadi lebih dahulu.

[Kembali ke panduan](README.md)

## Referensi endpoint

| Method dan path | Handler |
|---|---|
| `GET /api/v1/books/{book_id}/marketplace-prices` | [`compare_marketplace_prices`](../../app/api/v1/marketplaces.py) |
| `GET /api/v1/marketplaces` | [`list_marketplaces`](../../app/api/v1/marketplaces.py) |
| `POST /api/v1/books/{book_id}/marketplace-sources/seed` | [`seed_book_marketplace_sources`](../../app/api/v1/marketplaces.py) |
| `GET /api/v1/marketplace-sources` | [`list_marketplace_sources`](../../app/api/v1/marketplaces.py) |
| `POST /api/v1/marketplace-sources` | [`create_marketplace_source`](../../app/api/v1/marketplaces.py) |
| `PATCH /api/v1/marketplace-sources/{source_id}` | [`update_marketplace_source`](../../app/api/v1/marketplaces.py) |
| `DELETE /api/v1/marketplace-sources/{source_id}` | [`delete_marketplace_source`](../../app/api/v1/marketplaces.py) |
| `GET /api/v1/book-advisor/pricing` | [`advisor_pricing`](../../app/api/v1/book_advisor.py) |
| `POST /api/v1/book-advisor/chat` | [`chat`](../../app/api/v1/book_advisor.py) |
| `GET /api/v1/book-advisor/sessions/{session_id}/messages` | [`get_session_messages`](../../app/api/v1/book_advisor.py) |
| `GET /api/v1/book-advisor/preferences` | [`get_preferences`](../../app/api/v1/book_advisor.py) |
| `PATCH /api/v1/book-advisor/preferences` | [`update_preferences`](../../app/api/v1/book_advisor.py) |
| `POST /api/v1/book-advisor/feedback` | [`submit_feedback`](../../app/api/v1/book_advisor.py) |
| `POST /api/v1/ai/books/{book_id}/review` | [`generate_review`](../../app/api/v1/ai.py) |
| `GET /api/v1/ai/books/{book_id}/access` | [`review_access`](../../app/api/v1/ai.py) |
| `GET /api/v1/ai/reviews/{generation_id}` | [`get_review`](../../app/api/v1/ai.py) |
| `GET /api/v1/ai/reviews` | [`list_reviews`](../../app/api/v1/ai.py) |
