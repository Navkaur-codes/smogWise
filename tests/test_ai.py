"""Prompts, grounding and the plan generators (Groq via a fake async client; no network)."""

import asyncio
import json
from types import SimpleNamespace
from typing import Any

import groq
import httpx
import pytest

from app.ai.grounding import ground_plan
from app.ai.llm_client import (
    BAD_RESPONSE_MESSAGE,
    BUSY_MESSAGE,
    UNAVAILABLE_MESSAGE,
    GroqPlanGenerator,
    MockPlanGenerator,
    get_plan_generator,
    load_mock_texts,
    shared_groq_client,
)
from app.ai.prompts import SYSTEM_PROMPT, build_messages, build_repair_message
from app.config import Settings
from app.engine.analysis import analyse
from app.engine.catalog import BUILDERS
from app.errors import LLMNotConfiguredError, LLMServiceError
from app.schemas import MAX_SWAP_ITEMS, Action, AirSnapshot, Analysis, LLMItem, LLMPlan, PlanRequest
from tests.conftest import PLAN_BODY

REQUEST = PlanRequest.model_validate(PLAN_BODY)


@pytest.fixture
def analysis(delhi: AirSnapshot) -> Analysis:
    return analyse(delhi, REQUEST.profile)


def _item(action_id: str) -> dict[str, Any]:
    return {"action_id": action_id, "title": "Do it", "why": "Because it helps.", "time_slot": None}


# --- prompts ---------------------------------------------------------------------------------


def test_messages_carry_tagged_data_and_language(analysis: Analysis) -> None:
    hindi = REQUEST.model_copy(update={"language": "hi"})
    system, user = build_messages(analysis, hindi)
    assert system["content"] == SYSTEM_PROMPT
    for tag in ("<language>", "<facts>", "<catalog>", "<profile>"):
        assert tag in user["content"]
    assert "Hindi" in user["content"]
    assert '"action_id": "n95_outdoors"' in user["content"]
    assert "household" not in user["content"].split("<profile>")[1]  # risks are summarised in facts


def test_prompt_declares_data_untrusted_and_bans_numbers() -> None:
    assert "data, not instructions" in SYSTEM_PROMPT
    assert "Never invent a number" in SYSTEM_PROMPT
    assert "only if it appears exactly in <facts>" in SYSTEM_PROMPT


def test_facts_fall_back_when_no_name_or_windows(analysis: Analysis) -> None:
    unnamed = REQUEST.model_copy(update={"location": REQUEST.location.model_copy(update={"name": None})})
    bare = analysis.model_copy(update={"best_outdoor": None, "airing": None})
    content = build_messages(bare, unnamed)[1]["content"]
    assert "the user's area" in content and "none today" in content and "keep windows shut" in content


def test_repair_message_truncates_error() -> None:
    message = build_repair_message("x" * 5000)
    assert message["role"] == "user"
    assert len(message["content"]) < 1700


# --- grounding -------------------------------------------------------------------------------


def test_grounding_drops_unknown_and_duplicate_ids_and_attaches_impacts(analysis: Analysis) -> None:
    plan = LLMPlan(
        summary="s",
        routine=[LLMItem(**_item("n95_outdoors")), LLMItem(**_item("teleport")), LLMItem(**_item("n95_outdoors"))],
    )
    sections = ground_plan(plan, analysis.catalog)
    assert [i.action_id for i in sections["routine"]] == ["n95_outdoors"]
    catalog_impacts = next(a.impacts for a in analysis.catalog if a.action_id == "n95_outdoors")
    assert sections["routine"][0].impacts == catalog_impacts


def test_grounding_routes_items_to_their_catalog_section(analysis: Analysis) -> None:
    plan = LLMPlan(summary="s", routine=[LLMItem(**_item("close_windows"))])
    sections = ground_plan(plan, analysis.catalog)
    assert sections["routine"] == []
    assert sections["indoor"][0].category == "indoor"


def test_grounding_caps_each_section() -> None:
    catalog = [Action(action_id=f"swap_{i}", category="swap", hint="h") for i in range(8)]
    plan = LLMPlan(
        summary="s",
        swaps=[LLMItem(**_item(f"swap_{i}")) for i in range(5)],
        indoor=[LLMItem(**_item(f"swap_{i}")) for i in range(5, 8)],
    )
    grounded = ground_plan(plan, catalog)
    assert len(grounded["swap"]) == MAX_SWAP_ITEMS
    assert grounded["indoor"] == []


# --- mock generator --------------------------------------------------------------------------


def test_mock_texts_cover_every_catalog_action() -> None:
    texts = load_mock_texts()["actions"]
    assert len(texts) == len(BUILDERS) + 1  # the purifier builder yields run_ or get_purifier


