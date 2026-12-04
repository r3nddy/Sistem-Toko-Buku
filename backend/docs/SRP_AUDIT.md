# SRP Audit Report — Backend

Dokumen ini adalah hasil audit **Single Responsibility Principle** atas seluruh
kode Python backend. Audit bersifat *read-only*: tidak ada source code, dependency,
kontrak API, atau skema database yang diubah.

---

## 1. Executive Summary

| Metrik | Nilai |
|---|---|
| File Python diperiksa | **160** (`app/` 131, `tests/` 27, `scripts/` 1, `main.py` 1) |
| Baris kode diperiksa | ± **28.638** baris (app 19.140, tests 9.424, sisanya skrip) |
| Class dianalisis (AST) | **324** |
| Function/method dianalisis (AST) | **1.515** |
| Total temuan | **18** |
| — Violation | **10** |
| — Potential Violation | **7** |
| — Needs Context | **1** |
| Komponen dinilai *Not a Violation* | **10 kelompok** |

**Ringkasan hasil.** Sebagian besar backend sudah disiplin: layer API memang tipis,
service tidak mengimpor FastAPI, `payment_views`/`order_rules`/`permissions`/`ranking`
benar-benar murni, dan pola injeksi dependensi konsisten. Pelanggaran SRP yang
tersisa terkonsentrasi di **empat area**:

1. **Repository reward** (`RewardsRepository`) — satu class melayani tujuh domain
   tabel sekaligus (temuan paling berdampak).
2. **Pipeline perbandingan harga** — `MarketplaceComparisonService` dan
   `PriceValidationEngine` masing-masing memegang 4–5 tanggung jawab dalam satu
   method panjang.
3. **Pembayaran & pesanan** — `PaymentService` dan `OrderService` mencampur
   kebijakan bisnis, persistence, audit, dan kompensasi stok.
4. **Router yang masih memegang aturan bisnis** — `books.py` (alur berbayar AI)
   dan `marketplaces.py` (cooldown, seeding, commit).

**Area yang paling membutuhkan perhatian:** `app/services/rewards/repository.py`,
`app/services/marketplace/service.py`, `app/services/marketplace/decision_engine.py`,
dan `app/api/v1/books.py`.

**Catatan bug yang ikut ditemukan** (bukan pelanggaran SRP murni, tetapi muncul
saat analisis): `DashboardService.get_category_breakdown` tidak menyaring pesanan
`cancelled`, sehingga pesanan batal ikut terhitung di proporsi kategori
(`app/services/dashboard_service.py:106`). Lihat SRP-008.

---

## 2. Audit Methodology

### Definisi SRP yang dipakai

> *A module should have one, and only one, reason to change.*

Alasan perubahan = **stakeholder/kebutuhan yang berbeda**, bukan jumlah method.
Dua method yang selalu berubah bersama karena satu aturan bisnis adalah **satu**
tanggung jawab, bukan dua.

### Scope

- Seluruh file Python backend: `app/`, `tests/`, `scripts/`, `main.py`,
  `migrations/`.
- Yang **tidak** diaudit sebagai subjek: `.venv/`, `__pycache__/`, frontend,
  dependensi pihak ketiga. Migrasi Alembic hanya dibaca sebagai referensi
  perilaku.
- File `docs/solid/srp_demo.py` adalah materi presentasi, bukan kode produksi —
  tidak dinilai.

### Kriteria penilaian

- **Violation** — bukti jelas: dua alasan perubahan independen dalam satu
  komponen, terlihat dari kode aktual.
- **Potential Violation** — indikasi campuran tanggung jawab, tetapi pemisahan
  belum tentu sepadan dengan biayanya.
- **Needs Context** — butuh keputusan produk/arsitektur yang tidak bisa
  disimpulkan dari kode.
- **Not a Violation** — banyak method/CRUD/validasi sederhana, tetapi tetap satu
  tanggung jawab kohesif.

### Cara menghindari false positive

1. Setiap kandidat dibaca **lengkap** (bukan dari nama file/class).
2. Inheritance diperiksa: `SupabaseTableService`, `ReportService`,
   `MarketplaceAdapter`, `RewardsService` (7 mixin), `GroupService` dipakai
   lintas service lain.
3. Pemanggilan antar-layer ditelusuri (`grep` untuk `HTTPException` di
   `app/services`, `.table(` di `app/api`, `to_thread` di router).
4. Test yang ada dibaca sebagai referensi perilaku (`test_solid_contracts.py`,
   `test_oop_contracts.py`, `test_service_injection.py`, test per fitur).
5. Class dengan banyak method (CRUD, adapter marketplace, schema) **tidak**
   otomatis dianggap melanggar.

---

## 3. Backend Architecture Overview

Struktur yang **benar-benar ada** di repository (bukan asumsi):

```
backend/
├── main.py                  # entrypoint uvicorn
├── app/
│   ├── main.py              # FastAPI app, CORS, router wiring, lifespan
│   ├── api/
│   │   ├── deps.py          # provider service + error domain → HTTPException
│   │   └── v1/*.py          # 18 router: auth, books, cart, orders, payments, ...
│   ├── core/                # config, security (JWT+role), supabase client,
│   │                        # clock, shipping, uploads, cooldown, errors
│   ├── db/                  # Base + AsyncSession factory (`get_db`)
│   ├── models/              # 8 modul ORM (books, community, marketplace, ...)
│   ├── schemas/             # 19 modul Pydantic (request/response)
│   └── services/            # 26 modul + 4 paket (advisor, community,
│                            # marketplace, rewards)
├── migrations/              # Alembic
├── scripts/                 # smoke test manual
└── tests/                   # 27 file, 737 test function
```

### Tanggung jawab layer berdasarkan kode aktual

| Layer | Tanggung jawab | Bukti |
|---|---|---|
| `app/api/v1` | Terjemahan HTTP ↔ service, dependency otorisasi, envelope `ApiResponse` | `app/api/deps.py`; router memakai `Depends(require_admin/require_user)` |
| `app/services` | Aturan bisnis, orkestrasi, persistence lewat repository/klien | `app/services/__init__.py`; tidak ada `from fastapi` di service (dijaga `test_solid_contracts.py`) |
| `app/services/*/repository.py` | SQL/PostgREST, tanpa DTO | `community/repository.py`, `rewards/repository.py`, `marketplace_repository.py` |
| `app/core` | Infrastruktur lintas fitur (JWT, config, klien Supabase, jam toko) | `core/security.py`, `core/clock.py` |
| `app/schemas` | Validasi bentuk input + kontrak respons | `schemas/order.py`, `schemas/community.py` |
| `app/models` | Pemetaan tabel + cerminan CHECK constraint | `models/rewards.py` |

**Dua jalur data** (dijelaskan di `app/db/session.py`):

- **ORM** (`AsyncSession`): `books`, `community`, `reviews`, `marketplaces`,
  `ai`, `book_advisor`.
- **PostgREST** (`supabase_admin`): `category`, `promo`, `cart`, `order`,
  `inventory`, `dashboard`, `payment`, `rewards`, `auth`.

**Kontrak error.** Service melempar `ServiceError` turunan
(`PaymentError`, `CommunityError`, `ReviewError`, `RewardsError`,
`KesalahanKatalog`) dengan `status_code`; `app/api/deps.py` menerjemahkannya
menjadi `HTTPException`. Ini pembagian yang benar dan konsisten.

---

## 4. Findings Summary

| ID | File | Class/Function | Status | Severity | Ringkasan |
|---|---|---|---|---|---|
| SRP-001 | `app/services/rewards/repository.py` | `RewardsRepository` | Violation | High | Satu class melayani 7 domain tabel (profil, aturan, ledger, order, review, chat, generasi AI) |
| SRP-002 | `app/services/marketplace/service.py` | `MarketplaceComparisonService._compare_with_history` | Violation | High | Cache policy + scraping + persist snapshot + riwayat + bentuk respons dalam satu method |
| SRP-003 | `app/services/marketplace/decision_engine.py` | `PriceValidationEngine.validate_comparison` | Violation | High | Statistik + aturan deterministik + panggilan AI + kebijakan keputusan akhir (±290 baris) |
| SRP-004 | `app/api/v1/books.py` | `get_ai_book_review` | Violation | High | Router memegang alur tagihan poin, cabang auth, threading, dan bentuk respons |
| SRP-005 | `app/services/payment_service.py` | `PaymentService` | Violation | Medium | Baca pelanggan + baca admin + tulis bukti + keputusan admin + audit + storage |
| SRP-006 | `app/services/order_service.py` | `OrderService.update_status` | Violation | Medium | Transisi status + tulis pesanan + balik stok + pemberian reward lintas domain |
| SRP-007 | `app/api/v1/marketplaces.py` | router (modul) | Violation | Medium | Cooldown paksa, seeding sumber, commit sesi, cek buku ada — semua di HTTP layer |
| SRP-008 | `app/services/dashboard_service.py` | `DashboardService.get_category_breakdown` | Violation | Medium | Agregasi mencampur aturan laporan; filter `cancelled` hilang (bug) |
| SRP-009 | `app/services/book_service.py` | `BookWriteService.create` | Potential | Medium | Persistensi katalog + seeding sumber marketplace dalam satu transaksi |
| SRP-010 | `app/services/review_service.py` | `ReviewService.moderate` | Potential | Medium | Moderasi + reward + dua `commit()` + baca ulang dalam satu method |
| SRP-011 | `app/services/ai_review_service.py` | modul | Potential | Medium | Rantai provider + 150 baris teks template + prompt HTTP + parsing dalam satu modul |
| SRP-012 | `app/services/advisor/service.py` | `BookAdvisorService` | Potential | Low | Orkestrasi percakapan + penulisan teks balasan (`_summary`, `_ask_question`, dst.) |
| SRP-013 | `app/core/security.py` | `resolve_user_role` | Potential | Low | Verifikasi token + query `profiles` + pemetaan HTTP dalam satu modul |
| SRP-014 | `app/services/order_views.py` | `serialize_items` | Potential | Low | Modul "murni" melakukan query `books` (I/O) di dalam pemetaan respons |
| SRP-015 | `app/services/marketplace/service.py` | `FullAttemptCooldown` | Violation | Low | Kebijakan cooldown didefinisikan di modul service, bukan `app/core/cooldown.py` |
| SRP-016 | `app/api/v1/books.py` | `list_books` | Violation | Low | Duplikasi urutan fallback ORM→PostgREST yang sudah ada di `BookReadService.list_page` |
| SRP-017 | `app/services/rewards/service.py` | `RewardsService` | Needs Context | Low | 7 mixin → puluhan method publik; perilaku dijaga test, pemisahan butuh keputusan produk |
| SRP-018 | `app/services/marketplace/ai_price_validator.py` | `AIPriceValidator` | Potential | Low | Transport HTTP + prompt + cache + parsing dalam satu class |

---

## 5. Detailed Findings

### SRP-001 — `RewardsRepository` melayani tujuh domain tabel

- **File:** `app/services/rewards/repository.py`
- **Class/Function:** `RewardsRepository`
- **Line:** 110–464
- **Status:** Violation
- **Severity:** High

#### Current Implementation

Satu class dengan puluhan method publik yang menyentuh tabel milik fitur berbeda:
`profiles` (`get_profile`, `count_profiles`), `reward_rules` (`load_rules`,
`set_rules`), `point_transactions` (`list_transactions`, `find_transaction`,
`find_transaction_by_id`), `orders` (`get_order`, `list_completed_orders`),
`reviews` (`get_review`, `list_reviews`, `mark_review_rewarded`),
`chat_messages` + `chat_message_helpful_marks` (`get_message`,
`count_helpful_marks`, `list_approved_messages`), `reward_activities`
(`upsert_activity`, `get_activity`, `list_activities`), dan
`ai_review_generations` (sembilan method `*_generation*`).

#### SRP Analysis

Tujuh alasan perubahan independen:

