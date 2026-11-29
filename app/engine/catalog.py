"""The action catalog: every recommendation the plan may contain, decided by explicit rules.

Each builder looks at the air situation and the household profile and returns an Action (with
its server-computed impacts) or None when the action does not apply. The LLM later chooses,
orders and personalises actions from this list, but can never add one or change a number.
"""

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from statistics import fmean

from app.engine import impact as fx
from app.engine.aqi import category_rank
from app.engine.constants import (
    ACTIVE_MODES_MAX_KM,
    BREATHING_LIGHT_M3H,
    BREATHING_MODERATE_M3H,
    CAR_MODES,
    CAR_RECIRCULATION_FACTOR,
    CARPOOL_OCCUPANTS,
    CHILD_OUTDOOR_PLAY_HOURS,
    CLEAN_FUEL_PM25_REDUCTION,
    COMMUTE_DAYS_PER_WEEK,
    ERRAND_HOURS,
    EXERCISE_HOUR,
    EXERCISE_HOURS,
    INFILTRATION_CLOSED,
    INFILTRATION_OPEN,
    KITCHEN_EXHAUST_REDUCTION,
    MIN_MEANINGFUL_REDUCTION,
    N95_REAL_WORLD_EFFICIENCY,
    OZONE_LOW_HOURS,
    OZONE_PEAK_HOURS,
    RUSH_HOURS,
    WORK_FROM_HOME_DAYS_SUGGESTED,
)
from app.schemas import Action, AqiReading, HourPoint, NaqiCategory, Profile, Situation, TimeWindow

MOTORISED_MODES = frozenset({*CAR_MODES, "two_wheeler", "bus_metro"})
PRIVATE_MOTOR_MODES = frozenset({*CAR_MODES, "two_wheeler"})
HIGH_TIERS = frozenset({"high", "very_high"})
INDOORS_REDUCTION = 1 - INFILTRATION_CLOSED


def _clock(window: TimeWindow) -> str:
    return f"{window.start:%H:%M}–{window.end:%H:%M}"


