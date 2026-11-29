"""Community actions: what neighbours, RWAs and schools can do together about local pollution."""

from app.engine import impact as fx
from app.engine.actions.context import INDOORS_REDUCTION, Builder, CatalogContext
from app.schemas import Action


def report_burning(ctx: CatalogContext) -> Action | None:
    """Report open burning, a major winter smog source."""
    if "winter_smog" not in ctx.situation.sources:
        return None
    hint = (
        "Report open garbage, leaf or crop burning through the CPCB 'Sameer' app or your city helpline, "
        "and agree a no-burning rule with your RWA."
    )
    return Action(action_id="report_burning", category="community", hint=hint, impacts=[fx.exposure_now(ctx.pm25)])


def report_dust(ctx: CatalogContext) -> Action | None:
    """Report uncovered construction sites and dusty roads on high-dust days."""
    pm10 = ctx.mean("pm10")
    if "dust" not in ctx.situation.sources or pm10 is None:
        return None
    hint = (
        "Report uncovered construction material, unpaved roads or dry sweeping on the Sameer app or to the "
        "municipal helpline; dust-control rules require sites to cover and sprinkle."
    )
    impacts = [fx.level("pm10_level", pm10, "µg/m³", "average PM10 today")]
    return Action(action_id="report_dust", category="community", hint=hint, impacts=impacts)


def school_air_plan(ctx: CatalogContext) -> Action | None:
    """Ask the school to move assemblies and sports indoors, or into the cleanest window, on poor-air days."""
    if ctx.profile.household.children == 0 or not ctx.at_least("poor"):
        return None
    hint = (
        "Ask your child's school, with other parents, to hold assembly and sports indoors or in the cleanest "
        "window on poor-air days, and to keep classroom windows shut."
    )
    impacts = [fx.percent_less("pm25_inhaled", INDOORS_REDUCTION, "less PM2.5 for children at school")]
    return Action(action_id="school_air_plan", category="community", hint=hint, impacts=impacts)


def check_on_neighbours(ctx: CatalogContext) -> Action | None:
    """On very poor days, look out for older or unwell neighbours."""
    if not ctx.at_least("very_poor"):
        return None
    hint = (
        "Check on older or unwell neighbours: share the cleanest window, help them seal one room, "
        "and make sure they have masks and their usual medicines."
    )
    impacts = [fx.level("naqi_now", ctx.aqi.naqi, "AQI", "today's air quality index")]
    return Action(action_id="check_on_neighbours", category="community", hint=hint, impacts=impacts)


BUILDERS: tuple[Builder, ...] = (
    report_burning,
    report_dust,
    school_air_plan,
    check_on_neighbours,
)
