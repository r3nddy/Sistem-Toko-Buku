"""Pipeline orkestrasi scraping harga buku secara berkala.

Dipakai dalam dua bentuk:

- **Worker cron** (`python -m src.main`): ambil buku dari database, scrape semua
  marketplace, simpan ke `marketplace_prices`.
- **Server API** (`python -m src.api`): dipanggil backend saat pengguna membuka
  perbandingan harga. Hasilnya dikembalikan lewat HTTP, *tidak* disimpan ke
  database — backend yang menyimpan.

Bentuk OOP: `ScrapePipeline` menyimpan **ketergantungan** (daftar scraper,
browser, akses database), sehingga pengujian dapat menggantinya tanpa jaringan.
Scraper adalah variasi implementasi yang sudah memakai `BaseMarketplaceScraper`
(ABC) — pipeline tidak tahu apa pun tentang Tokopedia atau Shopee.

Fungsi level modul di bagian bawah dipertahankan sebagai pembungkus tipis:
`src/api.py` dan `src/main.py` memanggilnya dengan signature lama.
"""

from __future__ import annotations

import asyncio
import logging
import random
import time
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Any

from src.browser import BrowserManager, browser_manager
from src.config import settings
from src.db import fetch_books_to_scrape, get_db_session, save_marketplace_price
from src.scrapers.base import (
    BaseMarketplaceScraper,
    ScrapedItem,
    ScraperUnavailable,
    author_in_keyword,
)
from src.scrapers.blibli import BlibliScraper
from src.scrapers.filtering import select_best_offer
from src.scrapers.gramedia import GramediaScraper
from src.scrapers.lazada import LazadaScraper
from src.scrapers.periplus import PeriplusScraper
from src.scrapers.shopee import ShopeeScraper
from src.scrapers.tokopedia import TokopediaScraper

logger = logging.getLogger(__name__)

#: Marketplace yang di-scrape, dalam urutan percobaan. Semuanya lewat browser:
#: Shopee sering dialihkan ke verifikasi; tetap dicoba agar kegagalan tercatat di UI.
DEFAULT_SCRAPERS: tuple[BaseMarketplaceScraper, ...] = (
    TokopediaScraper(),
    LazadaScraper(),
    BlibliScraper(),
    GramediaScraper(),
    PeriplusScraper(),
    ShopeeScraper(),
)

MARKETPLACE_SLUGS: tuple[str, ...] = tuple(scraper.marketplace for scraper in DEFAULT_SCRAPERS)

#: Batas waktu satu buku di semua marketplace.
DEFAULT_DEADLINE_SECONDS = 18.0


@dataclass
class BookScrapeResult:
    """Hasil satu buku: penawaran terbaik per marketplace dan alasannya."""

    offers: dict[str, ScrapedItem]
    #: Slug marketplace yang gagal/kosong beserta alasan singkat untuk UI.
    failures: dict[str, str]


