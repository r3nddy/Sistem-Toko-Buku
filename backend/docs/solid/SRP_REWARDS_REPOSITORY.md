# SRP pada `RewardsRepository`

## 1. Konsep dan masalah: sebelum refactoring

**SRP:** sebuah modul hanya boleh punya **satu** alasan untuk berubah.

`app/services/rewards/repository.py` sebelumnya berisi satu class,
`RewardsRepository`, dengan 27 method yang menyentuh **tujuh** domain tabel
sekaligus:

| Domain | Tabel / RPC | Method |
|---|---|---|
| Profil & saldo | `profiles` | `get_profile`, `count_profiles` |
| Aturan reward | `reward_rules`, RPC `set_reward_rules` | `load_rules`, `set_rules` |
| Buku besar poin | `point_transactions`, RPC `reconcile_reward_points` | `list_transactions`, `find_transaction`, `find_transaction_by_id`, `reconcile` |
| Aktivitas reward | `reward_activities` | `upsert_activity`, `get_activity`, `list_activities` |
| Generasi ulasan AI | `ai_review_generations` | `create_generation`, `get_generation`, `get_unlocked_generation`, `find_success_generation`, `get_generation_by_id`, `list_generations`, `update_generation`, `list_stale_pending` |
| Pesanan (sumber) | `orders`, RPC `reward_units_bought` | `get_order`, `list_completed_orders`, `count_books_bought` |
| Ulasan (sumber) | `reviews` | `get_review`, `list_reviews`, `mark_review_rewarded` |
| Komunitas (sumber) | `chat_messages`, `chat_message_helpful_marks` | `get_message`, `count_helpful_marks`, `list_approved_messages` |

**Masalahnya:**

1. **Banyak alasan perubahan.** Kalau skema `ai_review_generations` berubah,
   file reward ikut berubah. Kalau `orders` menambah kolom, file reward ikut
   berubah. Tabel-tabel itu milik fitur lain (`OrderService`,
   `ReviewService`, `MessageService`).
2. **Permukaan besar untuk fake.** Tes harus meniru seluruh 27 method walau
   hanya menguji satu jalur (lihat `FakeRepo` di `tests/test_rewards.py`).
3. **Sulit dibaca.** 470 baris untuk mencari satu query; komentar seksi
   `# -- ulasan`, `# -- komunitas`, dst. adalah tanda logis pemisahan yang
   sudah disadari penulis tetapi belum dieksekusi.

**Yang bukan masalah:** class yang banyak *method* demi *satu* tabel (mis.
`GenerasiUlasanRepository` tetap punya 8 method) — itu satu tanggung jawab.

---

## 2. Solusi refactoring

Pecah berdasarkan **aggregate yang punya alasan perubahan sendiri**:

```
sebelum                                   sesudah
RewardsRepository (27 method, 7 tabel) ─┬─ ProfilPoinRepository        (profiles)
                                         ├─ AturanRewardRepository      (reward_rules)
                                         ├─ BukuBesarPoinRepository     (point_transactions)
                                         ├─ AktivitasRewardRepository   (reward_activities)
                                         ├─ GenerasiUlasanRepository    (ai_review_generations)
                                         └─ SumberRewardRepository      (orders, reviews, chat_*)
```

Kelima tabel reward di atas digabung sesuai **pemilik data**. Bedanya,
`SumberRewardRepository` mengumpulkan tiga tabel milik fitur lain, karena
alasan perubahannya sama: *"bentuk data sumber reward berubah"*. Ketiganya
**hanya dibaca**, kecuali satu pengecualian: `mark_review_rewarded` (satu-satunya
status ulasan yang diubah oleh reward).

`LedgerGateway` dan `SupabaseLedger` tetap di file yang sama. Keduanya
adalah jalur RPC perubahan saldo, bukan akses tabel biasa. Mengubahnya berarti
mengubah protokol ledger, dan itu memang berbeda dari membaca tabel.

`RewardsCore` menyuntikkan enam repository; setiap mixin (`account`,
`purchase`, `content`, `admin`, `billing`, `generation`) hanya memakai repository
yang domainnya sendiri.

---

## 3. Kode before vs after

### 3.1 `app/services/rewards/repository.py` — sebelum

