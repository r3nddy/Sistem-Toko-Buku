# I — Interface Segregation Principle

**Mengapa `get_by_id` tidak diwajibkan oleh kontrak tabel umum?** Karena kemampuan yang dimiliki suatu service belum tentu perlu dijanjikan kepada semua pemakainya.

ISP meminta kita menyusun kontrak dari kebutuhan pemakai. Analoginya: kartu anggota perpustakaan perlu mendukung peminjaman, tetapi tidak harus memberi akses ke fungsi inventaris petugas.

[`app/services/kontrak_tabel.py` — `LayananKategori`](../../app/services/kontrak_tabel.py)

```python
class LayananKategori(LayananTabel[Buat, Ubah]):
    """ISP: hanya router kategori memerlukan pembacaan detail."""

    @abstractmethod
    def get_by_id(self, category_id: str) -> Baris | None:
        """Ambil detail satu kategori."""
```

- **Yang tetap:** `LayananTabel` menjanjikan `get_all`, `create`, `update`, dan `delete`. Pemakai kontrak umum tidak ditawari operasi detail.
- **Yang ditambahkan:** `LayananKategori` menjanjikan `get_by_id` untuk [router kategori](../../app/api/v1/categories.py). FastAPI memilih kontrak service melalui [deklarasi dependensi](../../app/api/deps.py).
- **Batas:** [service promo](../../app/services/promo_service.py) boleh memakai `get_by_id` secara internal. ISP membatasi apa yang perlu diketahui pemakai, bukan melarang method tambahan pada implementasi.

**Untuk presentasi:** “Baca interface dari kursi pemanggil: operasi apa yang benar-benar perlu dijanjikan kepadanya?”

**Latihan:** jika service promo membaca satu promo sebelum menghapusnya, apakah `get_by_id` harus naik ke kontrak umum? **Kunci:** tidak. Pemeriksaan internal tidak menambah kebutuhan router promo.

[Sebelumnya: LSP](03-liskov-substitution.md) · [Panduan utama](../OOP_SOLID_FASTAPI.md) · [Berikutnya: DIP](05-dependency-inversion.md)
