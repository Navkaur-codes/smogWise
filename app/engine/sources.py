"""Work out what is driving pollution right now, so advice can target the real cause.

Each detector is a small, named rule over the current hour, the 24 h forecast and the household
profile. Together they cover winter smog and every other common urban pollution situation.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from statistics import fmean

from app.engine.constants import (
    DUST_MAX_PM_RATIO,
    INVERSION_MAX_BOUNDARY_LAYER_M,
    INVERSION_MAX_WIND_KMH,
    INVERSION_MIN_HOURS,
    SMOKE_MIN_PM_RATIO,
    SOURCE_FLAG_MIN_SUB_INDEX,
    SPIKE_FACTOR,
    WINTER_MONTHS,
)
from app.schemas import AqiReading, HourPoint, Pollutant, PollutionSource, Profile, Situation

INDOOR_FUELS = frozenset({"biomass", "kerosene"})


@dataclass(frozen=True)
class SourceContext:
    """Facts every detector may look at."""

    aqi: AqiReading
    current: HourPoint
    forecast: Sequence[HourPoint]
    profile: Profile
    inversion: bool
    pm_ratio: float | None

    def elevated(self, pollutant: Pollutant) -> bool:
        """True when this pollutant alone pushes the index to "moderate" or worse."""
        return self.aqi.sub_indices.get(pollutant, 0) >= SOURCE_FLAG_MIN_SUB_INDEX


def is_inversion(point: HourPoint) -> bool:
    """Shallow mixing layer plus weak wind: pollution is trapped near the ground this hour."""
    if point.boundary_layer_m is None or point.wind_kmh is None:
        return False
    return point.boundary_layer_m <= INVERSION_MAX_BOUNDARY_LAYER_M and point.wind_kmh <= INVERSION_MAX_WIND_KMH


def pm_ratio(point: HourPoint) -> float | None:
    """PM2.5 / PM10: below ~0.4 suggests coarse dust, above ~0.6 combustion smoke."""
    pm25, pm10 = point.readings.pm2_5, point.readings.pm10
    if pm25 is None or not pm10:
        return None
    return round(min(pm25 / pm10, 1.0), 2)


def _winter_smog(ctx: SourceContext) -> bool:
    smoky = ctx.pm_ratio is None or ctx.pm_ratio >= SMOKE_MIN_PM_RATIO
    seasonal = ctx.inversion or ctx.current.time.month in WINTER_MONTHS
    return ctx.elevated("pm2_5") and smoky and seasonal


def _traffic(ctx: SourceContext) -> bool:
    return ctx.elevated("no2") or ctx.elevated("co")


def _dust(ctx: SourceContext) -> bool:
    return ctx.elevated("pm10") and ctx.pm_ratio is not None and ctx.pm_ratio < DUST_MAX_PM_RATIO


def _ozone(ctx: SourceContext) -> bool:
    return ctx.elevated("o3")


def _industrial(ctx: SourceContext) -> bool:
    return ctx.elevated("so2")


def _episodic_spike(ctx: SourceContext) -> bool:
    values = [p.readings.pm2_5 for p in ctx.forecast if p.readings.pm2_5 is not None]
    if not values:
        return False
    return max(values) > SPIKE_FACTOR * fmean(values)


def _indoor(ctx: SourceContext) -> bool:
    profile = ctx.profile
    return profile.indoor_smoke or profile.cooking_fuel in INDOOR_FUELS or profile.heating == "wood_coal"


DETECTORS: tuple[tuple[PollutionSource, Callable[[SourceContext], bool]], ...] = (
    ("winter_smog", _winter_smog),
    ("traffic", _traffic),
    ("dust", _dust),
    ("ozone", _ozone),
    ("industrial", _industrial),
    ("episodic_spike", _episodic_spike),
    ("indoor", _indoor),
)


def detect_situation(aqi: AqiReading, current: HourPoint, forecast: Sequence[HourPoint], profile: Profile) -> Situation:
    """Run every detector and report the sources that apply, in priority order."""
    trapped_hours = sum(1 for point in forecast if is_inversion(point))
    ctx = SourceContext(
        aqi=aqi,
        current=current,
        forecast=forecast,
        profile=profile,
        inversion=trapped_hours >= INVERSION_MIN_HOURS,
        pm_ratio=pm_ratio(current),
    )
    sources = [name for name, detector in DETECTORS if detector(ctx)]
    return Situation(sources=sources, inversion=ctx.inversion, inversion_hours=trapped_hours, pm_ratio=ctx.pm_ratio)
