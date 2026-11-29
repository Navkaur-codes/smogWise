"""Low-exposure, low-emission daily routine: masks, timing, children's play, commuting."""

from app.engine import impact as fx
from app.engine.actions.context import INDOORS_REDUCTION, Builder, CatalogContext, clock_range, window_hours
from app.engine.constants import (
    BREATHING_LIGHT_M3H,
    BREATHING_MODERATE_M3H,
    CAR_MODES,
    CAR_RECIRCULATION_FACTOR,
    CHILD_OUTDOOR_PLAY_HOURS,
    EXERCISE_HOUR,
    EXERCISE_HOURS,
    MIN_MEANINGFUL_REDUCTION,
    N95_REAL_WORLD_EFFICIENCY,
    OZONE_LOW_HOURS,
    OZONE_PEAK_HOURS,
    RUSH_HOURS,
    TRAFFIC_OFF_PEAK_HOURS,
)
from app.schemas import Action


def n95_outdoors(ctx: CatalogContext) -> Action | None:
    """Mask up outdoors when air is poor, or moderate with a high-risk family member."""
    if not (ctx.at_least("poor") or (ctx.at_least("moderate") and ctx.any_high_risk)):
        return None
    avoided = fx.inhaled_ug(ctx.pm25, BREATHING_LIGHT_M3H, ctx.outdoor_hours()) * N95_REAL_WORLD_EFFICIENCY
    hint = (
        "Wear the N95 masks you have outdoors, sealed at nose and chin; replace when breathing gets hard."
        if ctx.profile.has_n95
        else "Get certified N95/FFP2 masks; cloth and surgical masks do little against fine smog particles."
    )
    impacts = [fx.percent_less("pm25_inhaled", N95_REAL_WORLD_EFFICIENCY, "less PM2.5 inhaled outdoors")]
    return Action(action_id="n95_outdoors", category="routine", hint=hint, impacts=[*impacts, fx.dose_avoided(avoided)])


def _usual_exercise_pm25(ctx: CatalogContext) -> float | None:
    hour = EXERCISE_HOUR.get(ctx.profile.exercise)
    return None if hour is None else ctx.mean("pm2_5", [hour])


def shift_exercise(ctx: CatalogContext) -> Action | None:
    """Move outdoor exercise to the cleanest daylight window when that clearly helps."""
    usual, window = _usual_exercise_pm25(ctx), ctx.best_outdoor
    if usual is None or window is None:
        return None
    better = ctx.mean("pm2_5", window_hours(window))
    if not better or not usual or 1 - better / usual < MIN_MEANINGFUL_REDUCTION:
        return None
    hint = f"Cleanest outdoor window today is {clock_range(window)}; move the {ctx.profile.exercise} workout there."
    avoided = fx.inhaled_ug(usual - better, BREATHING_MODERATE_M3H, EXERCISE_HOURS)
    impacts = [
        fx.percent_less("pm25_inhaled", 1 - better / usual, "less PM2.5 during exercise"),
        fx.dose_avoided(avoided),
    ]
    return Action(action_id="shift_exercise", category="routine", hint=hint, impacts=impacts)


def indoor_exercise(ctx: CatalogContext) -> Action | None:
    """Exercise indoors when no daylight window is clean enough."""
    usual = _usual_exercise_pm25(ctx)
    if usual is None or ctx.best_outdoor is not None:
        return None
    avoided = fx.inhaled_ug(usual, BREATHING_MODERATE_M3H, EXERCISE_HOURS) * INDOORS_REDUCTION
    hint = "No daylight hour is clean enough for hard outdoor exercise today; do yoga or a home workout, windows shut."
    impacts = [fx.percent_less("pm25_inhaled", INDOORS_REDUCTION, "less PM2.5 than exercising outside")]
    return Action(
        action_id="indoor_exercise", category="routine", hint=hint, impacts=[*impacts, fx.dose_avoided(avoided)]
    )