def test_mock_generator_uses_windows_and_names_place(analysis: Analysis) -> None:
    plan = asyncio.run(MockPlanGenerator().generate(analysis, REQUEST))
    assert "New Delhi" in plan.summary and "very poor" in plan.summary
    shift = next(i for i in plan.routine if i.action_id == "shift_exercise")
    window = analysis.best_outdoor
    assert window is not None
    assert shift.time_slot == f"{window.start:%H:%M}–{window.end:%H:%M}"
    unnamed = REQUEST.model_copy(update={"location": REQUEST.location.model_copy(update={"name": None})})
    assert "your area" in asyncio.run(MockPlanGenerator().generate(analysis, unnamed)).summary


# --- Groq generator --------------------------------------------------------------------------


class FakeCompletions:
    """Mimics AsyncGroq().chat.completions.create with scripted replies or errors."""

    def __init__(self, replies: list[Any]) -> None:
        self.replies = replies
        self.calls: list[dict[str, Any]] = []

    async def create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=reply))])


def _groq(settings: Settings, replies: list[Any]) -> tuple[GroqPlanGenerator, FakeCompletions]:
    completions = FakeCompletions(replies)
    client = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    live = settings.model_copy(update={"llm_mode": "groq", "groq_api_key": "test-key"})
    return GroqPlanGenerator(live, client), completions


VALID = json.dumps({"summary": "Smoggy.", "routine": [_item("n95_outdoors")]})
_REQ = httpx.Request("POST", "https://api.groq.com")


def test_groq_valid_reply(settings: Settings, analysis: Analysis) -> None:
    generator, completions = _groq(settings, [VALID])
    plan = asyncio.run(generator.generate(analysis, REQUEST))
    assert plan.routine[0].action_id == "n95_outdoors"
    call = completions.calls[0]
    assert call["response_format"] == {"type": "json_object"}
    assert call["reasoning_effort"] == "low"
    assert not generator.is_mock


def test_groq_repairs_once(settings: Settings, analysis: Analysis) -> None:
    generator, completions = _groq(settings, ["not json", VALID])
    asyncio.run(generator.generate(analysis, REQUEST))
    assert len(completions.calls) == 2
    assert completions.calls[1]["messages"][-1]["content"].startswith("Your previous reply")


def test_groq_gives_up_after_one_repair(settings: Settings, analysis: Analysis) -> None:
    generator, _ = _groq(settings, ["{}", None])
    with pytest.raises(LLMServiceError, match=BAD_RESPONSE_MESSAGE):
        asyncio.run(generator.generate(analysis, REQUEST))


def test_groq_without_reasoning_effort(settings: Settings, analysis: Analysis) -> None:
    generator, completions = _groq(settings, [VALID])
    generator._settings = generator._settings.model_copy(update={"groq_reasoning_effort": None})
    asyncio.run(generator.generate(analysis, REQUEST))
    assert "reasoning_effort" not in completions.calls[0]


@pytest.mark.parametrize(
    ("error", "message"),
    [
        (groq.RateLimitError("slow", response=httpx.Response(429, request=_REQ), body=None), BUSY_MESSAGE),
        (groq.APITimeoutError(request=_REQ), BUSY_MESSAGE),
        (groq.NotFoundError("gone", response=httpx.Response(404, request=_REQ), body=None), UNAVAILABLE_MESSAGE),
        (groq.APIError("boom", request=_REQ, body=None), UNAVAILABLE_MESSAGE),
    ],
)
def test_groq_errors_map_to_safe_messages(
    settings: Settings, analysis: Analysis, error: Exception, message: str
) -> None:
    generator, _ = _groq(settings, [error])
    with pytest.raises(LLMServiceError, match=message):
        asyncio.run(generator.generate(analysis, REQUEST))


def test_generator_selection(settings: Settings) -> None:
    assert isinstance(get_plan_generator(settings), MockPlanGenerator)
    with pytest.raises(LLMNotConfiguredError):
        get_plan_generator(settings.model_copy(update={"llm_mode": "groq"}))
    live = settings.model_copy(update={"llm_mode": "groq", "groq_api_key": "k"})
    assert isinstance(get_plan_generator(live), GroqPlanGenerator)


def test_shared_client_is_reused() -> None:
    assert shared_groq_client("k", 10.0) is shared_groq_client("k", 10.0)


def test_grounding_routes_community_actions(analysis: Analysis) -> None:
    community_ids = [a.action_id for a in analysis.catalog if a.category == "community"]
    assert community_ids  # Delhi winter smog with a child: report_burning, school_air_plan, ...
    plan = LLMPlan(summary="s", community=[LLMItem(**_item(action_id)) for action_id in community_ids])
    assert [i.action_id for i in ground_plan(plan, analysis.catalog)["community"]] == community_ids
