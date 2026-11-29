"""Rate limiter window and memory bound; pipeline urgent note and empty-plan guard."""

import asyncio

import pytest

from app.ai.llm_client import MockPlanGenerator
from app.data.air_quality import FixtureAirProvider
from app.errors import LLMServiceError, RateLimitExceededError
from app.pipeline import build_plan
from app.rate_limit import RateLimiter, client_ip
from app.schemas import Analysis, LLMItem, LLMPlan, PlanRequest
from tests.conftest import PLAN_BODY


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def test_limit_resets_after_window() -> None:
    clock = FakeClock()
    limiter = RateLimiter(2, 60, "slow down", clock)
    limiter.check("a")
    limiter.check("a")
    with pytest.raises(RateLimitExceededError, match="slow down"):
        limiter.check("a")
    limiter.check("b")  # other clients are unaffected
    clock.now = 61
    limiter.check("a")


def test_idle_clients_are_purged(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.rate_limit._MAX_TRACKED_CLIENTS", 2)
    clock = FakeClock()
    limiter = RateLimiter(5, 10, "x", clock)
    for key in ("a", "b", "c"):
        limiter.check(key)
    clock.now = 100
    limiter.check("d")
    assert set(limiter._hits) == {"d"}


class NoActionsGenerator:
    is_mock = False

    async def generate(self, analysis: Analysis, request: PlanRequest) -> LLMPlan:
        return LLMPlan(summary="s", routine=[LLMItem(action_id="made_up", title="t", why="w")])


def test_pipeline_rejects_plan_with_no_grounded_actions() -> None:
    request = PlanRequest.model_validate(PLAN_BODY)
    with pytest.raises(LLMServiceError, match="usable actions"):
        asyncio.run(build_plan(request, FixtureAirProvider(), NoActionsGenerator()))


def test_pipeline_adds_urgent_note_only_for_high_risk_in_severe_air(monkeypatch: pytest.MonkeyPatch) -> None:
    request = PlanRequest.model_validate(PLAN_BODY)
    monkeypatch.setattr("app.pipeline.needs_urgent_note", lambda *_args: True)
    plan = asyncio.run(build_plan(request, FixtureAirProvider(), MockPlanGenerator(), is_demo=True))
    assert plan.urgent_note and plan.is_demo


# --- which IP the limit counts -----------------------------------------------------------------


def _ip_of(headers: dict[str, str], header_setting: str, peer: str = "10.0.0.1") -> str:
    from types import SimpleNamespace

    request = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(client_ip_header=header_setting)),
        headers=headers,
        client=SimpleNamespace(host=peer),
    )
    return client_ip(request)  # type: ignore[arg-type]


def test_trusted_header_gives_the_visitor_ip() -> None:
    assert _ip_of({"cf-connecting-ip": "203.0.113.7"}, "cf-connecting-ip") == "203.0.113.7"


@pytest.mark.parametrize(
    ("headers", "setting"),
    [
        ({"x-forwarded-for": "1.2.3.4"}, ""),  # forged header is never trusted
        ({"cf-connecting-ip": "1.2.3.4"}, ""),  # header ignored unless configured
        ({"cf-connecting-ip": "not-an-ip"}, "cf-connecting-ip"),  # junk value falls back
        ({}, "cf-connecting-ip"),  # header missing falls back
    ],
)
def test_untrusted_or_invalid_values_fall_back_to_the_peer(headers: dict[str, str], setting: str) -> None:
    assert _ip_of(headers, setting) == "10.0.0.1"


def test_no_peer_is_unknown() -> None:
    from types import SimpleNamespace

    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(client_ip_header="")), headers={}, client=None)
    assert client_ip(request) == "unknown"  # type: ignore[arg-type]