```python
"""Akses data untuk Book Rewards. ..."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Protocol
from uuid import UUID

from app.core.supabase import supabase_admin
from supabase import Client

class LedgerGateway(Protocol):
    """Permukaan minimal ledger yang dipakai service dan tes."""
    def apply(self, *, user_id, delta, transaction_type, source_type, source_id,
              idempotency_key, metadata=None, created_by=None, book_id=None,
              daily_cap=None, cap_type=None) -> dict[str, Any] | None: ...

class SupabaseLedger(LedgerGateway):
    """Pemanggil RPC `apply_point_transaction` (migrasi `20261019_11`)."""
    def __init__(self, client: Client | None = None) -> None:
        self._client = client or supabase_admin

    def apply(self, *, user_id, delta, transaction_type, source_type, source_id,
              idempotency_key, metadata=None, created_by=None, book_id=None,
              daily_cap=None, cap_type=None) -> dict[str, Any] | None:
        response = self._client.rpc("apply_point_transaction", {...}).execute()
        data = response.data
        if isinstance(data, list):
            return data[0] if data else None
        return data

def _rows(response: Any) -> list[dict[str, Any]]:
    return list(getattr(response, "data", None) or [])

class RewardsRepository:
    """Kueri pendukung ledger. Tidak pernah menulis `point_transactions` langsung."""

    def __init__(self, client: Client | None = None) -> None:
        self._client = client or supabase_admin

    # -- profil & saldo -------------------------------------------------
    def get_profile(self, user_id: UUID | str) -> dict[str, Any] | None: ...

    # -- aturan ---------------------------------------------------------
    def load_rules(self) -> dict[str, int]: ...
    def set_rules(self, values: dict[str, int], *, actor_id: UUID | str) -> None: ...

    # -- ledger ---------------------------------------------------------
    def list_transactions(self, user_id, *, page, limit): ...
    def find_transaction(self, *, idempotency_key=None, user_id=None,
                         transaction_type=None, source_type=None, source_id=None): ...
    def find_transaction_by_id(self, transaction_id): ...
    def reconcile(self) -> list[dict[str, Any]]: ...
    def count_profiles(self) -> int: ...

    # -- pembelian ------------------------------------------------------
    def get_order(self, order_id): ...
    def list_completed_orders(self): ...
    def count_books_bought(self, user_id, *, book_id=None) -> int: ...

    # -- ulasan ---------------------------------------------------------
    def get_review(self, review_id): ...
    def list_reviews(self, *, status): ...
    def mark_review_rewarded(self, review_id) -> None: ...

    # -- komunitas ------------------------------------------------------
    def get_message(self, message_id): ...
    def count_helpful_marks(self, message_id) -> int: ...
    def list_approved_messages(self): ...

    # -- aktivitas ------------------------------------------------------
    def upsert_activity(self, *, user_id, activity_type, source_type, source_id,
                        status, points_awarded=None, reviewed_by=None,
                        reviewed_at=None, approved_at=None,
                        rejection_reason=None) -> None: ...
    def get_activity(self, *, user_id, activity_type, source_type, source_id): ...
    def list_activities(self, *, status, page, limit): ...

    # -- generasi AI ----------------------------------------------------
    def create_generation(self, *, generation_id, user_id, book_id, spoiler_level,
                          access_method, points_spent, idempotency_key): ...
    def get_generation(self, *, user_id, idempotency_key): ...
    def get_unlocked_generation(self, *, user_id, book_id, spoiler_level): ...
    def find_success_generation(self, *, user_id, book_id, spoiler_level): ...
    def get_generation_by_id(self, generation_id): ...
    def list_generations(self, user_id, *, page, limit): ...
    def update_generation(self, generation_id, **changes) -> None: ...
    def list_stale_pending(self, *, older_than): ...
```

> Potongan `...` di atas merangkum 470 baris; isi setiap method identik dengan
> versi sesudah, hanya dipindah ke class lain.

### 3.2 `app/services/rewards/repository.py` — sesudah