1. Skema tabel `orders` berubah → repository reward ikut berubah, walau
   `OrderService` yang memiliki tabel itu.
2. Aturan reward (`reward_rules`) berubah → method aturan harus berubah.
3. Fitur AI review menambah kolom generasi → sembilan method generasi berubah.
4. Fitur komunitas mengubah bentuk pesan → method chat berubah.
5. Fitur ulasan mengubah status → `mark_review_rewarded` berubah.

Tidak ada satu pun pasangan di atas yang **harus** berubah bersama. Ini
pelanggaran SRP klasik: satu modul, banyak stakeholder.

#### Evidence

```python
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
    def find_transaction(self, *, idempotency_key=None, user_id=None, ...): ...

    # -- pembelian ------------------------------------------------------
    def get_order(self, order_id: str) -> dict[str, Any] | None: ...
    def list_completed_orders(self) -> list[dict[str, Any]]: ...

    # -- ulasan ---------------------------------------------------------
    def get_review(self, review_id): ...
    def mark_review_rewarded(self, review_id) -> None: ...

    # -- komunitas ------------------------------------------------------
    def get_message(self, message_id): ...
    def count_helpful_marks(self, message_id) -> int: ...

    # -- aktivitas ------------------------------------------------------
    def upsert_activity(self, *, user_id, activity_type, ...) -> None: ...

    # -- generasi AI ----------------------------------------------------
    def create_generation(self, *, generation_id, ...): ...
    def update_generation(self, generation_id, **changes) -> None: ...
    # ... dan seterusnya untuk setiap domain di atas
```

#### Recommended Refactoring

Pecah berdasarkan **aggregate yang memiliki alasan perubahan sendiri**, lalu
biarkan `RewardsCore` menyuntikkan masing-masing:

| Repository baru | Tabel | Dipakai oleh |
|---|---|---|
| `ProfilePointsRepository` | `profiles` | `AccountRewards`, `AdminRewards` |
| `RewardRulesRepository` | `reward_rules` | `RewardsCore.rules`, `AdminRewards` |
| `RewardLedgerRepository` | `point_transactions` | `PurchaseRewards`, `ContentRewards`, `AdvisorBilling`, `AiReviewGeneration` |
| `RewardActivityRepository` | `reward_activities` | `ContentRewards`, `AdminRewards` |
| `AiGenerationRepository` | `ai_review_generations` | `AiReviewGeneration` |
| `RewardSourceRepository` | `orders`, `reviews`, `chat_messages` | dipakai lintas modul reward |

`RewardSourceRepository` sengaja digabung: ketiganya hanya **membaca** tabel milik
fitur lain, dan alasan perubahannya sama — "bentuk data sumber berubah".

#### Before

```python
# app/services/rewards/core.py
class RewardsCore:
    def __init__(self, ledger=None, repository=None) -> None:
        self._ledger = ledger or SupabaseLedger()
        self._repo: RewardsRepository = repository or RewardsRepository()

    def rules(self) -> dict[str, int]:
        return {**DEFAULT_VALUES, **self._repo.load_rules()}
```

#### After

```python
# app/services/rewards/core.py
class RewardsCore:
    def __init__(
        self,
        ledger: LedgerGateway | None = None,
        *,
        profiles: ProfilePointsRepository | None = None,
        rules: RewardRulesRepository | None = None,
        ledger_rows: RewardLedgerRepository | None = None,
        activities: RewardActivityRepository | None = None,
        generations: AiGenerationRepository | None = None,
        sources: RewardSourceRepository | None = None,
    ) -> None:
        self._ledger = ledger or SupabaseLedger()
        self._profiles = profiles or ProfilePointsRepository()
        self._rules = rules or RewardRulesRepository()
        self._ledger_rows = ledger_rows or RewardLedgerRepository()
        self._activities = activities or RewardActivityRepository()
        self._generations = generations or AiGenerationRepository()
        self._sources = sources or RewardSourceRepository()

    def rules(self) -> dict[str, int]:
        return {**DEFAULT_VALUES, **self._rules.load()}
```

Pemanggil berubah dari `self._repo.get_order(...)` menjadi
`self._sources.get_order(...)`, `self._generations.create(...)`, dan seterusnya.

#### Benefits

- Perubahan skema `orders` tidak lagi menyentuh file reward.
- Fake untuk pengujian bisa dibuat per kebutuhan (`FakeGenerations` saja, tanpa
  harus mengimplementasikan seluruh permukaan repository).
- Setiap file punya satu alasan berubah, sesuai tujuan dokumen ini.

#### Trade-offs

- `RewardsCore` mendapat enam parameter konstruktor; test lama yang menyuntikkan
  satu `repository=` harus diperbarui.
- Jika tim ingin diff minimal, sediakan `RewardsRepository` sebagai **facade**
  delegasi yang mempertahankan nama method lama. Ini menambah satu lapisan
  indireksi dan sedikit menunda manfaatnya.

---

### SRP-002 — `_compare_with_history` mencampur cache, scraping, persistence, dan bentuk respons

- **File:** `app/services/marketplace/service.py`
- **Class/Function:** `MarketplaceComparisonService._compare_with_history`
- **Line:** 225–360 (±135 baris)
- **Status:** Violation
- **Severity:** High

#### Current Implementation

Method ini sekaligus: (a) menentukan snapshot mana yang basi, (b) menjalankan
scraping paralel dengan timeout, (c) menerapkan backoff percobaan penuh,
(d) menyisipkan snapshot baru ke database, (e) menunggu task riwayat dan
menambal hasilnya di memori, (f) memanggil validator harga, dan (g) menyusun
dict respons lengkap.

#### SRP Analysis

Alasan perubahan yang berbeda:

| Perubahan | Bagian yang harus disentuh |
|---|---|
| Kebijakan TTL cache berubah | blok `_is_stale` di dalam method |
| Marketplace menambah adapter baru | blok `_scrape` dipanggil dari sini |
| Bentuk riwayat grafik berubah | blok `del points[:-HISTORY_LIMIT]` |
| Kontrak respons API berubah | `return {...}` di akhir |
| Aturan validasi harga berubah | `self._validator.validate_comparison(...)` |

Kelima stakeholder itu tidak pernah berubah bersamaan. Method ini juga sulit
diuji: menguji kebijakan cache memaksa menyiapkan validator dan repository.

#### Evidence

```python
async def _compare_with_history(self, *, book_id, book, book_title, keyword,
                                sources, latest_by_slug, history_task,
                                force_refresh, extra_warnings=None):
    now = self._clock()
    warnings: list[str] = list(extra_warnings or [])
    quotes: dict[str, FetchResult] = {}
    scraped_slugs: set[str] = set()
    history: dict[str, list[dict[str, Any]]] = {}
    new_snapshots: list[Any] = []
    try:
        stale: list[Any] = []
        for source in sources:                      # (a) kebijakan cache
            ...
        if stale:
            try:
                fresh, failures = await asyncio.wait_for(   # (b) scraping
                    self._scrape(...), timeout=self._scrape_timeout,
                )
            except TimeoutError:
                self._mark_full_attempt(book_id, sources)   # (c) backoff
                ...
            if new_snapshots:
                await self._prices.add_snapshots(new_snapshots)  # (d) persist
        history = await history_task                 # (e) riwayat
        ...
    validation_outcome = await self._validator.validate_comparison(...)  # (f)
    return {                                          # (g) bentuk respons
        "book_id": book_id, "quotes": raw_quote_payloads, ...
    }
```

#### Recommended Refactoring

Ekstrak dua kolaborator + satu fungsi assembler murni:

1. `SnapshotCachePolicy` — memutuskan `stale` vs segar (`is_stale`, `apply_backoff`).
2. `SnapshotScraper` — memanggil `_scrape` + timeout + backoff + batch insert.
3. `build_comparison_payload(...)` — fungsi murni yang menyusun dict respons.

`_compare_with_history` tinggal menjadi ±30 baris orkestrasi.

#### Before

```python
# potongan di dalam _compare_with_history
stale: list[Any] = []
for source in sources:
    row = latest_by_slug.get(source.marketplace)
    if row is None or force_refresh or self._is_stale(row, now):
        stale.append(source)
    else:
        quotes[source.marketplace] = _result_from_row(row)

if stale:
    fresh, failures = await asyncio.wait_for(self._scrape(...), timeout=self._scrape_timeout)
    warnings.extend(failures)
    for source in stale:
        ...
    if new_snapshots:
        await self._prices.add_snapshots(new_snapshots)
```

#### After

```python
# app/services/marketplace/snapshot_cache.py
class SnapshotCachePolicy:
    """Kapan snapshot dianggap basi. Satu alasan berubah: kebijakan cache."""

    def __init__(self, ttl: timedelta, clock: Callable[[], datetime]) -> None:
        self._ttl = ttl
        self._clock = clock

    def partition(self, sources, latest_by_slug, *, force_refresh: bool):
        """(segar, basi) — snapshot segar langsung dipakai sebagai kutipan."""
        now = self._clock()
        fresh, stale = {}, []
        for source in sources:
            row = latest_by_slug.get(source.marketplace)
            if row is None or force_refresh or self.is_stale(row, now):
                stale.append(source)
            else:
                fresh[source.marketplace] = _result_from_row(row)
        return fresh, stale

    def is_stale(self, row, now: datetime) -> bool:
        fetched_at = _as_aware(row.fetched_at)
        return fetched_at is None or now - fetched_at > self._ttl
```

```python
# app/services/marketplace/service.py — setelah refactor
async def _compare_with_history(self, *, book_id, book, book_title, keyword,
                                sources, latest_by_slug, history_task,
                                force_refresh, extra_warnings=None):
    quotes, stale = self._cache.partition(sources, latest_by_slug,
                                          force_refresh=force_refresh)
    warnings = list(extra_warnings or [])
    if stale:
        scraped, failures = await self._scraper.scrape_stale(
            stale, book_title=book_title, author=book.get("author"), keyword=keyword,
        )
        quotes.update(scraped)
        warnings.extend(failures)
    history = await history_task
    return build_comparison_payload(
        book=book, book_id=book_id, book_title=book_title, quotes=quotes,
        history=history, latest_by_slug=latest_by_slug,
        validator=self._validator, warnings=warnings, from_cache=not stale,
        now=self._clock(),
    )
```

#### Benefits

- Uji kebijakan cache tanpa HTTP, tanpa validator, tanpa database.
- Uji bentuk respons sebagai fungsi murni (dict masuk → dict keluar).
- Menambah adapter/scraper baru tidak menyentuh logika respons.

#### Trade-offs

- Tiga file baru untuk satu alur; jika tim menganggap fitur ini stabil, manfaatnya
  lebih kecil dari biaya indireksi.
- `history_task` tetap harus dibatalkan di jalur error — pemindahan harus
  mempertahankan `except BaseException: history_task.cancel()`.

---

### SRP-003 — `validate_comparison` menggabungkan statistik, aturan, AI, dan kebijakan keputusan

- **File:** `app/services/marketplace/decision_engine.py`
- **Class/Function:** `PriceValidationEngine.validate_comparison`
- **Line:** 49–341 (±290 baris)
- **Status:** Violation
- **Severity:** High

#### Current Implementation

Satu method berisi empat fase bernomor di komentar: (1) kumpulkan harga
pembanding untuk statistik, (2) evaluasi deterministik, (3) panggil AI validator,
(4) kebijakan keputusan akhir backend (gabungan aturan 1–3 + penyusunan
`ValidatedMarketplaceQuote`).

#### SRP Analysis

Empat alasan perubahan independen:

- Ambang statistik (`SUSPICIOUS_LOW_THRESHOLD` dsb.) → fase 1–2.
- Prompt/format AI berubah → fase 3.
- Kebijakan bisnis "kapan penawaran dianggap valid" berubah → fase 4.
- Bentuk kutipan tervalidasi berubah → konstruksi `ValidatedMarketplaceQuote`.

