# S — Single Responsibility Principle

**Jika kategori harus diurutkan dari Z ke A, siapa yang perlu berubah?** `CategoryService` menentukan urutan; repository hanya menerapkannya. Router tetap mengirim daftar kategori.

SRP memisahkan **alasan untuk berubah**. Bayangkan pustakawan menentukan susunan buku, sedangkan petugas rak menjalankan instruksinya. Mengubah kebijakan urutan tidak mengharuskan petugas mempelajari prosedur baru.

### Telusuri keputusan urutan

[`app/services/category_service.py` — `CategoryService._order_clause`](../../app/services/category_service.py)

```python
def _order_clause(self) -> tuple[str, bool]:
    """Kategori diurutkan menurut nama, menaik."""
    return ("name", False)
```

`False` berarti *bukan* urutan menurun. [`SupabaseTableService.get_all`](../../app/services/base.py) meneruskan kolom dan arah ke [`RepositoriSupabase.daftar`](../../app/services/repositori_tabel.py). Di sanalah keduanya menjadi argumen query PostgREST. Repository tahu **cara mengurutkan**, bukan **mengapa kategori diurutkan menurut nama**.

| Perubahan | Lokasi yang diperiksa lebih dulu | Yang tetap |
|---|---|---|
| Nama kategori dari Z ke A | `_order_clause` kategori | Query umum dan format HTTP |
| Cara SDK menyatakan arah urutan | `RepositoriSupabase.daftar` | Kebijakan urutan kategori |

**Batas:** SRP bukan “satu method per class”. Memecah penentuan kolom dan arah menjadi dua class tidak membantu: keduanya menyatakan satu keputusan urutan.

**Untuk presentasi:** “Cari pihak yang menentukan urutan, lalu bedakan dari pihak yang menjalankannya.”

**Latihan:** apakah membalik urutan di router setelah hasil diterima setara secara desain? **Kunci:** hasilnya bisa terlihat sama, tetapi kebijakan urutan kini tersebar. Pemanggil service lain tetap menerima urutan lama.

[Panduan utama](../OOP_SOLID_FASTAPI.md) · [Studi kasus: kode lengkap sebelum/sesudah](srp-studi-kasus.md) · [Berikutnya: OCP](02-open-closed.md)
