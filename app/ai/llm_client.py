"""Plan generators: a mock (default, zero API calls) and a live Groq client.

Both return an `LLMPlan` that only references catalog actions by id; grounding happens later.
"""

import json
import logging
from functools import lru_cache
from pathlib import Path
from typing import Any, Protocol

import groq
from fastapi import Depends
from pydantic import ValidationError

from app.ai.prompts import build_messages, build_repair_message
from app.config import MOCK_LLM_OUTPUT_PATH, Settings, get_settings
from app.errors import LLMNotConfiguredError, LLMServiceError
from app.schemas import (
    MAX_COMMUNITY_ITEMS,
    MAX_INDOOR_ITEMS,
    MAX_ROUTINE_ITEMS,
    MAX_SWAP_ITEMS,
    Analysis,
    LLMItem,
    LLMPlan,
    PlanRequest,
)

logger = logging.getLogger(__name__)

BUSY_MESSAGE = "The AI service is busy right now. Please try again shortly."
UNAVAILABLE_MESSAGE = "The AI service is unavailable right now. Please try again later."
BAD_RESPONSE_MESSAGE = "The AI response could not be processed. Please try again."
NOT_CONFIGURED_MESSAGE = "Live AI mode is enabled but no API key is configured."
SECTION_FOR = {"routine": "routine", "indoor": "indoor", "swap": "swaps", "community": "community"}


class PlanGenerator(Protocol):
    """Anything that can write a plan from the engine's analysis."""

    is_mock: bool

    async def generate(self, analysis: Analysis, request: PlanRequest) -> LLMPlan:
        """Return the model's plan (not yet grounded)."""
        ...


def parse_plan(raw: str) -> LLMPlan:
    """Parse and validate model output. Raises ValidationError for bad JSON or the wrong shape."""
    return LLMPlan.model_validate_json(raw)


@lru_cache(maxsize=1)
def load_mock_texts(path: Path = MOCK_LLM_OUTPUT_PATH) -> dict[str, Any]:
    """Hand-written English texts for every catalog action, parsed once."""
    return json.loads(path.read_text(encoding="utf-8"))


@lru_cache(maxsize=4)
def shared_groq_client(api_key: str, timeout_s: float) -> groq.AsyncGroq:
    """One client per key, so HTTP connections are pooled and reused across requests."""
    return groq.AsyncGroq(api_key=api_key, timeout=timeout_s, max_retries=0)


class MockPlanGenerator:
    """Builds a plan from fixed texts for whatever actions the catalog holds. No network calls."""

    is_mock = True

    async def generate(self, analysis: Analysis, request: PlanRequest) -> LLMPlan:
        """Every catalog action, in catalog order, with its hand-written title and reason."""
        texts = load_mock_texts()
        windows = {"shift_exercise": analysis.best_outdoor, "air_out_window": analysis.airing}
        sections: dict[str, list[LLMItem]] = {"routine": [], "indoor": [], "swaps": [], "community": []}
        for action in analysis.catalog:
            text = texts["actions"][action.action_id]
            window = windows.get(action.action_id)
            slot = f"{window.start:%H:%M}–{window.end:%H:%M}" if window else text.get("time_slot")
            sections[SECTION_FOR[action.category]].append(
                LLMItem(action_id=action.action_id, title=text["title"], why=text["why"], time_slot=slot)
            )
        summary = texts["summary"].format(
            place=request.location.name or "your area",
            category=analysis.aqi.category.replace("_", " "),
            dominant=analysis.aqi.dominant.upper().replace("_", "."),
        )
        return LLMPlan(
            summary=summary,
            routine=sections["routine"][:MAX_ROUTINE_ITEMS],
            indoor=sections["indoor"][:MAX_INDOOR_ITEMS],
            swaps=sections["swaps"][:MAX_SWAP_ITEMS],
            community=sections["community"][:MAX_COMMUNITY_ITEMS],
        )


class GroqPlanGenerator:
    """One Groq chat completion per plan, with at most one repair retry on invalid output."""

    is_mock = False

    def __init__(self, settings: Settings, client: Any | None = None) -> None:
        self._settings = settings
        self._client = client or shared_groq_client(settings.groq_api_key, settings.groq_timeout_s)

    async def generate(self, analysis: Analysis, request: PlanRequest) -> LLMPlan:
        """Ask the model for a plan; on invalid output, send the error back once and retry."""
        messages = build_messages(analysis, request)
        raw = await self._complete(messages)
        try:
            return parse_plan(raw)
        except ValidationError as first_error:
            logger.warning("LLM output failed validation; attempting one repair")
            messages += [{"role": "assistant", "content": raw}, build_repair_message(str(first_error))]

        raw = await self._complete(messages)
        try:
            return parse_plan(raw)
        except ValidationError as exc:
            logger.warning("LLM output failed validation after repair")
            raise LLMServiceError(BAD_RESPONSE_MESSAGE) from exc

    async def _complete(self, messages: list[dict[str, str]]) -> str:
        options: dict[str, Any] = {}
        if self._settings.groq_reasoning_effort:
            options["reasoning_effort"] = self._settings.groq_reasoning_effort
        try:
            response = await self._client.chat.completions.create(
                model=self._settings.groq_model,
                messages=messages,
                temperature=self._settings.groq_temperature,
                max_tokens=self._settings.groq_max_tokens,
                response_format={"type": "json_object"},
                **options,
            )
        except (groq.RateLimitError, groq.APITimeoutError) as exc:
            logger.warning("Groq busy: %s", type(exc).__name__)
            raise LLMServiceError(BUSY_MESSAGE) from exc
        except groq.NotFoundError as exc:
            logger.error("Groq model not found: %s (check GROQ_MODEL)", self._settings.groq_model)
            raise LLMServiceError(UNAVAILABLE_MESSAGE) from exc
        except groq.APIError as exc:
            logger.error("Groq API error: %s", type(exc).__name__)
            raise LLMServiceError(UNAVAILABLE_MESSAGE) from exc
        return response.choices[0].message.content or ""


def get_plan_generator(settings: Settings = Depends(get_settings)) -> PlanGenerator:
    """Pick the generator from LLM_MODE. Never falls back silently from groq to mock."""
    if settings.llm_mode == "groq":
        if not settings.groq_api_key:
            raise LLMNotConfiguredError(NOT_CONFIGURED_MESSAGE)
        return GroqPlanGenerator(settings)
    return MockPlanGenerator()
