# OCP pada `InventoryService.adjust_stock`

Dokumen ini terdiri dari dua bagian:

1. **Konsep dan masalah** — konsep OCP, kode `adjust_stock` sebelum refactor,
   dan apa yang salah dengan percabangan `if/elif`-nya.
2. **Solusi refactoring** — kode lengkap setiap class sesudah refactor
   (OOP, `ABC` + `@abstractmethod`, OCP), dengan pola yang sama seperti
   `AiReviewService.generate`: pemanggil tidak mengecek varian satu per satu.

---

## 1. Konsep dan masalah: sebelum refactoring

**O — Open/Closed Principle:** class **terbuka untuk ekstensi** (class baru
ditambahkan), namun **tertutup untuk modifikasi** (kode yang sudah stabil tidak
disentuh). Masalah yang dicegah utamanya: **percabangan `if/elif` berulang yang
rawan bug setiap kali ada fitur baru** — satu lupa edit, perilaku lama berubah.
Titik ujinya sederhana: *berapa banyak kode lama yang harus disentuh untuk
menambah satu varian baru?*

Pergerakan stok punya empat jenis (`Restok`, `Penjualan`, `Penyesuaian`,
`Retur`), dan masing-masing punya rumus stok akhir sendiri. Sebelum refactor,
`InventoryService.adjust_stock` — `backend/app/services/inventory_service.py`
(lihat `git show HEAD:backend/app/services/inventory_service.py`) — memilih rumus
lewat rantai `if/elif`. Berikut method lengkapnya:

```python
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

**Masalahnya:**

1. **Varian baru = edit method inti.** Menambah jenis (mis. `KoreksiOpname`
   yang `quantity`-nya selisih bertanda) berarti mengubah `adjust_stock`,
   yaitu method yang juga memegang query, validasi stok negatif, dan update
   tabel — tiga alasan berubah dalam satu blok.
2. **`else` adalah jebakan.** Cabang terakhir adalah "Penyesuaian", yang
   artinya **stok diganti angka dari klien**. Setiap jenis yang lolos ke
   `else` (salah ketik, nilai baru dari klien, string kosong) berubah menjadi
   "atur ulang stok" — perilaku paling merusak di domain inventori, tanpa
   error apa pun.
3. **Rumus tidak bisa diuji sendiri.** Untuk menguji "Retur menambah stok",
   tes harus menyiapkan klien Supabase palsu, baris `books`, dan payload —
   padahal yang diuji hanya satu baris aritmetika.
4. **Akses database menyatu dengan aturan domain.** Rantai
   `.table("books").select(...)` dan `.update(...)` ditulis langsung di method
   yang sama dengan rumus stok, sehingga repository tidak bisa diganti dan tes
   harus meniru rantai PostgREST.
5. **Hasil dan aturan stok berupa variabel lepas.** `stock_before`,
   `stock_after`, cek negatif, dan dict respons tersebar di method. Tidak ada
   objek yang menjamin "stok sesudah" selalu valid, dan aturannya tidak bisa
   diuji tanpa menjalankan seluruh method.

Kelas masalah yang sama sudah dikenali di modul pembayaran: memilih cara bayar
lewat `if/elif` berdasarkan string membuat setiap metode baru menyentuh fungsi
pembayaran yang sudah ada. OCP menyelesaikannya dengan satu kontrak abstrak
dan satu class per varian:

```python
from abc import ABC, abstractmethod

class Payment(ABC):
    @abstractmethod
    def pay(self, amount: int):
        pass

class QRIS(Payment):
    def pay(self, amount: int):
        print(f"Pay {amount} with QRIS")

class Transfer(Payment):
    def pay(self, amount: int):
        print(f"Pay {amount} with Transfer")