```python
"""Akses data untuk Book Rewards, dipecah per aggregate.
...
**Jalur klien.** Setiap repository menerima `Client` konkret. Pemanggil yang
ingin klien dibaca saat dipanggil ... menyuntikkan `_KlienLazy()` ...
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Protocol
from uuid import UUID

from app.core.supabase import supabase_admin
from supabase import Client

#: Sumber klien yang bisa diberikan ke repository.
SumberKlien = Client | Any


class _KlienLazy:
    """Callable yang membaca `app.core.supabase.supabase_admin` saat dipanggil."""

    def __call__(self) -> Client:
        return supabase_admin


class _RepositoryDasar:
    """Menyelesaikan `SumberKlien` menjadi klien untuk satu operasi."""

    def __init__(self, client: SumberKlien | None = None) -> None:
        self._sumber = client if client is not None else _KlienLazy()

    @property
    def _client(self) -> Client:
        return self._sumber() if callable(self._sumber) else self._sumber


def _rows(response: Any) -> list[dict[str, Any]]: ...
def _is_unique_violation(error: Exception) -> bool: ...


class LedgerGateway(Protocol): ...          # tidak berubah
class SupabaseLedger(LedgerGateway): ...   # tidak berubah


# ---------------------------------------------------------------------------
# Profil & saldo (`profiles`)
# ---------------------------------------------------------------------------
class ProfilPoinRepository(_RepositoryDasar):
    """Saldo cache di `profiles.points`; sumber kebenaran tetap ledger."""

    def get_profile(self, user_id): ...
    def count_profiles(self) -> int: ...


# ---------------------------------------------------------------------------
# Aturan reward (`reward_rules`)
# ---------------------------------------------------------------------------
class AturanRewardRepository(_RepositoryDasar):
    """Baca/ubah `reward_rules`; penulisan hanya lewat RPC ber-audit."""

    def load_rules(self) -> dict[str, int]: ...
    def set_rules(self, values, *, actor_id) -> None: ...


# ---------------------------------------------------------------------------
# Ledger (`point_transactions`)
# ---------------------------------------------------------------------------
class BukuBesarPoinRepository(_RepositoryDasar):
    """Baca `point_transactions`. Tidak pernah menulis ledger secara langsung."""

    def list_transactions(self, user_id, *, page, limit): ...
    def find_transaction(self, *, idempotency_key=None, user_id=None,
                         transaction_type=None, source_type=None, source_id=None): ...
    def find_transaction_by_id(self, transaction_id): ...
    def reconcile(self): ...


# ---------------------------------------------------------------------------
# Aktivitas reward (`reward_activities`)
# ---------------------------------------------------------------------------
class AktivitasRewardRepository(_RepositoryDasar):
    """Jejak moderasi reward ulasan/kontribusi/jawaban membantu."""

    def upsert_activity(self, *, user_id, activity_type, source_type, source_id,
                        status, points_awarded=None, reviewed_by=None,
                        reviewed_at=None, approved_at=None,
                        rejection_reason=None) -> None: ...
    def get_activity(self, *, user_id, activity_type, source_type, source_id): ...
    def list_activities(self, *, status, page, limit): ...


# ---------------------------------------------------------------------------
# Generasi ulasan AI (`ai_review_generations`)
# ---------------------------------------------------------------------------
class GenerasiUlasanRepository(_RepositoryDasar):
    """Siklus hidup baris `ai_review_generations`."""

    def create_generation(self, *, generation_id, user_id, book_id, spoiler_level,
                          access_method, points_spent, idempotency_key): ...
    def get_generation(self, *, user_id, idempotency_key): ...
    def get_unlocked_generation(self, *, user_id, book_id, spoiler_level): ...
    def find_success_generation(self, *, user_id, book_id, spoiler_level): ...
    def get_generation_by_id(self, generation_id): ...
    def list_generations(self, user_id, *, page, limit): ...
    def update_generation(self, generation_id, **changes) -> None: ...
    def list_stale_pending(self, *, older_than): ...


# ---------------------------------------------------------------------------
# Sumber reward — tabel milik fitur lain, hanya dibaca
# ---------------------------------------------------------------------------
class SumberRewardRepository(_RepositoryDasar):
    """Baca sumber reward dari tabel fitur lain. Tidak pernah menulisnya.

    Satu repository karena satu alasan berubah: "bentuk data sumber berubah".
    """

    # -- pembelian (orders) ---------------------------------------------
    def get_order(self, order_id): ...
    def list_completed_orders(self): ...
    def count_books_bought(self, user_id, *, book_id=None) -> int: ...

    # -- ulasan (reviews) -----------------------------------------------
    def get_review(self, review_id): ...
    def list_reviews(self, *, status): ...
    def mark_review_rewarded(self, review_id) -> None:
        """Satu-satunya pengecualian tulis: menandai `rewarded` setelah ledger sukses."""

    # -- komunitas (chat_messages, chat_message_helpful_marks) ----------
    def get_message(self, message_id): ...
    def count_helpful_marks(self, message_id) -> int: ...
    def list_approved_messages(self): ...


ledger_gateway: LedgerGateway = SupabaseLedger()
```

### 3.3 Inti perubahan perilaku klien: `_KlienLazy` + `_RepositoryDasar`

Sebelumnya `self._client = client or supabase_admin` **menyalin** klien saat
konstruksi. Test yang mem-patch `app.core.supabase.supabase_admin` setelah
service dibuat (singleton) tidak akan berpengaruh. Dengan `_KlienLazy`,
repository tanpa argumen tetap membaca global **saat dipanggil**.

