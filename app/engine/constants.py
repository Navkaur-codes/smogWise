"""Every number the rules engine relies on, named and sourced in one place.

Values are deliberately conservative, rounded, publicly documented figures. They drive
estimates for household guidance, not regulatory or clinical calculations; the README
lists the same sources under "Assumptions & limitations".
"""

from typing import Final

from app.schemas import CommuteMode, MemberGroup, NaqiCategory, Pollutant, RiskTier

# --- Indian National Air Quality Index (NAQI) ------------------------------------------------
# Source: CPCB, "National Air Quality Index" (2014), Table of breakpoints.
# Each band maps a concentration range to an index range; the index is linearly interpolated
# inside the band and the overall AQI is the maximum sub-index.
# Units: µg/m³, except CO in mg/m³. Averaging periods: 24 h (PM, NO2, SO2), 8 h (O3, CO).

NAQI_INDEX_BANDS: Final[tuple[tuple[int, int, NaqiCategory], ...]] = (
    (0, 50, "good"),
    (51, 100, "satisfactory"),
    (101, 200, "moderate"),
    (201, 300, "poor"),
    (301, 400, "very_poor"),
    (401, 500, "severe"),
)

# Concentration breakpoints aligned with NAQI_INDEX_BANDS. CPCB leaves the "severe" band
# open-ended; the upper value here is the conventional cap at which the index reaches 500.
NAQI_BREAKPOINTS: Final[dict[Pollutant, tuple[tuple[float, float], ...]]] = {
    "pm2_5": ((0, 30), (31, 60), (61, 90), (91, 120), (121, 250), (251, 380)),
    "pm10": ((0, 50), (51, 100), (101, 250), (251, 350), (351, 430), (431, 510)),
    "no2": ((0, 40), (41, 80), (81, 180), (181, 280), (281, 400), (401, 520)),
    "o3": ((0, 50), (51, 100), (101, 168), (169, 208), (209, 748), (749, 1000)),
    "so2": ((0, 40), (41, 80), (81, 380), (381, 800), (801, 1600), (1601, 2100)),
    "co": ((0, 1.0), (1.1, 2.0), (2.1, 10.0), (10.1, 17.0), (17.1, 34.0), (34.1, 50.0)),
}
NAQI_MAX: Final = 500
# CPCB averaging periods (hours) for the headline index. Forecast-strip hours use single-hour
# values instead, which is what matters when choosing *when* to go out.
NAQI_AVERAGING_HOURS: Final[dict[Pollutant, int]] = {
    "pm2_5": 24,
    "pm10": 24,
    "no2": 24,
    "so2": 24,
    "o3": 8,
    "co": 8,
}
CO_UG_PER_MG: Final = 1000.0  # Open-Meteo reports CO in µg/m³; NAQI uses mg/m³.

# --- Risk tiers ------------------------------------------------------------------------------
# Source: CPCB NAQI health statements per category, e.g. "satisfactory: minor breathing
# discomfort to sensitive people", "poor: breathing discomfort to most people on prolonged
# exposure", "severe: affects healthy people and seriously impacts those with existing diseases".
# Sensitivity 0 = healthy adults, 1 = children / older adults / pregnancy, 2 = lung or heart disease.

GROUP_SENSITIVITY: Final[dict[MemberGroup, int]] = {
    "adults": 0,
    "children": 1,
    "elderly": 1,
    "pregnant": 1,
    "respiratory": 2,
    "cardiac": 2,
}
RISK_MATRIX: Final[dict[NaqiCategory, tuple[RiskTier, RiskTier, RiskTier]]] = {
    "good": ("low", "low", "low"),
    "satisfactory": ("low", "low", "moderate"),
    "moderate": ("low", "moderate", "high"),
    "poor": ("moderate", "high", "high"),
    "very_poor": ("high", "high", "very_high"),
    "severe": ("high", "very_high", "very_high"),
}
HIGH_RISK_GROUPS: Final[frozenset[MemberGroup]] = frozenset({"respiratory", "cardiac", "pregnant"})