```

Pola inilah yang dipakai untuk `adjust_stock`: **`AturanPergerakanStok`** adalah
`Payment`, dan **`Restok` / `Penjualan` / `Penyesuaian` / `Retur`** adalah
`QRIS` / `Transfer`-nya.

Catatan: `StockMovementType` di `app/schemas/inventory.py` (Literal Pydantic)
memang sudah menolak jenis asing di batas API. Tetapi service tidak boleh
mengandalkan satu-satunya pagar itu: service juga dipanggil dari kode internal
dan tes, dan `else` yang permisif membuat pagar itu tidak terasa di level
domain.

---

## 2. Solusi refactoring: sesudah OCP

**Prinsipnya:** pemanggil **memanggil kontrak**, tanpa mengecek nama varian
satu per satu. `if/elif` yang dulu memilih rumus dipindahkan ke tempat
penentuan: katalog memetakan `type` → class, lalu pemanggil cukup memanggil
method kontraknya. Varian baru menambah class dan satu entri daftar; pemanggil
tidak disentuh.

### 2.1 Langkah refactoring

Sebelum refactor, `adjust_stock` mencampur lima tanggung jawab. Refactor
memindahkan tiap tanggung jawab ke class sendiri, berurutan:

| # | Bagian `adjust_stock` lama | Menjadi | Alasan dipisah |
|---|---|---|---|
| 1 | `if/elif/else` pemilihan rumus | `AturanPergerakanStok` (ABC) + `Restok`, `Retur`, `Penjualan`, `Penyesuaian`; dipilih lewat `ATURAN_PERGERAKAN` / `aturan_untuk()` | Ini inti OCP: jenis baru = subclass baru, bukan cabang baru. |
| 2 | `raise ValueError(...)` | `InventoryError` + `ProdukTidakDitemukan`, `StokTidakMencukupi`, `PergerakanStokTidakDikenal` | Kesalahan membawa status HTTP sendiri; layer API cukup `except InventoryError`. |
| 3 | `stock_before`, `stock_after`, cek negatif, dict respons | Entitas `StokProduk` (`terapkan()`, `ke_dict()`) | Aturan stok bisa diuji tanpa service atau database. |
| 4 | `.table("books").select(...)` / `.update(...)` | `RepositoriBuku` (ABC) + `RepositoriBukuSupabase` | Akses data tidak menyatu dengan aturan domain; tes memakai repositori in-memory. |
| 5 | Satu class `InventoryService` berisi tiga method | Kontrak per operasi: `BacaRiwayatStok`, `SesuaikanStok`, `BacaStokKritis` (ABC) + satu service per operasi + `InventoryServiceGabungan` (facade) | Setiap operasi satu class; router bergantung pada kontrak operasi, bukan class konkret. |

Baris 5 adalah OCP di level *operasi*: dulu `InventoryService` satu class
konkret berisi tiga method, sehingga operasi keempat berarti mengedit class
yang sama. Sekarang setiap operasi adalah class sendiri, dan
`InventoryServiceGabungan` hanya merangkai — operasi baru tidak mengubah
`PergerakanStokService`, `PenyesuaianStokService`, maupun `StokKritisService`.

#### OCP bertingkat: dua titik ekstensi

| Tingkat | Kontrak (ABC) | Varian | Titik ekstensi |
|---|---|---|---|
| Jenis pergerakan stok | `AturanPergerakanStok` | `Restok`, `Retur`, `Penjualan`, `Penyesuaian` | `ATURAN_PERGERAKAN` |
| Operasi inventori | `BacaRiwayatStok`, `SesuaikanStok`, `BacaStokKritis` | `PergerakanStokService`, `PenyesuaianStokService`, `StokKritisService` | `InventoryServiceGabungan.__init__` (`pergerakan=`, `penyesuaian=`, `stok_kritis=`) |

Keduanya mengikuti rumus yang sama: **kontrak abstrak + subclass per varian +
satu titik pendaftaran**, dan pemanggil tidak pernah mengecek nama varian.

#### Kenapa kontrak dipisah per operasi, bukan satu ABC lebar

Versi antara refactor ini sempat memakai satu ABC `InventoryService` dengan tiga
`@abstractmethod`, lalu setiap subclass menulis `raise NotImplementedError`
untuk dua method yang bukan urusannya:

```python
class PergerakanStokService(InventoryService):
    def get_movements(self, page=1, limit=10, product_id=None): ...
    def adjust_stock(self, payload): raise NotImplementedError(...)
    def get_low_stock_products(self): raise NotImplementedError(...)
