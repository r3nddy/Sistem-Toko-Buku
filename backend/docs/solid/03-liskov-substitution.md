# L — Liskov Substitution Principle

**Dua repository sama-sama punya `ambil`. Apakah pemanggil aman menukarnya?** Belum tentu. LSP menuntut pengganti menjaga **perilaku yang dijanjikan**: hasil, kondisi kegagalan, dan efek yang diandalkan pemanggil. Dua loket pencarian arsip belum tentu setara jika satu memberi jawaban “tidak ada”, sedangkan yang lain menghentikan proses dengan error.

[`tests/test_kontrak_tabel.py` — isi `test_repository_dapat_diganti`](../../tests/test_kontrak_tabel.py)

```python
for layanan in (CategoryService, PromoService):
    repo = create_autospec(RepositoriTabel, instance=True, spec_set=True)
    repo.ambil.return_value = None
    assert layanan(repo).get_by_id("kosong") is None
    repo.ambil.assert_called_once_with(layanan.COLUMNS, "kosong")
```

**Yang berubah:** repository produksi diganti objek uji. **Yang tetap:** ketika `ambil` menjawab `None`, kedua service meneruskan hasil tersebut dan memakai kolom serta ID yang diharapkan. Perhatikan bahwa test **mengatur** hasil `None`, bukan menemukannya lewat query nyata.

**Batas di kode:** [`RepositoriPromo.ambil` dan `RepositoriKategori.ambil`](../../app/services/repositori_tabel.py) berbeda saat baris kosong. Promo memeriksa daftar hasil dan mengembalikan `None`; kategori memakai `.single()`, yang dapat menghasilkan error PostgREST. Kontrak abstrak menyebut semantik tiap tabel. Jadi pemanggil umum tidak boleh menganggap semua adapter menjanjikan `None` untuk ID hilang. Type hint `Baris | None` juga tidak melarang exception.

**Untuk presentasi:** “Nama method membuktikan kita bisa memanggilnya; kontrak perilaku menentukan apakah kita aman menggantinya.”

**Latihan:** test apa yang masih dibutuhkan jika tim sepakat bahwa ID hilang harus selalu menghasilkan `None`? **Kunci:** uji kedua adapter dengan hasil query nol baris, tanpa mengatur `ambil` agar langsung menjawab `None`. Uji gangguan DB terpisah agar tidak disamarkan sebagai data hilang.

[Sebelumnya: OCP](02-open-closed.md) · [Panduan utama](../OOP_SOLID_FASTAPI.md) · [Berikutnya: ISP](04-interface-segregation.md)