# --- Pollution-source detection (heuristics) -------------------------------------------------
# Inversion / stagnation: a shallow mixing layer with weak wind traps pollution near the ground.
# Source: WMO / IMD winter smog descriptions for the Indo-Gangetic Plain; thresholds are heuristics.
INVERSION_MAX_BOUNDARY_LAYER_M: Final = 300.0
INVERSION_MAX_WIND_KMH: Final = 7.0
INVERSION_MIN_HOURS: Final = 6  # Trapped hours in the next 24 h before we flag an inversion episode.

# PM2.5/PM10 ratio: coarse dust dominates below ~0.4, combustion smoke above ~0.6.
# Source: typical ratios reported for Indian cities (e.g. CPCB source-apportionment studies, Delhi 2016).
DUST_MAX_PM_RATIO: Final = 0.4
SMOKE_MIN_PM_RATIO: Final = 0.6

# A forecast hour counts as an episodic spike (fireworks, burning event) when it exceeds the
# 24 h mean PM2.5 by this factor.
SPIKE_FACTOR: Final = 1.5
# A source is flagged when its pollutant's sub-index reaches this NAQI level ("moderate").
SOURCE_FLAG_MIN_SUB_INDEX: Final = 101
WINTER_MONTHS: Final[frozenset[int]] = frozenset({11, 12, 1, 2})

# --- Time windows ----------------------------------------------------------------------------
DAYLIGHT_START_HOUR: Final = 7
DAYLIGHT_END_HOUR: Final = 19  # exclusive
OUTDOOR_WINDOW_HOURS: Final = 2
AIRING_WINDOW_HOURS: Final = 1
FORECAST_STRIP_HOURS: Final = 24
# Above this NAQI ("very poor") no hour is recommended for outdoor exercise.
MAX_OUTDOOR_NAQI: Final = 300
# Above this NAQI ("poor") airing out the home brings in more pollution than it removes.
MAX_AIRING_NAQI: Final = 200

# Local hours used to compare typical activity times against the forecast.
EXERCISE_HOUR: Final[dict[str, int]] = {"morning": 7, "evening": 18}
RUSH_HOURS: Final[frozenset[int]] = frozenset({8, 9, 10, 17, 18, 19, 20})
# Daylight hours between the rush peaks, used as the traffic "off-peak" comparison.
TRAFFIC_OFF_PEAK_HOURS: Final[frozenset[int]] = frozenset(range(11, 17))
OZONE_LOW_HOURS: Final[frozenset[int]] = frozenset({6, 7, 8, 9})
OZONE_PEAK_HOURS: Final[frozenset[int]] = frozenset({12, 13, 14, 15, 16})
# Smallest improvement worth recommending a change of routine for.
MIN_MEANINGFUL_REDUCTION: Final = 0.05

# --- Exposure and dose -----------------------------------------------------------------------
# Inhalation rates in m³/h. Source: US EPA Exposure Factors Handbook (2011), Table 6-2
# (adult means, rounded): sedentary 0.29, light 0.72, moderate 1.56, high 2.9.
BREATHING_REST_M3H: Final = 0.3
BREATHING_LIGHT_M3H: Final = 0.7
BREATHING_MODERATE_M3H: Final = 1.6
BREATHING_VIGOROUS_M3H: Final = 3.0
EXERCISE_HOURS: Final = 1.0
ERRAND_HOURS: Final = 1.0  # Baseline daily time outdoors for anyone (shopping, school run).
CHILD_OUTDOOR_PLAY_HOURS: Final = 2.0

# Cigarette equivalence: breathing 22 µg/m³ of PM2.5 for 24 h ≈ smoking one cigarette.
# Source: Berkeley Earth, "Air Pollution and Cigarette Equivalence" (Muller & Muller, 2015).
CIGARETTE_PM25_UGM3: Final = 22.0

