# Open/Closed Principle: menghapus kategori dan promo

## 1. Konsep dan masalah — sebelum refactoring

**Open/Closed Principle (OCP)** berarti perilaku baru bisa ditambahkan tanpa mengedit alur yang sudah stabil. Contoh di backend: kategori dan promo sama-sama bisa dihapus berdasarkan ID, tetapi khusus promo, service harus memastikan promo tersebut ada sebelum menghapusnya.

Berikut isi method `delete()` pada masing-masing class sebelum commit `cc8e67e` (revisi `cc8e67e^`):

**`CategoryService`** — `backend/app/services/category_service.py`

```python
    @staticmethod
    def delete(category_id: str) -> bool:
        supabase_admin.table("categories").delete().eq("id", category_id).execute()
        return True
```

**`PromoService`** — `backend/app/services/promo_service.py`

```python
    @staticmethod
    def delete(promo_id: str) -> None:
        if not PromoService.get_by_id(promo_id):
            raise PromoNotFound(f"Promo dengan ID {promo_id} tidak ditemukan.")
        supabase_admin.table("promos").delete().eq("id", promo_id).execute()
```

**Masalahnya:** untuk menambahkan satu pemeriksaan, `PromoService` juga harus memiliki implementasi hapus sendiri. Tidak ada tempat khusus untuk menambahkan aturan *sebelum hapus* tanpa menulis kembali operasi hapusnya.

## 2. Solusi refactoring — sesudah penerapan OCP

Class induk [`SupabaseTableService`](../../app/services/base.py#L157-L172) menentukan urutan sekali: **jalankan pemeriksaan, lalu hapus**. Method `_before_delete()` adalah *hook*: method yang sengaja disediakan agar subclass dapat menambahkan perilaku pada langkah tertentu. Berikut kedua method lengkap dari class induk:

```python
    def delete(self, row_id: str) -> None:
        """Hapus satu baris, setelah menjalankan hook `_before_delete()`."""
        self._before_delete(row_id)
        self._repositori.hapus(row_id)

    def _before_delete(self, row_id: str) -> None:
        """Dijalankan `delete()` sebelum baris dihapus. Default: tidak melakukan apa-apa."""
        return
```

*Docstring `delete()` diringkas; instruksi Python sama dengan sumber.*

[`CategoryService`](../../app/services/category_service.py) mewarisi kedua method tanpa menggantinya. [`PromoService`](../../app/services/promo_service.py#L145-L148) juga mewarisi `delete()`, tetapi mengganti `_before_delete()` dengan aturan khusus promo:

```python
    def _before_delete(self, promo_id: str) -> None:
        """Hook dari induk: promo yang tidak ada tidak boleh dihapus diam-diam."""
        if not self.get_by_id(promo_id):
            raise PromoNotFound(f"Promo dengan ID {promo_id} tidak ditemukan.")
```

| Saat `delete(id)` dipanggil | Hasil pada versi sekarang |
|---|---|
| Kategori | Hook bawaan tidak melakukan apa-apa; repository menjalankan hapus. |
| Promo ditemukan | Pemeriksaan lolos; method induk melanjutkan ke repository. |
| Promo tidak ditemukan | Hook melempar `PromoNotFound`; repository tidak dipanggil untuk menghapus. |

**Apa yang terbuka?** Aturan sebelum penghapusan. Jika suatu subclass memerlukan pemeriksaan tambahan, tulis `_before_delete()` di subclass itu. **Apa yang tidak perlu diubah?** `SupabaseTableService.delete()` dan subclass lain. Memindahkan query ke repository bukan inti OCP di sini; yang menunjukkan OCP adalah kemampuan menambahkan aturan tanpa menulis ulang `delete()`.

Catatan perbandingan: `CategoryService.delete()` lama mengembalikan `True`, sedangkan method induk sekarang mengembalikan `None`. Perbedaan nilai balik ini bukan bagian dari prinsip OCP.