def kids_indoor_play(ctx: CatalogContext) -> Action | None:
    """Keep children's active play indoors on poor-air days."""
    if ctx.profile.household.children == 0 or not ctx.at_least("poor"):
        return None
    avoided = fx.inhaled_ug(ctx.pm25, BREATHING_LIGHT_M3H, CHILD_OUTDOOR_PLAY_HOURS) * INDOORS_REDUCTION
    hint = "Children breathe faster for their size; swap outdoor play for indoor games, or use the cleanest window."
    impacts = [
        fx.percent_less("pm25_inhaled", INDOORS_REDUCTION, "less PM2.5 for each child"),
        fx.dose_avoided(avoided),
    ]
    return Action(action_id="kids_indoor_play", category="routine", hint=hint, impacts=impacts)


def car_recirculation(ctx: CatalogContext) -> Action | None:
    """In a car, keep windows up and air on recirculate."""
    if ctx.profile.commute_mode not in CAR_MODES or not ctx.at_least("moderate"):
        return None
    hint = "In the car keep windows up and set the air to recirculate; it blocks much of the traffic exhaust."
    impacts = [fx.percent_less("in_car_pm25", 1 - CAR_RECIRCULATION_FACTOR, "less PM2.5 inside the car")]
    return Action(action_id="car_recirculation", category="routine", hint=hint, impacts=impacts)


def avoid_rush_hour(ctx: CatalogContext) -> Action | None:
    """Traffic pollution: travel outside rush hour when the forecast shows it is cleaner."""
    if "traffic" not in ctx.situation.sources or ctx.profile.commute_mode == "work_from_home":
        return None
    rush, other = ctx.mean("no2", RUSH_HOURS), ctx.mean("no2", TRAFFIC_OFF_PEAK_HOURS)
    if not rush or other is None or 1 - other / rush < MIN_MEANINGFUL_REDUCTION:
        return None
    hint = "Traffic fumes (NO₂) peak at rush hour; shift travel to late morning or use quieter back roads."
    impacts = [fx.percent_less("no2_exposure", 1 - other / rush, "less NO₂ than at rush hour")]
    return Action(action_id="avoid_rush_hour", category="routine", hint=hint, impacts=impacts)


def ozone_morning(ctx: CatalogContext) -> Action | None:
    """Ozone builds in afternoon sun: be active in the early morning instead."""
    if "ozone" not in ctx.situation.sources:
        return None
    low, peak = ctx.mean("o3", OZONE_LOW_HOURS), ctx.mean("o3", OZONE_PEAK_HOURS)
    if low is None or not peak or 1 - low / peak < MIN_MEANINGFUL_REDUCTION:
        return None
    hint = "Ozone forms in afternoon sunlight; plan outdoor activity before 10:00."
    impacts = [fx.percent_less("o3_exposure", 1 - low / peak, "less ozone than in the afternoon")]
    return Action(action_id="ozone_morning", category="routine", hint=hint, impacts=impacts)


def plan_around_spike(ctx: CatalogContext) -> Action | None:
    """A sharp spike is forecast (fireworks, burning): stay in during the peak."""
    if "episodic_spike" not in ctx.situation.sources:
        return None
    peak = max(
        (p for p in ctx.forecast if p.readings.pm2_5 is not None), key=lambda p: p.readings.pm2_5 or 0.0, default=None
    )
    if peak is None:
        return None
    hint = f"PM2.5 is forecast to spike around {peak.time:%H:%M}; finish errands before then and stay indoors."
    impacts = [fx.level("peak_pm25", peak.readings.pm2_5 or 0.0, "µg/m³", "forecast PM2.5 peak")]
    return Action(action_id="plan_around_spike", category="routine", hint=hint, impacts=impacts)


BUILDERS: tuple[Builder, ...] = (
    n95_outdoors,
    shift_exercise,
    indoor_exercise,
    kids_indoor_play,
    car_recirculation,
    avoid_rush_hour,
    ozone_morning,
    plan_around_spike,
)
