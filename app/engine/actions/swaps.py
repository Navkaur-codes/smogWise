"""Sustainable alternatives for the household: cleaner fuels and lower-emission commuting."""

from app.engine import impact as fx
from app.engine.actions.context import MOTORISED_MODES, PRIVATE_MOTOR_MODES, Builder, CatalogContext
from app.engine.constants import (
    ACTIVE_MODES_MAX_KM,
    CAR_MODES,
    CARPOOL_OCCUPANTS,
    CLEAN_FUEL_PM25_REDUCTION,
    COMMUTE_DAYS_PER_WEEK,
    WORK_FROM_HOME_DAYS_SUGGESTED,
)
from app.schemas import Action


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


BUILDERS: tuple[Builder, ...] = (
    clean_cooking_fuel,
    clean_heating,
    public_transport,
    walk_or_cycle,
    work_from_home_day,
    carpool,
)
