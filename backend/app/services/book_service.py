"""Repository katalog buku: dua jalur baca, masing-masing menyembunyikan detailnya.

Tabel `books` dibaca lewat dua jalur yang memang sudah dipakai aplikasi:

- **SQLAlchemy** (`OrmBookRepository`) — jalur utama, memakai sesi transaksi ORM
  yang asinkron.
- **PostgREST Supabase** (`RestBookRepository`) — jalur cadangan ketika lapisan
  database ORM tidak terjangkau. Klien `supabase` bersifat sinkron/blokir.

Kedua class memakai nama method yang sama (`get`, `list_page`) dengan bentuk hasil
yang sama, sehingga layer API dapat berpindah jalur tanpa mengubah cara pemakaiannya.
Dua perbedaan tipe pengembaliannya disengaja:

- `get` mengembalikan **dict** di kedua jalur, karena respons `GET /books/{id}`
  memang berbentuk dict di kontrak API.
- `list_page` mengembalikan **objek ORM** di jalur SQLAlchemy dan **dict** di jalur
  PostgREST. Keduanya diterima `BookRead` lewat `from_attributes`, jadi kontrak
  respons tetap sama.

Catatan desain — **kontrak baca ditegakkan lewat `BookRepository(ABC)`**
(`app/services/base.py`). Kedua class di bawah mewarisinya, sehingga kontraknya
eksplisit: Python akan menolak class yang lupa mengimplementasikan `get`/`list_page`.
Yang **tidak** dilakukan ABC ini adalah memaksa satu signature `async` vs sinkron —
model eksekusinya memang berbeda secara mendasar (`AsyncSession` hanya bisa
di-`await`, sedangkan klien `supabase` tidak punya varian async), jadi ABC hanya
menuntut *nama method*, bukan bentuk coroutine-nya. Jalur tulis sengaja tidak masuk
kontrak: hanya jalur baca yang punya dua implementasi untuk dipertukarkan.

Batas tanggung jawab: penulisan buku (create/update/delete) selalu lewat ORM dan
tinggal di layer API, karena butuh instance ORM yang terikat sesi
(`add`/`commit`/`refresh`/`delete`). Repository ini juga **tidak** menangkap
kegagalan koneksi: pemilihan jalur cadangan adalah keputusan pemanggil, sehingga
bug pemrograman tidak diam-diam tersamar sebagai "database mati".
"""

import logging
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.supabase import supabase_admin
from app.models import Book
from app.schemas.book import BookCreate, BookUpdate
from app.services.base import BookRepository
from app.services.marketplace.seeding import build_default_source_rows
from app.services.marketplace_repository import OrmMarketplaceSourceRepository

logger = logging.getLogger(__name__)

#: Kegagalan yang menandakan database tidak terjangkau, bukan bug pemrograman.
#: `OSError` wajib ikut: asyncpg melempar `socket.gaierror` mentah saat nama host
#: tidak bisa di-resolve, dan itu tidak diturunkan dari `SQLAlchemyError`.
DB_UNREACHABLE = (SQLAlchemyError, OSError)

# Kolom `books` yang dibutuhkan `BookRead`; dipakai jalur baca PostgREST.
_BOOK_COLUMNS = "id, title, author, isbn, description, price, stock, cover_url, created_at, updated_at"


def book_to_dict(book: Book) -> dict[str, Any]:
    """Ubah model ORM menjadi dict berkunci kolom `books`.

    Dipakai agar sisa modul hanya berurusan dengan satu bentuk data (dict),
    alih-alih menebak antara model ORM dan hasil PostgREST di setiap pemakaian.
    """
    return {
        "id": str(book.id),
        "title": book.title,
        "author": book.author,
        "isbn": book.isbn,
        "description": book.description,
        "price": book.price,
        "stock": book.stock,
        "cover_url": book.cover_url,
        "created_at": book.created_at,
        "updated_at": book.updated_at,
    }


