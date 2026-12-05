# LSP pada `LayananTabel`: `CategoryService` vs `PromoService`

Dokumen ini terdiri dari dua bagian:

1. **Konsep dan masalah**: konsep LSP, kode `CategoryService` sebelum refactor,
   dan kenapa ia tidak bisa menggantikan `PromoService` di kontrak yang sama.
2. **Solusi refactoring**: kode sesudah refactor dan tes yang menguncinya.

---

## 1. Konsep dan masalah: sebelum refactoring

**L (Liskov Substitution Principle):** jika kode bekerja dengan tipe induk,
setiap subclass harus bisa dipasang tanpa membuat kode itu kaget. "Kaget"
artinya subclass melempar error yang tidak dijanjikan kontrak, diam-diam tidak
melakukan apa-apa, atau mengembalikan bentuk hasil yang berbeda.

Titik ujinya: *kalau implementasi A ditukar dengan implementasi B, apakah
pemanggil harus menulis `if isinstance(...)` atau `try/except` tambahan?*
Kalau ya, LSP dilanggar.

### Kontraknya

Router kategori dan promo bergantung pada kontrak yang sama,
`LayananTabel` ([`app/services/kontrak_tabel.py`](../../app/services/kontrak_tabel.py#L11)):

```python
class LayananTabel(ABC, Generic[Buat, Ubah]):
    @abstractmethod
    def update(self, identitas: str, /, payload: Ubah) -> Baris: ...

    @abstractmethod
    def delete(self, identitas: str, /) -> None: ...
```

Kedua implementasinya mewarisi kerangka `SupabaseTableService`
([`app/services/base.py`](../../app/services/base.py#L44)).

### [`PromoService`](../../app/services/promo_service.py#L113): perilaku yang benar

```python
def update(self, promo_id, payload):
    current = self.get_by_id(promo_id)
    if not current:
        raise PromoNotFound(...)          # 404, tanpa menulis
    changes = payload.model_dump(mode="json", exclude_unset=True)
    if not changes:
        return current                    # patch kosong: tanpa query
    ...
    return super().update(promo_id, payload)

def _before_delete(self, promo_id):
    if not self.get_by_id(promo_id):
        raise PromoNotFound(...)          # 404, tanpa menghapus
```

### [`CategoryService`](../../app/services/category_service.py#L50): sebelum refactor

```python
def update(self, category_id, payload):
    update_data = {k: v for k, v in payload.model_dump().items() if v is not None}
    return self._repositori.ubah(category_id, update_data)

# delete: tidak di-override, tidak ada hook `_before_delete`.

def update_checked(self, category_id, payload):
    self._pastikan_ada(category_id)
    return self.update(category_id, payload)

def delete_checked(self, category_id):
    existing = self._pastikan_ada(category_id)
    self.delete(category_id)
    return existing
```

### Masalahnya

Untuk ID yang tidak ada, dua implementasi dari kontrak yang sama memberi hasil
berbeda:

| Operasi (ID tidak ada) | `PromoService` | `CategoryService` lama |
|---|---|---|
| `update` | `PromoNotFound` (404), tanpa menulis | query `UPDATE` tetap jalan, lalu `.data[0]` pada list kosong melempar `IndexError` |
| `delete` | `PromoNotFound` (404), tanpa menghapus | `DELETE` jalan, **sukses diam-diam** |
| `update` dengan patch kosong | kembalikan baris lama, tanpa query | kirim `UPDATE` dengan `{}` |
| hasil `update` | lewat `_serialize` | baris mentah, `_serialize` dilewati |

Akibatnya:

1. **Pemanggil harus tahu implementasinya.** Kode yang memegang `LayananTabel`
   tidak bisa mengandalkan "ID tidak ada → 404". Untuk promo itu benar, untuk
   kategori tidak.
2. **Aturan ditambal di luar kontrak.** `update_checked`/`delete_checked` ada
   justru untuk menutup lubang ini. Siapa pun yang memanggil `update`/`delete`
   biasa (job, skrip admin, endpoint baru) kembali mendapat perilaku rusak.
3. **`IndexError` bukan error domain.** Pesannya muncul sebagai
   `"Gagal memperbarui kategori: list index out of range"` (400), padahal
   seharusnya 404 dengan pesan jelas.
4. **Hapus diam-diam lebih berbahaya daripada error.** Klien mengira kategori
   terhapus, padahal ID-nya salah.

Pelanggaran yang sama sudah pernah diperbaiki di layer repositori:
`RepositoriKategori.ambil` dulu melempar `APIError` sementara
`RepositoriPromo.ambil` mengembalikan `None` (lihat docstring
`app/services/repositori_tabel.py`). Refactor ini menerapkan perbaikan yang
sama satu tingkat di atasnya, di layer service.

---

## 2. Solusi refactoring: sesudah LSP

**Prinsipnya:** perilaku untuk ID yang tidak ada ditulis di **kontrak**, lalu
setiap implementasi wajib memenuhinya. Perilaku itu tidak boleh diserahkan
ke selera tiap subclass.

### 2.1 File yang berubah

Semua tautan relatif dari `backend/docs/solid/`.

| File | Bagian yang berubah |
|---|---|
| [`app/services/kontrak_tabel.py`](../../app/services/kontrak_tabel.py#L11) | `LayananTabel.update`/`delete` — postcondition LSP di docstring |
| [`app/services/base.py`](../../app/services/base.py#L151) | `SupabaseTableService.update`/`delete`/`_before_delete` — parameter `identitas` |
| [`app/services/category_service.py`](../../app/services/category_service.py#L50) | `update` memeriksa ID, `_before_delete` baru, `update_checked`/`delete_checked` disederhanakan |
| [`app/services/promo_service.py`](../../app/services/promo_service.py#L113) | `update`/`_before_delete` — parameter `identitas` |
| [`tests/test_repositori_lsp.py`](../../tests/test_repositori_lsp.py#L68) | Tes parametrik perilaku dan signature untuk kedua service |

### 2.2 Langkah refactoring

| # | Sebelum | Sesudah | Alasan |
|---|---|---|---|
| 1 | Docstring `LayananTabel.update`/`delete` tidak menyebut kasus "tidak ada" | Postcondition eksplisit: ID tidak ada → `EntriTidakDitemukan`, tanpa tulisan | Kontrak yang tidak tertulis tidak bisa ditaati. |
| 2 | `CategoryService.update` langsung menulis | Memanggil `_pastikan_ada` dulu; patch kosong mengembalikan baris lama; hasil lewat `_serialize` | Perilakunya sekarang sama dengan `PromoService.update`. |
| 3 | `delete` kategori tanpa pemeriksaan | Override hook `_before_delete` → `_pastikan_ada` | Memakai titik ekstensi yang sudah disediakan induk, sama seperti promo. |
| 4 | `update_checked` memeriksa sendiri | Cukup memanggil `update` | Pemeriksaan sudah milik `update`. Method tetap ada agar kontrak `LayananKategori` dan router tidak berubah. |
| 5 | `delete_checked` memanggil `delete()` | Memanggil `self._repositori.hapus()` langsung | Menghindari pembacaan baris dua kali (`_pastikan_ada` + `_before_delete`). |
| 6 | Parameter ID bernama `row_id` (induk), `category_id`, `promo_id` | Semua bernama `identitas`, sama dengan kontrak | Substitusi by-keyword bekerja untuk implementasi mana pun. |

### 2.3 `kontrak_tabel.py`: postcondition di kontrak

```python
@abstractmethod
def update(self, identitas: str, /, payload: Ubah) -> Baris:
    """Perbarui baris berdasarkan ID.

    Postcondition untuk semua implementasi (LSP): ID tidak ada memunculkan
    `EntriTidakDitemukan` sebelum ada tulisan apa pun.
    """

@abstractmethod
def delete(self, identitas: str, /) -> None:
    """Hapus baris berdasarkan ID.

    Postcondition untuk semua implementasi (LSP): ID tidak ada memunculkan
    `EntriTidakDitemukan`, bukan sukses diam-diam.
    """
```

`PromoNotFound` adalah subclass `EntriTidakDitemukan`, jadi `PromoService`
sudah memenuhi kontrak ini tanpa perubahan.

### 2.4 [`category_service.py`](../../app/services/category_service.py#L50): sesudah refactor

```python
def update(self, identitas: str, payload: CategoryUpdate) -> dict[str, Any]:
    current = self._pastikan_ada(identitas)
    update_data = {k: v for k, v in payload.model_dump().items() if v is not None}
    if not update_data:
        return current
    return self._serialize(self._repositori.ubah(identitas, update_data))

def _before_delete(self, identitas: str) -> None:
    self._pastikan_ada(identitas)

def update_checked(self, category_id, payload):
    return self.update(category_id, payload)

def delete_checked(self, category_id):
    existing = self._pastikan_ada(category_id)
    self._repositori.hapus(category_id)
    return existing
```

Aturan "`None` berarti jangan ubah" (beda dengan `exclude_unset` milik promo)
**tetap** ada. LSP tidak melarang subclass berbeda dalam detail. Yang
dilarang adalah melanggar janji kontrak.

### 2.5 Hasil: perilaku seragam

| Operasi (ID tidak ada) | `PromoService` | `CategoryService` |
|---|---|---|
| `update` | `EntriTidakDitemukan` (404), tanpa menulis | sama |
| `delete` | `EntriTidakDitemukan` (404), tanpa menghapus | sama |
| patch kosong | baris lama, tanpa query | sama |

Pemanggil yang memegang `LayananTabel` sekarang bisa menukar kedua
implementasi tanpa `if`/`try` tambahan. Router kategori dan promo tidak
diubah. Handler `KesalahanKatalog` di `app/main.py` sudah memetakan
`EntriTidakDitemukan` ke 404.

Signature-nya juga seragam, jadi pemanggilan by-keyword aman:

```
LayananTabel.update          (self, identitas: str, /, payload: Ubah)
SupabaseTableService.update  (self, identitas: str, payload: Any)
CategoryService.update       (self, identitas: str, payload: CategoryUpdate)
PromoService.update          (self, identitas: str, payload: PromoUpdate)
```

### 2.6 Tes

Satu tes dijalankan untuk **setiap** implementasi
([`tests/test_repositori_lsp.py`](../../tests/test_repositori_lsp.py#L68)).
Inilah bentuk paling langsung dari LSP: kontrak yang sama, implementasi
berbeda, hasil harus sama.

```python
@pytest.mark.parametrize("layanan", [CategoryService, PromoService])
@pytest.mark.parametrize("operasi", ["update", "delete"])
def test_missing_row_write_raises_the_same_for_every_service(layanan, operasi):
    repo = MagicMock()
    repo.ambil.return_value = None
    service = layanan(repositori=repo)
    args = ("kosong", MagicMock()) if operasi == "update" else ("kosong",)

    with pytest.raises(EntriTidakDitemukan) as exc:
        getattr(service, operasi)(*args)

    assert exc.value.status_code == 404
    repo.ubah.assert_not_called()
    repo.hapus.assert_not_called()


@pytest.mark.parametrize("layanan", [CategoryService, PromoService])
@pytest.mark.parametrize("operasi", ["update", "delete"])
def test_signature_matches_the_contract(layanan, operasi):
    """Substitusi by-keyword harus bekerja untuk implementasi mana pun."""
    milik_kontrak = inspect.signature(getattr(LayananTabel, operasi))
    milik_layanan = inspect.signature(getattr(layanan, operasi))

    assert list(milik_layanan.parameters) == list(milik_kontrak.parameters)
```

Tes kedua menjaga bagian yang paling mudah rusak diam-diam: postcondition
bisa benar padahal nama parameternya berbeda, dan pemanggil by-keyword tetap
gagal. Sebelum perbaikan, `PromoService.update(promo_id=...)` dan
`CategoryService.update(category_id=...)` tidak bisa dipakai bergantian.

Di kode lama, kombinasi `CategoryService` × `update`/`delete` gagal, karena
tidak ada error yang dilempar. Sesudah refactor, keempat kombinasi lulus.

Tes yang dijalankan: `test_repositori_lsp.py`, `test_category_rules.py`,
`test_kontrak_tabel.py`, `test_oop_contracts.py`, `test_promos.py`,
`test_api.py`, `test_category_response.py`: **72 lulus**.

### 2.7 Yang belum ditangani

- `get_by_id` lalu `ubah`/`hapus` adalah dua query terpisah. Kalau baris
  dihapus di antara keduanya, `ubah` masih bisa melempar `IndexError`. Ini
  berlaku untuk kedua service sejak sebelum refactor. Perbaikannya: buat
  `RepositoriSupabase.ubah` mengembalikan `None` saat tidak ada baris.
- `delete_checked` sekarang memakai `_repositori.hapus` langsung. Kalau kelak
  `SupabaseTableService.delete` diberi langkah tambahan selain hook,
  `delete_checked` perlu ikut diperbarui.
- Postcondition hanya ditegakkan lewat tes. `LayananTabel` adalah ABC yang
  memeriksa *adanya* method, bukan perilakunya; implementasi konkretnya juga
  mewarisi `SupabaseTableService` yang bukan subclass `LayananTabel`. Kalau
  ada implementasi baru, jalankan tes parametrik di atas terhadap class itu.