```

Itu pelanggaran **LSP**: `PergerakanStokService` tidak bisa dipakai di tempat
yang mengharapkan `InventoryService`, karena `adjust_stock`-nya melempar
alih-alih menjalankan kontrak. **ISP** memperbaikinya: kontrak dipecah per
operasi, dan setiap class hanya mewarisi kontrak yang benar-benar ia penuhi.
Tidak ada lagi method yang hanya berisi `raise NotImplementedError`.

Konsekuensinya, `InventoryServiceGabungan` mewarisi **ketiga** kontrak sekaligus
dan meneruskan ke implementasi yang sah, sehingga ia tetap dapat menggantikan
kontrak mana pun tanpa kejutan (LSP). Router juga tidak lagi bergantung pada
facade konkret: `app/api/deps.py` menyediakan satu alias per kontrak, dan setiap
endpoint memakai alias sesuai operasi yang dipanggilnya:

```python
InventorySvc = Annotated[SesuaikanStok, Depends(get_inventory_service)]
RiwayatStokSvc = Annotated[BacaRiwayatStok, Depends(get_inventory_service)]
StokKritisSvc = Annotated[BacaStokKritis, Depends(get_inventory_service)]
```

Hasil akhir di `PenyesuaianStokService.adjust_stock`: tidak ada
`if payload.type == "Restok"`, `elif ... "Penjualan"`, atau `else`; yang tersisa
hanya `aturan_untuk(payload.type)` lalu `aturan.stok_akhir(...)`, dibungkus
`StokProduk.terapkan(...)` dan `RepositoriBuku`.

### 2.2 Pola yang sama di `AiReviewService`

`AiReviewService.generate` (`app/services/ai_review_service.py`) menyelesaikan
masalah yang sama dengan bentuk berbeda: ia **hanya melakukan iterasi pada
daftar `providers`** (`for provider in self._providers`) tanpa mengecek nama
provider. Provider baru cukup didaftarkan di `build_review_service()`.

| | `AiReviewService` | `InventoryService` |
|---|---|---|
| Kontrak abstrak | `ReviewProvider` | `AturanPergerakanStok`, `BacaRiwayatStok`, `SesuaikanStok`, `BacaStokKritis` |
| Varian | `OpenRouterReviewProvider`, `RuleBasedReviewProvider` | `Restok`, `Penjualan`, `Penyesuaian`, `Retur`; `PergerakanStokService`, `PenyesuaianStokService`, `StokKritisService` |
| Titik ekstensi | `build_review_service()` | `ATURAN_PERGERAKAN`, `InventoryServiceGabungan.__init__` |
| Cara memilih | coba berurutan sampai ada yang menghasilkan | pilih langsung satu class dari `type` |
| Cek `if nama == ...` | tidak ada | tidak ada |

Perbedaannya di cara memilih, bukan di prinsipnya: provider bersifat
cadangan berurutan, sedangkan jenis pergerakan ditentukan klien dan hanya
satu yang berlaku, sehingga pemilihan langsung lewat katalog lebih tepat
daripada iterasi.

### 2.3 Alur sesudah refactor

```
POST /api/v1/inventory/adjust
  └─ router: service: SesuaikanStok (alias `InventorySvc` di deps.py)
       try: service.adjust_stock(payload) except InventoryError → 400
       └─ InventoryServiceGabungan.adjust_stock()      # facade, meneruskan
            └─ PenyesuaianStokService.adjust_stock()
                 ├─ aturan = aturan_untuk(payload.type)       # pilih class aturan dari katalog
                 ├─ buku   = self._repositori.cari_stok(id)   # RepositoriBukuSupabase
                 ├─ StokProduk.terapkan(..., aturan=aturan)   # polymorphism: rumus milik class
                 │     └─ raise StokTidakMencukupi(...)       # exception class → 400
                 ├─ self._repositori.simpan_stok(id, stok)
                 └─ stok.ke_dict()                            # respons API
```

### 2.4 `stok_views.py` — kontrak dan subclass rumus

```python
"""Jenis pergerakan stok: rumus stok akhir per jenis, tanpa I/O.

Dulu `InventoryService.adjust_stock` memilih rumus lewat rantai `if/elif`
berdasarkan string jenis pergerakan, dengan `else` sebagai "Penyesuaian". Setiap
jenis baru (mis. "KoreksiOpname") berarti mengedit method yang sama, dan salah
ketik jenis berakhir diam-diam sebagai "stok diatur ulang" — perilaku yang
paling merusak. Sekarang setiap jenis adalah subclass dari `AturanPergerakanStok`,
dan jenis baru cukup menambah satu class lalu mendaftarkannya di
`ATURAN_PERGERAKAN` (OCP).

Modul ini murni (tanpa klien database), sehingga setiap rumus dapat diuji
sendiri-sendiri tanpa mock.
"""

from __future__ import annotations

from abc import ABC, abstractmethod


class JenisPergerakanTidakDikenal(ValueError):
    """Jenis pergerakan di luar `JENIS_PERGERAKAN`; stok tidak diubah."""


class AturanPergerakanStok(ABC):
    """Kontrak satu jenis pergerakan: hitung stok akhir dari stok sebelum."""

    #: Nilai string yang dikirim klien, sekaligus kunci di `ATURAN_PERGERAKAN`.
    jenis: str

    @abstractmethod
    def stok_akhir(self, stok_sebelum: int, jumlah: int) -> int:
        """Stok setelah pergerakan. Negatif dibiarkan agar pemanggil yang menolak."""
        ...


class PergerakanBerjumlah(AturanPergerakanStok):
    """Dasar untuk jenis yang `quantity` berarti **jumlah barang** yang masuk/keluar.

    `abs()` menjaga kontrak lama: klien yang mengirim `-5` untuk "Retur" tetap
    menambah stok 5, bukan mengurangi.
    """

    @abstractmethod
    def arah(self) -> int:
        """+1 jika barang masuk, -1 jika barang keluar."""
        ...

    def stok_akhir(self, stok_sebelum: int, jumlah: int) -> int:
        return stok_sebelum + self.arah() * abs(jumlah)


class Restok(PergerakanBerjumlah):
    """Barang masuk dari pemasok: stok bertambah."""

    jenis = "Restok"

    def arah(self) -> int:
        return 1