class ScrapePipeline:
    """Scrape satu buku di banyak marketplace, dan simpan hasilnya bila diminta."""

    def __init__(
        self,
        scrapers: Sequence[BaseMarketplaceScraper] = DEFAULT_SCRAPERS,
        *,
        browser: BrowserManager = browser_manager,
        concurrency: int | None = None,
        deadline_seconds: float = DEFAULT_DEADLINE_SECONDS,
        fetch_books: Callable[..., Awaitable[list[dict[str, Any]]]] = fetch_books_to_scrape,
        save_price: Callable[..., Awaitable[None]] = save_marketplace_price,
        session_factory: Callable[..., Any] = get_db_session,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._scrapers = tuple(scrapers)
        self._browser = browser
        self._concurrency = concurrency or settings.CONCURRENCY
        self._deadline = deadline_seconds
        self._fetch_books = fetch_books
        self._save_price = save_price
        self._session_factory = session_factory
        self._sleep = sleep

    @property
    def slugs(self) -> tuple[str, ...]:
        """Slug marketplace yang dilayani pipeline ini."""
        return tuple(scraper.marketplace for scraper in self._scrapers)

    # ------------------------------------------------------------------ scraping

    async def scrape_book_offers(
        self,
        title: str,
        author: str | None = None,
        *,
        keywords: dict[str, str] | None = None,
        deadline_seconds: float | None = None,
    ) -> BookScrapeResult:
        """Scrape satu buku di semua marketplace, berjalan **bersamaan**.

        Berurutan, lima marketplace butuh 60-90 detik; berjalan bersamaan cukup
        selama marketplace terlambat (12-16 detik). Itu syarat agar prefetch dari
        backend tidak melewati batas waktu permintaan HTTP.

        `keywords` memungkinkan backend mengirim kata kunci berbeda per marketplace
        (kolom `search_keyword` di `marketplace_sources`); tanpa itu dipakai
        judul + penulis.
        """
        deadline = self._deadline if deadline_seconds is None else deadline_seconds
        semaphore = asyncio.Semaphore(self._concurrency)
        start_time = time.monotonic()

        async def run(scraper: BaseMarketplaceScraper) -> tuple[str, ScrapedItem | None, str | None]:
            query = (keywords or {}).get(scraper.marketplace) or title
            # `search_keyword` dari backend sudah berisi judul + penulis. Bila kata
            # kunci itu ditambal dengan judul (mis. keyword lama hanya berisi judul),
            # penulis tetap terkirim; bila sudah memuat penulis, jangan dikirim lagi
            # karena setiap scraper akan menambahkannya sekali lagi ke query.
            scraper_author = None if author_in_keyword(query, author) else author

            async def _no_slot() -> tuple[str, ScrapedItem | None, str | None]:
                async with self._browser.new_page() as page:
                    candidates = await scraper.search_offers(
                        page, query, scraper_author, match_title=title
                    )
                if not candidates:
                    return (
                        scraper.marketplace,
                        None,
                        f"{scraper.label}: tidak ada penawaran.",
                    )
                best = select_best_offer(candidates, title, author)
                if best is not None:
                    return scraper.marketplace, best, None
                return (
                    scraper.marketplace,
                    None,
                    f"{scraper.label}: tidak ada penawaran yang cocok dengan judul.",
                )

            # Sisa waktu dihitung **setelah** slot didapat: scraper yang mengantre
            # lama sudah kehilangan waktu itu. Batas atas `deadline` tetap berlaku
            # untuk seluruh run agar satu scraper tidak menahan yang lain.
            async def _bounded() -> tuple[str, ScrapedItem | None, str | None]:
                async with semaphore:
                    remaining = max(1.0, deadline - (time.monotonic() - start_time))
                    return await asyncio.wait_for(_no_slot(), timeout=remaining)

            try:
                return await asyncio.wait_for(_bounded(), timeout=deadline + 1.0)
            except asyncio.TimeoutError:
                logger.warning(
                    f"  -> Timeout pada {scraper.label} untuk '{title}' (>{deadline:.0f}s)"
                )
                return scraper.marketplace, None, f"{scraper.label} tidak bisa diakses (melewati batas waktu)."
            except ScraperUnavailable as exc:
                logger.warning(f"  -> Tidak tersedia {scraper.label} untuk '{title}': {exc}")
                return scraper.marketplace, None, str(exc)
            except Exception as exc:  # noqa: BLE001 - satu marketplace gagal bukan fatal
                logger.error(f"  -> Gagal pada {scraper.label} untuk '{title}': {exc}")
                return scraper.marketplace, None, f"{scraper.label} gagal diakses."

        offers: dict[str, ScrapedItem] = {}
        failures: dict[str, str] = {}
        outcomes = await asyncio.gather(*(run(scraper) for scraper in self._scrapers))
        for slug, item, failure in outcomes:
            if item is not None:
                offers[slug] = item
            elif failure is not None:
                failures[slug] = failure

        return BookScrapeResult(offers=offers, failures=failures)

    # ------------------------------------------------------------------ database

    async def process_single_book(self, book: dict[str, Any]) -> int:
        """Scrape satu buku lalu simpan tiap penawaran sebagai snapshot baru."""
        book_id = book["id"]
        title = book["title"]

        logger.info(f"=== [Mulai] Scraping buku: '{title}' (ID: {book_id}) ===")
        result = await self.scrape_book_offers(title, book.get("author"))
        for message in result.failures.values():
            logger.warning(f"  -> {message}")

        saved_slugs: set[str] = set()
        for slug, item in result.offers.items():
            if await self._save_item(book_id, item):
                saved_slugs.add(slug)

        missing = sorted(set(self.slugs) - saved_slugs)
        logger.info(
            f"=== [Selesai] '{title}': {len(saved_slugs)}/{len(self.slugs)} "
            f"penawaran tersimpan ({', '.join(sorted(saved_slugs)) or '-'})"
            + (f"; tanpa penawaran: {', '.join(missing)}" if missing else "")
            + " ===\n"
        )
        return len(saved_slugs)

    async def _save_item(self, book_id: Any, item: ScrapedItem) -> bool:
        """Simpan satu penawaran ke DB; kembalikan True bila tersimpan.

        Kegagalan satu penawaran (mis. constraint DB) hanya menggugurkan penawaran
        itu, bukan seluruh run — sebelumnya satu baris ditolak membatalkan semua.
        """
        try:
            async with self._session_factory() as session:
                await self._save_price(session, item.to_dict(book_id))
        except Exception as exc:  # noqa: BLE001 - satu baris gagal bukan fatal
            logger.error(f"  -> Gagal simpan {item.marketplace.title()} ke DB: {exc}")
            return False
        logger.info(
            f"  -> Disimpan ke DB: {item.marketplace.title()} - "
            f"Rp {item.price:,.0f} ({item.title[:60]}, score {item.match_score:.2f})"
        )
        return True

    # --------------------------------------------------------------------- run

    async def run(self) -> dict[str, Any]:
        """Jalankan siklus lengkap scraping untuk seluruh buku."""
        start_time = time.monotonic()
        logger.info("Memulai pipeline cron scraping harga buku...")

        await self._browser.start()

        total_quotes = 0
        books_processed = 0

        try:
            async with self._session_factory() as session:
                books = await self._fetch_books(session, limit=settings.MAX_BOOKS_PER_RUN)

            if not books:
                logger.warning("Tidak ada buku yang ditemukan di database untuk di-scrape.")
                return {"books": 0, "quotes": 0, "duration": 0}

            logger.info(f"Ditemukan {len(books)} buku untuk diproses.")

            for book in books:
                saved = await self.process_single_book(book)
                total_quotes += saved
                books_processed += 1

                # Jeda antar buku
                inter_book_delay = random.uniform(
                    settings.DELAY_MIN_SECONDS * 1.5, settings.DELAY_MAX_SECONDS * 2
                )
                await self._sleep(inter_book_delay)

        finally:
            # Selalu tutup browser setelah pipeline selesai
            await self._browser.close()

        elapsed = round(time.monotonic() - start_time, 2)
        logger.info(
            f"Pipeline selesai dalam {elapsed}s: "
            f"{books_processed} buku diproses, {total_quotes} snapshot harga baru disimpan ke Supabase."
        )

        return {
            "books_processed": books_processed,
            "quotes_saved": total_quotes,
            "duration_seconds": elapsed,
        }


#: Instance proses tunggal — dipakai pembungkus di bawah.
pipeline = ScrapePipeline()


async def scrape_book_offers(
    title: str,
    author: str | None = None,
    *,
    keywords: dict[str, str] | None = None,
    deadline_seconds: float = DEFAULT_DEADLINE_SECONDS,
) -> BookScrapeResult:
    """Pembungkus kompatibel untuk `src/api.py`."""
    return await pipeline.scrape_book_offers(
        title, author, keywords=keywords, deadline_seconds=deadline_seconds
    )


async def process_single_book(book: dict[str, Any]) -> int:
    """Pembungkus kompatibel untuk pemanggil lama."""
    return await pipeline.process_single_book(book)


async def run_scrape_pipeline() -> dict[str, Any]:
    """Pembungkus kompatibel untuk `src/main.py`."""
    return await pipeline.run()