Selain itu, fase 4 memakai **dua** sumber kebenaran untuk status: hasil
deterministik dan hasil AI, dengan prioritas yang ditulis sebagai if-bertumpuk.
Mengubah satu aturan berarti membaca 290 baris untuk memastikan tidak ada
interaksi lain.

#### Evidence

```python
async def validate_comparison(self, *, book, raw_quotes, client=None):
    ...
    # Langkah 1: statistik
    comparable_prices: list[Decimal] = []
    ...
    statistics = calculate_price_statistics(comparable_prices)

    # Langkah 2: deterministik
    for idx, quote in enumerate(raw_quotes):
        det_eval = evaluate_candidate_deterministically(...)
        deterministic_results[quote_id] = det_eval
        if det_eval.is_data_valid:
            ai_candidates.append({...})

    # Langkah 3: AI
    if self._ai.is_configured and ai_candidates:
        ai_result = await self._ai.validate_offers(...)

    # Langkah 4: kebijakan keputusan (≈110 baris if/elif)
    for idx, quote in enumerate(raw_quotes):
        ...
        if not det.is_data_valid or det.rejection_reasons:
            final_status = "rejected"
        if ai_item:
            if ai_item.product_match == "mismatch": ...
            elif ai_item.suggested_status == "rejected": ...
        if final_status != "rejected":
            if det.review_reasons: ...
            if det.match_status == "uncertain": ...
            if det.is_outlier: ...
```

#### Recommended Refactoring

Pisahkan menjadi:

1. `collect_comparable_prices(store_price, raw_quotes)` — murni.
2. `run_deterministic(raw_quotes, target)` — sudah ada sebagai fungsi murni.
3. `run_ai(candidates, ...)` — panggilan AI, sudah terisolasi di `AIPriceValidator`.
4. `OfferDecisionPolicy.decide(det, ai_item) -> Decision` — **satu-satunya** tempat
   aturan prioritas ditulis, sebagai tabel keputusan yang bisa diuji per kasus.

#### Before

```python
# di dalam validate_comparison
reasons: list[str] = []
final_status: ValidationStatus = "valid"
match_status: ProductMatchStatus = det.match_status
price_assessment: PriceAssessment = det.price_assessment
confidence: float = 1.0

if not det.is_data_valid or det.rejection_reasons:
    final_status = "rejected"
    reasons.extend(det.rejection_reasons)
    confidence = 0.95

if ai_item:
    confidence = round(ai_item.confidence, 2)
    for r in ai_item.reasons:
        if r not in reasons:
            reasons.append(f"[AI] {r}")
    if ai_item.product_match == "mismatch":
        match_status = "mismatch"
        if final_status != "rejected":
            final_status = "rejected"
            reasons.append("[AI] Produk dinilai tidak cocok dengan target.")
    elif ai_item.product_match in ("likely_match", "match") and match_status == "uncertain":
        match_status = ai_item.product_match
    ...
```

#### After

```python
# app/services/marketplace/offer_policy.py
@dataclass(frozen=True)
class OfferDecision:
    status: ValidationStatus
    match_status: ProductMatchStatus
    price_assessment: PriceAssessment
    confidence: float
    reasons: tuple[str, ...]


class OfferDecisionPolicy:
    """Satu-satunya tempat prioritas aturan deterministik vs AI ditulis."""

    def decide(self, det: DeterministicEvaluation, ai: AICandidateAssessment | None) -> OfferDecision:
        reasons: list[str] = list(det.rejection_reasons)
        status: ValidationStatus = "rejected" if det.rejection_reasons or not det.is_data_valid else "valid"
        match_status = det.match_status
        assessment = det.price_assessment
        confidence = 0.95 if status == "rejected" else 1.0

        if ai is not None:
            confidence = round(ai.confidence, 2)
            reasons += [f"[AI] {r}" for r in ai.reasons if f"[AI] {r}" not in reasons]
            status, match_status = self._apply_ai(status, match_status, det, ai, reasons)

        if status != "rejected":
            status = self._apply_review_rules(status, det, reasons)
        return OfferDecision(status, match_status, assessment, confidence, tuple(reasons))
```

`validate_comparison` kemudian tinggal memanggil `policy.decide(det, ai_item)`
di dalam loop dan mengelompokkan hasil.

#### Benefits

- Tabel keputusan bisa diuji sebagai matriks (det × ai → status) tanpa AI/DB.
- Perubahan kebijakan bisnis hanya menyentuh satu class kecil.
- Method orkestrasi turun dari ±290 menjadi ±50 baris.

#### Trade-offs

- `OfferDecisionPolicy` menambah satu file dan satu objek; jika kebijakan ini
  jarang berubah, manfaatnya lebih kecil.
- Perilaku harus identik: setiap cabang if/elif lama wajib punya test regresi
  sebelum pemindahan (`tests/test_price_validation.py` sudah mencakup banyak
  kasus — gunakan sebagai jaring).

---

### SRP-004 — Router `books.py` memegang alur berbayar ulasan AI

- **File:** `app/api/v1/books.py`
- **Class/Function:** `get_ai_book_review` (+ `_ai_alias_run`)
- **Line:** 198–264
- **Status:** Violation
- **Severity:** High

#### Current Implementation

Endpoint alias lama ini: memuat buku, memilih jalur gratis vs berbayar, menolak
pengguna tanpa token, menolak admin, memanggil `asyncio.to_thread`, menerjemahkan
`RewardsError`, dan memetakan hasil generasi ke `AIReviewResponse`.

#### SRP Analysis

Router punya satu alasan berubah: **kontrak HTTP**. Di sini ia juga berubah jika:

- aturan harga/poin berubah (jalur gratis vs berbayar),
- aturan siapa yang boleh (user vs admin vs anonim) berubah,
- cara memanggil generator (threading) berubah,
- bentuk hasil generasi berubah.

Ini persis kondisi yang sudah diperbaiki untuk Book Advisor lewat
`AdvisorChatFlow` — tetapi alur ulasan AI belum mengikuti pola yang sama.
Ketidakonsistenan ini juga menyulitkan pengujian: aturan tagihan tidak bisa
diuji tanpa HTTP.

#### Evidence

```python
@router.post("/{book_id}/ai-review", response_model=AIReviewResponse, deprecated=True)
async def get_ai_book_review(book_id, payload, db, user, rewards) -> AIReviewResponse:
    book = await load_book_for_read(book_id, db)
    level = payload.spoiler_level

    if level in FREE_SPOILER_LEVELS:
        return await generate_ai_book_review(...)

    if user is None:
        raise HTTPException(status_code=401, detail="Tingkat spoiler ini membutuhkan login dan poin.", ...)
    if user.role != "user":
        raise HTTPException(status_code=403, detail="Akses ditolak. Fitur ini hanya untuk akun pelanggan.")
    try:
        generation, _reused = await asyncio.to_thread(_ai_alias_run, rewards, user, book_id, book, level)
    except RewardsError as exc:
        raise rewards_http(exc) from exc
    if generation.status != "success" or not generation.result:
        raise HTTPException(status_code=502, detail="Ulasan AI gagal dibuat. Poin yang terpotong sudah dikembalikan.")
    return AIReviewResponse.model_validate({**generation.result, "cached": False})
```

#### Recommended Refactoring

Buat `PaidAiReviewFlow` (sejajar dengan `AdvisorChatFlow` di
`app/services/advisor/chat_flow.py`) yang menangani: pemilihan jalur gratis,
validasi peran, pemanggilan generator di thread, dan pemetaan hasil. Router
tinggal memanggil satu method.

#### Before

```python
# app/api/v1/books.py
if level in FREE_SPOILER_LEVELS:
    return await generate_ai_book_review(...)
if user is None:
    raise HTTPException(401, ...)
if user.role != "user":
    raise HTTPException(403, ...)
generation, _ = await asyncio.to_thread(_ai_alias_run, rewards, user, book_id, book, level)
```

#### After

```python
# app/services/ai_review_flow.py
class AiReviewFlow:
    """Satu unit kerja ulasan AI (gratis atau berbayar); bebas HTTP."""

    def __init__(self, rewards: RewardsService, *, to_thread=asyncio.to_thread) -> None:
        self._rewards = rewards
        self._to_thread = to_thread

    async def run(self, user: UserPayload | None, *, book: dict, book_id: UUID,
                  level: SpoilerLevel) -> AIReviewResponse:
        if level in FREE_LEVELS:
            return await generate_ai_book_review(...)
        if user is None:
            raise ReviewError(401, "Tingkat spoiler ini membutuhkan login dan poin.")
        if user.role != "user":
            raise ReviewError(403, "Akses ditolak. Fitur ini hanya untuk akun pelanggan.")
        generation, _ = await self._to_thread(
            self._rewards.generate_ai_review, user, book_id=book_id,
            spoiler_level=level, book=book, generator=generate_review_sync,
        )
        if generation.status != "success" or not generation.result:
            raise ReviewError(502, "Ulasan AI gagal dibuat. Poin yang terpotong sudah dikembalikan.")
        return AIReviewResponse.model_validate({**generation.result, "cached": False})
```

```python
# app/api/v1/books.py — setelah refactor
@router.post("/{book_id}/ai-review", response_model=AIReviewResponse, deprecated=True)
async def get_ai_book_review(book_id, payload, db, user, rewards) -> AIReviewResponse:
    book = await load_book_for_read(book_id, db)
    try:
        return await AiReviewFlow(rewards).run(user, book=book, book_id=book_id, level=payload.spoiler_level)
    except ReviewError as exc:
        raise review_http(exc) from exc
```

#### Benefits

- Aturan tagihan & peran bisa diuji tanpa `TestClient`.
- Konsisten dengan pola `AdvisorChatFlow` yang sudah ada.
- Endpoint deprecated tetap kompatibel (kontrak HTTP tidak berubah).

#### Trade-offs

- Satu class baru; jika endpoint ini akan dihapus, investasinya sia-sia.
  Karena itu statusnya `deprecated` perlu ditinjau sebelum refactor.

---

### SRP-005 — `PaymentService` mencampur baca, tulis, audit, dan storage

- **File:** `app/services/payment_service.py`
- **Class/Function:** `PaymentService`
- **Line:** 102–566
- **Status:** Violation
- **Severity:** Medium

#### Current Implementation

Satu class (569 baris) dengan empat kelompok perilaku: pembacaan pelanggan
(`get_for_owner`), pembacaan admin dengan filter+pencarian+paginasi di memori
(`list_for_admin`, `get_for_admin`), penulisan bukti termasuk validasi gambar &
unggah Storage (`submit_proof`), dan keputusan admin termasuk audit log
(`approve`, `reject`, `_decide`).

#### SRP Analysis

Pemisahan yang **sudah** dilakukan (`payment_views` untuk bentuk respons,
`payment_storage` untuk bucket) menunjukkan tim sudah menyadari masalahnya.
Yang tersisa: query dan aturan keputusan berada di class yang sama.

Alasan perubahan berbeda:

- Laporan/daftar admin berubah (filter, kolom, pencarian) → `list_for_admin`.
- Kebijakan unggahan bukti berubah (format, ukuran, status) → `submit_proof`.
- Kebijakan approve/reject berubah (nominal, alasan, audit) → `approve/reject`.

#### Evidence

```python
def list_for_admin(self, page, limit, status_filter, search):
    query = self._client.table("payments").select("*, order:orders!inner(...)", count="exact")
    ...
    if search:                       # filter di memori setelah paginasi DB
        needle = search.lower()
        items = [item for item in items if needle in (item.order_number or "").lower() ...]
        total = len(items)
        start = (page - 1) * limit
        items = items[start:start + limit]
    return items, total
```