**Before:**

```python
class RewardsRepository:
    def __init__(self, client: Client | None = None) -> None:
        self._client = client or supabase_admin     # disalin sekarang juga
```

**After:**

```python
class _KlienLazy:
    def __call__(self) -> Client:
        return supabase_admin


class _RepositoryDasar:
    def __init__(self, client: SumberKlien | None = None) -> None:
        self._sumber = client if client is not None else _KlienLazy()

    @property
    def _client(self) -> Client:
        return self._sumber() if callable(self._sumber) else self._sumber
```

### 3.4 `app/services/rewards/core.py` — before

```python
class RewardsCore:
    def __init__(
        self,
        ledger: LedgerGateway | None = None,
        repository: RewardsRepository | None = None,
    ) -> None:
        self._ledger: LedgerGateway = ledger or SupabaseLedger()
        self._repo: RewardsRepository = repository or RewardsRepository()

    def rules(self) -> dict[str, int]:
        return {**DEFAULT_VALUES, **self._repo.load_rules()}
```

### 3.5 `app/services/rewards/core.py` — after

```python
class RewardsCore:
    def __init__(
        self,
        ledger: LedgerGateway | None = None,
        *,
        profil: ProfilPoinRepository | None = None,
        aturan: AturanRewardRepository | None = None,
        buku_besar: BukuBesarPoinRepository | None = None,
        aktivitas: AktivitasRewardRepository | None = None,
        generasi: GenerasiUlasanRepository | None = None,
        sumber: SumberRewardRepository | None = None,
    ) -> None:
        self._ledger: LedgerGateway = ledger or SupabaseLedger()
        self._profil = profil or ProfilPoinRepository()
        self._aturan = aturan or AturanRewardRepository()
        self._buku_besar = buku_besar or BukuBesarPoinRepository()
        self._aktivitas = aktivitas or AktivitasRewardRepository()
        self._generasi = generasi or GenerasiUlasanRepository()
        self._sumber = sumber or SumberRewardRepository()

    def rules(self) -> dict[str, int]:
        return {**DEFAULT_VALUES, **self._aturan.load_rules()}
```

### 3.6 Call-site di mixin — contoh per domain

Pemetaan yang dipakai di seluruh modul (43 call-site):

| Method lama | Repository baru |
|---|---|
| `self._repo.get_profile` / `count_profiles` | `self._profil` |
| `self._repo.load_rules` / `set_rules` | `self._aturan` |
| `self._repo.list_transactions` / `find_transaction` / `find_transaction_by_id` / `reconcile` | `self._buku_besar` |
| `self._repo.upsert_activity` / `get_activity` / `list_activities` | `self._aktivitas` |
| `self._repo.*_generation*` | `self._generasi` |
| `self._repo.get_order` / `list_completed_orders` / `count_books_bought` / `get_review` / `list_reviews` / `mark_review_rewarded` / `get_message` / `count_helpful_marks` / `list_approved_messages` | `self._sumber` |

**`account.py` — before:**

```python
profile = self._repo.get_profile(user.id)
rules = self.rules()
total_units = self._repo.count_books_bought(user.id)
units = (
    self._repo.count_books_bought(user.id, book_id=book_id)
    if book_id is not None
    else total_units
)
...
unlocked = self._repo.find_success_generation(
    user_id=user.id, book_id=book_id, spoiler_level=level
) is not None
recent, _ = self._repo.list_transactions(user.id, page=1, limit=50)
```

**`account.py` — after:**

```python
profile = self._profil.get_profile(user.id)
rules = self.rules()
total_units = self._sumber.count_books_bought(user.id)
units = (
    self._sumber.count_books_bought(user.id, book_id=book_id)
    if book_id is not None
    else total_units
)
...
unlocked = self._generasi.find_success_generation(
    user_id=user.id, book_id=book_id, spoiler_level=level
) is not None
recent, _ = self._buku_besar.list_transactions(user.id, page=1, limit=50)
```

**`generation.py` — sebelum (semua lewat satu objek):**

```python
existing = self._repo.get_generation(user_id=user.id, idempotency_key=key)
created = self._repo.create_generation(
    generation_id=generation_id, user_id=user.id, book_id=book_id, ...
)
units = self._repo.count_books_bought(user.id, book_id=book_id)
```

**`generation.py` — sesudah (tiga repository berbeda, sesuai domain):**

```python
existing = self._generasi.get_generation(user_id=user.id, idempotency_key=key)
created = self._generasi.create_generation(
    generation_id=generation_id, user_id=user.id, book_id=book_id, ...
)
units = self._sumber.count_books_bought(user.id, book_id=book_id)
```

