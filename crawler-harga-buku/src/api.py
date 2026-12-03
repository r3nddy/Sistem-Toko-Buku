"""HTTP API scraper: dipakai backend saat pengguna membuka perbandingan harga.

Kenapa HTTP dan bukan backend menjalankan Playwright sendiri: satu permintaan
yang menunggu Chromium menahan worker FastAPI selama 15-25 detik, dan Chromium
membutuhkan ratusan MB memori. Proses ini memisahkan keduanya — backend cukup
memanggil ``POST /scrape`` lalu menyimpan hasilnya sebagai snapshot.

Worker cron (`python -m src.main`) tetap tersedia dan memakai pipeline yang
sama; bedanya, cron menyimpan ke database sendiri.

Bentuk OOP: cache dan batas konkurensi dibungkus `ScrapeCache`/`ScrapeGate`,
sehingga router hanya menyusun objek lalu menerjemahkan HTTP.

Jalankan::

    uv run python -m src.api
"""

from __future__ import annotations

import asyncio
import logging
import sys
import time
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Header, HTTPException, status
from pydantic import BaseModel, Field

from src.browser import browser_manager
from src.config import settings
from src.pipeline import BookScrapeResult, ScrapePipeline

logger = logging.getLogger("scraper_api")

#: Umur cache hasil scrape (detik). Klik berulang pada buku yang sama dilayani
#: dari memori, bukan menekan marketplace lagi.
CACHE_TTL_SECONDS = 300.0

#: Batas jumlah entri cache sebelum entri kedaluwarsa dibuang.
CACHE_MAX_ENTRIES = 200


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Nyalakan Chromium sekali untuk seluruh umur proses, tutup saat berhenti."""
    await browser_manager.start()
    try:
        yield
    finally:
        await browser_manager.close()


app = FastAPI(title="Scraper Service", version="0.1.0", lifespan=lifespan)


class ScrapeRequest(BaseModel):
    """Satu buku yang hendak dicari harganya."""

    title: str = Field(min_length=1, max_length=512)
    author: str | None = Field(default=None, max_length=255)
    #: Kata kunci per marketplace dari `marketplace_sources.search_keyword`.
    keywords: dict[str, str] = Field(default_factory=dict)


class ScrapeResponse(BaseModel):
    """Penawaran terbaik per marketplace, plus alasan yang tidak dapat penawaran."""

    offers: dict[str, dict]
    failures: dict[str, str]


class ScrapeCache:
    """Cache hasil scrape per (judul, penulis, kata kunci) dengan TTL."""

    def __init__(
        self,
        ttl_seconds: float = CACHE_TTL_SECONDS,
        max_entries: int = CACHE_MAX_ENTRIES,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._ttl = ttl_seconds
        self._max_entries = max_entries
        self._clock = clock
        self._items: dict[tuple[str, str, tuple[tuple[str, str], ...]], tuple[float, Any]] = {}

    @staticmethod
    def key(payload: ScrapeRequest) -> tuple[str, str, tuple[tuple[str, str], ...]]:
        return (
            payload.title.strip().lower(),
            (payload.author or "").strip().lower(),
            tuple(sorted(payload.keywords.items())),
        )

    def get(self, key: tuple[str, str, tuple[tuple[str, str], ...]]) -> Any | None:
        entry = self._items.get(key)
        if entry is None:
            return None
        stored_at, result = entry
        if self._clock() - stored_at >= self._ttl:
            self._items.pop(key, None)
            return None
        return result

    def put(self, key: tuple[str, str, tuple[tuple[str, str], ...]], result: Any) -> None:
        self._items[key] = (self._clock(), result)
        if len(self._items) > self._max_entries:
            now = self._clock()
            for stale_key, (stored_at, _) in list(self._items.items()):
                if now - stored_at >= self._ttl:
                    self._items.pop(stale_key, None)


class ScrapeGate:
    """Batasi scraping bersamaan: tiap scrape membuka 5 tab Chromium, dan tanpa
    batas beberapa permintaan bersamaan bisa menghabiskan memori container."""

    def __init__(
        self,
        slots: int | None = None,
        wait_seconds: float = 1.0,
        *,
        acquire: Callable[[float], Awaitable[None]] | None = None,
    ) -> None:
        self._semaphore = asyncio.Semaphore(slots or settings.MAX_CONCURRENT_SCRAPES)
        self._wait = wait_seconds
        self._acquire_override = acquire

    async def acquire(self) -> None:
        """Ambil satu slot; melempar `TimeoutError` bila sibuk lebih dari batas."""
        if self._acquire_override is not None:
            await self._acquire_override(self._wait)
            return
        await asyncio.wait_for(self._semaphore.acquire(), timeout=self._wait)

    def release(self) -> None:
        if self._acquire_override is None:
            self._semaphore.release()


def _format_response(result: BookScrapeResult) -> ScrapeResponse:
    return ScrapeResponse(
        offers={
            slug: {
                "title": item.title,
                "price": str(item.price),
                "product_url": item.product_url,
                "seller_name": item.seller_name,
                "in_stock": item.in_stock,
                "match_score": item.match_score,
            }
            for slug, item in result.offers.items()
        },
        failures=result.failures,
    )


def _check_token(token: str | None) -> None:
    """Tolak permintaan tanpa token bila `SCRAPER_API_TOKEN` diatur."""
    expected = settings.SCRAPER_API_TOKEN
    if expected and token != expected:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token scraper salah.")


class ScrapeApi:
    """Orkestrasi satu permintaan scrape: token → cache → batas → pipeline."""

    def __init__(
        self,
        pipeline: ScrapePipeline,
        *,
        cache: ScrapeCache | None = None,
        gate: ScrapeGate | None = None,
    ) -> None:
        self._pipeline = pipeline
        self._cache = cache or ScrapeCache()
        self._gate = gate or ScrapeGate()

    async def scrape(self, payload: ScrapeRequest, token: str | None) -> ScrapeResponse:
        _check_token(token)
        key = self._cache.key(payload)
        cached = self._cache.get(key)
        if cached is not None:
            logger.info(f"Cache hit untuk '{payload.title}'")
            return _format_response(cached)

        try:
            await self._gate.acquire()
        except TimeoutError:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Server scraper sedang sibuk memproses permintaan lain. Silakan coba sesaat lagi.",
                headers={"Retry-After": "5"},
            ) from None

        try:
            result = await self._pipeline.scrape_book_offers(
                payload.title, payload.author, keywords=payload.keywords
            )
            self._cache.put(key, result)
            return _format_response(result)
        finally:
            self._gate.release()


scrape_api = ScrapeApi(ScrapePipeline())


@app.get("/health")
async def health() -> dict[str, str]:
    """Penanda hidup untuk Railway healthcheck."""
    return {"status": "ok"}


@app.post("/scrape", response_model=ScrapeResponse)
async def scrape(
    payload: ScrapeRequest,
    x_scraper_token: str | None = Header(default=None),
) -> ScrapeResponse:
    """Scrape satu buku di semua marketplace yang didukung."""
    return await scrape_api.scrape(payload, x_scraper_token)


def run() -> None:
    """Entry point `python -m src.api`."""
    import uvicorn

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        stream=sys.stdout,
    )
    uvicorn.run(app, host="0.0.0.0", port=settings.PORT)


if __name__ == "__main__":
    run()