```python
def submit_proof(self, order_id, user_id, file_bytes, filename, declared_content_type):
    ...
    content_type, extension = uploads.validate_image(file_bytes, declared_content_type)
    storage_path = f"orders/{order_id}/{uuid.uuid4().hex}.{extension}"
    storage.upload(storage_path, file_bytes, content_type)
    self._client.table("payment_proofs").update({"status": "superseded"})...
    new_proof = self._client.table("payment_proofs").insert({...}).execute().data[0]
    updated = self._client.table("payments").update({...}).eq("id", ...).in_("status", ["pending", "failed"]).execute().data
    self._audit(payment, "proof_submitted", user_id, "user", proof_id=new_proof["id"])
    return self.get_for_owner(order_id, user_id)
```

#### Recommended Refactoring

Pecah menjadi dua service dengan alasan perubahan berbeda:

- `PaymentQueryService` — `get_for_owner`, `list_for_admin`, `get_for_admin`.
- `PaymentDecisionService` — `submit_proof`, `approve`, `reject`, `_decide`.

Repository tabel (`_order`, `_payment_of_order`, `_proofs`, `_payment`) dipindah ke
`PaymentRepository` (class kecil, 5 method) yang disuntikkan ke keduanya. Ini
menghapus duplikasi query antar dua service sekaligus.

#### Before

```python
class PaymentService:
    def get_for_owner(self, order_id: str, user_id: str) -> PaymentRead: ...
    def list_for_admin(self, page, limit, status_filter, search): ...
    def get_for_admin(self, payment_id: str) -> PaymentDetailRead: ...
    def submit_proof(self, order_id, user_id, file_bytes, filename, content_type) -> PaymentRead: ...
    def approve(self, payment_id: str, admin_id: str) -> PaymentRead: ...
    def reject(self, payment_id: str, admin_id: str, reason: str) -> PaymentRead: ...
```

#### After

```python
class PaymentRepository:
    """Akses tabel `payments`/`payment_proofs`/`orders` untuk pembayaran."""

    def __init__(self, client: Any) -> None:
        self._client = client

    def order(self, order_id: str) -> dict | None: ...
    def payment_of_order(self, order_id: str) -> dict | None: ...
    def proofs(self, payment_id: str) -> list[dict]: ...
    def proofs_for(self, payment_ids: list[str]) -> dict[str, list[dict]]: ...


class PaymentQueryService:
    """Pembacaan pembayaran: milik pelanggan dan daftar admin."""

    def __init__(self, repo: PaymentRepository, storage: PaymentProofStorage) -> None: ...


class PaymentDecisionService:
    """Keputusan pembayaran: unggah bukti, approve, reject, audit."""

    def __init__(self, repo: PaymentRepository, storage: PaymentProofStorage) -> None: ...
```

`app/api/deps.py` menyediakan dua provider (`get_payment_query_service`,
`get_payment_decision_service`), dan `PaymentSvc` dipecah sesuai router mana yang
memakainya.

#### Benefits

- Perubahan tampilan daftar admin tidak menyentuh aturan approve/reject.
- Query pembayaran punya satu tempat (tidak digandakan di tiga method).
- Test approve/reject tidak perlu menyiapkan jalur baca daftar.

#### Trade-offs

- Dua service + satu repository = tiga objek; `deps.py` dan router harus
  diperbarui (empat endpoint pelanggan, tiga admin).
- `PaymentSvc` saat ini dipakai sebagai satu anotasi di `app/api/deps.py:69` —
  pemecahan menyentuh kontrak dependency.

---

### SRP-006 — `OrderService.update_status` mencampur transisi, stok, dan reward

- **File:** `app/services/order_service.py`
- **Class/Function:** `OrderService.update_status`
- **Line:** 236–283
- **Status:** Violation
- **Severity:** Medium

#### Current Implementation

Satu method: membaca pesanan, memvalidasi transisi (`order_rules.assert_transition`),
menulis status + nomor resi, mengembalikan stok saat batal, lalu memberi/mencabut
poin reward. Ia juga menelan semua kegagalan reward dengan `logger.exception`.

#### SRP Analysis

Tiga domain dengan alasan perubahan berbeda:

1. **Aturan transisi status** (`order_rules`) — domain pesanan.
2. **Kebijakan stok** — dipotong saat dibuat, dikembalikan saat batal.
3. **Kebijakan reward** — poin saat `completed`, dicabut saat `cancelled`.

`OrderService` sudah menerima `RewardsService` lewat konstruktor (DIP), tetapi
*keputusan* kapan reward diberikan masih ditulis di sini. Akibatnya perubahan
aturan reward (mis. poin juga untuk `shipped`) menyentuh service pesanan.

#### Evidence

```python
def update_status(self, order_id: str, payload: OrderStatusUpdate) -> dict[str, Any]:
    current = self.get_by_id(order_id)
    if not current:
        raise ValueError(f"Pesanan dengan ID {order_id} tidak ditemukan.")
    old_status = current["status"]
    new_status = payload.status
    order_rules.assert_transition(old_status, new_status, current.get("payment_status") or "pending")

    update_data: dict[str, Any] = {"status": new_status}
    if payload.tracking_number:
        update_data["tracking_number"] = payload.tracking_number
    self._client.table("orders").update(update_data).eq("id", order_id).execute()

    if new_status == "cancelled" and old_status != "cancelled":
        items_res = self._client.table("order_items").select("book_id, quantity").eq("order_id", order_id).execute()
        self._stock.adjust(items_res.data or [], 1)

    rewards: dict[str, Any] = {}
    try:
        if new_status == "completed" and old_status != "completed":
            granted = self._rewards.reward_order(str(order_id))
            ...
        elif new_status == "cancelled":
            revoked = self._rewards.reverse_order(str(order_id))
            ...
    except Exception:
        logger.exception("Reward poin untuk pesanan %s gagal", order_id)
```

#### Recommended Refactoring

Ekstrak satu kolaborator `OrderRewardPolicy` (kecil, 2 method) yang memutuskan
reward berdasarkan transisi, dan satu helper `_restore_stock_if_cancelled`.
`update_status` tinggal: validasi → tulis → efek samping.

#### Before

```python
if new_status == "cancelled" and old_status != "cancelled":
    items_res = self._client.table("order_items").select("book_id, quantity").eq("order_id", order_id).execute()
    self._stock.adjust(items_res.data or [], 1)

rewards: dict[str, Any] = {}
try:
    if new_status == "completed" and old_status != "completed":
        granted = self._rewards.reward_order(str(order_id))
        if granted is not None:
            rewards["points_awarded"] = granted.points_delta
    elif new_status == "cancelled":
        revoked = self._rewards.reverse_order(str(order_id))
        if revoked is not None:
            rewards["points_reversed"] = -revoked.points_delta
except Exception:
    logger.exception("Reward poin untuk pesanan %s gagal", order_id)
```

#### After

```python
# app/services/order_rewards.py
class OrderRewardPolicy:
    """Kapan poin pembelian diberikan/dicabut. Satu alasan berubah: aturan reward."""

    def __init__(self, rewards: RewardsService) -> None:
        self._rewards = rewards

    def apply(self, order_id: str, old_status: str, new_status: str) -> dict[str, int]:
        try:
            if new_status == "completed" and old_status != "completed":
                granted = self._rewards.reward_order(order_id)
                return {"points_awarded": granted.points_delta} if granted else {}
            if new_status == "cancelled" and old_status != "cancelled":
                revoked = self._rewards.reverse_order(order_id)
                return {"points_reversed": -revoked.points_delta} if revoked else {}
        except Exception:
            logger.exception("Reward poin untuk pesanan %s gagal", order_id)
        return {}
```

```python
# OrderService.update_status — setelah refactor
self._client.table("orders").update(update_data).eq("id", order_id).execute()
if new_status == "cancelled" and old_status != "cancelled":
    self._restore_stock(order_id)
rewards = self._reward_policy.apply(str(order_id), old_status, new_status)
return {"order_id": order_id, "old_status": old_status, "new_status": new_status,
        "sukses": True, **({"rewards": rewards} if rewards else {})}
```

#### Benefits

- Aturan reward pesanan punya rumah sendiri, sejajar `rewards/purchase.py`.
- `update_status` turun ke ±15 baris dan mudah dibaca.
- Penanganan kegagalan reward (swallow + log) hanya ditulis sekali.

#### Trade-offs

- Satu class baru dan satu dependency baru di `OrderService.__init__`; test
  `test_orders.py` yang menyuntikkan `rewards=` tetap bisa dipakai jika
  `OrderRewardPolicy` menerima service yang sama.

---

### SRP-007 — Router `marketplaces.py` memegang cooldown, seeding, dan commit

- **File:** `app/api/v1/marketplaces.py`
- **Class/Function:** modul router (`_guard_force_refresh`, `seed_book_marketplace_sources`, `_ensure_book_exists`)
- **Line:** 61–92, 157–184, 292–302
- **Status:** Violation
- **Severity:** Medium

#### Current Implementation

Router ini menyimpan: (a) state cooldown global `_force_refresh_guard` dan
kebijakan 429, (b) orkestrasi seeding sumber default (ambil buku → bangun baris →
`create_many_if_absent` → `db.commit()`), (c) pemeriksaan keberadaan buku untuk
sumber, (d) `db.commit()` setelah setiap operasi tulis.

#### SRP Analysis

Router seharusnya hanya: parse HTTP → panggil service → bentuk respons. Di sini
router ikut berubah jika kebijakan anti-tekan berubah, jika aturan seeding
berubah, atau jika transaksi perlu dipecah. Ini juga membuat aturan tersebut
tidak bisa diuji tanpa `TestClient` (lihat `tests/test_marketplaces.py` yang
menguji lewat HTTP).

#### Evidence

```python
_force_refresh_guard = CooldownGuard(FORCE_REFRESH_COOLDOWN_SECONDS)

def _guard_force_refresh(book_id: str) -> None:
    remaining = _force_refresh_guard.remaining(book_id)
    if remaining:
        raise HTTPException(status_code=429, detail=f"... Coba lagi dalam {remaining} detik.")
    _force_refresh_guard.touch(book_id)

@router.post("/books/{book_id}/marketplace-sources/seed", ...)
async def seed_book_marketplace_sources(book_id, current_user, service, db):
    parsed = _uuid_or_422(book_id)
    await _ensure_book_exists(parsed, db)
    book = await OrmBookRepository(db).get(parsed)
    created_rows = await service.sources.create_many_if_absent(
        build_default_source_rows(parsed, title=book.get("title") or "", author=book.get("author"))
    )
    await db.commit()
```

#### Recommended Refactoring

Pindahkan ke service:

- `MarketplaceSourceService.seed_defaults(book_id) -> list[source]` — memuat buku,
  membangun baris, memanggil repository, commit.
- `MarketplaceSourceService.ensure_book(book_id)` — validasi buku ada.
- `ForceRefreshGuard` sebagai objek yang disuntikkan ke service perbandingan
  (bukan ke router), sehingga 429 diputuskan service dan diterjemahkan router.

#### Before

```python
# app/api/v1/marketplaces.py
if refresh:
    _guard_force_refresh(book_id)

try:
    book = await BookReadService(db, RestBookRepository()).get(book_id)
except BookNotFound:
    raise HTTPException(status_code=404, detail="Buku tidak ditemukan.") from None
compared = await service.compare_book(book, force_refresh=refresh)
await db.commit()
```

#### After

```python
# app/services/marketplace/source_service.py
class MarketplaceSourceService:
    """Pengelolaan sumber marketplace: seeding, validasi buku, guard paksa."""

    def __init__(self, sources, books, guard: CooldownGuard) -> None:
        self._sources = sources
        self._books = books
        self._guard = guard

    async def seed_defaults(self, book_id: UUID) -> list[Any]:
        book = await self._books.get(book_id)
        if book is None:
            raise BookNotFound("Buku tidak ditemukan.")
        rows = await self._sources.create_many_if_absent(
            build_default_source_rows(book_id, title=book.get("title") or "", author=book.get("author"))
        )
        return rows

    def check_force_refresh(self, book_id: str) -> None:
        remaining = self._guard.remaining(book_id)
        if remaining:
            raise MarketplaceThrottled(remaining)
        self._guard.touch(book_id)
```

