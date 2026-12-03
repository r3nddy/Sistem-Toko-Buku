# OOP dan SOLID di backend Readr

**Daftar isi:** [1. Gambaran umum](#1-gambaran-umum) · [2. Alur request](#2-alur-request) · [3. Konsep](#3-konsep) · [4. Peta kode](#4-peta-kode) · [5. Class diagram](#5-class-diagram) · [6. Demo](#6-demo) · [7. Batasan](#7-batasan) · [8. Presentasi](#8-presentasi) · [9. Belajar mandiri](#9-belajar-mandiri)

## 1. Gambaran umum

Readr menyediakan katalog buku, kategori, promo, serta layanan pemesanan dan pembayaran. Kita ikuti satu pertanyaan pembaca: **“Kategori buku apa saja yang tersedia?”** Jawabannya sederhana, tetapi jalur menuju jawaban itu memperlihatkan siapa yang mengurus HTTP, urutan kategori, dan penyimpanan.

**Untuk:** pemula–menengah. **Presentasi:** 10 menit. **Stack:** Python ≥3.12, FastAPI, Pydantic v2, Supabase/PostgREST pada jalur kategori. Backend juga memiliki jalur SQLAlchemy async; jangan menyamakan semua endpoint dengan kategori.

Peta file terpilih, relatif terhadap `backend/`:

```text
backend/
├── pyproject.toml                 # Versi Python dan dependensi.
├── app/main.py                    # Aplikasi FastAPI, pemasangan router dan handler.
├── app/api/deps.py                # Provider yang memilih service untuk router.
├── app/api/v1/categories.py       # Endpoint kategori publik dan admin.
├── app/core/                      # Konfigurasi, keamanan, dan klien Supabase.
├── app/schemas/                   # Model Pydantic untuk data masuk dan keluar.
├── app/models/                    # Model ORM; bukan perantara wajib setiap query.
├── app/db/                        # Infrastruktur database jalur ORM.
├── app/services/base.py           # Kerangka CRUD bersama.
├── app/services/kontrak_tabel.py  # Kontrak service tabel dan kategori.
├── app/services/category_service.py # Aturan khusus kategori.
├── app/services/promo_service.py  # Aturan khusus promo.
├── app/services/repositori_tabel.py # Kontrak repository dan adapter PostgREST.
├── app/services/kesalahan_katalog.py # Jenis kesalahan katalog.
└── tests/test_kontrak_tabel.py    # Bukti substitusi repository dan kontrak provider.
```

```mermaid
flowchart LR
  R[Router kategori] --> S[CategoryService]
  S --> P[RepositoriKategori]
  P --> T[(Tabel categories via PostgREST)]
  R --> M[Model respons Pydantic]
```

**Cara membaca:** panah ke tabel berarti akses data; panah ke model berarti membentuk respons. Repository kategori menerima baris `dict`, bukan objek ORM. Karena itu model respons berada di sisi router, bukan di antara repository dan tabel.

## 2. Alur request

Ikuti `GET /api/v1/categories` dengan prefix default, tanpa token admin:

1. `app/main.py` memasang `categories.router` di `settings.API_V1_PREFIX`. FastAPI mencocokkan `GET` dengan `list_categories` di `app/api/v1/categories.py`.
2. Sebelum fungsi dipanggil, FastAPI membaca `CategorySvc` di `app/api/deps.py`. `Depends(get_category_service)` meminta provider menyiapkan layanan kategori. Inilah *dependency injection*: pemakai menerima objek, bukan membuatnya sendiri.
3. Router memanggil `service.get_all()`. `CategoryService` memakai algoritme induk `SupabaseTableService.get_all` (`app/services/base.py`), tetapi `_order_clause()` milik kategori memilih `("name", False)`: nama menaik.
4. `RepositoriKategori` mewarisi `RepositoriSupabase.daftar` di `app/services/repositori_tabel.py`. Repository memilih kolom, meminta urutan ke PostgREST, dan mengembalikan daftar baris. Jalur ini tidak membuka session SQLAlchemy.
5. Service menjalankan `_serialize` per baris; kategori mengembalikan baris apa adanya. Router membungkus daftar dalam `ApiResponse`; FastAPI memeriksa hasil terhadap `ApiResponse[list[CategoryResponse]]`. Sukses: HTTP 200, `sukses=True`, pesan “Daftar kategori berhasil dimuat.”, dan `data` berupa daftar. Jika tabel kosong, `data` adalah `[]`, bukan 404.

```mermaid
sequenceDiagram
    actor Pembaca
    participant API as FastAPI / list_categories
    participant DI as get_category_service
    participant S as CategoryService
    participant R as RepositoriKategori
    participant DB as Supabase/PostgREST
    Pembaca->>API: GET /api/v1/categories
    API->>DI: Resolve CategorySvc
    DI-->>API: layanan kategori
    API->>S: get_all()
    S->>R: daftar(COLUMNS, name, False)
    R->>DB: select dan order pada categories
    DB-->>R: hasil query
    R-->>S: daftar baris
    S-->>API: daftar terserialisasi
    API-->>Pembaca: 200 ApiResponse
```

## 3. Konsep

Cuplikan berikut berasal dari proyek; komentar berawalan `#` membantu membaca. Perbandingan “tanpa” menjelaskan alternatif desain, bukan klaim tentang riwayat git.

### 3.1 Abstraction — janjinya apa?

**Definisi:** abstraksi menyebut apa yang bisa diminta, tanpa menentukan cara mengerjakannya. **Analogi:** menu menyebut hidangan, bukan resep dapur.

**Lokasi:** `app/services/repositori_tabel.py` · `RepositoriTabel.daftar`
```python
# Kontrak baca: ada pilihan kolom, urutan, dan arah.
@abstractmethod
def daftar(self, kolom: str, urutan: str, menurun: bool) -> list[Baris]:
    """Baca baris sesuai urutan."""
```
**Kenapa penting:** tanpa kontrak ini, service bisa ikut mengenal rantai `.select().order().execute()`. Dengan abstract base class (ABC), subclass konkret harus menyediakan operasi abstraknya agar bisa dibuat objeknya. ABC tidak memeriksa apakah urutan hasil benar.

### 3.2 Polymorphism — siapa yang menjawab?

**Definisi:** pemanggilan yang sama bisa dijawab objek berbeda. **Analogi:** kasir meminta pembayaran dengan perintah yang sama; alat pembayaran menentukan prosesnya.

**Lokasi:** `app/services/category_service.py` · `CategoryService.get_by_id`
```python
# Objek repository saat runtime menentukan cara membaca.
return self._repositori.ambil(self.COLUMNS, category_id)
```
**Kenapa penting:** repository produksi mengirim query; repository pengganti di test menjawab tanpa jaringan. Service tidak perlu cabang “kalau sedang dites”. Bukti substitusi ada di §6.

### 3.3 S — Single Responsibility Principle

**Definisi:** pisahkan keputusan yang berubah karena alasan berbeda. **Analogi:** pustakawan menentukan urutan katalog; teknisi menentukan cara mengambil datanya.

**Lokasi:** `app/services/category_service.py` · `CategoryService._order_clause`
```python
def _order_clause(self) -> tuple[str, bool]:
    """Kategori diurutkan menurut nama, menaik."""
    return ("name", False)  # Kebijakan kategori, bukan sintaks query.
```
**Kenapa penting:** mengganti urutan kategori tidak mengharuskan perubahan format HTTP atau penulisan ulang query. SRP bukan aturan “satu class hanya boleh punya satu method”.

### 3.4 O — Open/Closed Principle

**Definisi:** perilaku tertentu bisa diperluas tanpa menyunting algoritme yang sudah dipakai bersama. **Analogi:** prosedur penghapusan arsip menyediakan satu tahap pemeriksaan khusus sebelum arsip dihapus.

**Lokasi:** `app/services/base.py` · `SupabaseTableService.delete`
```python
# Hook: subclass boleh menambah pemeriksaan sebelum hapus.
self._before_delete(row_id)
self._repositori.hapus(row_id)
```
**Kenapa penting:** induk tidak perlu mengenal jenis tabel satu per satu. `PromoService._before_delete` menolak ID promo yang tidak ditemukan. Urutan “periksa dulu, hapus kemudian” tetap satu sumber. Ini contoh *template method*: induk menetapkan urutan langkah.

### 3.5 L — Liskov Substitution Principle

**Definisi:** pengganti yang sah tetap memenuhi janji perilaku yang diandalkan pemanggil, bukan sekadar memiliki nama method sama. **Analogi:** dua loket boleh mencari arsip dengan cara berbeda, tetapi arti jawaban “tidak ada” harus jelas.

**Lokasi:** `tests/test_kontrak_tabel.py` · `test_repository_dapat_diganti`
```python
repo.ambil.return_value = None
# Dalam skenario ini service meneruskan hasil kosong.
assert layanan(repo).get_by_id("kosong") is None
```
**Kenapa penting:** test ini membuktikan satu perilaku dengan pengganti, bukan bahwa seluruh repository setara. `RepositoriKategori.ambil` memakai `.single()` yang dapat melempar error untuk nol baris; `RepositoriPromo.ambil` mengembalikan `None`. Konsumen yang menganggap semua implementasi selalu mengembalikan `None` bisa gagal. Lihat §7.

### 3.6 I — Interface Segregation Principle

**Definisi:** pemakai sebaiknya bergantung hanya pada operasi yang dibutuhkannya. **Analogi:** kartu akses gudang tidak otomatis perlu membuka ruang kasir.

**Lokasi:** `app/services/kontrak_tabel.py` · `LayananKategori.get_by_id`
```python
class LayananKategori(LayananTabel[Buat, Ubah]):
    """ISP: hanya router kategori memerlukan pembacaan detail."""

    @abstractmethod
    def get_by_id(self, category_id: str) -> Baris | None:
        """Ambil detail satu kategori."""
```
**Kenapa penting:** kontrak umum `LayananTabel` tidak mewajibkan pembacaan detail. Implementasi promo tetap boleh memakai `get_by_id` untuk keperluan internal; kemampuan internal bukan otomatis janji kepada router.

### 3.7 D — Dependency Inversion Principle

**Definisi:** pemakai tingkat atas bergantung pada janji, bukan detail implementasi. **Analogi:** perangkat butuh stopkontak yang cocok, bukan pengetahuan tentang pembangkit listrik.

**Lokasi:** `app/api/deps.py` · alias `CategorySvc`, provider `get_category_service`
```python
# Kontrak menyatakan kebutuhan; Depends menunjuk penyedia objek.
CategorySvc = Annotated[LayananKategori[CategoryCreate, CategoryUpdate], Depends(get_category_service)]
```
**Kenapa penting:** router meminta `LayananKategori`, tidak membuat `CategoryService` atau klien Supabase. DIP menjelaskan **arah ketergantungan**; DI menjelaskan **cara objek diberikan**. Menyuntikkan objek konkret saja belum otomatis memenuhi DIP.

### 3.8 Exception handling — dari kegagalan ke HTTP

**Definisi:** exception menyatakan operasi gagal; handler menerjemahkannya menjadi respons. **Analogi:** petugas gudang melaporkan “barang tidak ditemukan”; petugas loket menyampaikan hasil ke pelanggan.

**Lokasi:** `app/services/kesalahan_katalog.py` · `EntriTidakDitemukan`; `app/main.py` · `tangani_kesalahan_katalog`
```python
class EntriTidakDitemukan(KesalahanKatalog):
    """Kategori atau promo yang diminta tidak tersedia."""

    status_code = 404  # Nilai khusus; induknya memakai 400.
```
**Kenapa penting:** handler terdaftar untuk `KesalahanKatalog`, sehingga juga menangani turunannya, termasuk `PromoNotFound`. Pada operasi tulis yang dibungkus `operasi_katalog`, exception katalog diteruskan; error lain yang termasuk `SERVICE_ERRORS` diberi konteks dan dibungkus dengan `raise ... from exc`. Ini bukan penangkap semua error backend.

### 3.9 Collections & Generics — banyak baris, tipe input berbeda

**Definisi:** collection menyimpan sekumpulan nilai; generic memberi kontrak yang sama tempat untuk tipe berbeda. **Analogi:** formulir induk punya dua slot: jenis formulir pembuatan dan jenis formulir perubahan.

**Lokasi:** `app/services/kontrak_tabel.py` · `LayananTabel.get_all`, `create`, `update`
```python
Buat = TypeVar("Buat", contravariant=True)
Ubah = TypeVar("Ubah", contravariant=True)
Baris = dict[str, Any]  # Satu record; list[Baris] berarti banyak record.

class LayananTabel(ABC, Generic[Buat, Ubah]):
    """DIP: router memakai kontrak CRUD tanpa mengenal Supabase."""
```
**Kenapa penting:** `LayananKategori[CategoryCreate, CategoryUpdate]` membedakan masukan buat dan ubah tanpa menduplikasi CRUD. Kedua `TypeVar` dipakai sebagai input; *contravariant* berarti penerima tipe lebih umum dapat memenuhi kebutuhan penerima tipe lebih khusus. Type hint membantu pemeriksa tipe; bukan validasi runtime. Pydantic menangani validasi di batas API.

## 4. Peta kode

| Konsep | File (relatif `backend/`) | Class/fungsi | Bukti yang bisa ditunjuk |
|---|---|---|---|
| Abstraction | `app/services/repositori_tabel.py` | `RepositoriTabel.daftar` | Kontrak tanpa query |
| Polymorphism | `app/services/category_service.py` | `CategoryService.get_by_id` | Memanggil `ambil` pada objek suntikan |
| S | `app/services/category_service.py` | `_order_clause` | Aturan urut terpisah dari query |
| O | `app/services/promo_service.py` | `_before_delete` | Menambah pemeriksaan tanpa menyalin `delete` |
| L | `tests/test_kontrak_tabel.py` | `test_repository_dapat_diganti` | Hasil `None` diteruskan pada kasus yang diuji |
| I | `app/services/kontrak_tabel.py` | `LayananKategori` | Operasi detail tidak membebani kontrak umum |
| D | `app/api/deps.py` | `CategorySvc` | Router menerima kontrak melalui provider |
| Exception | `app/main.py` | `tangani_kesalahan_katalog` | Satu handler untuk keluarga error |
| Generics | `app/services/kontrak_tabel.py` | `LayananTabel` | Dua parameter tipe, hasil berupa baris/list |

## 5. Class diagram

```mermaid
classDiagram
    LayananTabel <|-- LayananKategori
    LayananKategori <|-- CategoryService
    SupabaseTableService <|-- CategoryService
    SupabaseTableService <|-- PromoService
    SupabaseTableService --> RepositoriTabel : memakai
    RepositoriTabel <|-- RepositoriSupabase
    RepositoriSupabase <|-- RepositoriKategori
    RepositoriSupabase <|-- RepositoriPromo
    class LayananTabel {
        <<abstract>>
        get_all()
        create(payload)
        update(id, payload)
        delete(id)
    }
    class LayananKategori {
        get_by_id(category_id)
    }
    class RepositoriTabel {
        <<abstract>>
        daftar(kolom, urutan, menurun)
        ambil(kolom, identitas)
    }
```

Panah segitiga menunjuk induk; panah biasa berarti “memakai”. Diagram memilih relasi yang diperlukan untuk membaca demo, bukan seluruh method atau seluruh backend.

## 6. Demo

**Tukar penyimpanan tanpa mengubah router/service.** Proyek tidak perlu adapter SQL baru untuk membuktikan titik penggantian. Test berikut mengganti repository produksi dengan *test double* (objek pengganti untuk pengujian) lewat constructor.

`tests/test_kontrak_tabel.py` · test proyek
```python
def test_repository_dapat_diganti() -> None:
    """Kedua service membaca repository suntikan tanpa akses jaringan."""
    for layanan in (CategoryService, PromoService):
        repo = create_autospec(RepositoriTabel, instance=True, spec_set=True)
        repo.ambil.return_value = None
        assert layanan(repo).get_by_id("kosong") is None
        repo.ambil.assert_called_once_with(layanan.COLUMNS, "kosong")
```

Assertion pertama memeriksa hasil; kedua memeriksa kolom dan ID yang benar-benar diteruskan. Test ini bukan bukti bahwa SQL dan Supabase menghasilkan data identik.

**Tambah perilaku lewat subclass.** Bandingkan hook bawaan yang tidak melakukan apa-apa dengan implementasi promo berikut. Fitur tambahannya: menolak penghapusan promo yang tidak ada. Tidak perlu membuat class rekaan untuk mendemonstrasikannya.

`app/services/promo_service.py` · `PromoService._before_delete`
```python
def _before_delete(self, promo_id: str) -> None:
    """Hook dari induk: promo yang tidak ada tidak boleh dihapus diam-diam."""
    if not self.get_by_id(promo_id):
        raise PromoNotFound(f"Promo dengan ID {promo_id} tidak ditemukan.")
```

## 7. Batasan

| Temuan | Dampak | Langkah masuk akal |
|---|---|---|
| CRUD kategori sederhana tersebar di router, alias, provider, kontrak, induk, dan adapter. | Membaca satu request perlu beberapa file. Untuk prototipe satu tabel, biaya ini belum tentu sepadan. | Pertahankan pemisahan yang punya alasan nyata: aturan berbeda atau penggantian saat test. |
| `ambil` membolehkan `None`, tetapi `.single()` pada kategori bisa melempar error. | Pengecekan `if not cat` di router bukan jaminan 404 untuk semua hasil kosong di produksi. | Sepakati arti “tidak ditemukan”; uji adapter nyata untuk nol baris dan bedakan dari kegagalan koneksi. |
| `async def list_categories` memanggil query sinkron. | Menunggu jaringan bisa menahan event loop. Pewarisan tidak menyelesaikan masalah I/O. | Ukur latensi dan konkurensi sebelum memilih route sinkron atau klien async. |
| `dict[str, Any]` dan `payload: Any` fleksibel. | Pemeriksa tipe sulit menangkap kolom salah atau payload tanpa `model_dump`. | Perketat tipe pada batas yang sering salah; jangan buat model baru untuk setiap dict. |
| Exception katalog tidak mengimpor FastAPI, tetapi menyimpan `status_code`. | Domain masih mengetahui konvensi HTTP. | Jika service juga dipakai di luar HTTP, pertimbangkan pemetaan status di handler saja. |

## 8. Presentasi

### Delapan slide, sepuluh menit termasuk demo

| Waktu | Judul | Tiga poin di slide | Naskah bicara |
|---|---|---|---|
| 0:00–1:00 | Satu pertanyaan pembaca | Readr; daftar kategori; hasil terurut | “Kalau pembaca membuka daftar kategori, siapa yang memutuskan urutannya? Pegang pertanyaan itu saat kita buka kode.” |
| 1:00–2:00 | Batas lapisan | HTTP di router; aturan di service; query di repository | “Cari `.order()` di router dan kita tidak akan menemukannya. Tetapi nama kolom juga bukan keputusan repository.” |
| 2:00–3:15 | Ikuti request | `Depends`; `get_all`; model respons | “Provider memilih objeknya. Induk mengatur langkahnya. Kategori hanya memberi tahu bahwa nama diurutkan menaik.” |
| 3:15–4:30 | Janji dan pengganti | ABC; polymorphism; batas LSP | “Dua objek bisa sama-sama punya `ambil`. Pertanyaan berikutnya lebih sulit: apa yang terjadi kalau barisnya tidak ada?” |
| 4:30–5:30 | Perubahan lokal | SRP: urutan; OCP: hook; ISP: detail | “Promo perlu pemeriksaan sebelum hapus. Alih-alih menambah percabangan di induk, promo mengisi satu langkah yang sengaja disediakan.” |
| 5:30–7:30 | Demo tanpa database | constructor injection; test double; dua assertion | “Perhatikan ID `kosong`. Test tidak cuma lulus karena hasilnya `None`; test juga memeriksa bahwa service bertanya ke repository dengan ID yang tepat.” |
| 7:30–8:45 | Tipe dan kegagalan | DTO buat/ubah; daftar kosong; error katalog | “Daftar kosong adalah hasil sukses. Detail yang tidak ada punya arti lain. Model dan handler menjaga dua hal ini di batas yang berbeda.” |
| 8:45–10:00 | Kapan desainnya layak? | Biaya navigasi; beda `.single()`; pengujian lanjutan | “Bukti yang kita punya adalah service bisa diganti dependensinya. Bukti yang belum kita punya dari demo ini adalah dua adapter berperilaku sama di database nyata.” |

### Alur demo langsung

Dari root repo, gunakan terminal dengan `uv` dan lingkungan pengujian backend siap. Perintah berikut menyebut **hasil yang diharapkan**, bukan transkrip eksekusi.

1. `cd backend` — direktori aktif memuat `pyproject.toml` dan `tests/`.
2. `uv run pytest -q tests/test_kontrak_tabel.py::test_kontrak_provider_tabel` — harapkan `1 passed`; tunjukkan bedanya kontrak abstrak dan objek konkret dari provider.
3. `uv run pytest -q tests/test_kontrak_tabel.py::test_repository_dapat_diganti` — harapkan `1 passed`; satu test mengulang pemeriksaan untuk dua jenis service tanpa query jaringan.
4. Buka `app/services/base.py`, lalu `app/services/promo_service.py`; bandingkan `delete` dan `_before_delete`. Minta audiens memprediksi apakah `hapus` dipanggil bila hook melempar exception. Jawaban: tidak.

### Sepuluh pertanyaan audiens

| Pertanyaan | Jawaban singkat |
|---|---|
| 1. Kenapa interface kalau hanya satu implementasi produksi? | Jika sudah ada kebutuhan pengganti untuk test, kontrak punya kegunaan hari ini. Tanpa kebutuhan itu, class konkret bisa cukup. |
| 2. Apakah semua subclass otomatis memenuhi LSP? | Tidak. Cek hasil, efek samping, dan kegagalan yang dijanjikan, bukan hanya hubungan pewarisan. |
| 3. Kenapa model ORM tidak ada di sequence diagram? | Jalur kategori menggunakan PostgREST dan dict. Model Pydantic memeriksa bentuk respons, bukan menjalankan query. |
| 4. Siapa memilih urutan nama? | `CategoryService._order_clause`; repository menerapkannya pada query. |
| 5. Apa beda DI dengan DIP? | DI memberikan objek; DIP mengarahkan ketergantungan ke kontrak. |
| 6. Kenapa `get_by_id` bukan method kontrak umum? | Router promo tidak perlu dijanjikan operasi detail untuk menggunakan CRUD umum. |
| 7. Apakah `TypeVar` menolak request yang salah? | Tidak. Type hint membantu analisis statis; validasi request dilakukan Pydantic/FastAPI. |
| 8. Apa beda daftar kosong dan detail hilang? | Daftar kosong tetap hasil daftar yang sah. Untuk detail, aplikasi perlu kebijakan tidak ditemukan yang konsisten. |
| 9. Apakah test double menguji Supabase? | Tidak. Ia menguji interaksi service dengan kontrak repository. |
| 10. Mengapa tidak menangkap semua `Exception` sebagai 400? | Bug program atau gangguan infrastruktur tidak otomatis kesalahan klien. Pemetaan terlalu luas menyembunyikan penyebab. |

### Ringkasan satu menit

“Di Readr, satu pertanyaan sederhana memperlihatkan pembagian kerja backend: pembaca meminta daftar kategori, router mengurus HTTP, service menentukan urutan nama, dan repository menjalankan query. Karena service menerima repository dari luar, kita bisa menguji alurnya tanpa database. Pewarisan juga punya fungsi konkret: promo menambah pemeriksaan sebelum hapus tanpa menyalin algoritme hapus. Tetapi nama method yang sama belum menjamin perilaku sama. Saat data tidak ditemukan, adapter kategori dan promo bisa memberi hasil berbeda. Jadi cara menjelaskan SOLID bukan menghafal lima huruf. Tunjukkan satu perubahan yang bisa dilakukan secara lokal, satu test yang membuktikannya, dan satu batas yang masih perlu diuji.”

## 9. Belajar mandiri

**Glosarium:** *router*: pemetaan HTTP ke fungsi; *service*: pelaksana aturan aplikasi; *repository*: batas akses data; *adapter*: penerjemah kontrak ke teknologi tertentu; *ABC*: kelas dasar abstrak; *subclass*: kelas turunan; *hook*: langkah yang dapat diisi turunan; *provider*: penyedia objek; *DI*: pemberian dependensi dari luar; *DTO*: pembawa data antarbagian; *generic*: tipe dengan parameter tipe; *test double*: objek pengganti saat test; *handler*: penerjemah exception menjadi respons.

| Tingkat | Latihan | Kunci jawaban |
|---|---|---|
| 1 · Temukan | Dari endpoint daftar, sebut baris keputusan bisnis yang paling kecil. | `return ("name", False)` di `_order_clause`; bukan `.order(...)` di adapter. |
| 2 · Prediksi | Query daftar menghasilkan nol baris. Apa yang dilihat pembaca? | HTTP 200, `data=[]`; repository memakai `or []` dan service memetakan daftar kosong. |
| 3 · Telusuri | Promo hilang saat pemeriksaan sebelum hapus. Langkah mana dilewati? | Hook melempar `PromoNotFound`; `self._repositori.hapus(row_id)` tidak berjalan. Handler katalog menangani turunannya. |
| 4 · Bedah test | Jika service meneruskan ID keliru tetapi hasil mock tetap `None`, assertion mana menangkapnya? | `assert_called_once_with(layanan.COLUMNS, "kosong")`; assertion hasil saja tidak cukup. |
| 5 · Rancang kontrak | Bagaimana membuktikan adapter baru aman menggantikan adapter lama untuk `ambil`? | Sepakati dulu hasil untuk ID ada, ID hilang, dan gangguan DB. Jalankan kasus yang sama pada tiap adapter; jangan samakan gangguan DB dengan “tidak ada”. |

**Kesalahan umum:** menyebut semua pewarisan sebagai LSP; mengira `Depends` selalu membuat session DB; menganggap `async def` mengubah query sinkron jadi nonblocking; menyamakan type hint dengan validasi; menyimpulkan adapter produksi benar hanya karena mock lulus.

**Uji pemahaman tanpa catatan:** jika urutan kategori berubah besok, file mana yang perlu disentuh, dan mengapa router maupun repository tidak perlu tahu alasan perubahan itu?
