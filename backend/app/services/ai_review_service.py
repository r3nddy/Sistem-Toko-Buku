"""Ulasan buku bertenaga AI dengan kontrol tingkat spoiler.

Bentuknya OOP karena ada **dua variasi implementasi** yang nyata, bukan karena
ingin membuat class:

- `OpenRouterReviewProvider` — memanggil model Qwen lewat OpenRouter.
- `RuleBasedReviewProvider` — menyusun ulasan dari template aturan.

Keduanya memenuhi kontrak `ReviewProvider` yang sama. `AiReviewService` hanya
tahu kontrak itu, jadi menambah provider baru (mis. Gemini) cukup menambah satu
class dan mendaftarkannya di `build_review_service()` — tidak ada `if provider
== ...` yang harus diubah (OCP). Cache juga kontrak (`ReviewCache`), sehingga
pengujian bisa menyuntikkan cache palsu.

`generate_ai_book_review` dipertahankan sebagai pembungkus tipis: signature lama
tetap berlaku untuk `app/api/v1/ai.py` dan `app/api/v1/books.py`.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

import httpx

from app.core.config import settings
from app.schemas.ai_review import AIReviewResponse, SpoilerLevel

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ReviewRequest:
    """Seluruh data yang dibutuhkan satu provider untuk menyusun ulasan."""

    book_id: str
    title: str
    author: str
    description: str
    isbn: str
    spoiler_level: SpoilerLevel

    @property
    def cache_key(self) -> str:
        return f"{self.book_id}:{self.spoiler_level.value}"


class ReviewCache(Protocol):
    """Kontrak cache ulasan; nilai yang dikembalikan bertanda `cached=True`."""

    def get(self, key: str) -> AIReviewResponse | None: ...

    def put(self, key: str, review: AIReviewResponse) -> None: ...


class InMemoryReviewCache:
    """Cache dict per-proses. Salinan dikembalikan agar pemanggil tidak bisa
    mengubah isi cache lewat objek yang diterimanya."""

    def __init__(self) -> None:
        self._items: dict[str, AIReviewResponse] = {}

    def get(self, key: str) -> AIReviewResponse | None:
        stored = self._items.get(key)
        if stored is None:
            return None
        cached = stored.model_copy()
        cached.cached = True
        return cached

    def put(self, key: str, review: AIReviewResponse) -> None:
        # Salinan disimpan, bukan objek yang dikembalikan ke pemanggil: tanpa
        # ini, pemanggil pertama bisa mengubah isi cache diam-diam.
        self._items[key] = review.model_copy()


class ReviewProvider(Protocol):
    """Satu sumber ulasan. `None` berarti "provider ini tidak bisa melayani",
    sehingga service mencoba provider berikutnya."""

    name: str

    async def generate(self, request: ReviewRequest) -> AIReviewResponse | None: ...


class RuleBasedReviewProvider:
    """Fallback tanpa jaringan: ulasan terstruktur dari template aturan."""

    name = "rule_based"

    async def generate(self, request: ReviewRequest) -> AIReviewResponse:
        return _generate_rule_based_review(
            book_id=request.book_id,
            title=request.title,
            author=request.author,
            description=request.description,
            isbn=request.isbn,
            spoiler_level=request.spoiler_level,
        )


class OpenRouterReviewProvider:
    """Provider OpenRouter (model Qwen). `None` bila kunci kosong atau gagal."""

    name = "openrouter"

    def __init__(self, *, api_key: str, model: str) -> None:
        self._api_key = api_key
        self._model = model

    async def generate(self, request: ReviewRequest) -> AIReviewResponse | None:
        return await _call_openrouter_qwen(
            book_id=request.book_id,
            title=request.title,
            author=request.author,
            description=request.description,
            isbn=request.isbn,
            spoiler_level=request.spoiler_level,
            api_key=self._api_key,
            model_name=self._model,
        )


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


_CACHE = InMemoryReviewCache()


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


def _generate_rule_based_review(
    book_id: str,
    title: str,
    author: str,
    description: str,
    isbn: str,
    spoiler_level: SpoilerLevel,
) -> AIReviewResponse:
    """
    Fallback ulasan terstruktur berkualitas jika OpenRouter API tidak terjangkau atau tanpa API key.
    """
    clean_desc = (description or "").strip()
    short_desc = clean_desc if clean_desc else f"Buku karya {author} dengan ISBN {isbn}."

    if spoiler_level == SpoilerLevel.NO_SPOILER:
        overview = (
            f"'{title}' merupakan karya dari {author} yang menawarkan pengalaman membaca memikat. "
            f"Buku ini berfokus pada tema eksplorasi naratif yang kaya dengan latar belakang cerita yang kuat. "
            "Tanpa mengungkap alur cerita, buku ini membangun rasa ingin tahu pembaca sejak bab awal."
        )
        writing_style = (
            f"Gaya penulisan {author} terasa mengalir dan terstruktur dengan rapi. "
            "Pemilihan diksi memikat serta tempo cerita yang seimbang membuat pembaca mudah tenggelam ke dalam setiap halaman."
        )
        characters = (
            "Karakter diperkenalkan dengan kepribadian unik dan dinamika hubungan yang realistis, "
            "memberikan fondasi kuat bagi pembaca untuk terhubung secara emosional tanpa membuka rahasia karakter lebih jauh."
        )
        strengths = [
            "Penyampaian tema yang berbobot dan mudah dipahami",
            "Gaya bahasa dan ritme bercerita yang memikat",
            "World-building dan suasana cerita yang hidup",
        ]
        weaknesses = [
            "Di beberapa bagian awal pembaca membutuhkan sedikit waktu untuk beradaptasi dengan ritme penulisan",
        ]
        who_should_read = (
            f"Sangat direkomendasikan bagi penikmat karya {author} maupun pembaca umum yang mencari bacaan bermutu "
            "dengan eksplorasi tema yang mendalam."
        )
        verdict = (
            f"'{title}' adalah bacaan yang sangat layak dikoleksi. Nilai estetika dan narasi yang dibawakan "
            "menjadikannya rekomendasi utama di katalog toko buku."
        )
        plot_analysis = None
        character_development = None
        ending_analysis = None

    elif spoiler_level == SpoilerLevel.LOW:
        overview = (
            f"'{title}' mengisahkan perjalanan yang berakar dari premis: {short_desc[:250]}... "
            "Buku ini mulai membuka sedikit konflik awal dan memperkenalkan tantangan yang dihadapi tokoh utama."
        )
        writing_style = (
            "Penulis meramu bab-bab pembuka dengan introduksi setting yang kaya. "
            "Pemberian petunjuk-petunjuk kecil (foreshadowing) membuat alur awal terasa berbobot."
        )
        characters = (
            "Tokoh utama menghadapi dilema awal yang memicu pergerakan plot. Motivasi dasar karakter digambarkan jelas "
            "sehingga pembaca memahami latar belakang tindakan mereka."
        )
        strengths = [
            "Premis cerita yang memikat sejak bab-bab pembuka",
            "Pengenalan konflik awal yang memancing rasa penasaran",
            "Karakterisasi awal yang kokoh dan berkesan",
        ]
        weaknesses = [
            "Eksplorasi beberapa subplot awal masih memerlukan kesabaran pembaca",
        ]
        who_should_read = (
            "Pembaca yang menyukai premis dengan latar belakang cerita yang detail dan bertahap."
        )
        verdict = (
            f"Dengan premis yang menarik dan pembangunan konflik awal yang solid, '{title}' menjanjikan petualangan bacaan yang memuaskan."
        )
        plot_analysis = "Konflik awal mulai terbangun saat tantangan pertama muncul, menguji kesiapan tokoh utama dalam menghadapi dinamika cerita."
        character_development = "Karakter mulai mengalami pergeseran sudut pandang seiring peristiwa awal yang terjadi."
        ending_analysis = None

    elif spoiler_level == SpoilerLevel.MEDIUM:
        overview = (
            f"Pada tingkat spoiler medium, '{title}' membawa pembaca ke dalam pergulatan konflik inti: {short_desc}. "
            "Ketegangan antar tokoh dan rintangan utama mulai mencapai titik krusial di pertengahan cerita."
        )
        writing_style = (
            "Tempo cerita meningkat tajam di bagian pertengahan, didukung dialog-dialog intensif yang mempertegas perbedaan prinsip antar tokoh."
        )
        characters = (
            "Hubungan antar karakter mengalami dinamika yang signifikan. Aliansi dan benturan kepentingan memperlihatkan sisi lain dari kepribadian mereka."
        )
        strengths = [
            "Peningkatan tensi cerita dan konflik yang matang di pertengahan buku",
            "Pengembangan relasi dan gesekan antar karakter yang kuat",
            "Keputusan-keputusan krusial yang mengubah arah cerita",
        ]
        weaknesses = [
            "Pergantian fokus antar adegan terkadang berlangsung cepat sehingga membutuhkan fokus tinggi",
        ]
        who_should_read = (
            "Pembaca yang menyukai analisis plot mendalam dan dinamika relasi karakter yang kompleks."
        )
        verdict = (
            f"'{title}' berhasil menjaga intensitas cerita melalui jalinan konflik yang tersusun rapi hingga menjelang babak akhir."
        )
        plot_analysis = "Plot bergerak melalui serangkaian rintangan beruntun yang mempertemukan berbagai kepentingan tokoh dalam satu titik konfrontasi."
        character_development = "Karakter dipaksa keluar dari zona nyaman dan mengambil keputusan sulit yang berdampak pada nasib mereka."
        ending_analysis = None

    else:  # HEAVY SPOILER
        overview = (
            f"Secara menyeluruh, '{title}' membawa pembaca melewati busur cerita lengkap: dari introduksi, eskalasi konflik ({short_desc}), "
            "hingga klimaks dan penyelesaian akhir cerita."
        )
        writing_style = (
            "Penyelesaian cerita diikat dengan gaya penulisan yang emosional dan penutupan benang-benang merah cerita secara tuntas."
        )
        characters = (
            "Transformasi karakter mencapai puncaknya di babak akhir, di mana setiap tokoh menerima konsekuensi dari pilihan-pilihan mereka sepanjang narasi."
        )
        strengths = [
            "Penyelesaian konflik cerita yang menyeluruh dan memuaskan",
            "Konklusi busur perkembangan setiap karakter yang tuntas",
            "Pesan moral dan dampak emosional yang tertinggal setelah bab penutup",
        ]
        weaknesses = [
            "Beberapa detail kecil terselesaikan dengan cepat di bagian epilog",
        ]
        who_should_read = (
            "Pembaca yang telah menyelesaikan buku ini atau pembaca yang ingin memahami analisis menyeluruh termasuk klimaks dan pesan akhir."
        )
        verdict = (
            f"'{title}' memberikan konklusi yang kuat dan berkesan, menegaskan kualitas karya {author} sebagai buku yang patut diperbincangkan."
        )
        plot_analysis = "Seluruh rangkaian plot mencapai klimaks di babak puncak sebelum menemukan titik keseimbangan baru pada penutup kisah."
        character_development = "Evolusi karakter selesai dengan kedewasaan dan konsekuensi nyata atas perjalanan yang dilalui."
        ending_analysis = "Penyelesaian cerita memberikan kejelasan atas nasib para tokoh dan pesan filosofis utama dari keseluruhan narasi."

    return AIReviewResponse(
        book_id=book_id,
        title=title,
        author=author,
        spoiler_level=spoiler_level,
        overview=overview,
        writing_style=writing_style,
        characters=characters,
        strengths=strengths,
        weaknesses=weaknesses,
        who_should_read=who_should_read,
        verdict=verdict,
        plot_analysis=plot_analysis,
        character_development=character_development,
        ending_analysis=ending_analysis,
        cached=False,
    )


async def _call_openrouter_qwen(
    book_id: str,
    title: str,
    author: str,
    description: str,
    isbn: str,
    spoiler_level: SpoilerLevel,
    api_key: str,
    model_name: str,
) -> AIReviewResponse | None:
    """
    Memanggil API OpenRouter menggunakan model Qwen (Gratis)
    Model: nvidia/nemotron-3-ultra-550b-a55b:free atau qwen/qwen-2-7b-instruct:free
    """
    system_prompt = (
        "Anda adalah seorang pengulas buku profesional berbahasa Indonesia. "
        "Tugas Anda adalah membuat ulasan buku yang terstruktur, elegan, mendalam, dan akurat berdasarkan informasi buku yang diberikan.\n\n"
        f"SPOILER LEVEL ATURAN KETAT: {spoiler_level.value.upper()}\n"
        "- no_spoiler: TIDAK BOLEH mengungkap ending, plot twist, kematian karakter, atau rahasia penting cerita.\n"
        "- low: Boleh premis & konflik awal saja.\n"
        "- medium: Boleh beberapa konflik inti & pergulatan pertengahan cerita.\n"
        "- heavy: Boleh mengulas plot lengkap, klimaks, dan ending (bab penutup).\n\n"
        "RESPONS HARUS BERBENTUK JSON MURNI tanpa markdown format ```json dengan struktur berikut:\n"
        "{\n"
        '  "overview": "...",\n'
        '  "writing_style": "...",\n'
        '  "characters": "...",\n'
        '  "strengths": ["...", "...", "..."],\n'
        '  "weaknesses": ["..."],\n'
        '  "who_should_read": "...",\n'
        '  "verdict": "...",\n'
        '  "plot_analysis": "..." (opsional),\n'
        '  "character_development": "..." (opsional),\n'
        '  "ending_analysis": "..." (opsional)\n'
        "}"
    )

    user_prompt = (
        f"Judul Buku: {title}\n"
        f"Penulis: {author}\n"
        f"ISBN: {isbn}\n"
        f"Deskripsi Buku: {description or 'Buku pilihan berkualitas.'}\n"
        f"Tingkat Spoiler yang Diminta: {spoiler_level.value}"
    )

    headers = {
        "Authorization": f"Bearer {api_key}",
        "HTTP-Referer": "http://localhost:3000",
        "X-Title": "Sistem Toko Buku Gramedia",
        "Content-Type": "application/json",
    }

    payload = {
        "model": model_name,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.7,
        "max_tokens": 1200,
    }

    try:
        async with httpx.AsyncClient(timeout=25.0) as client:
            res = await client.post("https://openrouter.ai/api/v1/chat/completions", headers=headers, json=payload)
            if res.status_code == 200:
                data = res.json()
                content = data["choices"][0]["message"]["content"].strip()
                content = content.removeprefix("```json")
                content = content.removeprefix("```")
                content = content.removesuffix("```")
                parsed = json.loads(content.strip())

                return AIReviewResponse(
                    book_id=book_id,
                    title=title,
                    author=author,
                    spoiler_level=spoiler_level,
                    overview=parsed.get("overview", ""),
                    writing_style=parsed.get("writing_style", ""),
                    characters=parsed.get("characters", ""),
                    strengths=parsed.get("strengths", ["Ulasan berkualitas"]),
                    weaknesses=parsed.get("weaknesses", ["Tempo narasi"]),
                    who_should_read=parsed.get("who_should_read", ""),
                    verdict=parsed.get("verdict", ""),
                    plot_analysis=parsed.get("plot_analysis"),
                    character_development=parsed.get("character_development"),
                    ending_analysis=parsed.get("ending_analysis"),
                    cached=False,
                )
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        # Model eksternal bisa membalas non-JSON atau field tak terduga; pemanggil
        # lalu memakai ulasan berbasis aturan sebagai fallback.
        logger.warning("Ulasan AI gagal diurai (%s): %s", type(exc).__name__, exc)

    return None


async def generate_ai_book_review(
    book_id: str,
    title: str,
    author: str,
    description: str,
    isbn: str,
    spoiler_level: SpoilerLevel,
) -> AIReviewResponse:
    """Bungkus kompatibel: susun service sesuai konfigurasi lalu jalankan."""
    return await build_review_service().generate(
        ReviewRequest(
            book_id=book_id,
            title=title,
            author=author,
            description=description,
            isbn=isbn,
            spoiler_level=spoiler_level,
        )
    )


def generate_review_sync(book: dict, spoiler_level: SpoilerLevel) -> AIReviewResponse:
    """Adapter **sinkron** untuk pemanggil yang berjalan di thread terpisah.

    `RewardsService.generate_ai_review` memanggil generator di
    `asyncio.to_thread` dengan signature `(book=..., spoiler_level=...)`; di
    thread itu belum ada event loop, jadi coroutine dijalankan dengan loop baru.

    Dulu fungsi ini hidup di router `app/api/v1/ai.py`, sehingga router lain
    (`books.py`) harus mengimpornya secara lokal untuk menghindari impor
    melingkar. Sekarang kedua router bergantung pada service ini saja.
    """
    return asyncio.run(
        generate_ai_book_review(
            book_id=str(book["id"]),
            title=book.get("title") or "Buku",
            author=book.get("author") or "Penulis",
            description=book.get("description") or "",
            isbn=book.get("isbn") or "",
            spoiler_level=spoiler_level,
        )
    )