```python
# app/api/v1/marketplaces.py — setelah refactor
try:
    if refresh:
        source_service.check_force_refresh(book_id)
    book = await source_service.require_book(book_id)
except MarketplaceThrottled as exc:
    raise HTTPException(status_code=429, detail=f"Perbarui terlalu sering. Coba lagi dalam {exc.remaining} detik.") from None
except BookNotFound:
    raise HTTPException(status_code=404, detail="Buku tidak ditemukan.") from None
compared = await service.compare_book(book, force_refresh=refresh)
```

#### Benefits

- Aturan anti-tekan dan seeding dapat diuji tanpa HTTP.
- Router kembali tipis; otorisasi tetap di dependency (tidak berubah).
- Commit transaksi menjadi tanggung jawab service yang memiliki unit kerja.

#### Trade-offs

- `db.commit()` pindah ke service berarti service ORM harus menerima sesi —
  pola ini sudah dipakai `BookWriteService`/`GroupService`, jadi konsisten.
- `tests/test_marketplaces.py` meng-override `comparison_service`; menambah
  provider baru berarti test perlu override tambahan.

---

### SRP-008 — `get_category_breakdown` mencampur aturan laporan dan kehilangan filter `cancelled`

- **File:** `app/services/dashboard_service.py`
- **Class/Function:** `DashboardService.get_category_breakdown`
- **Line:** 106–143
- **Status:** Violation
- **Severity:** Medium

#### Current Implementation

Method membaca **seluruh** `order_items` tanpa join status pesanan, mengagregasi
per kategori, lalu menghitung persentase. Aturan "pesanan `cancelled` bukan
penjualan" yang dipusatkan di `ReportService._is_revenue_order` **tidak** dipakai
di sini, padahal `get_summary` dan `get_monthly_reports` memakainya.

#### SRP Analysis

Dua masalah sekaligus:

1. **SRP:** class yang sama berisi aturan laporan yang ditulis dengan cara
   berbeda. `get_sales_timeseries` bahkan menduplikasi aturan itu secara literal
   (`if row.get("status") == "cancelled"`), bukan memanggil
   `ReportService._is_revenue_order` — dua sumber kebenaran untuk satu aturan.
2. **Bug:** proporsi kategori menghitung penjualan dari pesanan batal.

Alasan perubahan aturan laporan = satu; tetapi saat ini tersebar di tiga method
dengan tiga implementasi berbeda.

#### Evidence

```python
def get_category_breakdown(self) -> list[dict[str, Any]]:
    res = (
        self._client.table("order_items")
        .select("quantity, price, books(category_id, categories(name))")
        .execute()
    )
    data = res.data or []
    ...
    for row in data:
        ...
        rev = float(row.get("price", 0)) * qty
        total_rev += rev
```

```python
def get_sales_timeseries(self, days: int = 30) -> list[dict[str, Any]]:
    ...
    for row in orders:
        if row.get("status") == "cancelled":     # duplikasi aturan
            continue
```

#### Recommended Refactoring

Tambahkan satu helper di `ReportService` (sudah ada kelasnya) untuk mengambil
**baris item yang boleh dihitung**:

```python
class ReportService(ABC):
    @staticmethod
    def _is_revenue_order(row): ...
```

lalu `get_category_breakdown` memakai query yang menyertakan status pesanan dan
menyaring dengan helper itu; `get_sales_timeseries` juga memakai helper yang
sama. Ini memperbaiki bug sekaligus menyatukan aturan.

#### Before

```python
res = self._client.table("order_items").select(
    "quantity, price, books(category_id, categories(name))"
).execute()
for row in res.data or []:
    rev = float(row.get("price", 0)) * row.get("quantity", 0)
    total_rev += rev
```

#### After

```python
# app/services/dashboard_service.py
rows = (
    self._client.table("order_items")
    .select("quantity, price, order:orders(status), books(categories(name))")
    .execute()
    .data or []
)
for row in rows:
    if not ReportService._is_revenue_order(row.get("order") or {}):
        continue
    rev = float(row.get("price", 0)) * int(row.get("quantity") or 0)
    total_rev += rev
```

#### Benefits

- Satu aturan "pesanan batal bukan penjualan" untuk seluruh laporan.
- Laporan kategori menjadi benar (tidak menghitung pesanan batal).
- Perubahan definisi pendapatan hanya menyentuh satu helper.

#### Trade-offs

- Query bertambah satu join; pada tabel `order_items` besar ini menambah beban.
  Alternatif: agregasi di SQL (SUM ... WHERE status <> 'cancelled') — lebih cepat,
  tetapi mengunci aturan ke SQL dan mempersulit fake session di test.
- Perubahan angka laporan berarti test dashboard perlu diperbarui.

---

### SRP-009 — `BookWriteService.create` mencampur persistensi katalog dan seeding marketplace

- **File:** `app/services/book_service.py`
- **Class/Function:** `BookWriteService.create`
- **Line:** 207–234
- **Status:** Potential Violation
- **Severity:** Medium

#### Current Implementation

Satu method: menyiapkan nilai, membuat `Book`, `flush`, memanggil
`OrmMarketplaceSourceRepository.create_many_if_absent(build_default_source_rows(...))`,
`commit`, menangani `IntegrityError` ISBN, lalu `refresh`.

#### SRP Analysis

Dua alasan perubahan: skema/aturan katalog buku, dan aturan sumber marketplace
default (daftar slug, kata kunci). Yang kedua milik fitur marketplace.

Pemisahan **tidak wajib** di sini karena keduanya harus atomik dalam satu
transaksi — memisah ke dua service akan memaksa transaksi lintas service. Karena
itu statusnya *Potential*, bukan *Violation*: masalahnya bukan campuran logika,
melainkan **ketergantungan arah** (fitur katalog mengimpor detail fitur
marketplace).

#### Evidence

```python
async def create(self, data: BookCreate) -> Book:
    values = data.model_dump()
    ...
    book = Book(**values)
    book.id = uuid4()
    self._db.add(book)
    try:
        await self._db.flush()
        await OrmMarketplaceSourceRepository(self._db).create_many_if_absent(
            build_default_source_rows(book.id, title=book.title, author=book.author)
        )
        await self._db.commit()
    except IntegrityError as exc:
        await self._db.rollback()
        if is_isbn_conflict(exc):
            raise BookIsbnConflict("ISBN sudah terdaftar.") from exc
        raise
    await self._db.refresh(book)
    return book
```

#### Recommended Refactoring

Suntikkan seeder sebagai kolaborator (bukan panggil langsung), sehingga
`BookWriteService` tidak tahu isi aturan seeding:

```python
class BookWriteService:
    def __init__(self, db: AsyncSession, seed_sources: SourceSeeder | None = None) -> None:
        self._db = db
        self._seed_sources = seed_sources or MarketplaceSourceSeeder(db)
```

#### Before

```python
await OrmMarketplaceSourceRepository(self._db).create_many_if_absent(
    build_default_source_rows(book.id, title=book.title, author=book.author)
)
```

#### After

```python
await self._seed_sources.for_new_book(book)   # seeder memegang aturan marketplace
```

#### Benefits

- Aturan seeding (slug mana, kata kunci apa) tinggal di fitur marketplace.
- Transaksi tetap satu (seeder menerima sesi yang sama).
- Test katalog bisa menyuntikkan seeder no-op.

#### Trade-offs

- Satu interface + satu class; untuk dua pemanggil (create & endpoint seed) ini
  masih sepadan, tetapi jika seeding dihapus kelak, abstraksinya ikut dibuang.
- Jika tim memilih mempertahankan panggilan langsung, **dokumentasikan** alasan
  atomisitasnya (sudah sebagian ada di docstring) dan tandai sebagai keputusan
  sadar — itu cukup untuk menutup temuan ini.

---

### SRP-010 — `ReviewService.moderate` mencampur moderasi, reward, dan dua commit

- **File:** `app/services/review_service.py`
- **Class/Function:** `ReviewService.moderate`
- **Line:** 199–239
- **Status:** Potential Violation
- **Severity:** Medium

#### Current Implementation

Method ini: mengunci baris, menolak status final, menulis keputusan, membaca ulang,
memanggil hook reward **sebelum** commit, commit, lalu (jika approved) menandai
`rewarded` + commit **kedua** + baca ulang lagi.

#### SRP Analysis

Ada dua tanggung jawab yang terlihat dari dua `commit()` dan dua pembacaan ulang:
(a) keputusan moderasi, (b) pemberian reward. Keduanya sengaja dijaga agar
kegagalan reward membatalkan moderasi (didokumentasikan), tetapi implementasinya
bercabang di tengah method sehingga sulit dibaca dan diuji per bagian.

Ini *Potential*, bukan *Violation* penuh, karena urutan commit adalah keputusan
transaksi yang nyata — memisahkannya ke dua service berisiko mengubah perilaku.

#### Evidence

```python
async def moderate(self, admin, review_id, payload) -> ReviewRead:
    review = await self._reviews.get_for_update(review_id)
    ...
    await self._reviews.decide(review_id, status=payload.status, moderator_id=..., reason=...)
    refreshed = await self._reviews.get(review_id)
    result = _to_read(ReviewRow(review=refreshed, author=None))

    if payload.status == "approved" and self._on_approved is not None:
        await self._on_approved(admin, result)     # reward sebelum commit

    await self._reviews.commit()
    if payload.status == "approved" and self._on_approved is not None:
        await self._reviews.mark_rewarded(review_id)   # commit kedua
        await self._reviews.commit()
        refreshed = await self._reviews.get(review_id)
        ...
    return result
```

#### Recommended Refactoring

Ekstrak dua langkah privat: `_decide(...)` dan `_grant_reward(...)`, sehingga
`moderate` menjadi urutan baca:

```python
await self._decide(...)
if payload.status == "approved":
    result = await self._grant_reward(admin, review_id, result)
return result
```

#### Before

```python
if payload.status == "approved" and self._on_approved is not None:
    await self._on_approved(admin, result)
await self._reviews.commit()
if payload.status == "approved" and self._on_approved is not None:
    await self._reviews.mark_rewarded(review_id)
    await self._reviews.commit()
    refreshed = await self._reviews.get(review_id)
    if refreshed is not None:
        result = _to_read(ReviewRow(review=refreshed, author=None))
return result
```

#### After

```python
async def moderate(self, admin, review_id, payload) -> ReviewRead:
    review = await self._lock_moderatable(review_id)
    await self._decide(review_id, admin, payload)
    if payload.status != "approved" or self._on_approved is None:
        await self._reviews.commit()
        return _to_read(ReviewRow(review=await self._reviews.get(review_id), author=None))
    return await self._grant_reward(admin, review_id)

async def _grant_reward(self, admin, review_id) -> ReviewRead:
    """Reward + tandai `rewarded`. Dipisah karena urutan commit-nya khas."""
    result = _to_read(ReviewRow(review=await self._reviews.get(review_id), author=None))
    await self._on_approved(admin, result)     # gagal di sini = moderasi batal
    await self._reviews.commit()
    await self._reviews.mark_rewarded(review_id)
    await self._reviews.commit()
    refreshed = await self._reviews.get(review_id)
    return _to_read(ReviewRow(review=refreshed, author=None)) if refreshed else result
```

#### Benefits

- Urutan transaksi terbaca sebagai tiga langkah bernama, bukan if bersarang.
- `_grant_reward` bisa diuji dengan repository palsu tanpa menyentuh jalur tolak.
- Perubahan aturan reward tidak menyentuh logika moderasi.

#### Trade-offs

- Dua `commit()` tetap ada (batasan ledger PostgREST vs ORM); refactor ini hanya
  memperjelas, tidak menghilangkan.
- Risiko regresi urutan; `tests/test_reviews.py` harus dijalankan penuh.

---

### SRP-011 — `ai_review_service` mencampur rantai provider, teks template, dan transport HTTP

