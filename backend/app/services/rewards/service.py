"""`RewardsService` — facade tipis di atas modul reward per tanggung jawab.

Sebelumnya satu class 800 baris memegang enam tanggung jawab: pembelian, konten,
admin, penagihan advisor, generasi AI, dan ringkasan pengguna. Kini masing-masing
punya modulnya sendiri, dan class ini hanya merangkainya:

- `core.py` — state bersama (`_ledger`, repository per aggregate) dan `_apply()`;
- `account.py` — `get_me`, `list_transactions`, `get_balance`, `spoiler_access`;
- `purchase.py` — `reward_order`, `reverse_order`;
- `content.py` — `reward_review`, `reward_contribution`, `reward_helpful_answer`;
- `admin.py` — aturan, penyesuaian manual, backfill, rekonsiliasi, aktivitas;
- `billing.py` — biaya/potong/refund pesan advisor;
- `generation.py` — siklus generasi ulasan AI.

**Mengapa inheritance, bukan komposisi.** Method-method ini berbagi satu state
(`_ledger`, repository, dan `_apply` yang di-patch tes). Kalau tiap modul menjadi
objek terpisah, patch `svc._apply` di `tests/test_rewards.py` tidak lagi
mempengaruhi jalur lain, dan setiap router harus menyusun enam objek. Dengan
mixin, pemanggil tetap memakai satu instance, sementara setiap berkas punya satu
alasan untuk berubah.
"""

from __future__ import annotations

from app.services.rewards.account import RECENT_REWARDS_LIMIT, AccountRewards
from app.services.rewards.admin import AdminRewards
from app.services.rewards.billing import AdvisorBilling
from app.services.rewards.content import ContentRewards
from app.services.rewards.core import LedgerResult, RewardsCore
from app.services.rewards.generation import (
    STALE_GENERATION_AFTER,
    AiReviewGeneration,
    ReviewGenerator,
)
from app.services.rewards.purchase import PurchaseRewards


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


rewards_service = RewardsService()

__all__ = [
    "RECENT_REWARDS_LIMIT",
    "STALE_GENERATION_AFTER",
    "LedgerResult",
    "ReviewGenerator",
    "RewardsService",
    "rewards_service",
]
