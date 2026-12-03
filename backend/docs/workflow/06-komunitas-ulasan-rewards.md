# 06 · Komunitas, ulasan, dan rewards

**Mulai dari siapa yang melihat data.** Anggota grup, penulis ulasan, dan pengelola poin tidak selalu melihat hal yang sama.

1. [list_groups](../../app/api/v1/community.py) menerima pengguna, pencarian, kategori, filter `mine`, dan paginasi. Service memakai identitas itu untuk menampilkan grup publik dan grup privat yang diikuti. Router menerjemahkan `CommunityError`. Untuk alur berikutnya lihat [service anggota](../../app/services/community/member_service.py) atau [service pesan](../../app/services/community/message_service.py).
2. [list_reviews](../../app/api/v1/reviews.py) meminta `list_visible` untuk satu buku. Hasil memuat ulasan tayang dan rata-rata rating. Menulis ulasan tidak sama dengan memoderasinya; telusuri [ReviewService](../../app/services/review_service.py) untuk perubahan status.
3. [my_rewards](../../app/api/v1/rewards.py) meminta `get_me` untuk pelanggan, dengan ID buku opsional untuk akses spoiler. [Admin rewards](../../app/api/v1/admin_rewards.py) mengelola aturan dan penyesuaian lewat endpoint terpisah. Jangan menyimpulkan setiap pesan atau ulasan otomatis memberi poin; periksa aturan dan pemanggilnya.

**Bukti:** [komunitas](../../tests/test_community.py), [moderasi](../../tests/test_community_moderation.py), [ulasan](../../tests/test_reviews.py), [poin](../../tests/test_rewards.py).

**Ringkasan lisan:** “Untuk menjelaskan fitur sosial, tunjukkan siapa yang bertindak, status apa yang terlihat, lalu service yang membuat keputusan.”

**Uji:** apakah ulasan tersimpan otomatis terlihat di daftar buku? Tidak; daftar memakai aturan visibilitas, bukan semua baris.

[Kembali ke panduan](README.md)

## Referensi endpoint

| Method dan path | Handler |
|---|---|
| `GET /api/v1/community/groups` | [`list_groups`](../../app/api/v1/community.py) |
| `POST /api/v1/community/groups` | [`create_group`](../../app/api/v1/community.py) |
| `GET /api/v1/community/groups/{group_id}` | [`get_group`](../../app/api/v1/community.py) |
| `PATCH /api/v1/community/groups/{group_id}` | [`update_group`](../../app/api/v1/community.py) |
| `DELETE /api/v1/community/groups/{group_id}` | [`delete_group`](../../app/api/v1/community.py) |
| `POST /api/v1/community/groups/{group_id}/join` | [`join_group`](../../app/api/v1/community.py) |
| `POST /api/v1/community/groups/{group_id}/leave` | [`leave_group`](../../app/api/v1/community.py) |
| `GET /api/v1/community/groups/{group_id}/members` | [`list_members`](../../app/api/v1/community.py) |
| `POST /api/v1/community/groups/{group_id}/members` | [`add_member`](../../app/api/v1/community.py) |
| `GET /api/v1/community/groups/{group_id}/member-candidates` | [`search_member_candidates`](../../app/api/v1/community.py) |
| `PATCH /api/v1/community/groups/{group_id}/members/{user_id}` | [`update_member_role`](../../app/api/v1/community.py) |
| `DELETE /api/v1/community/groups/{group_id}/members/{user_id}` | [`remove_member`](../../app/api/v1/community.py) |
| `POST /api/v1/community/groups/{group_id}/transfer-owner` | [`transfer_owner`](../../app/api/v1/community.py) |
| `GET /api/v1/community/groups/{group_id}/messages` | [`list_messages`](../../app/api/v1/community.py) |
| `POST /api/v1/community/groups/{group_id}/messages` | [`send_message`](../../app/api/v1/community.py) |
| `DELETE /api/v1/community/groups/{group_id}/messages/{message_id}` | [`delete_message`](../../app/api/v1/community.py) |
| `POST /api/v1/community/groups/{group_id}/messages/{message_id}/moderate` | [`moderate_message`](../../app/api/v1/community.py) |
| `POST /api/v1/community/groups/{group_id}/messages/{message_id}/helpful` | [`mark_helpful`](../../app/api/v1/community.py) |
| `GET /api/v1/books/{book_id}/reviews` | [`list_reviews`](../../app/api/v1/reviews.py) |
| `POST /api/v1/books/{book_id}/reviews` | [`create_review`](../../app/api/v1/reviews.py) |
| `GET /api/v1/reviews/me` | [`list_my_reviews`](../../app/api/v1/reviews.py) |
| `PATCH /api/v1/reviews/{review_id}` | [`update_review`](../../app/api/v1/reviews.py) |
| `GET /api/v1/admin/reviews` | [`list_reviews_for_moderation`](../../app/api/v1/reviews.py) |
| `POST /api/v1/admin/reviews/{review_id}/moderate` | [`moderate_review`](../../app/api/v1/reviews.py) |
| `GET /api/v1/rewards/me` | [`my_rewards`](../../app/api/v1/rewards.py) |
| `GET /api/v1/rewards/transactions` | [`my_transactions`](../../app/api/v1/rewards.py) |
| `GET /api/v1/rewards/spoiler-access` | [`spoiler_access`](../../app/api/v1/rewards.py) |
| `GET /api/v1/admin/rewards/rules` | [`list_rules`](../../app/api/v1/admin_rewards.py) |
| `PATCH /api/v1/admin/rewards/rules` | [`update_rules`](../../app/api/v1/admin_rewards.py) |
| `POST /api/v1/admin/rewards/adjustments` | [`adjust_points`](../../app/api/v1/admin_rewards.py) |
| `POST /api/v1/admin/rewards/backfill` | [`backfill`](../../app/api/v1/admin_rewards.py) |
| `GET /api/v1/admin/rewards/reconcile` | [`reconcile`](../../app/api/v1/admin_rewards.py) |
| `GET /api/v1/admin/rewards/activities` | [`list_activities`](../../app/api/v1/admin_rewards.py) |
| `POST /api/v1/admin/rewards/ai/recover` | [`recover_stale_ai`](../../app/api/v1/admin_rewards.py) |