- **File:** `app/services/ai_review_service.py`
- **Class/Function:** modul (`_generate_rule_based_review`, `_call_openrouter_qwen`)
- **Line:** 169–420
- **Status:** Potential Violation
- **Severity:** Medium

#### Current Implementation

Modul 464 baris berisi: kontrak provider + cache (bagian OCP yang benar), 150 baris
teks ulasan berbasis aturan, prompt OpenRouter, dan klien HTTP + parsing JSON.

#### SRP Analysis

Tiga alasan perubahan berbeda: (a) gaya/isi ulasan fallback berubah (copywriting),
(b) prompt atau provider berubah (integrasi AI), (c) rantai provider berubah
(orkestrasi). Bagian (a) dan (b) tidak pernah berubah bersamaan dengan (c).

Catatan: struktur *provider chain* itu sendiri **bukan** pelanggaran — ia justru
contoh OCP yang baik (diuji di `test_solid_contracts.py`).

#### Evidence

```python
def _generate_rule_based_review(book_id, title, author, description, isbn, spoiler_level):
    ...
    if spoiler_level == SpoilerLevel.NO_SPOILER:
        overview = (f"'{title}' merupakan karya dari {author} yang menawarkan ...")
        writing_style = (...)
        strengths = [...]
        ...
    elif spoiler_level == SpoilerLevel.LOW:
        ...
```

#### Recommended Refactoring

Pindahkan teks ke `app/services/ai_review_templates.py` sebagai
`TEMPLATES: dict[SpoilerLevel, ReviewTemplate]`, dan pindahkan transport ke
`app/services/ai_review_openrouter.py`. `ai_review_service.py` tinggal berisi
kontrak, cache, dan rantai provider.

#### Before

```python
class RuleBasedReviewProvider:
    name = "rule_based"

    async def generate(self, request: ReviewRequest) -> AIReviewResponse:
        return _generate_rule_based_review(book_id=request.book_id, ...)
```

#### After

```python
# app/services/ai_review_templates.py
@dataclass(frozen=True)
class ReviewTemplate:
    overview: str
    writing_style: str
    characters: str
    strengths: tuple[str, ...]
    weaknesses: tuple[str, ...]
    who_should_read: str
    verdict: str
    plot_analysis: str | None = None
    character_development: str | None = None
    ending_analysis: str | None = None


TEMPLATES: dict[SpoilerLevel, ReviewTemplate] = {
    SpoilerLevel.NO_SPOILER: ReviewTemplate(
        overview="'{title}' merupakan karya dari {author} yang menawarkan ...",
        ...
    ),
    ...
}
```

```python
# app/services/ai_review_service.py
class RuleBasedReviewProvider:
    name = "rule_based"

    async def generate(self, request: ReviewRequest) -> AIReviewResponse:
        template = TEMPLATES[request.spoiler_level]
        return AIReviewResponse(
            book_id=request.book_id, title=request.title, author=request.author,
            spoiler_level=request.spoiler_level,
            **template.render(title=request.title, author=request.author, description=request.description),
            cached=False,
        )
```

#### Benefits

- Editor konten bisa mengubah teks tanpa menyentuh logika provider.
- File service kembali ±200 baris dan fokus pada rantai provider.
- Prompt/transport terpisah dari kontrak, memudahkan penambahan provider lain.

#### Trade-offs

- `format` string template harus hati-hati dengan kurung kurawal di teks.
- Dua modul baru untuk satu fitur; jika teks fallback jarang diubah, manfaatnya
  kecil — bisa ditunda ke Priority 3.

---

### SRP-012 — `BookAdvisorService` mencampur orkestrasi percakapan dan penulisan balasan

- **File:** `app/services/advisor/service.py`
- **Class/Function:** `BookAdvisorService` (`_summary`, `_fallback_reply`, `_ask_question`, `_no_result_message`, `_join_reply`, `_small_talk_fallback`)
- **Line:** 340–477
- **Status:** Potential Violation
- **Severity:** Low

#### Current Implementation

Selain `chat()` yang mengorkestrasi model, service ini memuat enam method statis
yang menyusun **teks** balasan pengguna (ringkasan rekomendasi, pertanyaan
lanjutan, balasan chit-chat, pesan "tidak ada hasil").

#### SRP Analysis

Alasan perubahan teks (nada bicara, bahasa, gaya) berbeda dari alasan perubahan
alur (urutan panggilan model, kapan mencari katalog). Saat ini mengubah nada
balasan berarti menyentuh file yang sama dengan logika orkestrasi.

Ini *Potential* dan severity rendah karena method-method tersebut murni dan sudah
dipisah secara fungsi (static), jadi risiko regresi rendah.

#### Evidence

```python
@staticmethod
def _summary(recommendations: list[Recommendation]) -> str:
    ...
    text = (
        f"Menurut katalog kami, '{top.title}' karya {top.author} paling pas untukmu "
        f"(harga {harga}). {recommendations[0].reason}"
    )
    ...
    return text + " Mau aku persempit lagi, atau cukup ini dulu?"

@staticmethod
def _ask_question(preferences: BookPreferences) -> str:
    missing = pref_rules.missing_preferences(preferences)
    if "interests" in missing:
        return "Buku tentang apa yang lagi bikin kamu penasaran? Cerita aja, nanti aku bantu carikan."
    ...
```

#### Recommended Refactoring

Pindahkan ke `app/services/advisor/replies.py` sebagai fungsi modul murni
(`summary_text`, `ask_question`, `fallback_reply`, `no_result_message`,
`join_reply`, `small_talk_fallback`). Service mengimpornya.

#### Before

```python
answer = self._join_reply(reply, question) or self._no_result_message(recommendations)
```

#### After

```python
from app.services.advisor import replies

answer = replies.join(reply, question) or replies.no_result(recommendations)
```

#### Benefits

- Perubahan copywriting terisolasi dari alur percakapan.
- Fungsi teks bisa diuji tanpa membuat service/sesi.
- File `service.py` kembali fokus pada satu alur.

#### Trade-offs

- Banyak test mengimpor `BookAdvisorService` dan memanggil method statis; alias
  kompatibilitas perlu dipertahankan atau test diperbarui.
- Manfaat kecil jika teks jarang berubah — kandidat Priority 3.

---

### SRP-013 — `core/security.py` mencampur verifikasi token, akses data, dan pemetaan HTTP

- **File:** `app/core/security.py`
- **Class/Function:** `resolve_user_role`
- **Line:** 89–121
- **Status:** Potential Violation
- **Severity:** Low

#### Current Implementation

Modul ini memverifikasi JWT (`_decode_token`), lalu `resolve_user_role` melakukan
query PostgREST ke `profiles` **dan** melempar `HTTPException` 403/503.

#### SRP Analysis

Modul `core` seharusnya infrastruktur autentikasi. Ia sekarang juga memegang:
(a) akses data profil, (b) kebijakan otorisasi (fail closed), (c) bentuk error
HTTP. Akibatnya, mengganti cara menyimpan role (mis. cache Redis) berarti
menyentuh modul autentikasi, dan modul ini bergantung pada klien Supabase.

Pemisahan berisiko rendah tetapi juga manfaatnya sederhana. Status *Potential*.

#### Evidence

```python
async def resolve_user_role(user_id: str) -> str:
    from app.core.supabase import supabase_admin
    try:
        row = supabase_admin.table("profiles").select("role").eq("id", user_id).maybe_single().execute()
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Gagal memverifikasi peran pengguna...") from exc
    role = (row.data or {}).get("role") if row else None
    if role not in VALID_ROLES:
        raise HTTPException(status_code=403, detail="Akun tidak memiliki peran yang sah...")
    return role
```

#### Recommended Refactoring

Pindahkan akses data ke `app/services/profile_role_service.py` yang melempar
error domain; `security.py` hanya menerjemahkan. Atau, minimal: pindahkan query ke
fungsi `_fetch_role(user_id)` di modul terpisah dan biarkan pemetaan HTTP di
`security.py`.

#### Before

```python
from app.core.supabase import supabase_admin
row = supabase_admin.table("profiles").select("role").eq("id", user_id).maybe_single().execute()
```

#### After

```python
# app/services/profile_role_service.py
class ProfileRoleService:
    """Sumber role tepercaya; satu alasan berubah: cara role disimpan."""

    def __init__(self, client: Any | None = None) -> None:
        self._client = client

    async def role_of(self, user_id: str) -> str | None:
        res = (self._client or supabase_admin).table("profiles").select("role").eq("id", user_id).maybe_single().execute()
        return (res.data or {}).get("role") if res else None
```

```python
# app/core/security.py
async def resolve_user_role(user_id: str) -> str:
    try:
        role = await ProfileRoleService().role_of(user_id)
    except Exception as exc:
        raise HTTPException(503, "Gagal memverifikasi peran pengguna...") from exc
    if role not in VALID_ROLES:
        raise HTTPException(403, "Akun tidak memiliki peran yang sah...")
    return role
```

#### Benefits

- Kebijakan "fail closed" tetap di `security.py`; akses data bisa diuji/diganti
  terpisah (cache, ORM, dsb.).
- Modul autentikasi tidak lagi bergantung pada detail tabel.

#### Trade-offs

- Satu file + satu class untuk satu query; manfaat kecil kecuali role akan
  di-cache.
- `resolve_user_role` saat ini dipanggil setiap request — menambah lapisan tidak
  boleh menambah round-trip.

---

### SRP-014 — `order_views.serialize_items` melakukan I/O di dalam modul pemetaan

- **File:** `app/services/order_views.py`
- **Class/Function:** `serialize_items` (dipanggil `serialize_order`)
- **Line:** 52–86
- **Status:** Potential Violation
- **Severity:** Low

#### Current Implementation

Modul ini didokumentasikan sebagai "bentuk respons … tetap murni — satu-satunya
ketergantungan luar adalah lookup judul/penulis/cover dari tabel `books`". Praktiknya
`serialize_items` membuka query `books` di tengah pemetaan.

#### SRP Analysis

Pemetaan data (baris → kontrak API) dan pengambilan data tambahan (lookup
katalog) adalah dua tanggung jawab. `PaymentService` memanggil
`serialize_order(..., client=...)`, sehingga pemetaan ikut menentukan kapan I/O
terjadi.

Namun ketergantungan ini sudah diakui di docstring dan hanya satu query batch —
jadi *Potential* severity rendah, bukan pelanggaran besar.

#### Evidence

```python
def serialize_items(rows: list[dict[str, Any]], client: Any | None = None) -> list[dict[str, Any]]:
    if not rows:
        return []
    book_ids = list({row["book_id"] for row in rows if row.get("book_id")})
    books: dict[str, dict[str, Any]] = {}
    if book_ids:
        table_client = client or supabase_admin
        res = table_client.table("books").select("id, author, cover_url").in_("id", book_ids).execute()
        books = {row["id"]: row for row in (res.data or [])}
    ...
```

#### Recommended Refactoring

Pisahkan menjadi:

- `serialize_items(rows, books)` — murni, `books` sudah tersedia.
- `fetch_item_books(rows, client)` — I/O, dipanggil pemanggil sebelum serialisasi.

`serialize_order` menerima `books` opsional; jika `None`, ia memanggil
`fetch_item_books` (kompatibilitas), sehingga pemanggil yang sudah punya data
tidak menambah query.

#### Before

```python
items=serialize_items(items if items is not None else row.get("items") or [], client),
```

#### After

```python
def serialize_items(rows: list[dict[str, Any]], books: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Murni: `books` sudah diambil pemanggil."""
    ...

def fetch_item_books(rows, client=None) -> dict[str, dict[str, Any]]:
    """Satu query batch untuk author/cover; dipanggil sebelum serialisasi."""
    ...

# serialize_order
books = books if books is not None else fetch_item_books(items, client)
items_out = serialize_items(items, books)
```

#### Benefits

- Pemetaan respons bisa diuji sebagai fungsi murni.
- Pemanggil yang sudah punya data buku (mis. `PaymentService.get_for_admin`) bisa
  menghindari query ganda.

