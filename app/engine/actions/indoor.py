"""Indoor air-quality hacks: sealing, timed airing, filtering, and cutting indoor smoke and dust."""

from app.engine import impact as fx
from app.engine.actions.context import Builder, CatalogContext, clock_range
from app.engine.constants import INFILTRATION_CLOSED, INFILTRATION_OPEN, KITCHEN_EXHAUST_REDUCTION
from app.schemas import Action


def close_windows(ctx: CatalogContext) -> Action | None:
    """Keep the home sealed while outdoor air is bad."""
    if not ctx.at_least("moderate"):
        return None
    fraction = 1 - INFILTRATION_CLOSED / INFILTRATION_OPEN
    hint = "Keep doors and windows shut; seal big gaps with a damp towel or weather strip."
    impacts = [
        fx.percent_less("indoor_pm25", fraction, "lower indoor PM2.5"),
        fx.cigarettes_avoided(ctx.pm25 * (INFILTRATION_OPEN - INFILTRATION_CLOSED)),
    ]
    return Action(action_id="close_windows", category="indoor", hint=hint, impacts=impacts)


def air_out_window(ctx: CatalogContext) -> Action | None:
    """Ventilate briefly during the cleanest hour to clear CO2, moisture and cooking fumes."""
    if ctx.airing is None:
        return None
    hint = f"Open windows for 10-15 minutes around {clock_range(ctx.airing)}, the cleanest hour, then close them."
    impacts = [fx.level("window_naqi", ctx.airing.mean_naqi, "AQI", "average AQI in that hour")]
    return Action(action_id="air_out_window", category="indoor", hint=hint, impacts=impacts)


def purifier(ctx: CatalogContext) -> Action | None:
    """Run (or get) a HEPA purifier in the room where the family spends most time."""
    if not ctx.at_least("moderate"):
        return None
    fraction = fx.purifier_reduction(ctx.profile.room_m2)
    indoor_pm25 = ctx.pm25 * INFILTRATION_CLOSED
    if ctx.profile.has_purifier:
        action_id, hint = (
            "run_purifier",
            "Run the purifier on high in the main room with the door shut, especially at night.",
        )
    else:
        action_id = "get_purifier"
        hint = "Get a HEPA purifier sized for the main room, or strap a MERV-13 filter to a box fan as a budget option."
    impacts = [
        fx.percent_less("indoor_pm25", fraction, "lower PM2.5 in that room"),
        fx.cigarettes_avoided(indoor_pm25 * fraction),
    ]
    return Action(action_id=action_id, category="indoor", hint=hint, impacts=impacts)


def kitchen_exhaust(ctx: CatalogContext) -> Action | None:
    """Vent cooking smoke, the biggest indoor source in most Indian homes."""
    if ctx.profile.cooking_fuel == "induction":
        return None
    hint = (
        "Switch on the chimney or exhaust fan, or open the kitchen window a crack, while cooking and 10 minutes after."
    )
    impacts = [fx.percent_less("kitchen_pm25", KITCHEN_EXHAUST_REDUCTION, "less cooking smoke in the kitchen")]
    return Action(action_id="kitchen_exhaust", category="indoor", hint=hint, impacts=impacts)


def stop_indoor_smoke(ctx: CatalogContext) -> Action | None:
    """No smoking, incense or mosquito coils indoors, on top of already-polluted air."""
    if not ctx.profile.indoor_smoke:
        return None
    hint = "Avoid smoking, incense, dhoop and mosquito coils indoors; they add fine smoke on top of the outdoor smog."
    return Action(action_id="stop_indoor_smoke", category="indoor", hint=hint, impacts=[fx.exposure_now(ctx.pm25)])


def damp_cleaning(ctx: CatalogContext) -> Action | None:
    """Dust days: wet-mop and wipe instead of sweeping, which re-suspends particles."""
    pm10 = ctx.mean("pm10")
    if "dust" not in ctx.situation.sources or pm10 is None:
        return None
    hint = "Coarse dust is high; wet-mop floors and wipe sills instead of sweeping, and shake out rugs outside."
    impacts = [fx.level("pm10_level", pm10, "µg/m³", "average PM10 today")]
    return Action(action_id="damp_cleaning", category="indoor", hint=hint, impacts=impacts)


BUILDERS: tuple[Builder, ...] = (
    close_windows,
    air_out_window,
    purifier,
    kitchen_exhaust,
    stop_indoor_smoke,
    damp_cleaning,
)
