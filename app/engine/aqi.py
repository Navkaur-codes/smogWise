"""Indian National Air Quality Index (NAQI) from pollutant concentrations.

Each pollutant's concentration is linearly interpolated inside its CPCB band to a sub-index;
the AQI is the highest sub-index, and that pollutant is the dominant one. The headline index
uses CPCB averaging periods (24 h for PM, NO2, SO2; 8 h for O3, CO); forecast-strip hours use
single-hour values as an indicative index.
"""

from collections.abc import Sequence
from statistics import fmean

from app.engine.constants import CO_UG_PER_MG, NAQI_AVERAGING_HOURS, NAQI_BREAKPOINTS, NAQI_INDEX_BANDS, NAQI_MAX
from app.errors import UpstreamServiceError
from app.schemas import AqiReading, HourPoint, NaqiCategory, Pollutant, PollutantReadings

CATEGORY_ORDER: tuple[NaqiCategory, ...] = tuple(category for _, _, category in NAQI_INDEX_BANDS)
NO_DATA_MESSAGE = "Air-quality readings are not available for this place right now."


def sub_index(pollutant: Pollutant, concentration: float | None) -> int | None:
    """NAQI sub-index (0-500) for one pollutant, or None when there is no reading.

    Open-Meteo reports CO in µg/m³; NAQI bands use mg/m³, so CO is converted first.
    Values that fall in the small gaps between CPCB bands (e.g. 30.5 µg/m³ PM2.5) are
    assigned to the higher band at its lower edge.
    """
    if concentration is None or concentration < 0:
        return None
    value = concentration / CO_UG_PER_MG if pollutant == "co" else concentration
    for (c_low, c_high), (i_low, i_high, _) in zip(NAQI_BREAKPOINTS[pollutant], NAQI_INDEX_BANDS, strict=True):
        if value <= c_high:
            clamped = max(value, c_low)
            return round(i_low + (i_high - i_low) * (clamped - c_low) / (c_high - c_low))
    return NAQI_MAX


def category_for(index: int) -> NaqiCategory:
    """NAQI category name for an index value."""
    for _, i_high, category in NAQI_INDEX_BANDS:
        if index <= i_high:
            return category
    return CATEGORY_ORDER[-1]


def category_rank(category: NaqiCategory) -> int:
    """0 for "good" up to 5 for "severe": lets rules compare categories."""
    return CATEGORY_ORDER.index(category)


def cpcb_average(points: Sequence[HourPoint]) -> PollutantReadings:
    """Average each pollutant over its CPCB period, using the most recent hours (oldest first in `points`)."""
    averaged: dict[str, float | None] = {}
    for pollutant, hours in NAQI_AVERAGING_HOURS.items():
        values = [v for p in points[-hours:] if (v := getattr(p.readings, pollutant)) is not None]
        averaged[pollutant] = fmean(values) if values else None
    return PollutantReadings(**averaged)


def compute_aqi(readings: PollutantReadings, us_aqi: int | None = None) -> AqiReading:
    """Overall NAQI, category and dominant pollutant for one set of readings."""
    sub_indices: dict[Pollutant, int] = {}
    for pollutant, concentration in readings.model_dump().items():
        index = sub_index(pollutant, concentration)
        if index is not None:
            sub_indices[pollutant] = index
    if not sub_indices:
        raise UpstreamServiceError(NO_DATA_MESSAGE)
    dominant = max(sub_indices, key=sub_indices.__getitem__)
    naqi = sub_indices[dominant]
    return AqiReading(naqi=naqi, category=category_for(naqi), dominant=dominant, sub_indices=sub_indices, us_aqi=us_aqi)


def naqi_or_none(readings: PollutantReadings) -> int | None:
    """Overall NAQI for a forecast hour, or None if the hour has no usable readings."""
    indices = [sub_index(p, c) for p, c in readings.model_dump().items()]
    valid = [index for index in indices if index is not None]
    return max(valid) if valid else None
