"""State bersama Book Rewards: klien ledger, repository, dan pembungkus RPC.

Modul ini sengaja tidak berisi aturan bisnis apa pun. Isinya hanya tiga hal
yang dipakai seluruh modul reward lain:

1. `RewardsCore.__init__` — injeksi `LedgerGateway` dan lima repository per
   aggregate (`repository.py`). Sebelumnya satu `RewardsRepository` melayani
   semua tabel; sekarang setiap modul memakai repository yang domainnya sama.
2. `rules()` — aturan reward dari tabel dengan fallback ke katalog bawaan.
3. `_apply()` — satu-satunya jalur perubahan saldo, lengkap dengan penerjemahan
   kode error PostgreSQL menjadi `RewardsError`.

Setiap repository opsional; yang tidak diberikan memakai implementasi PostgREST
bawaan. Tes cukup menyuntikkan repository yang benar-benar dipakai jalurnya.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from app.services.rewards.errors import RewardsError, from_rpc_error
from app.services.rewards.repository import (
    AktivitasRewardRepository,
    AturanRewardRepository,
    BukuBesarPoinRepository,
    GenerasiUlasanRepository,
    LedgerGateway,
    ProfilPoinRepository,
    SumberRewardRepository,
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