#### Trade-offs

- Menambah parameter pada fungsi yang dipakai beberapa pemanggil; jalur
  kompatibilitas harus dipertahankan agar test lama tetap lulus.

---

### SRP-015 — `FullAttemptCooldown` didefinisikan di modul service, bukan `core`

- **File:** `app/services/marketplace/service.py`
- **Class/Function:** `FullAttemptCooldown`
- **Line:** 71–116
- **Status:** Violation
- **Severity:** Low

#### Current Implementation

Class cooldown in-memory (state per proses) didefinisikan di dalam modul
orkestrasi marketplace, padahal `app/core/cooldown.py` sudah menyediakan
`CooldownGuard` untuk pola yang sama.

#### SRP Analysis

Ini *misplaced responsibility*: kebijakan pembatas laju adalah infrastruktur
lintas fitur, bukan bagian dari orkestrasi perbandingan harga. Menempatkannya di
sini membuat modul service berisi dua alasan berubah (alur perbandingan dan
kebijakan cooldown).

#### Evidence

```python
# app/services/marketplace/service.py
class FullAttemptCooldown:
    """Pantangan sementara per buku setelah satu putaran scraping gagal total."""
    def __init__(self) -> None:
        self._entries: dict[str, tuple[datetime, tuple[str, ...]]] = {}
    def clear(self) -> None: ...
    def remaining_minutes(self, book_id, sources, now) -> int | None: ...
    def mark(self, book_id, sources, now) -> None: ...

_FULL_ATTEMPT_COOLDOWN = FullAttemptCooldown()
```

#### Recommended Refactoring

Pindahkan class ke `app/core/cooldown.py` (bersama `CooldownGuard`), dan impor di
service. Tidak perlu menggabungkan dengan `CooldownGuard` — keduanya punya
semantik berbeda (jeda per kunci vs pantangan bersyarat).

#### Before

```python
from app.services.marketplace.service import FullAttemptCooldown
```

#### After

```python
from app.core.cooldown import FullAttemptCooldown
```

#### Benefits

- Infrastruktur laju terkumpul di satu modul; mudah menemukan semua pembatas.
- Modul marketplace kembali fokus pada alur perbandingan.

#### Trade-offs

- Test yang mengimpor `FullAttemptCooldown` dari modul service harus diperbarui
  (atau sediakan re-export di modul lama).

---

### SRP-016 — `list_books` menduplikasi urutan fallback yang sudah ada di `BookReadService`

- **File:** `app/api/v1/books.py`
- **Class/Function:** `list_books`
- **Line:** 111–130
- **Status:** Violation
- **Severity:** Low

#### Current Implementation

Router memanggil `OrmBookRepository(db).list_page` langsung, menangkap
`DB_UNREACHABLE`, mencatat warning, lalu memanggil `_list_books_from_rest`.
`BookReadService.list_page` (di `app/services/book_service.py:299`) melakukan
persis hal yang sama.

#### SRP Analysis

Kebijakan "ORM dulu, PostgREST cadangan" kini punya dua implementasi. Perubahan
kebijakan (mis. menambah jalur cache) harus dilakukan di dua tempat, dan keduanya
bisa berbeda diam-diam — contoh nyata: `read_book` memakai `BookReadService`,
`list_books` tidak.

#### Evidence

```python
@router.get("", response_model=BookPage)
async def list_books(db, page, page_size, q) -> BookPage:
    try:
        books, total = await OrmBookRepository(db).list_page(page=page, page_size=page_size, q=q)
    except DB_UNREACHABLE:
        logger.warning("Koneksi SQLAlchemy gagal saat mendaftar buku; memakai PostgREST.")
        return _list_books_from_rest(page=page, page_size=page_size, q=q)
    return BookPage(items=books, total=total, page=page, page_size=page_size)
```

```python
# BookReadService.list_page — implementasi yang sama
try:
    return await OrmBookRepository(self._db).list_page(page=page, page_size=page_size, q=q)
except DB_UNREACHABLE:
    logger.warning("Koneksi SQLAlchemy gagal saat mendaftar buku; memakai PostgREST.")
    return self._rest.list_page(page=page, page_size=page_size, q=q)
```

#### Recommended Refactoring

Router memakai `BookReadService` (sudah ada `_RestBooks` adaptor):

#### Before

```python
try:
    books, total = await OrmBookRepository(db).list_page(page=page, page_size=page_size, q=q)
except DB_UNREACHABLE:
    logger.warning("...")
    return _list_books_from_rest(page=page, page_size=page_size, q=q)
```

#### After

```python
books, total = await BookReadService(db, _RestBooks()).list_page(
    page=page, page_size=page_size, q=q
)
return BookPage(items=books, total=total, page=page, page_size=page_size)
```

#### Benefits

- Satu kebijakan fallback untuk baca katalog.
- Router kembali hanya menyusun respons.

#### Trade-offs

- `BookReadService.list_page` mengembalikan objek ORM pada jalur utama (bukan
  `BookPage`); pembungkusan tetap di router — tidak ada perubahan kontrak.

---

### SRP-017 — `RewardsService` adalah komposisi tujuh mixin (Needs Context)

- **File:** `app/services/rewards/service.py`
- **Class/Function:** `RewardsService`
- **Line:** 38–50
- **Status:** Needs Context
- **Severity:** Low

#### Current Implementation

`RewardsService(RewardsCore, AccountRewards, PurchaseRewards, ContentRewards,
AdminRewards, AdvisorBilling, AiReviewGeneration)` — satu class dengan puluhan
method publik (method dari tujuh mixin digabung dalam satu permukaan).

#### SRP Analysis

Secara *permukaan*, ini class dengan banyak tanggung jawab. Namun kode aktual
menunjukkan pemisahan sudah dilakukan per modul, dan docstring menjelaskan
alasannya: method berbagi state (`_ledger`, `_repo`, `_apply` yang di-patch test),
dan `tests/test_rewards.py` mem-patch `svc._apply`. Memisahkan ke komposisi akan
memecah patch tersebut dan menyentuh seluruh router.

Karena itu statusnya **Needs Context**: apakah tim ingin mempertahankan facade
mixin (alasan test & kompatibilitas) atau menerima biaya migrasi ke komposisi.
Dari kode saja, tidak ada bukti bahwa class ini berubah karena stakeholder yang
berbeda — setiap mixin sudah punya file sendiri.

#### Evidence

```python
class RewardsService(
    RewardsCore,
    AccountRewards,
    PurchaseRewards,
    ContentRewards,
    AdminRewards,
    AdvisorBilling,
    AiReviewGeneration,
):
    """Satu pintu untuk seluruh perubahan poin; perilakunya tidak berubah."""
```

#### Recommended Refactoring

Tidak ada rekomendasi perubahan tanpa keputusan tim. Jika komposisi dipilih:

```python
class RewardsService:
    def __init__(self, core: RewardsCore) -> None:
        self.core = core
        self.account = AccountRewards(core)
        self.purchase = PurchaseRewards(core)
        ...
```

Router kemudian memanggil `rewards.account.get_me(...)`, yang berarti perubahan
kontrak di semua router yang memakai `RewardsSvc` + test.

#### Benefits

- Komposisi menghapus permukaan puluhan method dari satu objek.
- Setiap modul bisa diuji dengan dependency sendiri.

#### Trade-offs

- Memecah `svc._apply` patch di test; seluruh router dan `deps.py` berubah.
- Risiko regresi tinggi untuk manfaat arsitektural yang belum terbukti dibutuhkan.
  **Rekomendasi: pertahankan apa adanya**, dokumentasikan keputusan di
  `app/services/rewards/service.py` (sudah sebagian ada).

---

### SRP-018 — `AIPriceValidator` mencampur transport, prompt, cache, dan parsing

- **File:** `app/services/marketplace/ai_price_validator.py`
- **Class/Function:** `AIPriceValidator.validate_offers`
- **Line:** 88–271
- **Status:** Potential Violation
- **Severity:** Low

#### Current Implementation

Satu method: cek cache, susun prompt sistem + payload, kirim HTTP ke OpenRouter,
parse JSON, validasi per item Pydantic, simpan cache, dan memetakan error.

#### SRP Analysis

Empat alasan perubahan: format prompt, endpoint/model provider, skema keluaran
AI, dan kebijakan cache. Tidak ada yang harus berubah bersamaan, tetapi biaya
pemisahan (4 modul kecil) cukup tinggi untuk satu fitur validasi.

#### Evidence

```python
cache_key = _build_cache_key(book_id, target_title, candidate_quotes, self._model)
if cache_key in _AI_VALIDATION_CACHE:
    ...
system_prompt = ("Anda adalah AI Price Validation Analyst ...")
user_content = json.dumps({...})
headers = {"Authorization": f"Bearer {self._api_key}", ...}
body = {"model": self._model, "messages": [...], "temperature": 0.2, "max_tokens": 1000}
res = await client.post("https://openrouter.ai/api/v1/chat/completions", ...)
...
assessments[assessment.offer_id] = assessment
_AI_VALIDATION_CACHE[cache_key] = result
```

#### Recommended Refactoring

Minimal: ekstrak prompt ke konstanta modul (`_SYSTEM_PROMPT`) dan parsing ke
fungsi `_parse_assessments(payload) -> dict[str, AICandidateAssessment]`. Jika
provider akan bertambah, ekstrak transport ke `openrouter_client.py`.

#### Before

```python
system_prompt = ("Anda adalah AI Price Validation Analyst ..." "..." )
...
assessments: dict[str, AICandidateAssessment] = {}
for item in assessments_list:
    try:
        assessment = AICandidateAssessment.model_validate(item)
        assessments[assessment.offer_id] = assessment
    except ValidationError as val_err:
        logger.warning("Gagal memvalidasi output item AI: %s", val_err)
```

#### After

```python
_SYSTEM_PROMPT = "Anda adalah AI Price Validation Analyst ..."

def parse_assessments(raw: Any) -> dict[str, AICandidateAssessment]:
    """Validasi keluaran model; item rusak dilewati, bukan menggagalkan semua."""
    result: dict[str, AICandidateAssessment] = {}
    for item in raw or []:
        try:
            assessment = AICandidateAssessment.model_validate(item)
        except ValidationError as err:
            logger.warning("Gagal memvalidasi output item AI: %s", err)
            continue
        result[assessment.offer_id] = assessment
    return result
```

#### Benefits

- Prompt bisa diubah tanpa menyentuh logika HTTP.
- Parsing bisa diuji dengan payload contoh.

#### Trade-offs

- Manfaat kecil; kandidat Priority 3.

---

## 6. False Positives / Not a Violation

Komponen berikut **tampak** punya banyak tanggung jawab, tetapi kode aktual
menunjukkan satu tanggung jawab kohesif. Tidak perlu di-refactor.

### 6.1 `CartService` — `app/services/cart_service.py`

14 method, tetapi semuanya melayani satu use case: keranjang. `_serialize`
memang memetakan data, tetapi pemetaan itu adalah bentuk respons keranjang —
bukan tanggung jawab terpisah dengan stakeholder berbeda. Validasi stok
(`_require_quantity`) adalah aturan keranjang yang harus ada sebelum menyimpan.

### 6.2 `InventoryService` — `app/services/inventory_service.py`

Tiga method (`get_movements`, `adjust_stock`, `get_low_stock_products`) —
semuanya tentang stok. `adjust_stock` berisi percabangan tipe pergerakan
(`Restok`/`Retur`/`Penjualan`/`Penyesuaian`), tetapi itu satu aturan domain, bukan
tanggung jawab lain.

### 6.3 `DashboardService` (selain SRP-008)

Empat method agregasi adalah satu tanggung jawab: laporan admin. Banyaknya
method bukan pelanggaran. Yang perlu diperbaiki hanya aturan `cancelled`
(SRP-008).

### 6.4 Paket `community/` (`group_service`, `member_service`, `message_service`, `permissions`, `rate_limit`, `repository`)