class Retur(PergerakanBerjumlah):
    """Barang kembali dari pembeli: stok bertambah."""

    jenis = "Retur"

    def arah(self) -> int:
        return 1


class Penjualan(PergerakanBerjumlah):
    """Barang keluar karena terjual: stok berkurang."""

    jenis = "Penjualan"

    def arah(self) -> int:
        return -1


class Penyesuaian(AturanPergerakanStok):
    """Stok fisik hasil opname: `quantity` adalah **stok baru**, bukan selisih."""

    jenis = "Penyesuaian"

    def stok_akhir(self, stok_sebelum: int, jumlah: int) -> int:
        return jumlah


#: Peta jenis → strategy. Instance aman dibagi karena tidak punya state.
#: Satu-satunya daftar: `JENIS_PERGERAKAN` di bawah diturunkan dari sini.
ATURAN_PERGERAKAN: dict[str, AturanPergerakanStok] = {
    aturan.jenis: aturan for aturan in (Restok(), Penjualan(), Penyesuaian(), Retur())
}

#: Jenis pergerakan yang diterima API. Harus sama dengan `StockMovementType` di
#: `app.schemas.inventory` dan divalidasi ulang oleh tes kontrak.
JENIS_PERGERAKAN = tuple(ATURAN_PERGERAKAN)


def aturan_untuk(jenis: str) -> AturanPergerakanStok:
    """Strategy untuk `jenis`; melempar `JenisPergerakanTidakDikenal` bila asing.

    Melempar (bukan jatuh ke "Penyesuaian") supaya salah ketik tidak pernah
    mengubah stok menjadi angka yang dikirim klien.
    """
    try:
        return ATURAN_PERGERAKAN[jenis]
    except KeyError as exc:
        raise JenisPergerakanTidakDikenal(
            f"Jenis pergerakan stok '{jenis}' tidak dikenal. "
            f"Pilihan yang tersedia: {', '.join(JENIS_PERGERAKAN)}."
        ) from exc


__all__ = [
    "ATURAN_PERGERAKAN",
    "JENIS_PERGERAKAN",
    "AturanPergerakanStok",
    "JenisPergerakanTidakDikenal",
    "Penjualan",
    "Penyesuaian",
    "PergerakanBerjumlah",
    "Restok",
    "Retur",
    "aturan_untuk",
]
```

`AturanPergerakanStok` hanya mewajibkan `stok_akhir`. `PergerakanBerjumlah`
menyediakan implementasinya sekali untuk tiga jenis yang hanya beda arah,
dan sisanya cukup menulis `arah()`. `Penyesuaian` (yang tidak punya "arah")
**tidak dipaksa** mewarisi hal yang tidak relevan.

`stok_akhir` sengaja **membiarkan hasil negatif**: penolakan stok negatif
adalah aturan alur (dan pesannya menyebut judul buku), bukan aturan rumus.

`JENIS_PERGERAKAN` diturunkan dari `ATURAN_PERGERAKAN`, bukan daftar terpisah,
sehingga menambah jenis tidak bisa membuat dua daftar berbeda. Tes kontrak
tetap membandingkannya dengan `StockMovementType` di skema Pydantic.

### 2.5 `inventory_errors.py` — kesalahan domain

```python
"""Kesalahan operasi inventori, dipetakan ke status HTTP oleh layer API."""

from http import HTTPStatus

from app.core.service_error import ServiceError
from app.services.stok_views import JenisPergerakanTidakDikenal


class InventoryError(ServiceError):
    """Kegagalan operasi inventori yang wajar terjadi (input atau data tidak ada)."""


class ProdukTidakDitemukan(InventoryError):
    """Produk yang stoknya disesuaikan tidak ada di tabel `books`."""

    def __init__(self, product_id: str) -> None:
        super().__init__(
            HTTPStatus.BAD_REQUEST,
            f"Produk dengan ID {product_id} tidak ditemukan.",
        )


class StokTidakMencukupi(InventoryError):
    """Stok akhir akan negatif; permintaan ditolak sebelum tabel diubah."""

    def __init__(self, title: str | None, stock_before: int) -> None:
        super().__init__(
            HTTPStatus.BAD_REQUEST,
            f"Stok produk {title} tidak mencukupi (sisa {stock_before}).",
        )


class PergerakanStokTidakDikenal(InventoryError):
    """Jenis pergerakan di luar pilihan; pembungkus dari `stok_views`."""

    def __init__(self, exc: JenisPergerakanTidakDikenal) -> None:
        super().__init__(HTTPStatus.BAD_REQUEST, str(exc))


