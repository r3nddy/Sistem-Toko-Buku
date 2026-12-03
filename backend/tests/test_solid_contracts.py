"""Kontrak OOP untuk hasil refactor: substitusi, injeksi, dan pemisahan layer.

Berkas ini menguji **bentuk ketergantungan**, bukan perilaku fitur (yang sudah
diuji per fitur). Setiap tes gagal bila seseorang mengembalikan service ke
global modul, mengimpor FastAPI di service, atau menghapus titik suntik.
"""

from __future__ import annotations

import inspect
from http import HTTPStatus
from typing import Any

import pytest

from app.schemas.ai_review import AIReviewResponse, SpoilerLevel
from app.services import ai_review_service, auth_service, payment_views, upload_service
from app.services.advisor.chat_flow import AdvisorChatFlow, CatalogUnavailable
from app.services.ai_review_service import (
    AiReviewService,
    InMemoryReviewCache,
    ReviewRequest,
)
from app.services.auth_service import AuthError, AuthService
from app.services.rewards_hooks import RewardHooks
from app.services.upload_service import ProductImageStorage, UploadError, UploadService

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def _request(level: SpoilerLevel = SpoilerLevel.NO_SPOILER) -> ReviewRequest:
    return ReviewRequest(
        book_id="book-1",
        title="Bumi Manusia",
        author="Pramoedya",
        description="",
        isbn="",
        spoiler_level=level,
    )


def _review(request: ReviewRequest, cached: bool = False) -> AIReviewResponse:
    return AIReviewResponse(
        book_id=request.book_id,
        title=request.title,
        author=request.author,
        spoiler_level=request.spoiler_level,
        overview="o",
        writing_style="w",
        characters="c",
        strengths=[],
        weaknesses=[],
        who_should_read="s",
        verdict="v",
        cached=cached,
    )


# --- OCP: provider ulasan AI dapat dipertukarkan tanpa mengubah service --------


class _StubProvider:
    name = "stub"

    def __init__(self, *, fail: bool) -> None:
        self._fail = fail
        self.calls = 0

    async def generate(self, request: ReviewRequest) -> AIReviewResponse | None:
        self.calls += 1
        return None if self._fail else _review(request)


@pytest.mark.asyncio
async def test_review_service_falls_through_to_the_next_provider():
    """Provider yang mengembalikan `None` tidak menghentikan rantai."""
    broken = _StubProvider(fail=True)
    working = _StubProvider(fail=False)
    service = AiReviewService(InMemoryReviewCache(), [broken, working])

    result = await service.generate(_request())

    assert result.overview == "o"
    assert broken.calls == 1 and working.calls == 1


@pytest.mark.asyncio
async def test_review_service_caches_and_marks_hits():
    provider = _StubProvider(fail=False)
    service = AiReviewService(InMemoryReviewCache(), [provider])

    first = await service.generate(_request())
    second = await service.generate(_request())

    assert provider.calls == 1
    assert first.cached is False
    assert second.cached is True


@pytest.mark.asyncio
async def test_cache_returns_a_copy_so_callers_cannot_corrupt_it():
    provider = _StubProvider(fail=False)
    service = AiReviewService(InMemoryReviewCache(), [provider])

    first = await service.generate(_request())
    first.overview = "diubah pemanggil"
    again = await service.generate(_request())

    assert again.overview == "o"


def test_rule_based_provider_is_always_the_last_resort(monkeypatch):
    """Tanpa API key, rantai tetap berisi provider lokal — endpoint tidak 500."""
    monkeypatch.setattr(ai_review_service.settings, "OPENROUTER_API_KEY", "")

    service = ai_review_service.build_review_service()

    assert service._providers[-1].name == "rule_based"


# --- SRP: service tidak mengimpor FastAPI ------------------------------------


@pytest.mark.parametrize(
    "module",
    [ai_review_service, auth_service, upload_service, payment_views],
)
def test_services_do_not_depend_on_fastapi(module):
    source = inspect.getsource(module)
    assert "from fastapi" not in source
    assert "import fastapi" not in source


# --- DIP: kolaborator masuk lewat konstruktor --------------------------------


def test_auth_service_uses_injected_clients():
    class _Auth:
        def sign_in_with_password(self, _payload):
            raise AssertionError("tidak dipakai")

    admin = type("A", (), {"table": lambda self, _n: None})()
    service = AuthService(admin=admin, anon=_Auth())

    assert service._admin is admin


def test_auth_error_carries_an_http_status():
    assert issubclass(AuthError, Exception)
    assert AuthError(400, "x").status_code == HTTPStatus.BAD_REQUEST


def test_upload_service_rejects_non_images_before_touching_storage():
    class _Storage:
        def upload(self, *_args, **_kwargs):
            raise AssertionError("storage tidak boleh disentuh")

    service = UploadService(storage=_Storage())  # type: ignore[arg-type]

    with pytest.raises(UploadError) as exc:
        service.store_product_image(b"<html>", "image/png")

    assert exc.value.status_code == HTTPStatus.UNSUPPORTED_MEDIA_TYPE


def test_upload_service_stores_valid_images_and_returns_public_url():
    calls: list[tuple[str, str]] = []

    class _Storage:
        def upload(self, path: str, file_bytes: bytes, content_type: str) -> str:
            calls.append((path, content_type))
            return "https://cdn/x.png"

    service = UploadService(storage=_Storage())  # type: ignore[arg-type]
    data = service.store_product_image(PNG, "image/png")

    assert data["url"] == "https://cdn/x.png"
    assert calls and calls[0][0].startswith("covers/") and calls[0][0].endswith(".png")