class OrmBookRepository(BookRepository):  # memenuhi `BookReader`
    """Jalur baca SQLAlchemy. Memegang satu `AsyncSession` milik permintaan."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def get(self, book_id: UUID) -> dict[str, Any] | None:
        """Satu buku sebagai dict; `None` bila barisnya tidak ada."""
        book = await self.get_model(book_id)
        return book_to_dict(book) if book is not None else None

    async def get_model(self, book_id: UUID) -> Book | None:
        """Instance ORM mentah, untuk jalur tulis yang butuh objek terikat sesi."""
        return await self._db.get(Book, book_id)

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

    @staticmethod
    def _search_filters(q: str | None) -> list[Any]:
        """Filter pencarian katalog; kosong bila `q` tidak berisi kata kunci.

        Kata kuncinya dirapikan oleh `BookRepository._search_term` (diwarisi),
        sehingga aturan "kapan dianggap kosong" hanya ada di satu tempat.
        """
        term = BookRepository._search_term(q)
        if term is None:
            return []
        pattern = f"%{term}%"
        return [
            or_(Book.title.ilike(pattern), Book.author.ilike(pattern), Book.isbn.ilike(pattern))
        ]


class RestBookRepository(BookRepository):  # memenuhi `BookFallbackReader`
    """Jalur baca PostgREST Supabase. Sinkron, mengikuti klien `supabase`.

    Klien dapat disuntikkan lewat konstruktor (DIP). Tanpa itu, `supabase_admin`
    dibaca **saat dipanggil** dari modul ini — pengujian lama yang mem-patch
    `app.services.book_service.supabase_admin` tetap berlaku.
    """

    def __init__(self, client: Any | None = None) -> None:
        self._client_override = client

    @property
    def _client(self) -> Any:
        return self._client_override or supabase_admin

    def get(self, book_id: UUID) -> dict[str, Any] | None:
        """Satu buku sebagai dict; `None` bila barisnya tidak ada."""
        res = self._client.table("books").select(_BOOK_COLUMNS).eq("id", str(book_id)).execute()
        rows = res.data or []
        return rows[0] if rows else None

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


# ---------------------------------------------------------------------------
# Penulisan katalog
# ---------------------------------------------------------------------------

class BookNotFound(Exception):
    """Buku tidak ada. Dipetakan ke 404 oleh layer API."""


class BookIsbnConflict(Exception):
    """ISBN sudah dipakai buku lain (`uq_books_isbn`). Dipetakan ke 409."""


def is_isbn_conflict(error: IntegrityError) -> bool:
    """Deteksi pelanggaran UNIQUE `uq_books_isbn` dari `IntegrityError`.

    `sqlstate` 23505 adalah kode pelanggaran UNIQUE standar PostgreSQL, jadi
    dicek lebih dulu; pencocokan nama constraint dipakai sebagai cadangan untuk
    driver yang tidak mengisi `sqlstate`.
    """
    orig = error.orig
    if getattr(orig, "sqlstate", None) == "23505" or getattr(orig, "pgcode", None) == "23505":
        return True
    constraint_name = getattr(getattr(orig, "diag", None), "constraint_name", None)
    return constraint_name == "uq_books_isbn" or "uq_books_isbn" in str(orig)


class BookWriteService:
    """Penulisan katalog: create/update/delete plus seeding sumber marketplace.

    Router tidak lagi memegang sesi ORM, urutan `flush`/`commit`, atau
    penerjemahan error database. Semua aturan itu ada di sini, dan kegagalan
    dilaporkan sebagai error domain (`BookNotFound`, `BookIsbnConflict`) — bukan
    `HTTPException` — supaya service tetap bebas FastAPI.
    """

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def get_model(self, book_id: UUID) -> Book:
        """Instance ORM terikat sesi untuk diubah/dihapus."""
        book = await OrmBookRepository(self._db).get_model(book_id)
        if book is None:
            raise BookNotFound(f"Buku dengan ID {book_id} tidak ditemukan.")
        return book

    async def create(self, data: BookCreate) -> Book:
        """Buat buku + sumber marketplace bawaan dalam satu transaksi.

        `flush` menulis baris buku lebih dulu karena sumber marketplace punya FK
        ke `books.id`; `commit` tunggal membuat keduanya atomik. Bila ISBN
        bentrok, `rollback` membatalkan keduanya — tidak ada sumber yatim.
        """
        values = data.model_dump()
        if values.get("cover_url") is not None:
            values["cover_url"] = str(values["cover_url"])
        book = Book(**values)
        # `id` diisi `default=uuid.uuid4` saat flush, jadi dikirim eksplisit lebih
        # dulu supaya baris sumber tidak perlu kueri tambahan untuk `book.id`.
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

    async def update(self, book_id: UUID, data: BookUpdate) -> Book:
        """Patch parsial; PUT dan PATCH diperlakukan sama."""
        book = await self.get_model(book_id)
        values = data.model_dump(exclude_unset=True)
        if values.get("cover_url") is not None:
            values["cover_url"] = str(values["cover_url"])
        for field, value in values.items():
            setattr(book, field, value)
        try:
            await self._db.commit()
        except IntegrityError as exc:
            await self._db.rollback()
            if is_isbn_conflict(exc):
                raise BookIsbnConflict("ISBN sudah terdaftar.") from exc
            raise
        await self._db.refresh(book)
        return book

    async def delete(self, book_id: UUID) -> None:
        book = await self.get_model(book_id)
        await self._db.delete(book)
        await self._db.commit()



# ---------------------------------------------------------------------------
# Orkestrasi baca: SQLAlchemy dulu, PostgREST sebagai cadangan
# ---------------------------------------------------------------------------

class BookReadService:
    """Baca katalog dengan urutan fallback: ORM → PostgREST.

    Sebelumnya orkestrasi ini tinggal di router `app/api/v1/books.py`, sehingga
    router lain (`ai`, `marketplaces`) harus mengimpor helper dari router lain.
    Sekarang aturannya di sini; router hanya menerjemahkan `BookNotFound` ke 404.

    `rest` adalah objek apa pun yang punya `get(book_id)` dan
    `list_page(page, page_size, q)` — pada produksi `RestBookRepository`.
    Disuntikkan (DIP) supaya pengujian bisa memberi pembaca palsu.
    """

    def __init__(self, db: AsyncSession, rest: Any) -> None:
        self._db = db
        self._rest = rest

    async def get(self, book_id: UUID) -> dict[str, Any]:
        """Satu buku sebagai dict; `BookNotFound` bila tidak ada di jalur mana pun."""
        try:
            book = await OrmBookRepository(self._db).get(book_id)
        except DB_UNREACHABLE:
            logger.warning(
                "Koneksi SQLAlchemy gagal saat membaca buku %s; memakai PostgREST.",
                book_id,
            )
        else:
            if book is not None:
                return book

        row = self._rest.get(book_id)
        if row is None:
            raise BookNotFound(f"Buku dengan ID {book_id} tidak ditemukan.")
        return row

    async def list_page(
        self, *, page: int, page_size: int, q: str | None
    ) -> tuple[Any, int]:
        """Satu halaman buku; jatuh ke PostgREST bila ORM tidak terjangkau."""
        try:
            return await OrmBookRepository(self._db).list_page(
                page=page, page_size=page_size, q=q
            )
        except DB_UNREACHABLE:
            logger.warning(
                "Koneksi SQLAlchemy gagal saat mendaftar buku; memakai PostgREST."
            )
            return self._rest.list_page(page=page, page_size=page_size, q=q)