__all__ = [
    "InventoryError",
    "PergerakanStokTidakDikenal",
    "ProdukTidakDitemukan",
    "StokTidakMencukupi",
]
```

### 2.6 `inventory_stok.py` — entitas `StokProduk`

```python
"""Entitas stok: satu produk, nilai stok sebelum, dan hasil pergerakan.

Dulu `adjust_stock` memegang `stock_before`, `stock_after`, aturan "stok tidak
boleh negatif", dan pembentukan dict hasil sekaligus. Semua itu sekarang milik
objek `StokProduk`, sehingga aturannya bisa diuji tanpa service dan database.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.services.inventory_errors import StokTidakMencukupi
from app.services.stok_views import AturanPergerakanStok


@dataclass(frozen=True)
class StokProduk:
    """Stok satu produk sebelum dan sesudah satu pergerakan."""

    product_id: str
    title: str | None
    stok_sebelum: int
    stok_sesudah: int

    @classmethod
    def terapkan(
        cls,
        product_id: str,
        title: str | None,
        stok_sebelum: int,
        jumlah: int,
        aturan: AturanPergerakanStok,
    ) -> StokProduk:
        """Hitung stok baru lewat aturan jenis; tolak bila hasilnya negatif.

        Rumus berasal dari polimorfisme `aturan.stok_akhir(...)`; penolakan
        negatif tetap di sini karena pesannya menyebut judul buku.
        """
        stok_sesudah = aturan.stok_akhir(stok_sebelum, jumlah)
        if stok_sesudah < 0:
            raise StokTidakMencukupi(title, stok_sebelum)
        return cls(
            product_id=product_id,
            title=title,
            stok_sebelum=stok_sebelum,
            stok_sesudah=stok_sesudah,
        )

    def ke_dict(self) -> dict[str, Any]:
        """Bentuk respons API (kontrak lama tidak berubah)."""
        return {
            "product_id": self.product_id,
            "title": self.title,
            "stock_before": self.stok_sebelum,
            "stock_after": self.stok_sesudah,
            "sukses": True,
        }


__all__ = ["StokProduk"]
```

`terapkan` adalah *classmethod* pabrik: ia mengembalikan instance yang sudah
valid, sehingga object `StokProduk` yang ada **selalu** berstok non-negatif.

### 2.7 `inventory_repository.py` — akses data `books`

```python
"""Akses tabel `books` untuk inventori.

`adjust_stock` lama membaca dan menulis tabel Supabase langsung di dalam
method service. Akibatnya alur domain (rumus rumit, semua lewat OOP, akses
database) menyatu, dan tes harus meniru rantai `.table().select().eq()...`.
Repository ini memisahkan keduanya: service berbicara dengan abstract class
`RepositoriBuku`, dan tes cukup memakai subclass in-memory.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from app.core.supabase import supabase_admin


class RepositoriBuku(ABC):
    """Kontrak data produk yang dibutuhkan inventori."""

    @abstractmethod
    def cari_stok(self, produk_id: str) -> dict[str, Any] | None:
        """Baris `books` berisi `stock` dan `title`; `None` bila tidak ada."""
        ...

    @abstractmethod
    def simpan_stok(self, produk_id: str, stok: int) -> None:
        """Tulis stok baru ke satu baris `books`."""
        ...


class RepositoriBukuSupabase(RepositoriBuku):
    """Implementasi PostgREST. Klien disuntikkan agar tes tidak mem-patch global."""

    def __init__(self, client: Any | None = None) -> None:
        self._client_override = client

    @property
    def _client(self) -> Any:
        # `None` berarti "baca `supabase_admin` saat dipanggil": singleton sudah
        # terbentuk sebelum tes mengganti global modul itu.
        return self._client_override or supabase_admin

    def cari_stok(self, produk_id: str) -> dict[str, Any] | None:
        res = (
            self._client.table("books")
            .select("stock, title")
            .eq("id", produk_id)
            .single()
            .execute()
        )
        # `.single()` tanpa baris bisa mengembalikan `None` maupun dict kosong;
        # keduanya dinormalisasi menjadi `None` agar service cukup memeriksa falsy.
        return res.data or None

    def simpan_stok(self, produk_id: str, stok: int) -> None:
        self._client.table("books").update({"stock": stok}).eq("id", produk_id).execute()