def test_product_image_storage_reads_the_injected_client():
    class _Bucket:
        def upload(self, **_kwargs):
            return None

        def get_public_url(self, _path):
            return "https://cdn/x.png"

    class _Client:
        def __init__(self) -> None:
            self.storage = type("S", (), {"from_": lambda _self, _n: _Bucket()})()

    client = _Client()
    storage = ProductImageStorage(client=client)

    assert storage.upload("covers/x.png", PNG, "image/png") == "https://cdn/x.png"


# --- payment_views: murni, tanpa klien ---------------------------------------


@pytest.mark.parametrize(
    ("raw", "proof", "expected"),
    [
        ("pending", None, "pending"),
        ("pending", "pending", "under_review"),
        ("success", "approved", "paid"),
        ("failed", "rejected", "rejected"),
        ("refunded", None, "refunded"),
    ],
)
def test_payment_status_mapping_lives_in_the_pure_module(raw, proof, expected):
    assert payment_views.status_view({"status": raw}, proof) == expected


def test_serialize_payment_never_trusts_client_amount():
    payment = {"id": "p", "order_id": "o", "amount": 198000, "status": "pending"}
    read = payment_views.serialize_payment(payment, [], {})

    assert read.amount == 198000.0
    assert read.can_submit is True


# --- Hook reward: kegagalan reward tidak menggagalkan aksi utama --------------


class _BrokenRewards:
    def reward_contribution(self, **_kwargs):
        raise RuntimeError("cap harian")

    def reward_helpful_answer(self, **_kwargs):
        raise RuntimeError("cap harian")

    def reward_review(self, **_kwargs):
        raise RuntimeError("ledger mati")


async def _call_inline(fn, *args, **kwargs):
    return fn(*args, **kwargs)


@pytest.mark.asyncio
async def test_contribution_hook_swallows_reward_failures():
    hooks = RewardHooks(_BrokenRewards(), to_thread=_call_inline)  # type: ignore[arg-type]

    await hooks.contribution_approved(None, "m", "a", None)  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_review_hook_propagates_failures_so_moderation_can_roll_back():
    hooks = RewardHooks(_BrokenRewards(), to_thread=_call_inline)  # type: ignore[arg-type]

    class _Review:
        id = "r"

    with pytest.raises(RuntimeError):
        await hooks.review_approved(type("U", (), {"id": "admin"})(), _Review())  # type: ignore[arg-type]


# --- AdvisorChatFlow: orkestrasi tagihan keluar dari router -------------------


class _FakeRewards:
    def __init__(self, cost: int = 10, balance: int = 100) -> None:
        self.cost = cost
        self.balance = balance
        self.charged: list[Any] = []
        self.refunds: list[Any] = []

    def advisor_message_cost(self) -> int:
        return self.cost

    def get_balance(self, _user) -> int:
        return self.balance

    def charge_advisor_message(self, _user, *, message_id, cost) -> None:
        self.charged.append((message_id, cost))

    def refund_advisor_message(self, _user, *, message_id, charged, reason) -> None:
        self.refunds.append((message_id, charged, reason))


class _FakeAdvisor:
    def __init__(self, *, enabled: bool = True, outcome: Any = None, raises: Exception | None = None) -> None:
        self.ai_enabled = enabled
        self._outcome = outcome
        self._raises = raises

    async def chat(self, _user_id, payload):
        if self._raises is not None:
            raise self._raises

        class _Result:
            outcome = self._outcome

            def model_copy(self, *, update):
                return update

        return _Result()


class _User:
    id = "user-1"


def _payload():
    from app.schemas.book_advisor import AdvisorChatRequest

    return AdvisorChatRequest(message="halo")


@pytest.mark.asyncio
async def test_chat_flow_charges_before_calling_the_model():
    rewards = _FakeRewards()
    from app.schemas.book_advisor import AdvisorOutcome

    flow = AdvisorChatFlow(rewards, to_thread=_call_inline)  # type: ignore[arg-type]
    result = await flow.run(_User(), _payload(), _FakeAdvisor(outcome=AdvisorOutcome.ANSWERED))  # type: ignore[arg-type]

    assert rewards.charged and rewards.refunds == []
    assert result["points_charged"] == 10


@pytest.mark.asyncio
async def test_chat_flow_refunds_when_the_provider_fails():
    rewards = _FakeRewards()
    from app.schemas.book_advisor import AdvisorOutcome

    flow = AdvisorChatFlow(rewards, to_thread=_call_inline)  # type: ignore[arg-type]
    result = await flow.run(_User(), _payload(), _FakeAdvisor(outcome=AdvisorOutcome.PROVIDER_FAILED))  # type: ignore[arg-type]

    assert rewards.refunds and rewards.refunds[0][2] == "provider_failed"
    assert result["points_refunded"] == 10
    assert result["points_charged"] == 0


@pytest.mark.asyncio
async def test_chat_flow_refunds_and_reports_503_when_catalog_is_unreachable():
    from sqlalchemy.exc import SQLAlchemyError

    rewards = _FakeRewards()
    flow = AdvisorChatFlow(rewards, to_thread=_call_inline)  # type: ignore[arg-type]

    with pytest.raises(CatalogUnavailable) as exc:
        await flow.run(_User(), _payload(), _FakeAdvisor(raises=SQLAlchemyError("db down")))  # type: ignore[arg-type]

    assert exc.value.status_code == HTTPStatus.SERVICE_UNAVAILABLE
    assert rewards.refunds[0][2] == "catalog_unreachable"
