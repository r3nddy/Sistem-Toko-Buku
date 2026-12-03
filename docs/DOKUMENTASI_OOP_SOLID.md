PRESENTASI PENGEMBANGAN SISTEM

<a id="slide-1"></a>

# Implementasi Lanjutan OOP & Arsitektur Kode

Penerapan Polimorfisme, Abstraksi, SOLID, Exception Handling, serta Koleksi & Generik

Nama Kelompok / Anggota • Mata Kuliah Pemrograman Berorientasi Objek

**Daftar Isi**

1. [Implementasi Lanjutan OOP & Arsitektur Kode](#slide-1)
2. [Gambaran Singkat Proyek](#slide-2)
3. [Fondasi OOP](#fondasi-oop)
4. [Lima Pilar Penerapan Kode](#slide-3)
5. [Bagian 01: Abstraksi & Polimorfisme](#slide-4)
6. [Penerapan Abstraksi (Abstract Class / Interface)](#slide-5)
7. [Penerapan Polimorfisme (Overriding / Overloading)](#slide-6)
8. [Bagian 02: Penerapan Prinsip SOLID](#slide-7)
9. [Prinsip SOLID yang Diterapkan](#slide-8)
10. [Bukti Penerapan Kode Prinsip SOLID](#slide-9)
    - [SRP — Single Responsibility](#srp)
    - [OCP — Open/Closed](#ocp)
    - [LSP — Liskov Substitution](#lsp)
    - [ISP — Interface Segregation](#isp)
    - [DIP — Dependency Inversion](#dip)
11. [Studi Kasus SOLID pada Backend FastAPI](#studi-kasus)
12. [Penerapan Exception Handling](#slide-10)
13. [Penerapan Koleksi & Generik](#slide-11)
14. [Kesimpulan & Sesi Diskusi](#slide-12)

<a id="slide-2"></a>

## Gambaran Singkat Proyek

- **Konteks Proyek Sebelumnya:** Readr menyediakan API untuk katalog buku, kategori, promo, pesanan, dan akun pengguna. Backend memakai FastAPI untuk HTTP, serta Supabase dan SQLAlchemy untuk akses data.
- **Tujuan Pengembangan Lanjutan:** Pisahkan aturan bisnis dari query agar perubahan penyimpanan tidak memaksa router berubah. Pertahankan kontrak respons, termasuk ketika data tidak ditemukan.
- **Struktur Folder**

```text
backend/            # Akar backend Python
├── app/            # Paket aplikasi FastAPI
│   ├── main.py     # Registrasi router dan exception handler
│   ├── api/        # Endpoint dan provider dependency
│   ├── services/   # Logika bisnis, repository, dan adapter
│   ├── schemas/    # Model request dan response
│   └── models/     # Pemetaan entitas database
├── migrations/     # Perubahan skema database
└── tests/          # Test kontrak dan perilaku API
```

<a id="fondasi-oop"></a>

## Fondasi OOP

### Class dan Object

**Definisi:** Class adalah cetak biru data dan perilaku; object adalah instance yang dibuat dari class tersebut.

**Analogi:** `FetchResult` adalah formulir hasil scraping; setiap hasil Tokopedia atau Shopee mengisi satu formulir yang sama.

Contoh dari proyek: satu class `FetchResult` dipakai semua adapter, dan setiap pemanggilan `fetch()` menghasilkan satu object.

```python
# backend/app/services/marketplace/base.py

@dataclass(slots=True)
class FetchResult:
    """Satu harga dari satu marketplace, dalam bentuk yang seragam."""

    marketplace: str
    label: str
    title: str
    price: Decimal
    url: str | None = None
    seller: str | None = None
    in_stock: bool | None = None
    match_score: float = 0.0
    source: str = "search"

    def as_snapshot(self, book_id: str) -> dict:
        """Bentuk baris `marketplace_prices` untuk disimpan sebagai riwayat."""
        return {
            "book_id": book_id,
            "marketplace": self.marketplace,
            "price": self.price,
            "currency": "IDR",
            "product_url": self.url,
            "product_title": self.title[:512] if self.title else None,
            "seller_name": self.seller[:255] if self.seller else None,
            "in_stock": self.in_stock,
            "match_score": Decimal(str(round(self.match_score, 3))),
            "source": self.source,
            "fetched_at": datetime.now(UTC),
        }
```

**Penjelasan Kode**
- `FetchResult` adalah class; hasil `adapter.fetch(...)` adalah object-nya.
- `@dataclass(slots=True)` membuat `__init__` dari daftar atribut, sehingga setiap adapter tidak menulis konstruktor sendiri.
- `as_snapshot()` mengubah object menjadi baris riwayat `marketplace_prices`; method ini dipakai object, bukan class.

**Kapan Digunakan:** Saat beberapa sumber data harus mengembalikan bentuk yang sama.

### Encapsulation

**Definisi:** Encapsulation menyembunyikan detail internal dan hanya membuka operasi yang aman dipakai.

**Analogi:** Nama tabel disimpan di dalam service; pihak luar hanya bisa membacanya lewat satu pintu.

Contoh dari proyek: `SupabaseTableService` menyimpan `__table_name` sebagai atribut private dan hanya membuka `table_name` tanpa setter.

```python
# backend/app/services/base.py

    def __init__(self, repositori: RepositoriTabel | None = None) -> None:
        # State instance — inilah alasan method di class ini bukan @staticmethod.
        # Disimpan *private* (name-mangled jadi `_SupabaseTableService__table_name`)
        # supaya subclass tidak bisa menimpanya diam-diam dan merusak invariant
        # "satu service = satu tabel".
        self.__table_name = self.TABLE
        self._repositori = repositori if repositori is not None else self.jenis_repositori(self._table)

    @property
    def table_name(self) -> str:
        """Nama tabel yang dilayani service ini (read-only).

        Satu-satunya pintu membaca `__table_name` yang private. Tanpa setter,
        jadi pihak luar tidak bisa memindahkan service ke tabel lain.
        """
        return self.__table_name
```

**Penjelasan Kode**
- `__table_name` tidak dapat ditimpa subclass; nilai awalnya diambil dari `TABLE` milik subclass.
- `table_name` hanya punya getter, sehingga `CategoryService().table_name` bernilai `"categories"`.
- Menulis `service.table_name = "x"` gagal dengan `AttributeError` karena property tidak punya setter.

**Kapan Digunakan:** Saat ada invariant yang tidak boleh diubah dari luar object.

### Inheritance

**Definisi:** Inheritance membuat subclass mewarisi atribut dan method dari parent class.

**Analogi:** Seperti `RepositoriPromo` yang mendapat kemampuan simpan, ubah, dan hapus dari `RepositoriSupabase` tanpa menulis ulang query-nya.

Contoh dari proyek: `RepositoriPromo` mewarisi empat method konkret dari `RepositoriSupabase`, lalu menambah satu method sendiri.

```python
# backend/app/services/repositori_tabel.py

from collections.abc import Callable
from typing import Any

class RepositoriSupabase(RepositoriTabel):
    """Operasi PostgREST bersama; pembacaan detail ditentukan per tabel."""

    def __init__(self, tabel: Callable[[], Any]) -> None:
        self._tabel = tabel

    def daftar(self, kolom: str, urutan: str, menurun: bool) -> list[Baris]:
        return self._tabel().select(kolom).order(urutan, desc=menurun).execute().data or []

    def tambah(self, data: Baris) -> list[Baris]:
        return self._tabel().insert(data).execute().data or []

    def ubah(self, identitas: str, data: Baris) -> Baris:
        return self._tabel().update(data).eq("id", identitas).execute().data[0]

    def hapus(self, identitas: str) -> None:
        self._tabel().delete().eq("id", identitas).execute()

class RepositoriPromo(RepositoriSupabase):
    def ambil(self, kolom: str, identitas: str) -> Baris | None:
        """Kembalikan None bila promo tidak ditemukan."""
        rows = self._tabel().select(kolom).eq("id", identitas).execute().data
        return rows[0] if rows else None
```

**Penjelasan Kode**
- `RepositoriPromo` tidak menulis `daftar()`, `tambah()`, `ubah()`, atau `hapus()`; keempatnya diwarisi dari `RepositoriSupabase`.
- `__init__` juga diwarisi, jadi `RepositoriPromo(lambda: client.table("promos"))` langsung punya `self._tabel`.
- `ambil()` adalah tambahan khusus promo; kategori punya versi sendiri di subclass lain.

**Kapan Digunakan:** Saat beberapa subclass berbagi perilaku dasar yang sama dan hanya menambah bagian yang berbeda.

### Polymorphism

**Definisi:** Polymorphism memungkinkan satu pemanggilan method menghasilkan perilaku berbeda sesuai object yang menjalankannya.

**Analogi:** Perintah "buat URL pencarian" kepada adapter Tokopedia dan Shopee menghasilkan URL berbeda.

Contoh dari proyek: dua adapter meng-override `build_search_url()`, lalu `MarketplaceAdapter.fetch()` memanggilnya tanpa tahu toko mana yang aktif.

```python
# backend/app/services/marketplace/adapters/catalog.py

from urllib.parse import quote_plus

def _quote(value: str) -> str:
    """Kata kunci siap tempel di URL: spasi jadi `+`, sisanya di-escape."""
    return quote_plus(" ".join((value or "").split()) or "buku")

class TokopediaAdapter(MarketplaceAdapter):
    """Tokopedia — `/search?q=`."""

    slug = "tokopedia"
    label = "Tokopedia"

    def build_search_url(self, keyword: str) -> str:
        return f"https://www.tokopedia.com/search?q={_quote(keyword)}&st=product"

class ShopeeAdapter(MarketplaceAdapter):
    """Shopee Indonesia — `/search?keyword=`."""

    slug = "shopee"
    label = "Shopee"

    def build_search_url(self, keyword: str) -> str:
        return f"https://shopee.co.id/search?keyword={_quote(keyword)}"
```

Bukti pemanggilan yang sama ada di test proyek: satu fungsi dipanggil untuk setiap slug, hasilnya URL berbeda per adapter.

```python
# backend/tests/test_marketplaces.py

@pytest.mark.parametrize("slug", sorted(supported_slugs()))
def test_every_adapter_builds_an_absolute_https_url_and_escapes_the_keyword(slug):
    """Setiap adapter menghasilkan URL absolut dengan kata kunci ter-escape."""
    adapter = get_adapter(slug)
    url = adapter.build_search_url("bumi manusia & kisahnya")

    assert url.startswith("https://"), url
    # Spasi dan `&` tidak boleh lolos mentah: satu `&` mentah memecah query string
    # dan mengirim parameter palsu ke marketplace.
    assert " " not in url, url
    assert "bumi" in url
```

Di dalam `MarketplaceAdapter.fetch()` (`backend/app/services/marketplace/base.py`), pemanggilnya satu baris: `target = product_url or self.build_search_url(keyword)`.

**Penjelasan Kode**
- Di dalam `MarketplaceAdapter.fetch()`, baris `target = product_url or self.build_search_url(keyword)` hanya memanggil satu nama method.
- Object yang menjalankan menentukan URL: `self` berisi `TokopediaAdapter` atau `ShopeeAdapter`.
- Pemanggil tidak perlu `if slug == "tokopedia"`; menambah `LazadaAdapter` tidak mengubah `fetch()`.

**Kapan Digunakan:** Saat pemanggil ingin memperlakukan beberapa tipe dengan cara yang seragam.

### Abstraction

**Definisi:** Abstraction menetapkan kontrak perilaku tanpa memaksa satu cara implementasi.

**Analogi:** Colokan listrik menetapkan bentuk kontak, bukan cara pembangkit listrik bekerja.

Contoh dari proyek: `RepositoriTabel` hanya menyebut operasi yang wajib ada, tanpa satu baris pun query PostgREST.

```python
# backend/app/services/repositori_tabel.py

from abc import ABC, abstractmethod
from typing import Any

Baris = dict[str, Any]

class RepositoriTabel(ABC):
    """Operasi persistence tanpa DTO atau aturan bisnis."""

    @abstractmethod
    def daftar(self, kolom: str, urutan: str, menurun: bool) -> list[Baris]:
        """Baca baris sesuai urutan."""

    @abstractmethod
    def ambil(self, kolom: str, identitas: str) -> Baris | None:
        """Baca detail sesuai semantik tabel."""

    @abstractmethod
    def tambah(self, data: Baris) -> list[Baris]:
        """Simpan dan kembalikan baris hasil insert."""

    @abstractmethod
    def ubah(self, identitas: str, data: Baris) -> Baris:
        """Simpan perubahan parsial."""

    @abstractmethod
    def hapus(self, identitas: str) -> None:
        """Hapus berdasarkan ID."""
```

**Penjelasan Kode**
- `RepositoriTabel()` tidak dapat dibuat karena kelima method masih abstrak; Python melempar `TypeError`.
- `RepositoriSupabase` mengisi keempat method, lalu `RepositoriKategori` dan `RepositoriPromo` mengisi `ambil()`.
- `CategoryService` memakai `self._repositori.ambil(...)` tanpa tahu bahwa di baliknya ada PostgREST.

**Kapan Digunakan:** Saat beberapa implementasi harus mengikuti kontrak yang sama.

### Hubungan Inheritance dan Polymorphism

| Aspek | Inheritance | Polymorphism |
|---|---|---|
| Pertanyaan yang dijawab | Dari mana atribut dan method berasal? | Method mana yang dijalankan saat runtime? |
| Mekanisme | `class Dog(Animal)` | Overriding, interface, duck typing |
| Tanpa inheritance | Tetap mungkin | Tetap mungkin lewat `Protocol` atau objek apa pun yang punya method sama |
| Contoh proyek | `ShopeeAdapter(MarketplaceAdapter)` | `fetch()` memanggil `build_search_url()` milik adapter yang aktif |

Inheritance menyediakan perilaku; polymorphism memilih perilaku. Keduanya sering dipakai bersama, tetapi bukan hal yang sama.

<a id="slide-3"></a>

## Lima Pilar Penerapan Kode

1. [Abstraksi: Kerangka dasar perilaku objek.](#slide-5)
2. [Polimorfisme: Satu antarmuka beragam aksi.](#slide-6)
3. [Prinsip SOLID: Arsitektur bersih mudah dirawat.](#slide-7)
4. [Exception Handling: Penanganan galat saat eksekusi.](#slide-10)
5. [Koleksi & Generik: Manajemen data dinamis aman tipe.](#slide-11)

<a id="slide-4"></a>

## Bagian 01: Abstraksi & Polimorfisme

<a id="slide-5"></a>

### Penerapan Abstraksi (Abstract Class / Interface)

**Lokasi Penerapan**  
Diterapkan pada class `RepositoriTabel` di `backend/app/services/repositori_tabel.py` untuk menetapkan operasi penyimpanan kategori dan promo.

```python
# backend/app/services/repositori_tabel.py

from abc import ABC, abstractmethod
from collections.abc import Callable
from typing import Any

Baris = dict[str, Any]


class RepositoriTabel(ABC):
    """Operasi persistence tanpa DTO atau aturan bisnis."""

    @abstractmethod
    def daftar(self, kolom: str, urutan: str, menurun: bool) -> list[Baris]:
        """Baca baris sesuai urutan."""

    @abstractmethod
    def ambil(self, kolom: str, identitas: str) -> Baris | None:
        """Baca detail sesuai semantik tabel."""

    @abstractmethod
    def tambah(self, data: Baris) -> list[Baris]:
        """Simpan dan kembalikan baris hasil insert."""

    @abstractmethod
    def ubah(self, identitas: str, data: Baris) -> Baris:
        """Simpan perubahan parsial."""

    @abstractmethod
    def hapus(self, identitas: str) -> None:
        """Hapus berdasarkan ID."""
```

**Alasan & Fungsi Utama**

> "Saya memakai abstraksi agar service tahu operasi apa yang tersedia tanpa mengetahui cara PostgREST menjalankannya. Setiap subclass konkret wajib menyediakan method yang sama, baik sendiri maupun lewat induknya."

<a id="slide-6"></a>

### Penerapan Polimorfisme (Overriding / Overloading)

**Lokasi Penerapan**  
Method `ambil()` di-override pada class `RepositoriKategori` dan `RepositoriPromo` di `backend/app/services/repositori_tabel.py`. Method pemanggil di akhir blok berasal dari `PromoService`.

```python
# backend/app/services/repositori_tabel.py

from typing import Any

Baris = dict[str, Any]


class RepositoriKategori(RepositoriSupabase):
    def ambil(self, kolom: str, identitas: str) -> Baris | None:
        """Pertahankan error PostgREST bila single tidak menemukan satu baris."""
        return self._tabel().select(kolom).eq("id", identitas).single().execute().data


class RepositoriPromo(RepositoriSupabase):
    def ambil(self, kolom: str, identitas: str) -> Baris | None:
        """Kembalikan None bila promo tidak ditemukan."""
        rows = self._tabel().select(kolom).eq("id", identitas).execute().data
        return rows[0] if rows else None
```

```python
# backend/app/services/promo_service.py

    def get_by_id(self, promo_id: str) -> dict[str, Any] | None:
        """Satu promo; `None` bila tidak ada.

        Berbeda dari kategori: di sini baris kosong **bukan** error, melainkan
        mengembalikan `None`. Itulah sebabnya method ini abstract di induk.
        """
        row = self._repositori.ambil(self.COLUMNS, promo_id)
        return self._serialize(row) if row is not None else None
```

**Alasan & Fungsi Utama**

> "Saya memakai overriding agar service cukup memanggil `ambil()`. Repository kategori meminta tepat satu baris dengan `single()`, sedangkan repository promo membaca daftar dan mengembalikan `None` bila kosong."

Python tidak punya overloading berbasis jumlah parameter seperti Java. Padanannya adalah nilai default, `*args`, `functools.singledispatch`, atau operator overloading; proyek ini memakai default argument dan `| None` untuk variasi input.

<a id="slide-7"></a>

## Bagian 02: Penerapan Prinsip SOLID

<a id="slide-8"></a>

### Prinsip SOLID yang Diterapkan

| Prinsip | Class / File Terkait | Tujuan Penerapan |
|---|---|---|
| S - Single Responsibility | `PromoView` · `backend/app/services/promo_service.py` | Memisahkan tanggung jawab logika dan data. |
| O - Open/Closed | `MarketplaceAdapter` · `backend/app/services/marketplace/base.py` | Tambah fitur baru tanpa ubah kode lama. |
| L - Liskov Substitution | `RepositoriPromo` · `backend/app/services/repositori_tabel.py` | Objek turunan menggantikan induk tanpa galat. |
| I - Interface Segregation | `LayananKategori` · `backend/app/services/kontrak_tabel.py` | Memecah antarmuka besar menjadi spesifik. |
| D - Dependency Inversion | `LayananKategori` · `backend/app/api/deps.py` | Bergantung pada abstraksi bukan class konkret. |

<a id="slide-9"></a>

### Bukti Penerapan Kode Prinsip SOLID

<a id="srp"></a>

**S — Single Responsibility Principle**

**Pengertian**
Satu class sebaiknya punya satu tanggung jawab utama dan satu alasan utama untuk berubah.

**Tujuan**
Membatasi dampak perubahan: mengubah aturan stok tidak boleh memaksa mengubah cara membaca kredensial atau menyusun respons.

**Masalah yang Diselesaikan**
Satu method yang memeriksa kredensial, membaca profil, menyusun DTO, dan menerjemahkan error sekaligus sulit diuji dan mudah rusak.

**Contoh Kode yang Kurang Baik**
`AuthService.login` memegang empat urusan sekaligus: verifikasi Supabase Auth, pembacaan `profiles`, penyusunan `TokenResponse`, dan pemetaan semua exception menjadi `AuthError`.

```python
# backend/app/services/auth_service.py

    def login(self, payload: LoginRequest) -> TokenResponse:
        """Tukar email+password menjadi token; kredensial salah = 400."""
        try:
            res = self._anon.auth.sign_in_with_password({
                "email": payload.email,
                "password": payload.password,
            })
            if not res.session:
                raise AuthError(400, "Email atau kata sandi tidak cocok.")

            user_id = res.user.id
            profile_data = self._profile_row(user_id)
            return TokenResponse(
                access_token=res.session.access_token,
                token_type="bearer",
                user=UserProfileResponse(
                    id=user_id,
                    email=res.user.email or "",
                    full_name=profile_data.get(
                        "full_name", res.user.user_metadata.get("full_name", "Pengguna")
                    ),
                    role=profile_data.get("role", "user"),
                    avatar_url=profile_data.get("avatar_url"),
                    created_at=res.user.created_at,
                ),
            )
        except AuthError:
            raise
        except Exception as exc:
            raise AuthError(400, f"Gagal melakukan login: {exc!s}") from exc
```

**Refactoring**
Dua tanggung jawab sudah dipisah: pembacaan baris `profiles` ada di `_profile_row`, dan penyusunan `UserProfileResponse` ada di `get_profile`. `login` tinggal memverifikasi kredensial lalu memanggil keduanya.

```python
# backend/app/services/auth_service.py

    def _profile_row(self, user_id: str) -> dict[str, Any]:
        res = self._admin.table("profiles").select("*").eq("id", user_id).single().execute()
        return res.data or {}

    def get_profile(self, user: UserPayload) -> UserProfileResponse:
        """Profil pemilik token; `id`/`email` dari klaim, sisanya dari tabel."""
        data = self._profile_row(user.id)
        return UserProfileResponse(
            id=user.id,
            email=user.email or "",
            full_name=data.get("full_name", user.user_metadata.get("full_name", "Pengguna")),
            role=data.get("role", user.role),
            avatar_url=data.get("avatar_url"),
            created_at=data.get("created_at", ""),
        )
```

**Penjelasan Kode**
- `_profile_row` hanya menjalankan query `profiles`; ia tidak tahu token atau bentuk respons.
- `get_profile` hanya menyusun `UserProfileResponse`; ia tidak memverifikasi password.
- Mengubah bentuk respons cukup menyentuh `get_profile`, dan mengubah sumber profil cukup menyentuh `_profile_row`.
- Sisa tanggung jawab (verifikasi kredensial dan pemetaan exception) masih di `login`; lihat **Catatan** di bawah.

**Kesalahan Umum**
- Menganggap SRP berarti satu method per class. `PromoView` punya dua method karena keduanya melayani satu tujuan: membentuk respons promo.
- Memisahkan class yang perubahannya selalu terjadi bersamaan, sehingga justru menambah file tanpa manfaat.

**Catatan:** `login` masih menangkap `Exception` secara lebar dan menerjemahkan semuanya menjadi `AuthError(400)`. Pemetaan error ini sebaiknya dipisah agar kegagalan server tidak dilaporkan sebagai kesalahan kredensial.

**Penerapan di Backend Python**  
`PromoView` hanya membentuk satu baris promo; router `get_category` hanya mengurus HTTP; `RepositoriSupabase` hanya menjalankan query.

```python
# backend/app/services/promo_service.py

from datetime import date
from typing import Any

from app.core.clock import store_today
from app.core.supabase import supabase_admin

_NUMERIC_FIELDS = ("discount_value", "min_purchase", "max_discount")


class PromoView:
    """Pandangan domain atas satu baris `promos`.

    Baris mentah disimpan sebagai atribut **private** (name-mangled), jadi hanya
    nilai yang memang boleh keluar — lewat `status` dan `to_dict()` — yang bisa
    dibaca pihak lain. Ini memindahkan logika turunan dari fungsi `_serialize`
    (yang dulu hanya melewatkan dict) ke objek yang memang memiliki datanya.
    """

    def __init__(self, row: dict[str, Any]) -> None:
        self.__row = dict(row)

    @property
    def status(self) -> str:
        """Status promo — diturunkan, tidak pernah disimpan.

        Urutannya penting: `Nonaktif` menang atas rentang tanggal, jadi promo
        yang dimatikan tetap terbaca `Nonaktif` meski tanggalnya masih berjalan.
        """
        if not self.__row.get("is_active"):
            return "Nonaktif"
        today = store_today()
        if today > date.fromisoformat(str(self.__row["end_date"])):
            return "Kadaluarsa"
        if today < date.fromisoformat(str(self.__row["start_date"])):
            return "Jadwal"
        return "Aktif"

    def to_dict(self) -> dict[str, Any]:
        """Bentuk respons: numeric-as-string jadi angka, plus `status` turunan."""
        row = dict(self.__row)
        for key in _NUMERIC_FIELDS:
            if row.get(key) is not None:
                row[key] = float(row[key])
        row["status"] = self.status
        return row
```

```python
# backend/app/api/v1/categories.py

from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.api.deps import CategorySvc
from app.services.kesalahan_katalog import EntriTidakDitemukan, operasi_katalog
from app.core.security import UserPayload, require_admin
from app.schemas.category import CategoryCreate, CategoryResponse, CategoryUpdate
from app.schemas.common import ApiResponse

router = APIRouter(prefix="/categories", tags=["Kategori"])

@router.get("/{category_id}", response_model=ApiResponse[CategoryResponse])
async def get_category(category_id: str, service: CategorySvc):
    cat = service.get_by_id(category_id)
    if not cat:
        raise EntriTidakDitemukan(f"Kategori dengan ID {category_id} tidak ditemukan.")
    return ApiResponse(
        sukses=True,
        pesan="Detail kategori berhasil dimuat.",
        data=cat,
    )
```

**Alasan & Dampak ke Kode**

> "Saya memisahkan bentuk respons (`PromoView`) dari HTTP (`get_category`) agar tiap perubahan punya satu titik sentuh. Menambah kolom respons cukup mengubah view, sedangkan router tetap tidak menyentuh database."

<a id="ocp"></a>

**O — Open/Closed Principle**

**Pengertian**
Software entity sebaiknya terbuka untuk ekstensi dan tertutup untuk modifikasi.

**Tujuan**
Menambah perilaku baru dengan menambah class atau entri registry, bukan mengubah cabang `if/elif` yang sudah teruji.

**Masalah yang Diselesaikan**
Setiap tipe penyesuaian stok baru memaksa `adjust_stock` diedit, sehingga risiko regresi naik.

**Contoh Kode yang Kurang Baik**
`InventoryService.adjust_stock` memilih rumus stok lewat `if/elif` berdasarkan `payload.type`. Tipe baru berarti mengubah method ini.

```python
# backend/app/services/inventory_service.py

    def adjust_stock(self, payload: StockAdjustmentRequest) -> dict[str, Any]:
        """Sesuaikan stok langsung di tabel `books` (RPC `adjust_stock` tidak ada
        di database live). Penyesuaian manual lewat jalur ini; pemotongan karena
        penjualan dilakukan `OrderService.create`, dan pengembaliannya dilakukan
        `OrderService.update_status` saat pesanan dibatalkan."""
        res = self._client.table("books").select("stock, title").eq("id", payload.product_id).single().execute()
        book = res.data
        if not book:
            raise ValueError(f"Produk dengan ID {payload.product_id} tidak ditemukan.")

        stock_before = int(book.get("stock") or 0)

        if payload.type in ("Restok", "Retur"):
            stock_after = stock_before + abs(payload.quantity)
        elif payload.type == "Penjualan":
            stock_after = stock_before - abs(payload.quantity)
        else:  # Penyesuaian: nilai quantity adalah stok baru
            stock_after = payload.quantity

        if stock_after < 0:
            raise ValueError(f"Stok produk {book.get('title')} tidak mencukupi (sisa {stock_before}).")

        self._client.table("books").update({"stock": stock_after}).eq("id", payload.product_id).execute()

        return {
            "product_id": payload.product_id,
            "title": book.get("title"),
            "stock_before": stock_before,
            "stock_after": stock_after,
            "sukses": True,
        }
```

**Refactoring**
`AiReviewService` tidak mengenal provider mana pun; daftar provider disusun di `build_review_service`, sehingga provider baru cukup ditambahkan ke daftar.

```python
# backend/app/services/ai_review_service.py

class AiReviewService:
    """Urutan provider + cache; tidak tahu detail provider mana pun."""

    def __init__(self, cache: ReviewCache, providers: Sequence[ReviewProvider]) -> None:
        self._cache = cache
        self._providers = tuple(providers)

    async def generate(self, request: ReviewRequest) -> AIReviewResponse:
        cached = self._cache.get(request.cache_key)
        if cached is not None:
            return cached

        for provider in self._providers:
            review = await provider.generate(request)
            if review is not None:
                self._cache.put(request.cache_key, review)
                return review

        # Rule-based selalu tersedia sebagai provider terakhir, jadi baris ini
        # hanya tercapai bila daftar provider disusun salah.
        raise RuntimeError("Tidak ada provider ulasan AI yang menghasilkan ulasan.")

def build_review_service() -> AiReviewService:
    """Susun provider sesuai konfigurasi. Titik ekstensi untuk provider baru."""
    providers: list[ReviewProvider] = []
    api_key = os.getenv("OPENROUTER_API_KEY", settings.OPENROUTER_API_KEY)
    if api_key:
        model = (
            os.getenv("OPENROUTER_MODEL", settings.OPENROUTER_MODEL)
            or "nvidia/nemotron-3-ultra-550b-a55b:free"
        )
        providers.append(OpenRouterReviewProvider(api_key=api_key, model=model))
    providers.append(RuleBasedReviewProvider())
    return AiReviewService(_CACHE, providers)
```

**Penjelasan Kode**
- `AiReviewService.generate` hanya mengulang `self._providers`; tidak ada `if provider.name == ...`.
- `build_review_service` adalah satu-satunya tempat provider dipilih dan diurutkan.
- Menambah provider baru berarti menambah satu class dan satu baris `append`, tanpa menyentuh loop.

**Kesalahan Umum**
- Memakai inheritance untuk semua hal. OCP juga dapat dicapai lewat komposisi, fungsi callback, atau registry.
- Menambah subclass yang sebenarnya hanya membungkus satu `if`, tanpa menyederhanakan pemanggil.

**Penerapan di Backend Python**  
`MarketplaceAdapter` (`backend/app/services/marketplace/base.py`) menetapkan kontrak `build_search_url()`. Marketplace baru menjadi subclass yang mengisi method itu, lalu didaftarkan tanpa mengubah pemanggil.

```python
# backend/app/services/marketplace/base.py

class MarketplaceAdapter(ABC):
    """Satu marketplace. Subclass mengisi identitas dan cara mencari halamannya.

    `fetch` sengaja **konkret**: alur tentukan-URL → ambil → baca → pilih terbaik
    sama untuk semua marketplace. Adapter yang responsnya bukan HTML (mis. API
    JSON) cukup meng-override `parse`, dan yang punya aturan kecocokan berbeda
    cukup menaikkan `match_threshold`.
    """

    slug: str = ""
    label: str = ""
    match_threshold: float = MATCH_THRESHOLD

    @abstractmethod
    def build_search_url(self, keyword: str) -> str:
        """URL halaman pencarian untuk `keyword`."""
        raise NotImplementedError
```

```python
# backend/app/services/marketplace/adapters/catalog.py

from urllib.parse import quote_plus


def _quote(value: str) -> str:
    """Kata kunci siap tempel di URL: spasi jadi `+`, sisanya di-escape."""
    return quote_plus(" ".join((value or "").split()) or "buku")


class ShopeeAdapter(MarketplaceAdapter):
    """Shopee Indonesia — `/search?keyword=`."""

    slug = "shopee"
    label = "Shopee"

    def build_search_url(self, keyword: str) -> str:
        return f"https://shopee.co.id/search?keyword={_quote(keyword)}"
```

```python
# backend/app/services/marketplace/registry.py

ADAPTER_CLASSES: tuple[type[MarketplaceAdapter], ...] = (
    GoogleBooksAdapter,
    TokopediaAdapter,
    ShopeeAdapter,
    LazadaAdapter,
    BlibliAdapter,
    GramediaAdapter,
    PeriplusAdapter,
    OpenLibraryAdapter,
)
```

`get_adapter(slug)` membangun `_REGISTRY` dari tuple ini, sehingga toko baru tidak memerlukan cabang `if` di service.

Pola yang sama dipakai `RepositoriSupabase` (`backend/app/services/repositori_tabel.py`): `RepositoriPromo` menambah semantik baca tabel `promos` tanpa mengubah kelas induk, dan hook `_before_delete()` pada `PromoService` menambah pemeriksaan sebelum hapus tanpa mengubah `SupabaseTableService.delete()`.

**Alasan & Dampak ke Kode**

> "Saya menambah marketplace lewat subclass dan registry, bukan menambah cabang `if slug == ...` di service. Toko baru cukup mengisi `build_search_url()` dan satu baris `ADAPTER_CLASSES`, sehingga alur `fetch()` yang sudah teruji tidak berubah."

<a id="lsp"></a>

**L — Liskov Substitution Principle**

**Pengertian**
Subclass harus dapat menggantikan parent type tanpa merusak correctness atau kontrak perilaku program.

**Tujuan**
Menjaga agar pemanggil yang hanya tahu tipe induk tetap benar untuk semua subclass.

**Masalah yang Diselesaikan**
Subclass yang mengubah bentuk hasil membuat pemanggil gagal meski tipenya cocok.

**Contoh Kode yang Kurang Baik**
Kontrak `BookReader` menjanjikan `list[dict[str, Any]]`, tetapi `OrmBookRepository.list_page` mengembalikan `list[Book]`.

```python
# backend/app/services/base.py

class BookReader(Protocol):
    """Kontrak baca katalog jalur **async** (SQLAlchemy).

    Dua jalur baca tidak bisa berbagi satu kontrak: `OrmBookRepository` memakai
    `AsyncSession` (method `async`), sedangkan `RestBookRepository` memakai klien
    `supabase` yang sinkron. Memaksakan satu signature bersama membuat typing
    salah untuk salah satunya — persis kesalahan yang dulu ada di sini, ketika
    ABC mendeklarasikan `get()` sinkron sementara implementasi ORM-nya `async`.

    Karena itu kontrak dipisah per model eksekusi. Pemanggil memilih jalur
    eksplisit (`load_book_for_read` memilih keduanya dengan urutan fallback),
    bukan menukar objek dengan tipe yang sama.
    """

    async def get(self, book_id: UUID) -> dict[str, Any] | None:
        """Satu buku sebagai dict; `None` bila barisnya tidak ada."""
        ...

    async def list_page(
        self, page: int, page_size: int, q: str | None
    ) -> tuple[list[dict[str, Any]], int]:
        """Satu halaman buku (dict) beserta total baris."""
        ...
```

```python
# backend/app/services/book_service.py

    async def list_page(self, page: int, page_size: int, q: str | None) -> tuple[list[Book], int]:
        """Satu halaman buku (objek ORM) beserta total baris untuk paginasi."""
        filters = self._search_filters(q)
        count_query = select(func.count()).select_from(Book).where(*filters)
        total = (await self._db.execute(count_query)).scalar_one()
        query = (
            select(Book)
            .where(*filters)
            .order_by(Book.created_at.desc(), Book.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        books = (await self._db.execute(query)).scalars().all()
        return books, total
```

**Refactoring**
`RestBookRepository.list_page` memenuhi kontrak: mengembalikan `list[dict[str, Any]]` dan total baris.

```python
# backend/app/services/book_service.py

    def list_page(self, page: int, page_size: int, q: str | None) -> tuple[list[dict[str, Any]], int]:
        """Satu halaman buku (dict) beserta total baris untuk paginasi."""
        offset = (page - 1) * page_size
        sb_query = self._client.table("books").select("*", count="exact")
        term = self._search_term(q)
        if term is not None:
            sb_query = sb_query.or_(f"title.ilike.%{term}%,author.ilike.%{term}%,isbn.ilike.%{term}%")
        res = sb_query.order("created_at", desc=True).range(offset, offset + page_size - 1).execute()
        items = res.data or []
        total = res.count if res.count is not None else len(items)
        return items, total
```

**Penjelasan Kode**
- Nama method dan jumlah parameter sama, tetapi tipe hasil berbeda; pemanggil yang mengindeks `items[0]["title"]` gagal pada jalur ORM.
- `RestBookRepository` adalah pengganti yang benar karena bentuk hasilnya sama dengan kontrak.
- Memperbaiki jalur ORM cukup mengubah pemetaan hasil, bukan kontraknya.

**Kesalahan Umum**
- Menyatakan inheritance sebagai bukti LSP tanpa memeriksa perilaku dan tipe hasil.
- Memakai `isinstance()` di pemanggil untuk menambal subclass yang tidak patuh; itu tanda kontraknya salah.

**Penerapan di Backend Python**  
Kontrak `RepositoriTabel.ambil()` di `backend/app/services/repositori_tabel.py` mendeklarasikan hasil `Baris | None`. `RepositoriPromo` memenuhinya; `RepositoriKategori` tidak.

```python
# backend/app/services/repositori_tabel.py

class RepositoriKategori(RepositoriSupabase):
    def ambil(self, kolom: str, identitas: str) -> Baris | None:
        """Pertahankan error PostgREST bila single tidak menemukan satu baris."""
        return self._tabel().select(kolom).eq("id", identitas).single().execute().data


class RepositoriPromo(RepositoriSupabase):
    def ambil(self, kolom: str, identitas: str) -> Baris | None:
        """Kembalikan None bila promo tidak ditemukan."""
        rows = self._tabel().select(kolom).eq("id", identitas).execute().data
        return rows[0] if rows else None
```

**Alasan & Dampak ke Kode**

> "Saya memakai `RepositoriPromo` sebagai pengganti `RepositoriTabel` karena hasil kosong dikembalikan sebagai `None`, sesuai kontrak. `RepositoriKategori` justru melempar error dari `.single()`, jadi belum dapat dipertukarkan tanpa mengubah pemanggil."

**Catatan:** `RepositoriKategori.ambil` perlu mengembalikan `None` atau kontraknya perlu dinyatakan ulang. Pola serupa ada di `BookReader.list_page` (`backend/app/services/base.py`), yang menjanjikan `list[dict[str, Any]]`, sementara `OrmBookRepository.list_page` (`backend/app/services/book_service.py:97`) mengembalikan `list[Book]`.

<a id="isp"></a>

**I — Interface Segregation Principle**

**Pengertian**
Client tidak seharusnya dipaksa bergantung pada interface yang tidak dibutuhkannya.

**Tujuan**
Memecah kontrak besar menjadi beberapa kontrak kecil yang sesuai kebutuhan pemakai.

**Masalah yang Diselesaikan**
Client yang tidak memakai kemampuan tertentu tetap harus membawa method kosong atau penjaga yang melempar error.

**Contoh Kode yang Kurang Baik**
Endpoint sesi advisor tidak membaca katalog, tetapi `BookAdvisorService` tetap meminta `AdvisorCatalog`. `_NoCatalog` dipasang sebagai penjaga agar pemanggilan yang salah terlihat.

```python
# backend/app/api/v1/book_advisor.py

class _NoCatalog:
    """Katalog yang tidak boleh dipakai — untuk endpoint yang tidak membaca buku.

    Endpoint riwayat/preferensi/feedback tidak memindai katalog; memberi
    objek ini membuat pelanggaran kontrak terlihat saat pengujian, bukan
    diam-diam menjalankan kueri tak perlu.
    """

    async def search(self, *_args, **_kwargs):  # pragma: no cover - jaring pengaman
        raise RuntimeError("Endpoint ini tidak membaca katalog.")

def _session_service(db: AsyncSession | None) -> BookAdvisorService:
    """Service untuk satu permintaan; katalog hanya disuntikkan bila ada DB."""
    catalog = SqlAdvisorCatalog(db) if db is not None else _NoCatalog()
    return build_service(catalog, session_store)
```

**Refactoring**
Kontrak CRUD dipisah dari kontrak detail: `LayananTabel` hanya berisi empat operasi yang dipakai semua router, sedangkan `LayananKategori` menambah `get_by_id()` untuk router kategori.

```python
# backend/app/services/kontrak_tabel.py

class LayananTabel(ABC, Generic[Buat, Ubah]):
    """DIP: router memakai kontrak CRUD tanpa mengenal Supabase."""

    @abstractmethod
    def get_all(self) -> list[Baris]:
        """Ambil daftar terurut."""

    @abstractmethod
    def create(self, payload: Buat) -> Baris:
        """Buat satu baris."""

    @abstractmethod
    def update(self, identitas: str, /, payload: Ubah) -> Baris:
        """Perbarui baris berdasarkan ID."""

    @abstractmethod
    def delete(self, identitas: str, /) -> None:
        """Hapus baris berdasarkan ID."""

class LayananKategori(LayananTabel[Buat, Ubah]):
    """ISP: hanya router kategori memerlukan pembacaan detail."""

    @abstractmethod
    def get_by_id(self, category_id: str) -> Baris | None:
        """Ambil detail satu kategori."""
```

**Penjelasan Kode**
- Router promo memakai `LayananTabel`, sehingga tidak wajib menyediakan `get_by_id()`.
- Router kategori memakai `LayananKategori` karena endpoint detail memang membutuhkannya.
- Klien tidak lagi membawa method yang tidak dipakai; itulah inti ISP.

**Kesalahan Umum**
- Memecah setiap method menjadi interface sendiri, sehingga pemanggil harus merangkai terlalu banyak tipe.
- Membuat interface kecil tetapi isinya tetap memaksa implementasi yang tidak dipakai.

**Penerapan di Backend Python**  
`LayananKategori` menambah `get_by_id()` di atas `LayananTabel`, sehingga hanya router kategori yang bergantung pada pembacaan detail.

```python
# backend/app/services/kontrak_tabel.py

from abc import ABC, abstractmethod
from typing import Any, Generic, TypeVar

Buat = TypeVar("Buat", contravariant=True)
Ubah = TypeVar("Ubah", contravariant=True)
Baris = dict[str, Any]


class LayananTabel(ABC, Generic[Buat, Ubah]):
    """DIP: router memakai kontrak CRUD tanpa mengenal Supabase."""

    @abstractmethod
    def get_all(self) -> list[Baris]:
        """Ambil daftar terurut."""

    @abstractmethod
    def create(self, payload: Buat) -> Baris:
        """Buat satu baris."""

    @abstractmethod
    def update(self, identitas: str, /, payload: Ubah) -> Baris:
        """Perbarui baris berdasarkan ID."""

    @abstractmethod
    def delete(self, identitas: str, /) -> None:
        """Hapus baris berdasarkan ID."""


class LayananKategori(LayananTabel[Buat, Ubah]):
    """ISP: hanya router kategori memerlukan pembacaan detail."""

    @abstractmethod
    def get_by_id(self, category_id: str) -> Baris | None:
        """Ambil detail satu kategori."""
```

```python
# backend/app/services/advisor/catalog.py

class AdvisorCatalog(Protocol):
    """Kontrak baca katalog untuk advisor; dipenuhi repository SQL dan fake uji."""

    async def search(self, preferences: BookPreferences, *, limit: int = MAX_CANDIDATES) -> list[CandidateBook]:
        """Kandidat yang lolos syarat wajib, sebelum ranking."""
```

**Alasan & Dampak ke Kode**

> "Saya memisahkan `get_by_id()` dari kontrak CRUD agar router promo tidak bergantung pada operasi detail. Kontrak advisor hanya meminta `search()`, sehingga fake di test tidak perlu meniru seluruh repository."

<a id="dip"></a>

**D — Dependency Inversion Principle**

**Pengertian**
High-level module tidak seharusnya bergantung pada low-level module; keduanya bergantung pada abstraction.

**Tujuan**
Memungkinkan penggantian implementasi tanpa mengubah aturan bisnis.

**Masalah yang Diselesaikan**
Service yang memakai klien konkret sebagai default sulit diuji dan terkunci pada satu penyimpanan.

**Contoh Kode yang Kurang Baik**
`AuthService` menerima override opsional, tetapi default-nya tetap `supabase_admin` dan `supabase_anon` yang konkret.

```python
# backend/app/services/auth_service.py

    def __init__(self, *, admin: Any | None = None, anon: Any | None = None) -> None:
        self._admin_override = admin
        self._anon_override = anon

    @property
    def _admin(self) -> Any:
        return self._admin_override or supabase_admin

    @property
    def _anon(self) -> Any:
        return self._anon_override or supabase_anon
```

**Refactoring**
`BookAdvisorService` mewajibkan kolaborator lewat kontrak: `AdvisorCatalog`, `AdvisorSessionStore`, dan `ModelClient` tidak punya implementasi default.

```python
# backend/app/services/advisor/service.py

    def __init__(
        self,
        *,
        catalog: AdvisorCatalog,
        store: AdvisorSessionStore,
        model: ModelClient,
        weights: dict[str, float] | None = None,
    ) -> None:
        self._catalog = catalog
        self._store = store
        self._model = model
        self._weights = weights
```

**Penjelasan Kode**
- `AuthService` tetap dapat diuji karena ada parameter override, tetapi default-nya tetap membaca global `supabase_admin`/`supabase_anon`, jadi arah dependensinya masih ke object konkret.
- `BookAdvisorService` tidak mengimpor implementasi; `catalog`, `store`, dan `model` wajib diberikan pemanggil, dan `build_service()` yang memilih implementasi nyata.
- Hasilnya, fake dapat dipakai di test tanpa patch modul.

**Kesalahan Umum**
- Menyamakan DIP dengan Dependency Injection. DIP adalah arah dependensi; DI adalah teknik memasukkan object. DI tanpa abstraction tetap melanggar DIP.
- Membuat abstraction hanya karena "bagus", padahal hanya ada satu implementasi dan tidak ada rencana penggantian.

**Penerapan di Backend Python**  
Router kategori menerima `CategorySvc`; provider mengembalikan `LayananKategori`, bukan class konkret.

```python
# backend/app/api/deps.py

from typing import Annotated

from fastapi import Depends, HTTPException, status

from app.schemas.category import CategoryCreate, CategoryUpdate
from app.services.category_service import category_service
from app.services.kontrak_tabel import LayananKategori, LayananTabel


def get_category_service() -> LayananKategori[CategoryCreate, CategoryUpdate]:
    return category_service


CategorySvc = Annotated[LayananKategori[CategoryCreate, CategoryUpdate], Depends(get_category_service)]
```

```python
# backend/app/api/v1/categories.py

from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.api.deps import CategorySvc
from app.services.kesalahan_katalog import EntriTidakDitemukan, operasi_katalog
from app.core.security import UserPayload, require_admin
from app.schemas.category import CategoryCreate, CategoryResponse, CategoryUpdate
from app.schemas.common import ApiResponse

router = APIRouter(prefix="/categories", tags=["Kategori"])

@router.get("", response_model=ApiResponse[list[CategoryResponse]])
async def list_categories(service: CategorySvc):
    categories = service.get_all()
    return ApiResponse(
        sukses=True,
        pesan="Daftar kategori berhasil dimuat.",
        data=categories,
    )
```

**Alasan & Dampak ke Kode**

> "Saya menginjeksi service melalui `CategorySvc` agar router hanya mengenal kontrak `LayananKategori`. Test dapat mengganti provider lewat `dependency_overrides` tanpa mengubah endpoint."

DIP mengatur arah dependensi; DI hanya teknik menyediakan object. `Depends(get_category_service)` adalah DI, dan DIP terpenuhi karena tipe yang diminta adalah `LayananKategori`, bukan `CategoryService`.

<a id="studi-kasus"></a>

## Studi Kasus SOLID pada Backend FastAPI

Studi kasus memakai fitur akun yang benar-benar ada. Proyek ini belum punya modul `users` terpisah.

```text
backend/app/
├── api/v1/auth.py        # Router: login, register, me
├── services/auth_service.py  # Service: aturan akun
├── models/profile.py     # Model: tabel profiles
└── schemas/auth.py       # Schema: request dan response
```

| Layer | File | Peran |
|---|---|---|
| Router | `backend/app/api/v1/auth.py` | Menerima HTTP, memanggil service, membungkus `ApiResponse`. |
| Service | `backend/app/services/auth_service.py` | Aturan login/registrasi dan pembacaan profil. |
| Akses data | `supabase_anon` dan `supabase_admin` di dalam service | Belum ada repository terpisah. |
| Model | `backend/app/models/profile.py` | Struktur tabel `profiles` untuk fitur lain. |
| Schema | `backend/app/schemas/auth.py` | Validasi input dan bentuk respons. |

```python
# backend/app/api/v1/auth.py

from fastapi import APIRouter, Depends, HTTPException

from app.core.service_error import ServiceError
from app.schemas.auth import (
    LoginRequest,
    RegisterRequest,
    TokenResponse,
    UserProfileResponse,
)
from app.schemas.common import ApiResponse
from app.services.auth_service import AuthService

router = APIRouter(prefix="/auth", tags=["Autentikasi"])


def _http(exc: ServiceError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.detail)


@router.post("/login", response_model=ApiResponse[TokenResponse])
async def login(payload: LoginRequest, service: AuthSvc):
    try:
        token = service.login(payload)
    except ServiceError as exc:
        raise _http(exc) from None
    return ApiResponse(sukses=True, pesan="Login berhasil", data=token)
```

```python
# backend/app/services/auth_service.py

from typing import Any

from app.core.security import UserPayload
from app.core.service_error import ServiceError
from app.schemas.auth import (
    LoginRequest,
    RegisterRequest,
    TokenResponse,
    UserProfileResponse,
)


class AuthError(ServiceError):
    """Kegagalan autentikasi dengan status HTTP siap pakai."""


class AuthService:
    def _profile_row(self, user_id: str) -> dict[str, Any]:
        res = self._admin.table("profiles").select("*").eq("id", user_id).single().execute()
        return res.data or {}


    def get_profile(self, user: UserPayload) -> UserProfileResponse:
        """Profil pemilik token; `id`/`email` dari klaim, sisanya dari tabel."""
        data = self._profile_row(user.id)
        return UserProfileResponse(
            id=user.id,
            email=user.email or "",
            full_name=data.get("full_name", user.user_metadata.get("full_name", "Pengguna")),
            role=data.get("role", user.role),
            avatar_url=data.get("avatar_url"),
            created_at=data.get("created_at", ""),
        )
```

```python
# backend/app/schemas/auth.py

class UserProfileResponse(BaseModel):
    id: str
    email: str
    full_name: str
    role: str
    avatar_url: str | None = None
    created_at: str
```

**Alur Permintaan**

```text
POST /api/v1/auth/login
  -> login()                    # HTTP: baca payload, tangani ServiceError
  -> AuthSvc                    # Depends(get_auth_service)
  -> AuthService.login()        # aturan akun
  -> supabase_anon.auth         # verifikasi kredensial
  -> supabase_admin.table()     # baca profiles
  -> ApiResponse[TokenResponse] # respons seragam
```

**Catatan:** `AuthService` masih memanggil Supabase langsung; repository user belum dipisah. Langkah berikutnya adalah membuat `ProfileRepository` dengan kontrak `get_by_id()` dan menyuntikkannya lewat provider di `backend/app/api/deps.py`. Itu usulan, bukan kode yang sudah ada.

<a id="slide-10"></a>

## Penerapan Exception Handling

**Skenario Error yang Ditangani**  
Custom exception saat promo yang akan diubah tidak ditemukan. `PromoNotFound` mewarisi status 404 dari `EntriTidakDitemukan`; handler FastAPI menangkapnya melalui class induk `KesalahanKatalog`.

```python
# backend/app/services/kesalahan_katalog.py

class KesalahanKatalog(ValueError):
    """Operasi katalog ditolak; pesannya menjadi detail respons."""

    status_code = 400


class EntriTidakDitemukan(KesalahanKatalog):
    """Kategori atau promo yang diminta tidak tersedia."""

    status_code = 404


class PromoNotFound(EntriTidakDitemukan):
    """Promo yang akan diubah atau dihapus tidak tersedia."""
```

```python
# backend/app/main.py

import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.services.kesalahan_katalog import KesalahanKatalog


@app.exception_handler(KesalahanKatalog)
async def tangani_kesalahan_katalog(request: Request, exc: KesalahanKatalog) -> JSONResponse:
    """Pertahankan format detail API dan catat kegagalan operasi katalog."""
    if exc.__cause__ is not None:
        logging.getLogger(__name__).warning("Operasi katalog gagal: %s %s (%s)", request.method,
                                            request.url.path, type(exc.__cause__).__name__)
    return JSONResponse(status_code=exc.status_code, content={"detail": str(exc)})
```

**Contoh Output Pesan Error**  
HTTP 404 dari `backend/tests/test_promos.py::test_patch_missing_promo_returns_404`, saat mock Supabase mengembalikan daftar kosong.

```json
{"detail":"Promo dengan ID bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb tidak ditemukan."}
```

**Alasan & Fungsi Utama**

> "Saya menangani exception katalog di satu tempat agar kegagalan yang sudah dikenal tidak berakhir sebagai error server yang tidak tertangani. Pengguna mendapat status 404 dan tahu ID promo mana yang tidak ditemukan."

<a id="slide-11"></a>

## Penerapan Koleksi & Generik

**Struktur yang Digunakan**  
Menggunakan `list[T]` pada class `PaginatedResponse` di `backend/app/schemas/common.py` untuk menampung item satu halaman.

```python
# backend/app/schemas/common.py

from pydantic import BaseModel, Field


class PaginationMeta(BaseModel):
    total: int
    page: int
    limit: int
    total_pages: int


class PaginatedResponse[T](BaseModel):
    sukses: bool = True
    pesan: str = "Data berhasil diambil"
    data: list[T]
    meta: PaginationMeta
```

`[T]` mendeklarasikan parameter tipe pada class; `list[T]` memakai parameter itu sebagai tipe setiap item. Sintaks ini memakai PEP 695, sehingga membutuhkan Python 3.12 atau lebih baru.

**Alasan & Fungsi Utama**

> "Saya memakai list bertipe agar satu halaman dapat berisi jumlah item yang berbeda tanpa mengganti model respons. Ketika `T` ditentukan, Pydantic dapat memvalidasi tipe item tanpa casting manual di pemanggil."

<a id="slide-12"></a>

## Kesimpulan & Sesi Diskusi

- Kontrak repository menetapkan operasi yang sama tanpa menyeragamkan cara kategori dan promo membaca satu baris.
- Kontrak service dan provider FastAPI membuat router kategori dapat diuji tanpa database.
- Exception handler menjaga bentuk respons gagal, sedangkan model halaman generik menjaga tipe item pada respons berhasil.

Seluruh konsep OOP lanjutan telah terintegrasi untuk meningkatkan skalabilitas dan keamanan kode proyek.

**Terima Kasih**