# Well-fitted N95 lab efficiency is ≥95 % (NIOSH 42 CFR 84). Real-world fit leaks, so we use 80 %.
# Source: Cherrie et al., Ann. Work Expo. Health (2018), real-world mask leakage measurements.
N95_REAL_WORLD_EFFICIENCY: Final = 0.8

# Indoor/outdoor PM2.5 ratio for a home with windows shut vs. open.
# Source: Chen & Zhao, Atmos. Environ. 45 (2011), review of infiltration factors (mean ≈ 0.5–0.6).
INFILTRATION_CLOSED: Final = 0.6
INFILTRATION_OPEN: Final = 0.9

# Commuter exposure relative to the city's ambient level.
# Source: Goel et al., Atmos. Environ. 123 (2015), Delhi commuter PM2.5 exposure study (rounded).
COMMUTE_EXPOSURE_FACTOR: Final[dict[CommuteMode, float]] = {
    "walk": 1.3,
    "cycle": 1.3,
    "two_wheeler": 1.4,
    "bus_metro": 1.0,
    "car_petrol": 0.8,
    "car_diesel": 0.8,
    "car_cng": 0.8,
    "car_ev": 0.8,
    "work_from_home": 0.0,
}
CAR_RECIRCULATION_FACTOR: Final = 0.6  # Recirculation with windows shut, relative to fresh-air mode.
AVERAGE_COMMUTE_KMH: Final = 20.0  # Typical Indian urban door-to-door speed, used to estimate hours.

# --- Air purifier (steady-state mass balance) ------------------------------------------------
# Indoor fraction removed = purifier ACH / (purifier ACH + infiltration ACH + deposition rate).
# Sources: AHAM AC-1 (CADR definition); ASHRAE Handbook (typical leaky-home infiltration);
# Riley et al., Environ. Sci. Technol. 36 (2002) (PM2.5 deposition rate, rounded).
PURIFIER_CADR_M3H: Final = 250.0  # Typical budget HEPA purifier (~150 cfm).
CEILING_HEIGHT_M: Final = 2.7
INFILTRATION_ACH: Final = 0.5
PM25_DEPOSITION_PER_H: Final = 0.2
HOURS_INDOORS_PER_DAY: Final = 14.0

# --- Commute emissions -----------------------------------------------------------------------
# kg CO2 per passenger-km. Source: India GHG Program, "India Specific Road Transport Emission
# Factors" (2015); EV uses CEA CO2 Baseline Database grid factor (~0.71 kg/kWh) × 0.14 kWh/km.
COMMUTE_CO2_KG_PER_KM: Final[dict[CommuteMode, float]] = {
    "walk": 0.0,
    "cycle": 0.0,
    "bus_metro": 0.03,
    "two_wheeler": 0.035,
    "car_petrol": 0.13,
    "car_diesel": 0.14,
    "car_cng": 0.10,
    "car_ev": 0.10,
    "work_from_home": 0.0,
}
COMMUTE_DAYS_PER_WEEK: Final = 5
WORK_FROM_HOME_DAYS_SUGGESTED: Final = 1
CARPOOL_OCCUPANTS: Final = 2
CAR_MODES: Final[frozenset[CommuteMode]] = frozenset({"car_petrol", "car_diesel", "car_cng", "car_ev"})
ACTIVE_MODES_MAX_KM: Final = 5.0  # Walking/cycling suggested only for short trips.

# --- Indoor sources --------------------------------------------------------------------------
# Kitchen PM2.5 reduction from switching solid fuel / kerosene to LPG or induction.
# Source: WHO Household Air Pollution fact sheet (2024) and WHO indoor air quality guidelines
# for household fuel combustion (2014): clean fuels cut kitchen PM2.5 by roughly 90 %.
CLEAN_FUEL_PM25_REDUCTION: Final = 0.9
# Kitchen exhaust or chimney while cooking. Source: Singer et al., Indoor Air 27 (2017), range-hood
# capture efficiency for back burners (rounded).
KITCHEN_EXHAUST_REDUCTION: Final = 0.5