__all__ = ["RepositoriBuku", "RepositoriBukuSupabase"]
```

### 2.8 `inventory_service.py` — kontrak `ABC` per operasi dan subclass

```python
"""Inventori dan pergerakan stok.

Tabel `stock_movements` dan view `low_stock_products` tidak ada di database
live, jadi:

- Riwayat pergerakan **diturunkan** dari `order_items` (setiap item memotong
  stok saat pesanan dibuat).
- Produk stok kritis dibaca langsung dari `books` dengan ambang `stock <= 5`.

Penyesuaian manual menulis ke `books.stock`; pemotongan karena penjualan dan
pengembaliannya dikelola `OrderService`.

Bentuk OOP (SRP + OCP + LSP + ISP + DIP):

- Kontrak abstrak per operasi (`ABC`): `BacaRiwayatStok`, `SesuaikanStok`,
  `BacaStokKritis`. Implementasi hanya memenuhi kontrak yang didukungnya —
  tidak ada `NotImplementedError` (LSP).
- `PergerakanStokService` — riwayat pergerakan (`get_movements`).
- `PenyesuaianStokService` — `adjust_stock`; rumus per jenis lewat katalog
  `stok_views` (OCP: jenis baru cukup menambah subclass `AturanPergerakanStok`).
- `StokKritisService` — produk dengan `stock <= 5` (`get_low_stock_products`).
- `InventoryServiceGabungan` — facade yang memenuhi ketiga kontrak dan
  meneruskan ke tiga service di atas; instance modul `inventory_service`
  memakai class ini.

Pemisahan tanggung jawab lain:

- `stok_views.py` — rumus stok akhir per jenis pergerakan (strategy, murni).
- `inventory_errors.py` — kesalahan domain inventori.
- `inventory_stok.py` — entitas `StokProduk` (stok sebelum/sesudah, aturan negatif).
- `inventory_repository.py` — akses tabel `books` (`RepositoriBuku`).
"""

from abc import ABC, abstractmethod
from typing import Any

from app.core.supabase import supabase_admin
from app.schemas.inventory import StockAdjustmentRequest
from app.services.inventory_errors import (
    PergerakanStokTidakDikenal,
    ProdukTidakDitemukan,
)
from app.services.inventory_repository import RepositoriBuku, RepositoriBukuSupabase
from app.services.inventory_stok import StokProduk
from app.services.stok_views import JenisPergerakanTidakDikenal, aturan_untuk

# ---------------------------------------------------------------------------
# Kontrak per operasi (ISP)
# ---------------------------------------------------------------------------
#
# Dulu ada satu ABC `InventoryService` berisi tiga method, lalu setiap
# subclass menulis `raise NotImplementedError` untuk dua method yang bukan
# urusannya. Itu pelanggaran LSP: `PergerakanStokService` tidak bisa dipakai
# di tempat yang mengharapkan `InventoryService`, karena `adjust_stock`-nya
# melempar alih-alih menjalankan kontrak. Sekarang kontraknya dipisah per
# operasi: setiap class hanya mengimplementasikan kontrak yang benar-benar
# didukungnya, sehingga **setiap** implementasi dapat menggantikan kontraknya
# tanpa kejutan.


class LayananStok(ABC):
    """Dasar semua kontrak inventori: pemegang klien PostgREST.

    `None` berarti "baca `supabase_admin` saat dipanggil": singleton sudah
    terbentuk sebelum tes mengganti global modul.
    """

    def __init__(self, client: Any | None = None) -> None:
        self._client_override = client

    @property
    def _client(self) -> Any:
        return self._client_override or supabase_admin