Pemisahan sudah tepat: izin murni di `permissions`, SQL di `repository`, alur di
service. `GroupService.load_visible` dipakai bersama `MemberService` dan
`MessageService` — itu **bukan** duplikasi, melainkan satu aturan akses grup yang
sengaja dipusatkan (didokumentasikan di docstring).

### 6.5 `SupabaseTableService` — `app/services/base.py`

Kerangka CRUD + tiga method abstract. Ini penerapan template method yang sah:
`get_all`/`create`/`update`/`delete` adalah satu tanggung jawab (CRUD satu
tabel), dan perbedaan per tabel dititipkan ke hook. Banyaknya method diwarisi,
bukan ditulis ulang (`test_oop_contracts.py` membuktikannya).

### 6.6 `MarketplaceAdapter` dan adapter konkret — `marketplace/base.py`, `adapters/*`

Satu adapter = satu marketplace. `fetch` adalah template method; subclass hanya
mengisi URL/parse. `DemoStoreAdapter` meng-override `fetch` seluruhnya, tetapi
tetap memenuhi kontrak yang sama. Ini polymorphism yang benar.

### 6.7 Router tipis: `community.py`, `reviews.py`, `rewards.py`, `admin_rewards.py`, `payments.py`, `cart.py`

Pola `try/except DomainError → _http(exc)` berulang, tetapi itu adalah
**terjemahan HTTP** — satu tanggung jawab layer API. `asyncio.to_thread` di
`rewards.py`/`payments.py` juga konsisten (service reward/payment sinkron).
Tidak ada keputusan bisnis di sana.

### 6.8 `advisor/preferences.py`, `advisor/ranking.py`, `advisor/validation.py`, `rewards/access.py`, `order_rules.py`, `permissions.py`, `payment_views.py`

Semuanya fungsi murni tanpa I/O dengan satu domain masing-masing. Contoh terbaik
SRP di repo ini.

### 6.9 `app/schemas/*` dan `app/models/*`

Schema = kontrak input/output; model = pemetaan tabel. Jumlah class besar
(`schemas/community.py` 23 class) wajar karena satu resource punya banyak bentuk
(Create/Update/Read/Page). Bukan pelanggaran.

### 6.10 `app/api/deps.py`

Kumpulan provider satu baris + alias anotasi + penerjemah error. Satu tanggung
jawab: menyatukan titik suntik layer API. Banyak provider bukan pelanggaran.

---

## 7. Recommended Refactoring Priority

### Priority 1 — Pelanggaran SRP berdampak nyata

| ID | Alasan |
|---|---|
| SRP-001 | `RewardsRepository` satu class untuk 7 domain tabel; setiap perubahan skema fitur lain menyentuh file reward |
| SRP-002 | Method 135 baris; cache, scraping, DB, dan bentuk respons bercampur — sulit diuji |
| SRP-003 | Method ±290 baris; kebijakan bisnis harga tersembunyi di if-bertumpuk |
| SRP-004 | Router memegang alur tagihan poin; tidak bisa diuji tanpa HTTP |
| SRP-008 | Sekaligus bug: pesanan `cancelled` ikut dihitung di laporan kategori |

### Priority 2 — Pemisahan yang meningkatkan maintainability

| ID | Alasan |
|---|---|
| SRP-005 | PaymentService 569 baris; baca vs keputusan punya alasan berubah berbeda |
| SRP-006 | Reward pesanan bercampur dengan transisi status & stok |
| SRP-007 | Cooldown & seeding di router; aturan tidak teruji tanpa HTTP |
| SRP-009 | Arah dependensi katalog → marketplace (bukan sekadar campuran logika) |
| SRP-010 | Dua commit & dua baca ulang dalam satu method moderasi |
| SRP-016 | Duplikasi kebijakan fallback baca katalog |

### Priority 3 — Optional improvements

| ID | Alasan |
|---|---|
| SRP-011 | Ekstrak teks template & transport AI review |
| SRP-012 | Ekstrak teks balasan advisor |
| SRP-013 | Ekstrak akses role dari `core/security.py` |
| SRP-014 | Pisahkan lookup buku dari pemetaan `order_views` |
| SRP-015 | Pindahkan `FullAttemptCooldown` ke `core/cooldown.py` |
| SRP-018 | Ekstrak prompt/parsing `AIPriceValidator` |
| SRP-017 | **Tidak direkomendasikan** tanpa keputusan tim; pertahankan + dokumentasikan |

---

## 8. Refactoring Roadmap

Urutan aman: perbaiki yang berisiko rendah & terisolasi lebih dulu, lalu
infrastruktur bersama, lalu modul besar. Setiap tahap harus lulus seluruh test
sebelum lanjut.

### Tahap 1 — Perbaikan bug laporan (SRP-008)

- **Target:** `app/services/dashboard_service.py`
- **Perubahan:** `get_category_breakdown` menyertakan status pesanan dan memakai
  `ReportService._is_revenue_order`; `get_sales_timeseries` memakai helper yang
  sama.
- **Dependency:** tidak ada.
- **Risiko:** rendah; angka laporan berubah (memang seharusnya). `tests/test_dashboard.py`
  saat ini **belum** menguji `get_category_breakdown` untuk pesanan batal
  (`test_monthly_reports_skip_cancelled_orders` hanya menguji rekap bulanan).
- **Test:** `tests/test_dashboard.py` (4 test), ditambah satu kasus "pesanan
  cancelled tidak masuk proporsi kategori".

### Tahap 2 — Deduplikasi jalur baca (SRP-016) & pindah cooldown (SRP-015)

- **Target:** `app/api/v1/books.py`, `app/services/marketplace/service.py`,
  `app/core/cooldown.py`
- **Perubahan:** `list_books` memakai `BookReadService.list_page`;
  `FullAttemptCooldown` dipindah ke `core`.
- **Dependency:** tidak ada.
- **Risiko:** rendah (perilaku sama).
- **Test:** `tests/test_books.py`, `tests/test_marketplaces.py`.

### Tahap 3 — Pisahkan pembacaan dan keputusan pembayaran (SRP-005)

- **Target:** `app/services/payment_service.py`, `app/api/deps.py`,
  `app/api/v1/payments.py`
- **Perubahan:** `PaymentRepository`, `PaymentQueryService`,
  `PaymentDecisionService`.
- **Dependency:** Tahap 1–2 tidak terkait.
- **Risiko:** sedang — 7 endpoint dan `PaymentSvc` berubah.
- **Test:** `tests/test_payments.py` (16 test), `tests/test_solid_contracts.py`
  (17 test), `tests/test_service_injection.py`.

### Tahap 4 — Reward pesanan & moderasi (SRP-006, SRP-010)

- **Target:** `app/services/order_service.py`, `app/services/review_service.py`
- **Perubahan:** `OrderRewardPolicy`; `ReviewService._grant_reward`.
- **Dependency:** tidak bergantung Tahap 3, tetapi sebaiknya setelah SRP-001 agar
  repository reward stabil.
- **Risiko:** sedang — urutan commit & idempotensi.
- **Test:** `tests/test_orders.py`, `tests/test_reviews.py`, `tests/test_rewards.py`.

### Tahap 5 — Pecah repository reward (SRP-001)

- **Target:** `app/services/rewards/repository.py`, `core.py`, seluruh modul
  `rewards/*`
- **Perubahan:** enam repository per aggregate; `RewardsCore` menyuntikkan.
- **Dependency:** **harus** setelah Tahap 4 (modul reward dipakai `OrderService`
  dan `ReviewService`).
- **Risiko:** tinggi — puluhan call-site di seluruh `rewards/*` + test yang
  mem-patch `svc._repo` / `svc._apply`.
- **Test:** `tests/test_rewards.py` (30 test), `tests/test_advisor_billing.py`
  (19 test), `tests/test_book_advisor.py` (51 test), `tests/test_solid_contracts.py`.

### Tahap 6 — Router marketplace & alur ulasan AI (SRP-007, SRP-004)

- **Target:** `app/api/v1/marketplaces.py`, `app/api/v1/books.py`,
  `app/services/marketplace/source_service.py`, `app/services/ai_review_flow.py`
- **Perubahan:** pindahkan cooldown/seeding/commit ke service; pindahkan alur
  tagihan ulasan AI ke service.
- **Dependency:** Tahap 5 (karena alur ulasan AI memakai `RewardsService`).
- **Risiko:** sedang — `tests/test_marketplaces.py` meng-override provider
  dependency.
- **Test:** `tests/test_marketplaces.py` (57 test), `tests/test_books.py`
  (22 test), `tests/test_api.py` (4 test).

### Tahap 7 — Pipeline perbandingan harga (SRP-002, SRP-003)

- **Target:** `app/services/marketplace/service.py`, `decision_engine.py`, modul
  baru `snapshot_cache.py`, `offer_policy.py`
- **Perubahan:** ekstrak cache policy, scraper, assembler; ekstrak decision
  policy.
- **Dependency:** setelah Tahap 6 (router sudah tipis, sehingga perubahan service
  tidak tercampur perubahan HTTP).
- **Risiko:** tinggi — logika harga & validasi; `tests/test_price_validation.py`
  (25 test) dan `tests/test_marketplaces.py` harus hijau.
- **Test:** `tests/test_price_validation.py`, `tests/test_marketplaces.py`,
  `tests/test_solid_contracts.py`, `tests/test_oop_contracts.py`.

### Tahap 8 — Optional (Priority 3)

- **Target:** `ai_review_service.py`, `advisor/service.py`, `core/security.py`,
  `order_views.py`, `ai_price_validator.py`
- **Perubahan:** ekstraksi teks/prompt/akses data.
- **Dependency:** bebas.
- **Risiko:** rendah.
- **Test:** `tests/test_book_advisor.py`, `tests/test_solid_contracts.py`,
  `tests/test_oop_contracts.py`, `tests/test_security.py`.

---

## 9. Conclusion

Penerapan SRP di backend ini **sudah di atas rata-rata** untuk ukuran proyek
±19 ribu baris:

- Layer API benar-benar tipis di sebagian besar router; tidak ada `from fastapi`
  di `app/services` (dijaga test).
- Aturan murni sudah dipisahkan dengan disiplin: `order_rules`,
  `advisor/ranking`, `advisor/preferences`, `community/permissions`,
  `payment_views`, `rewards/access`.
- Pola injeksi dependensi konsisten (`client=`, `client_factory=`,
  `dependency_overrides`), sehingga service dapat diuji tanpa jaringan/database.
- Pemisahan fitur besar sudah dilakukan: `rewards/` (7 modul), `community/`
  (6 modul), `marketplace/` (adapters + registry + filtering + validasi).

Pelanggaran yang tersisa bukan karena "class terlalu banyak method", melainkan
karena **beberapa modul besar belum dipecah mengikuti alasan perubahan**:
repository reward, pipeline harga, pembayaran, dan dua router yang masih memegang
kebijakan. Satu di antaranya (`get_category_breakdown`) menyebabkan laporan yang
salah, sehingga layak diperbaiki lebih dulu.

Tidak ditemukan pelanggaran berat berupa business logic tersembunyi di schema,
model, atau utility. Abstraksi yang ada (ABC, Protocol, template method) dipakai
untuk perbedaan implementasi yang nyata, bukan sebagai wadah kosong — kecuali
`BookRepository` yang kini hanya menyimpan util (sudah didokumentasikan dan
diuji sebagai keputusan sadar di `test_oop_contracts.py:289`).

**Langkah berikutnya yang disarankan:** kerjakan Tahap 1 (bug laporan) dan
Tahap 2 (deduplikasi) lebih dulu — keduanya kecil, berisiko rendah, dan langsung
memperbaiki perilaku. Tahap 5 (pecah `RewardsRepository`) adalah investasi
terbesar; jadwalkan setelah test reward dijadikan jaring pengaman dan setelah
keputusan SRP-017 diambil.
