# D — Dependency Inversion Principle

**Router kategori perlu daftar kategori. Apakah ia juga harus tahu cara membuat klien Supabase?** Tidak. Router bergantung pada kontrak layanan; penyedia objek (*provider*) menangani pilihan implementasinya.

DIP mengatur **arah ketergantungan**: kode pemakai merujuk ke abstraksi, bukan ke detail penyimpanan. Seperti perangkat yang dibuat untuk spesifikasi stopkontak, router cukup mengetahui bentuk layanan yang dibutuhkan.

[`app/api/deps.py` — `CategorySvc`](../../app/api/deps.py)

```python
CategorySvc = Annotated[LayananKategori[CategoryCreate, CategoryUpdate], Depends(get_category_service)]
```

Baca alias ini dalam dua bagian:

1. `LayananKategori[CategoryCreate, CategoryUpdate]` menyatakan **apa yang dibutuhkan**. [`list_categories`](../../app/api/v1/categories.py) menerima `service: CategorySvc` lalu memanggil `service.get_all()` tanpa mengimpor repository. Ini sisi DIP.
2. `Depends(get_category_service)` memberi tahu FastAPI **cara memperoleh objek**. FastAPI menjalankan provider dan memberikan hasilnya kepada router. Ini *dependency injection* (DI), mekanisme untuk memasok dependensi.

**Yang bisa berubah:** implementasi yang dipilih provider. **Yang tetap:** kode router selama hasil dan perilaku layanan memenuhi kontrak. [Test kontrak provider](../../tests/test_kontrak_tabel.py) memeriksa bahwa provider kategori mengembalikan objek `LayananKategori`.

**Batas:** menyuntikkan objek tidak otomatis membuat desain memenuhi DIP. Jika router menerima klien Supabase lalu menyusun query sendiri, objeknya memang disuntikkan, tetapi router tetap bergantung pada API penyimpanan.

**Untuk presentasi:** “DIP menjawab ‘router tahu tentang apa?’, DI menjawab ‘siapa yang memberikan objeknya?’”

**Latihan:** jika provider memilih implementasi baru dan router tetap memanggil `get_all`, apa yang masih harus diuji? **Kunci:** perilaku yang diandalkan router, termasuk bentuk daftar, urutan kategori, dan hasil saat tabel kosong. Tipe yang tepat saja belum cukup.

[Sebelumnya: ISP](04-interface-segregation.md) · [Panduan utama](../OOP_SOLID_FASTAPI.md)
