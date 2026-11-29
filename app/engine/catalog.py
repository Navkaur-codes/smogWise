"""The action catalog: every recommendation the plan may contain, decided by explicit rules.

The rules live in `app/engine/actions/`, one module per plan section. The LLM later chooses,
orders and personalises actions from this list, but can never add one or change a number.
"""

from collections.abc import Iterable

from app.engine.actions import community, indoor, routine, swaps
from app.engine.actions.context import Builder, CatalogContext
from app.schemas import Action

HIGH_TIERS = frozenset({"high", "very_high"})

BUILDERS: tuple[Builder, ...] = (*routine.BUILDERS, *indoor.BUILDERS, *swaps.BUILDERS, *community.BUILDERS)


def build_catalog(ctx: CatalogContext) -> list[Action]:
    """Every action that applies to this household today, in builder order."""
    return [action for builder in BUILDERS if (action := builder(ctx)) is not None]


def has_high_risk(tiers: Iterable[str]) -> bool:
    """True if any household member is at high or very high risk."""
    return any(tier in HIGH_TIERS for tier in tiers)