### 3.7 Test — fixture disesuaikan

**`tests/test_rewards.py` — before:**

```python
@pytest.fixture
def service(ledger: FakeLedger, repo: FakeRepo) -> RewardsService:
    svc = RewardsService(ledger=ledger, repository=repo)  # type: ignore[arg-type]
```

**after:**

```python
@pytest.fixture
def service(ledger: FakeLedger, repo: FakeRepo) -> RewardsService:
    # Satu fake memenuhi semua repository: setelah refactor SRP, setiap aggregate
    # punya repository sendiri tetapi kontraknya tetap sesuai (lihat `FakeRepo`).
    svc = RewardsService(
        ledger=ledger,
        profil=repo,
        aturan=repo,
        buku_besar=repo,
        aktivitas=repo,
        generasi=repo,
        sumber=repo,
    )
```

**`tests/test_advisor_billing.py` — before:**

```python
class _BalanceReportingRewards(RewardsService):
    def __init__(self, ledger: FakeLedger) -> None:
        super().__init__(ledger=ledger, repository=FakeRepo(ledger))
```

**after:**

```python
class _BalanceReportingRewards(RewardsService):
    def __init__(self, ledger: FakeLedger) -> None:
        fake = FakeRepo(ledger)
        super().__init__(ledger=ledger, profil=fake, aturan=fake, buku_besar=fake)
```

`FakeRepo` tidak perlu diubah isinya: ia sudah punya semua method yang
dibutuhkan (meskipun lebih banyak dari yang dipakai), sehingga memenuhi kontrak
setiap repository.

---

## 4. Manfaat

1. **Satu alasan perubahan per file.** Perubahan skema `ai_review_generations`
   hanya menyentuh `GenerasiUlasanRepository`.
2. **Fake minimal per kebutuhan.** Test generasi cukup membuat `FakeGenerasi`
   dengan 8 method, tanpa `orders`/`chat_messages`.
3. **Arah dependensi jelas.** `SumberRewardRepository` menyatakan eksplisit
   bahwa reward hanya *membaca* data fitur lain.
4. **Tanpa perubahan perilaku.** Query, RPC, urutan, dan bentuk data identik;
   530 test lulus sebelum dan sesudah.

---

## 5. Trade-off dan risiko

| Aspek | Dampak | Mitigasi |
|---|---|---|
| Parameter `repository=` dihapus | Pemanggil lama error `TypeError` | Tidak ada pemanggil di `app/` (diverifikasi `grep`); test diperbarui |
| Enam parameter konstruktor | `RewardsCore.__init__` lebih panjang | Semua opsional; default produksi tetap satu baris |
| Satu fake memenuhi enam repository di test | Tidak menjamin kontrak per repository terpisah | Setiap repository kecil (2–9 method); kontrak dipisah dari sisi produksi |
| `SumberRewardRepository` tetap mengumpulkan 3 tabel | Bukan pelanggaran SRP: satu alasan berubah ("bentuk data sumber") | Bisa dipecah lagi per fitur bila salah satunya tumbuh jauh |

---

## 6. Hasil verifikasi

```text
.venv/Scripts/python.exe -m pytest -q
530 passed, 3 warnings in 110.73s

.venv/Scripts/python.exe -m ruff check app/services/rewards tests/test_rewards.py tests/test_advisor_billing.py
All checks passed!
```

---

## Ringkasan

1. **Konsep dan masalah.** SRP berarti satu modul hanya punya satu alasan untuk
   berubah. `RewardsRepository` melanggar itu: satu class dengan 27 method
   menyentuh tujuh domain tabel (`profiles`, `reward_rules`,
   `point_transactions`, `reward_activities`, `ai_review_generations`,
   `orders`/`reviews`, `chat_messages`). Akibatnya, perubahan skema tabel milik
   fitur lain memaksa file reward ikut berubah, dan fake di tes harus meniru
   seluruh permukaan class walau hanya menguji satu jalur.
2. **Solusi refactoring.** `RewardsRepository` dipecah per aggregate menjadi
   `ProfilPoinRepository`, `AturanRewardRepository`, `BukuBesarPoinRepository`,
   `AktivitasRewardRepository`, `GenerasiUlasanRepository`, dan
   `SumberRewardRepository` (tabel fitur lain yang hanya dibaca). `RewardsCore`
   menyuntikkan keenam repository, dan setiap mixin memakai repository sesuai
   domainnya. Query, RPC, dan perilaku tidak berubah: 530 test lulus sebelum dan
   sesudah refactor.

