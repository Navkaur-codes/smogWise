"""Find the cleanest hours in the next 24 h: for outdoor activity and for airing out the home."""

from collections.abc import Sequence
from datetime import timedelta
from statistics import fmean

from app.engine.aqi import category_for, naqi_or_none
from app.engine.constants import DAYLIGHT_END_HOUR, DAYLIGHT_START_HOUR, FORECAST_STRIP_HOURS
from app.schemas import ForecastPoint, HourPoint, TimeWindow

ONE_HOUR = timedelta(hours=1)


def forecast_strip(hourly: Sequence[HourPoint]) -> list[ForecastPoint]:
    """NAQI per hour for the next 24 h, skipping hours without readings."""
    points: list[ForecastPoint] = []
    for hour in hourly[:FORECAST_STRIP_HOURS]:
        naqi = naqi_or_none(hour.readings)
        if naqi is not None:
            points.append(ForecastPoint(time=hour.time, naqi=naqi, category=category_for(naqi)))
    return points


def _is_daylight(point: ForecastPoint) -> bool:
    return DAYLIGHT_START_HOUR <= point.time.hour < DAYLIGHT_END_HOUR


def _is_contiguous(run: Sequence[ForecastPoint]) -> bool:
    return all(later.time - earlier.time == ONE_HOUR for earlier, later in zip(run, run[1:], strict=False))


def best_window(points: Sequence[ForecastPoint], hours: int, max_naqi: int) -> TimeWindow | None:
    """Cleanest run of `hours` consecutive daylight hours, or None if even the best is above `max_naqi`.

    Ties go to the earliest window, so advice favours the next opportunity.
    """
    best: TimeWindow | None = None
    for start in range(len(points) - hours + 1):
        run = points[start : start + hours]
        if not all(_is_daylight(p) for p in run) or not _is_contiguous(run):
            continue
        mean = round(fmean(p.naqi for p in run))
        if best is None or mean < best.mean_naqi:
            best = TimeWindow(start=run[0].time, end=run[-1].time + ONE_HOUR, mean_naqi=mean)
    if best is None or best.mean_naqi > max_naqi:
        return None
    return best