class BacaRiwayatStok(LayananStok):
    """Kontrak operasi "baca riwayat pergerakan stok"."""

    @abstractmethod
    def get_movements(
        self,
        page: int = 1,
        limit: int = 10,
        product_id: str | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        """Satu halaman riwayat pergerakan beserta total baris."""
        ...


class SesuaikanStok(LayananStok):
    """Kontrak operasi "ubah stok produk"."""

    @abstractmethod
    def adjust_stock(self, payload: StockAdjustmentRequest) -> dict[str, Any]:
        """Terapkan satu pergerakan stok; mengembalikan stok sebelum/sesudah."""
        ...


class BacaStokKritis(LayananStok):
    """Kontrak operasi "baca produk dengan stok kritis"."""

    @abstractmethod
    def get_low_stock_products(self) -> list[dict[str, Any]]:
        """Produk dengan stok kritis (`stock <= 5`)."""
        ...


# ---------------------------------------------------------------------------
# Implementasi per operasi — masing-masing hanya memenuhi satu kontrak
# ---------------------------------------------------------------------------


class PergerakanStokService(BacaRiwayatStok):
    """Riwayat pergerakan stok, diturunkan dari `order_items`."""

    def get_movements(
        self,
        page: int = 1,
        limit: int = 10,
        product_id: str | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        # Tabel `stock_movements` tidak ada di database live; jejak pergerakan
        # diturunkan dari `order_items` buku (setiap item memotong stok saat
        # pesanan dibuat, lihat `OrderService.create`).
        offset = (page - 1) * limit
        query = self._client.table("order_items").select(
            "id, book_id, title_snapshot, quantity, price, order_id, created_at:orders(created_at), books(title)",
            count="exact",
        )

        if product_id:
            query = query.eq("book_id", product_id)

        query = query.order("id", desc=True).range(offset, offset + limit - 1)
        res = query.execute()

        rows = res.data or []
        movements = [
            {
                "id": row["id"],
                "product_id": row.get("book_id"),
                "product_title": (row.get("books") or {}).get("title") or row.get("title_snapshot"),
                "type": "Penjualan",
                "quantity": row.get("quantity"),
                "stock_before": None,
                "stock_after": None,
                "reason": f"Penjualan pesanan {row.get('order_id')}",
                "reference_id": row.get("order_id"),
                "created_by": None,
                "created_at": (row.get("orders") or {}).get("created_at"),
            }
            for row in rows
        ]

        total = res.count if res.count is not None else len(movements)
        return movements, total


class PenyesuaianStokService(SesuaikanStok):
    """Penyesuaian stok manual; rumus per jenis berasal dari katalog `stok_views`."""

    def __init__(
        self,
        client: Any | None = None,
        repositori: RepositoriBuku | None = None,
    ) -> None:
        super().__init__(client)
        # `repositori` adalah jalur utama (dependency injection untuk tes);
        # `client` tetap diterima untuk kompatibilitas pemanggil lama.
        self._repositori = repositori or RepositoriBukuSupabase(client)

    def adjust_stock(self, payload: StockAdjustmentRequest) -> dict[str, Any]:
        """Sesuaikan stok langsung di tabel `books` (RPC `adjust_stock` tidak ada
        di database live). Penyesuaian manual lewat jalur ini; pemotongan karena
        penjualan dilakukan `OrderService.create`, dan pengembaliannya dilakukan
        `OrderService.update_status` saat pesanan dibatalkan.

        Orkestrasi saja: aturan dipilih dari katalog (OCP), data lewat
        `RepositoriBuku`, dan aturan stok milik entitas `StokProduk`.
        """
        try:
            aturan = aturan_untuk(payload.type)
        except JenisPergerakanTidakDikenal as exc:
            raise PergerakanStokTidakDikenal(exc) from exc

        buku = self._repositori.cari_stok(payload.product_id)
        if not buku:
            raise ProdukTidakDitemukan(payload.product_id)

        stok = StokProduk.terapkan(
            product_id=payload.product_id,
            title=buku.get("title"),
            stok_sebelum=int(buku.get("stock") or 0),
            jumlah=payload.quantity,
            aturan=aturan,
        )
        self._repositori.simpan_stok(stok.product_id, stok.stok_sesudah)
        return stok.ke_dict()


class StokKritisService(BacaStokKritis):
    """Produk dengan stok kritis (`stock <= 5`)."""

    #: Ambang stok kritis; selaras `DashboardService`.
    AMBANG_STOK_KRITIS = 5

    def get_low_stock_products(self) -> list[dict[str, Any]]:
        # View `low_stock_products` tidak ada di database live.
        res = (
            self._client.table("books")
            .select("id, title, author, stock, cover_url")
            .lte("stock", self.AMBANG_STOK_KRITIS)
            .execute()
        )
        return res.data or []


class InventoryServiceGabungan(BacaRiwayatStok, SesuaikanStok, BacaStokKritis):
    """Facade: satu objek untuk layer API, meneruskan ke service per operasi.

    Facade *memenuhi ketiga kontrak* karena memang meneruskan ke implementasi
    yang sah untuk masing-masing; jadi ia tetap aman dipakai di mana pun
    `BacaRiwayatStok`/`SesuaikanStok`/`BacaStokKritis` diminta (LSP tanpa
    `NotImplementedError`). Menambah operasi baru = kontrak baru + method
    delegasi di sini.
    """

    def __init__(
        self,
        client: Any | None = None,
        repositori: RepositoriBuku | None = None,
        pergerakan: BacaRiwayatStok | None = None,
        penyesuaian: SesuaikanStok | None = None,
        stok_kritis: BacaStokKritis | None = None,
    ) -> None:
        super().__init__(client)
        self._pergerakan = pergerakan or PergerakanStokService(client)
        self._penyesuaian = penyesuaian or PenyesuaianStokService(client, repositori)
        self._stok_kritis = stok_kritis or StokKritisService(client)

    def get_movements(
        self,
        page: int = 1,
        limit: int = 10,
        product_id: str | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        return self._pergerakan.get_movements(page=page, limit=limit, product_id=product_id)

    def adjust_stock(self, payload: StockAdjustmentRequest) -> dict[str, Any]:
        return self._penyesuaian.adjust_stock(payload)

    def get_low_stock_products(self) -> list[dict[str, Any]]:
        return self._stok_kritis.get_low_stock_products()


inventory_service = InventoryServiceGabungan()


__all__ = [
    "BacaRiwayatStok",
    "BacaStokKritis",
    "InventoryServiceGabungan",
    "LayananStok",
    "PenyesuaianStokService",
    "PergerakanStokService",
    "SesuaikanStok",
    "StokKritisService",
    "inventory_service",
]
```

`inventory_service = InventoryServiceGabungan()` menjaga nama objek yang
sudah diimpor `app/api/deps.py`, sehingga provider dan layer API tidak berubah.

**Yang terbuka:** rumus per jenis (subclass `AturanPergerakanStok` baru,
didaftarkan di `ATURAN_PERGERAKAN`) dan operasi inventori baru (kontrak `ABC`
baru + subclass, dirangkai di `InventoryServiceGabungan`). **Yang tertutup:**
`PenyesuaianStokService.adjust_stock`, `PergerakanStokService`,
`StokKritisService`, `StokProduk`, `RepositoriBuku`, dan layer API.

Bandingkan dengan pola provider di `AiReviewService.generate` di atas —
sama-sama tidak mengecek varian satu per satu:

```python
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
```

### 2.9 Menambah jenis baru = menambah class

Contoh: `KoreksiOpname`, yang `quantity`-nya **selisih bertanda** (`-3` berarti
stok berkurang 3). Tidak ada satu baris pun di `adjust_stock` yang disentuh:

```python
class KoreksiOpname(AturanPergerakanStok):
    """Selisih hasil hitung fisik: `quantity` bertanda, ditambahkan apa adanya."""

    jenis = "KoreksiOpname"

    def stok_akhir(self, stok_sebelum: int, jumlah: int) -> int:
        return stok_sebelum + jumlah
```

Dua langkah tambahan, keduanya *penambahan*:

```python
ATURAN_PERGERAKAN: dict[str, AturanPergerakanStok] = {
    aturan.jenis: aturan
    for aturan in (Restok(), Penjualan(), Penyesuaian(), Retur(), KoreksiOpname())
}
```

Serta tambahkan `"KoreksiOpname"` di `StockMovementType`
(`app/schemas/inventory.py`) agar API menerimanya. `JENIS_PERGERAKAN` tidak
perlu disentuh — ia diturunkan dari `ATURAN_PERGERAKAN`. Bandingkan dengan
versi lama: jenis baru butuh `if`/`elif` baru di tengah `adjust_stock` — tepat
di blok yang juga memegang query dan update tabel.

### 2.10 Hasil pengujian

Rumus bisa diuji tanpa database (`tests/test_inventory.py`):

```python
def test_amount_based_types_use_absolute_quantity():
    """Tanda `quantity` diabaikan; arah ditentukan class jenis, bukan klien."""
    for jenis, harapan in (("Restok", 15), ("Retur", 15), ("Penjualan", 5)):
        assert aturan_untuk(jenis).stok_akhir(10, 5) == harapan
        assert aturan_untuk(jenis).stok_akhir(10, -5) == harapan


def test_adjustment_uses_quantity_as_the_new_stock():
    assert aturan_untuk("Penyesuaian").stok_akhir(10, 42) == 42
```

Service bisa diuji dengan `RepositoriBuku` in-memory, tanpa meniru PostgREST:

```python
class RepositoriBukuMemori(RepositoriBuku):
    """Subclass in-memory; membuktikan service bergantung pada abstract class."""

    def __init__(self, stok: dict[str, int | None] | None = None) -> None:
        self._stok = {"book-1": 10} if stok is None else dict(stok)
        self.tersimpan: list[tuple[str, int]] = []

    def cari_stok(self, produk_id: str) -> dict | None:
        if produk_id not in self._stok:
            return None
        return {"stock": self._stok[produk_id], "title": "Bumi Manusia"}

    def simpan_stok(self, produk_id: str, stok: int) -> None:
        self._stok[produk_id] = stok
        self.tersimpan.append((produk_id, stok))


def test_adjust_stock_memakai_repositori_tanpa_database():
    repositori = RepositoriBukuMemori()

    hasil = InventoryServiceGabungan(repositori=repositori).adjust_stock(_payload("Restok", 5))

    assert hasil["stock_after"] == 15
    assert repositori.tersimpan == [("book-1", 15)]
```

Kontrak per operasi dijaga tes tersendiri: setiap service **tidak** punya
method operasi lain (bukti ISP), dan implementasi palsu bisa menggantikan
kontraknya (bukti LSP):

```python
def test_each_service_exposes_only_the_operation_it_supports():
    """Kontrak dipisah per operasi: service tidak membawa method yang cuma melempar."""
    for layanan, method_lain in (
        (PergerakanStokService(), ("adjust_stock", "get_low_stock_products")),
        (PenyesuaianStokService(), ("get_movements", "get_low_stock_products")),
        (StokKritisService(), ("get_movements", "adjust_stock")),
    ):
        for method in method_lain:
            assert not hasattr(layanan, method), f"{type(layanan).__name__} tidak boleh punya {method}"
```

Seluruh suite saat dokumen ini ditulis: **555 lulus, 6 gagal**. Enam kegagalan
berada di `tests/test_marketplaces.py` (adapter demo) — berasal dari perubahan
marketplace yang belum selesai di working tree, bukan dari refactor inventori.
`tests/test_inventory.py` dan `tests/test_service_injection.py` sendiri: 28
lulus. Kontrak API (`POST /api/v1/inventory/adjust`, `GET /movements`,
`GET /low-stock`) tidak berubah.
