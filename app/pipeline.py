"""The plan pipeline shared by the API and scripts: fetch air -> analyse -> generate -> ground -> respond."""

import logging
import time
from datetime import UTC, datetime

from app.ai.grounding import ground_plan
from app.ai.llm_client import PlanGenerator
from app.data.air_quality import AirProvider
from app.engine.analysis import analyse
from app.engine.risk import needs_urgent_note
from app.errors import LLMServiceError
from app.schemas import URGENT_NOTE, PlanRequest, PlanResponse

logger = logging.getLogger(__name__)

EMPTY_PLAN_MESSAGE = "The AI response did not contain any usable actions. Please try again."


async def build_plan(
    request: PlanRequest, air: AirProvider, generator: PlanGenerator, *, is_demo: bool = False
) -> PlanResponse:
    """Build a grounded, personalised plan. Logs metadata only, never the profile."""
    started = time.perf_counter()
    snapshot = await air.fetch(request.location, request.weather)
    analysis = analyse(snapshot, request.profile)
    llm_plan = await generator.generate(analysis, request)
    sections = ground_plan(llm_plan, analysis.catalog)
    if analysis.catalog and not any(sections.values()):
        raise LLMServiceError(EMPTY_PLAN_MESSAGE)

    logger.info(
        "plan built category=%s catalog=%d items=%d mock=%s ms=%d",
        analysis.aqi.category,
        len(analysis.catalog),
        sum(len(items) for items in sections.values()),
        generator.is_mock,
        (time.perf_counter() - started) * 1000,
    )
    return PlanResponse(
        location=request.location,
        timezone=snapshot.timezone,
        generated_at=datetime.now(UTC),
        language=request.language,
        aqi=analysis.aqi,
        situation=analysis.situation,
        risks=analysis.risks,
        forecast=analysis.forecast,
        best_outdoor=analysis.best_outdoor,
        airing=analysis.airing,
        summary=llm_plan.summary,
        routine=sections["routine"],
        indoor=sections["indoor"],
        swaps=sections["swap"],
        community=sections["community"],
        urgent_note=URGENT_NOTE if needs_urgent_note(analysis.aqi.category, request.profile.household) else None,
        is_demo=is_demo,
        is_mock=generator.is_mock,
    )
