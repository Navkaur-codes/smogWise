"""What every action rule may consult, plus small helpers shared by the rule modules."""

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from statistics import fmean

from app.engine import impact as fx
from app.engine.aqi import category_rank
from app.engine.constants import CAR_MODES, ERRAND_HOURS, EXERCISE_HOURS, INFILTRATION_CLOSED
from app.schemas import Action, AqiReading, HourPoint, NaqiCategory, Profile, Situation, TimeWindow

MOTORISED_MODES = frozenset({*CAR_MODES, "two_wheeler", "bus_metro"})
PRIVATE_MOTOR_MODES = frozenset({*CAR_MODES, "two_wheeler"})
# Share of outdoor PM2.5 kept out by staying inside a closed home.
INDOORS_REDUCTION = 1 - INFILTRATION_CLOSED


def clock_range(window: TimeWindow) -> str:
    """Format a time window as "15:00–17:00"."""
    return f"{window.start:%H:%M}–{window.end:%H:%M}"


def window_hours(window: TimeWindow) -> set[int]:
    """Local clock hours covered by a window."""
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


Builder = Callable[[CatalogContext], Action | None]
