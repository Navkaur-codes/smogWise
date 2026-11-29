"""Server-side grounding: the plan may only contain catalog actions, and only the server sets numbers.

Each model item is checked against the action catalog. Unknown or repeated ids are dropped, items
are routed to the section matching their catalog category, section sizes are capped, and the
engine's computed impacts are attached. The model's output schema has no impact fields at all.
"""

import logging
from collections.abc import Iterable

from app.schemas import (
    MAX_COMMUNITY_ITEMS,
    MAX_INDOOR_ITEMS,
    MAX_ROUTINE_ITEMS,
    MAX_SWAP_ITEMS,
    Action,
    ActionCategory,
    LLMItem,
    LLMPlan,
    PlanItem,
)

logger = logging.getLogger(__name__)

SECTION_LIMITS: dict[ActionCategory, int] = {
    "routine": MAX_ROUTINE_ITEMS,
    "indoor": MAX_INDOOR_ITEMS,
    "swap": MAX_SWAP_ITEMS,
    "community": MAX_COMMUNITY_ITEMS,
}


def _model_items(plan: LLMPlan) -> Iterable[LLMItem]:
    yield from plan.routine
    yield from plan.indoor
    yield from plan.swaps
    yield from plan.community


def ground_plan(plan: LLMPlan, catalog: list[Action]) -> dict[ActionCategory, list[PlanItem]]:
    """Grounded items per section, keeping the model's order within each section."""
    by_id = {action.action_id: action for action in catalog}
    sections: dict[ActionCategory, list[PlanItem]] = {category: [] for category in SECTION_LIMITS}
    seen: set[str] = set()
    dropped = 0
    for item in _model_items(plan):
        action = by_id.get(item.action_id)
        if action is None or item.action_id in seen:
            dropped += 1
            continue
        seen.add(item.action_id)
        section = sections[action.category]
        if len(section) < SECTION_LIMITS[action.category]:
            section.append(PlanItem(**item.model_dump(), category=action.category, impacts=action.impacts))
    if dropped:
        logger.info("grounding dropped %d item(s) with unknown or repeated ids", dropped)
    return sections