def _window_hours(window: TimeWindow) -> set[int]:
    duration = int((window.end - window.start).total_seconds() // 3600)
    return {(window.start.hour + offset) % 24 for offset in range(duration)}


@dataclass(frozen=True)
class CatalogContext:
    """Everything the builders may consult."""

    profile: Profile
    aqi: AqiReading
    situation: Situation
    forecast: Sequence[HourPoint]
    best_outdoor: TimeWindow | None
    airing: TimeWindow | None
    any_high_risk: bool

    def at_least(self, category: NaqiCategory) -> bool:
        """True when the current air is this bad or worse."""
        return category_rank(self.aqi.category) >= category_rank(category)

    def mean(self, field: str, hours: Iterable[int] | None = None) -> float | None:
        """Mean of one pollutant over the 24 h forecast, optionally only at certain local hours."""
        wanted = None if hours is None else set(hours)
        values = [
            value
            for point in self.forecast
            if (wanted is None or point.time.hour in wanted) and (value := getattr(point.readings, field)) is not None
        ]
        return fmean(values) if values else None

    @property
    def pm25(self) -> float:
        """Average PM2.5 over the next 24 h (0 when unknown)."""
        return self.mean("pm2_5") or 0.0

    def outdoor_hours(self) -> float:
        """Rough daily time outdoors: errands, plus commute (unless by car or at home), plus exercise."""
        hours = ERRAND_HOURS
        if self.profile.commute_mode not in CAR_MODES:
            hours += fx.commute_hours_per_day(self.profile.commute_km)
        if self.profile.exercise != "none":
            hours += EXERCISE_HOURS
        return hours


# --- Routine ---------------------------------------------------------------------------------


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
    better = ctx.mean("pm2_5", _window_hours(window))
    if not better or not usual or 1 - better / usual < MIN_MEANINGFUL_REDUCTION:
        return None
    hint = f"Cleanest outdoor window today is {_clock(window)}; move the {ctx.profile.exercise} workout there."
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
    rush, other = ctx.mean("no2", RUSH_HOURS), ctx.mean("no2", set(range(11, 17)))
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


# --- Indoor ----------------------------------------------------------------------------------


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
    hint = f"Open windows for 10-15 minutes around {_clock(ctx.airing)}, the cleanest hour, then close them."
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


# --- Sustainable swaps -----------------------------------------------------------------------


def clean_cooking_fuel(ctx: CatalogContext) -> Action | None:
    """Move from wood, dung or kerosene to LPG, PNG or induction."""
    if ctx.profile.cooking_fuel not in {"biomass", "kerosene"}:
        return None
    hint = "Switch to LPG (PMUY connection subsidy may apply), PNG or an induction cooktop."
    impacts = [fx.percent_less("kitchen_pm25", CLEAN_FUEL_PM25_REDUCTION, "less kitchen smoke")]
    return Action(action_id="clean_cooking_fuel", category="swap", hint=hint, impacts=impacts)


def clean_heating(ctx: CatalogContext) -> Action | None:
    """Replace wood or coal heaters (angithi) with electric heating."""
    if ctx.profile.heating != "wood_coal":
        return None
    hint = "Replace the wood/coal angithi with an electric oil heater; burning fuel indoors also risks carbon monoxide."
    impacts = [fx.percent_less("indoor_pm25", CLEAN_FUEL_PM25_REDUCTION, "less smoke from heating")]
    return Action(action_id="clean_heating", category="swap", hint=hint, impacts=impacts)


def public_transport(ctx: CatalogContext) -> Action | None:
    """Swap a private vehicle for metro or bus."""
    mode, km = ctx.profile.commute_mode, ctx.profile.commute_km
    if mode not in PRIVATE_MOTOR_MODES or km <= 0:
        return None
    saved = fx.commute_co2_kg(mode, km) - fx.commute_co2_kg("bus_metro", km)
    hint = "Take the metro or bus for the commute; fewer vehicles means less exhaust for the whole neighbourhood."
    return Action(action_id="public_transport", category="swap", hint=hint, impacts=[fx.co2_saved(saved)])


def walk_or_cycle(ctx: CatalogContext) -> Action | None:
    """Short trips on foot or by bike, but only when the air is not poor."""
    mode, km = ctx.profile.commute_mode, ctx.profile.commute_km
    if mode not in MOTORISED_MODES or not 0 < km <= ACTIVE_MODES_MAX_KM or ctx.at_least("poor"):
        return None
    hint = "The commute is short: walk or cycle on cleaner days, away from main roads."
    return Action(
        action_id="walk_or_cycle", category="swap", hint=hint, impacts=[fx.co2_saved(fx.commute_co2_kg(mode, km))]
    )


def work_from_home_day(ctx: CatalogContext) -> Action | None:
    """One remote day a week cuts emissions and the most polluted part of the day."""
    mode, km = ctx.profile.commute_mode, ctx.profile.commute_km
    if mode not in MOTORISED_MODES or km <= 0:
        return None
    saved = fx.commute_co2_kg(mode, km, WORK_FROM_HOME_DAYS_SUGGESTED)
    hint = "Ask for one work-from-home day a week, ideally on the worst forecast day."
    impacts = [fx.co2_saved(saved), fx.percent_less("commute_trips", 1 / COMMUTE_DAYS_PER_WEEK, "fewer commute trips")]
    return Action(action_id="work_from_home_day", category="swap", hint=hint, impacts=impacts)


def carpool(ctx: CatalogContext) -> Action | None:
    """Share the car with a colleague or neighbour."""
    mode, km = ctx.profile.commute_mode, ctx.profile.commute_km
    if mode not in CAR_MODES or km <= 0:
        return None
    saved = fx.commute_co2_kg(mode, km) * (1 - 1 / CARPOOL_OCCUPANTS)
    hint = "Carpool with a colleague or neighbour on the same route."
    return Action(action_id="carpool", category="swap", hint=hint, impacts=[fx.co2_saved(saved)])


def report_burning(ctx: CatalogContext) -> Action | None:
    """Community action: report open burning, a major winter smog source."""
    if "winter_smog" not in ctx.situation.sources:
        return None
    hint = (
        "Report open garbage, leaf or crop burning through the CPCB 'Sameer' app or your city helpline, "
        "and agree a no-burning rule with your RWA."
    )
    return Action(action_id="report_burning", category="swap", hint=hint, impacts=[fx.exposure_now(ctx.pm25)])


BUILDERS: tuple[Callable[[CatalogContext], Action | None], ...] = (
    n95_outdoors,
    shift_exercise,
    indoor_exercise,
    kids_indoor_play,
    car_recirculation,
    avoid_rush_hour,
    ozone_morning,
    plan_around_spike,
    close_windows,
    air_out_window,
    purifier,
    kitchen_exhaust,
    stop_indoor_smoke,
    damp_cleaning,
    clean_cooking_fuel,
    clean_heating,
    public_transport,
    walk_or_cycle,
    work_from_home_day,
    carpool,
    report_burning,
)


def build_catalog(ctx: CatalogContext) -> list[Action]:
    """Every action that applies to this household today, in builder order."""
    return [action for builder in BUILDERS if (action := builder(ctx)) is not None]


def has_high_risk(tiers: Iterable[str]) -> bool:
    """True if any household member is at high or very high risk."""
    return any(tier in HIGH_TIERS for tier in tiers)
