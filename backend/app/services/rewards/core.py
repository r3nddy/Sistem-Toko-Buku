"""State bersama Book Rewards: klien ledger, repository, dan pembungkus RPC.

Modul ini sengaja tidak berisi aturan bisnis apa pun. Isinya hanya tiga hal
yang dipakai seluruh modul reward lain:

1. `RewardsCore.__init__` — injeksi `LedgerGateway` dan `RewardsRepository`.
2. `rules()` — aturan reward dari tabel dengan fallback ke katalog bawaan.
3. `_apply()` — satu-satunya jalur perubahan saldo, lengkap dengan penerjemahan
   kode error PostgreSQL menjadi `RewardsError`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from app.services.rewards.errors import RewardsError, from_rpc_error
from app.services.rewards.repository import (
    LedgerGateway,
    RewardsRepository,
    SupabaseLedger,
)
from app.services.rewards.rule_catalog import DEFAULT_VALUES


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


@dataclass(frozen=True)
class LedgerResult:
    """Hasil satu panggilan ledger yang sudah dinormalisasi."""

    transaction_id: UUID
    points_delta: int
    balance_after: int


class RewardsCore:
    """Fondasi bersama; bukan service yang dipakai langsung oleh router."""

    def __init__(
        self,
        ledger: LedgerGateway | None = None,
        repository: RewardsRepository | None = None,
    ) -> None:
        self._ledger: LedgerGateway = ledger or SupabaseLedger()
        self._repo: RewardsRepository = repository or RewardsRepository()

    def rules(self) -> dict[str, int]:
        return {**DEFAULT_VALUES, **self._repo.load_rules()}

    @staticmethod
    def _ledger_result(row: dict[str, Any] | None) -> LedgerResult | None:
        if not row:
            return None
        return LedgerResult(
            transaction_id=UUID(str(row["id"])),
            points_delta=int(row.get("points_delta") or 0),
            balance_after=int(row.get("balance_after") or 0),
        )

    def _apply(self, **kwargs: Any) -> LedgerResult | None:
        """Bungkus RPC dan terjemahkan kode error PostgreSQL ke `RewardsError`."""
        try:
            return self._ledger_result(self._ledger.apply(**kwargs))
        except RewardsError:
            raise
        except Exception as exc:
            mapped = from_rpc_error(exc)
            if mapped is not None:
                raise mapped from exc
            raise
