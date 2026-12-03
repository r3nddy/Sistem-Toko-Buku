# 02 · Request pertama: daftar kategori

**Pertanyaan pembaca:** dari mana daftar kategori yang tampil di layar berasal?

1. `GET /api/v1/categories` memilih [list_categories](../../app/api/v1/categories.py). Tidak perlu login. Prefix `/api/v1` berasal dari aplikasi; `/categories` dari router.
2. Parameter `service: CategorySvc` menunjuk [get_category_service](../../app/api/deps.py). FastAPI menyiapkan objek sebelum handler memanggil `service.get_all()`.
3. [SupabaseTableService.get_all](../../app/services/base.py) meminta [CategoryService._order_clause](../../app/services/category_service.py): `("name", False)` berarti urut nama menaik.
4. [RepositoriSupabase.daftar](../../app/services/repositori_tabel.py) menjalankan `select`, `order`, dan `execute` melalui PostgREST. Service menjalankan `_serialize` untuk setiap baris.
5. Kembali ke router: `ApiResponse[list[CategoryResponse]]` menentukan bentuk respons. Tabel kosong tetap sukses dengan `data=[]`. Jangan samakan dengan detail ID hilang: repository kategori memakai `.single()` yang dapat melempar error.

**Bandingkan:** [list_books](../../app/api/v1/books.py) memakai `OrmBookRepository.list_page` dengan session async, lalu beralih ke REST pada `DB_UNREACHABLE`. Hasilnya `BookPage`. [Daftar promo](../../app/api/v1/promos.py) mensyaratkan admin karena hasilnya termasuk promo terjadwal dan nonaktif.

**Bukti:** [respons kategori](../../tests/test_category_response.py), [kontrak repository](../../tests/test_kontrak_tabel.py), [buku](../../tests/test_books.py).

**Ringkasan lisan:** “Router tahu bentuk respons. Service tahu urutan yang dibutuhkan. Repository tahu cara menjalankan query. Ketiganya tidak harus tahu pekerjaan satu sama lain.”

**Uji:** jika urutan kategori dibalik, apakah router perlu berubah? Tidak; keputusan urutan ada di `_order_clause`.

[Kembali ke panduan](README.md)

## Referensi endpoint

| Method dan path | Handler |
|---|---|
| `GET /api/v1/books` | [`list_books`](../../app/api/v1/books.py) |
| `POST /api/v1/books` | [`create_book`](../../app/api/v1/books.py) |
| `GET /api/v1/books/{book_id}` | [`read_book`](../../app/api/v1/books.py) |
| `PATCH /api/v1/books/{book_id}` | [`update_book`](../../app/api/v1/books.py) |
| `PUT /api/v1/books/{book_id}` | [`update_book`](../../app/api/v1/books.py) |
| `DELETE /api/v1/books/{book_id}` | [`delete_book`](../../app/api/v1/books.py) |
| `POST /api/v1/books/{book_id}/ai-review` | [`get_ai_book_review`](../../app/api/v1/books.py) |
| `GET /api/v1/categories` | [`list_categories`](../../app/api/v1/categories.py) |
| `POST /api/v1/categories` | [`create_category`](../../app/api/v1/categories.py) |
| `GET /api/v1/categories/{category_id}` | [`get_category`](../../app/api/v1/categories.py) |
| `PUT /api/v1/categories/{category_id}` | [`update_category`](../../app/api/v1/categories.py) |
| `DELETE /api/v1/categories/{category_id}` | [`delete_category`](../../app/api/v1/categories.py) |
| `GET /api/v1/promos` | [`list_promos`](../../app/api/v1/promos.py) |
| `POST /api/v1/promos` | [`create_promo`](../../app/api/v1/promos.py) |
| `PATCH /api/v1/promos/{promo_id}` | [`update_promo`](../../app/api/v1/promos.py) |
| `DELETE /api/v1/promos/{promo_id}` | [`delete_promo`](../../app/api/v1/promos.py) |
