# O — Open/Closed Principle

**Bagaimana promo bisa menolak penghapusan ID yang tidak ada tanpa menulis ulang prosedur hapus?** Induk menyediakan satu langkah yang boleh disesuaikan turunan. Langkah ini disebut *hook*.

OCP berarti perilaku bisa diperluas pada titik tertentu tanpa mengubah algoritme bersama. Bayangkan prosedur penghapusan arsip: semua bagian mengikuti urutan yang sama, tetapi bagian keuangan punya pemeriksaan tambahan sebelum arsip dimusnahkan.

[`app/services/promo_service.py` — `PromoService._before_delete`](../../app/services/promo_service.py)

```python
def _before_delete(self, promo_id: str) -> None:
    """Hook dari induk: promo yang tidak ada tidak boleh dihapus diam-diam."""
    if not self.get_by_id(promo_id):
        raise PromoNotFound(f"Promo dengan ID {promo_id} tidak ditemukan.")
```

**Yang berubah:** `PromoService` mengisi pemeriksaan khusus promo. **Yang tetap:** [`SupabaseTableService.delete`](../../app/services/base.py) menjalankan `_before_delete` dahulu, baru `self._repositori.hapus(row_id)`. Jika hook melempar exception, langkah kedua tidak dijalankan. Induk tidak membutuhkan cabang khusus promo.

**Batas:** hook ini cocok untuk aturan *sebelum hapus*. Ia bukan titik yang tepat untuk pekerjaan yang hanya boleh terjadi *setelah penghapusan berhasil*.

**Untuk presentasi:** “Urutan kerja tetap milik induk; aturan yang berbeda ditempatkan di turunan.”

**Latihan:** mengapa tidak menyalin seluruh `delete` ke `PromoService`? **Kunci:** saat prosedur umum berubah, salinannya bisa tertinggal. Hook cukup mengganti bagian yang memang berbeda.

[Sebelumnya: SRP](01-single-responsibility.md) · [Panduan utama](../OOP_SOLID_FASTAPI.md) · [Berikutnya: LSP](03-liskov-substitution.md)
