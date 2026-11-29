"""Pydantic contracts shared by every layer: request, air data, engine output, LLM output, response.

Flow: PlanRequest -> AirSnapshot (data/) -> Analysis + catalog of Actions (engine/)
-> LLMPlan (ai/, model picks actions by id) -> PlanResponse (server attaches impacts).

The LLM output models deliberately have no impact fields: every number shown to the user
is computed by the rules engine, so the model can never invent a statistic.
"""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

DISCLAIMER = (
    "SmogWise gives general wellness and environmental guidance based on public air-quality forecasts. "
    "It is not medical advice. If anyone has trouble breathing, chest pain or a worsening condition, "
    "contact a doctor or emergency services."
)
URGENT_NOTE = (
    "Air quality is severe and your household includes people at high risk. Watch for breathlessness, "
    "wheezing, chest tightness or dizziness, keep prescribed medication within reach, and seek medical "
    "help quickly if symptoms appear."
)

COORD_DECIMALS = 2  # ~1 km: enough for city air data, too coarse to identify a home.
MAX_MEMBERS_PER_GROUP = 10
MAX_COMMUTE_KM = 100.0
MIN_ROOM_M2 = 5.0
MAX_ROOM_M2 = 100.0
MAX_ROUTINE_ITEMS = 8
MAX_INDOOR_ITEMS = 6
MAX_SWAP_ITEMS = 5
MAX_COMMUNITY_ITEMS = 4
# Browser-supplied weather: 23 past + 48 forecast hours fit easily; anything larger is rejected.
MAX_WEATHER_HOURS = 96
MAX_WIND_KMH = 300.0
MAX_BOUNDARY_LAYER_M = 10_000.0
MIN_TEMPERATURE_C = -90.0
MAX_TEMPERATURE_C = 70.0

Language = Literal["en", "hi"]
CommuteMode = Literal[
    "walk", "cycle", "bus_metro", "two_wheeler", "car_petrol", "car_diesel", "car_cng", "car_ev", "work_from_home"
]
ExerciseTime = Literal["none", "morning", "evening"]
CookingFuel = Literal["lpg_png", "induction", "biomass", "kerosene"]
Heating = Literal["none", "electric", "wood_coal", "gas"]
Pollutant = Literal["pm2_5", "pm10", "no2", "o3", "so2", "co"]
NaqiCategory = Literal["good", "satisfactory", "moderate", "poor", "very_poor", "severe"]
RiskTier = Literal["low", "moderate", "high", "very_high"]
MemberGroup = Literal["adults", "children", "elderly", "respiratory", "cardiac", "pregnant"]
PollutionSource = Literal["winter_smog", "traffic", "dust", "ozone", "industrial", "episodic_spike", "indoor"]
ActionCategory = Literal["routine", "indoor", "swap", "community"]


class StrictModel(BaseModel):
    """Base for user-supplied input: unknown fields are rejected, not silently ignored."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


# --- Request ---------------------------------------------------------------------------------


class Location(StrictModel):
    """A point on the map, rounded for privacy and cache reuse."""

    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    name: str | None = Field(default=None, max_length=120)

    @field_validator("latitude", "longitude")
    @classmethod
    def _round(cls, value: float) -> float:
        return round(value, COORD_DECIMALS)


class Household(StrictModel):
    """How many people of each sensitivity group live in the home."""

    adults: int = Field(default=1, ge=0, le=MAX_MEMBERS_PER_GROUP)
    children: int = Field(default=0, ge=0, le=MAX_MEMBERS_PER_GROUP)
    elderly: int = Field(default=0, ge=0, le=MAX_MEMBERS_PER_GROUP)
    respiratory: int = Field(default=0, ge=0, le=MAX_MEMBERS_PER_GROUP)
    cardiac: int = Field(default=0, ge=0, le=MAX_MEMBERS_PER_GROUP)
    pregnant: int = Field(default=0, ge=0, le=MAX_MEMBERS_PER_GROUP)

    @model_validator(mode="after")
    def _not_empty(self) -> "Household":
        if self.total() == 0:
            raise ValueError("household must include at least one person")
        return self

    def counts(self) -> dict[MemberGroup, int]:
        """Group sizes keyed by group name, in display order."""
        return {
            "adults": self.adults,
            "children": self.children,
            "elderly": self.elderly,
            "respiratory": self.respiratory,
            "cardiac": self.cardiac,
            "pregnant": self.pregnant,
        }

    def total(self) -> int:
        """Number of people across all groups."""
        return sum(self.counts().values())


class Profile(StrictModel):
    """Lifestyle details that change which actions matter and how much they help."""

    household: Household = Field(default_factory=Household)
    commute_mode: CommuteMode = "work_from_home"
    commute_km: float = Field(default=0.0, ge=0, le=MAX_COMMUTE_KM, description="One-way distance.")
    exercise: ExerciseTime = "none"
    cooking_fuel: CookingFuel = "lpg_png"
    heating: Heating = "none"
    indoor_smoke: bool = Field(default=False, description="Smoking or incense indoors.")
    has_purifier: bool = False
    room_m2: float = Field(default=12.0, ge=MIN_ROOM_M2, le=MAX_ROOM_M2, description="Main room floor area.")
    has_n95: bool = False


WindKmh = Annotated[float, Field(ge=0, le=MAX_WIND_KMH)]
BoundaryLayerM = Annotated[float, Field(ge=0, le=MAX_BOUNDARY_LAYER_M)]
TemperatureC = Annotated[float, Field(ge=MIN_TEMPERATURE_C, le=MAX_TEMPERATURE_C)]
HourStamp = Annotated[str, Field(pattern=r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$")]


class ClientWeather(StrictModel):
    """Hourly weather the visitor's browser fetched from Open-Meteo (same shape as its `hourly` block).

    It is untrusted: every value is range-checked, the columns must line up, and the server uses it
    only for this request (never cached), matching hours to the air data by timestamp.
    """

    time: list[HourStamp] = Field(max_length=MAX_WEATHER_HOURS)
    wind_speed_10m: list[WindKmh | None] = Field(max_length=MAX_WEATHER_HOURS)
    boundary_layer_height: list[BoundaryLayerM | None] = Field(max_length=MAX_WEATHER_HOURS)
    temperature_2m: list[TemperatureC | None] = Field(max_length=MAX_WEATHER_HOURS)

    @model_validator(mode="after")
    def _columns_line_up(self) -> "ClientWeather":
        lengths = {len(self.wind_speed_10m), len(self.boundary_layer_height), len(self.temperature_2m)}
        if lengths != {len(self.time)}:
            raise ValueError("weather columns must have one value per hour")
        return self


class PlanRequest(StrictModel):
    """Body of POST /api/plan."""

    location: Location
    profile: Profile = Field(default_factory=Profile)
    language: Language = "en"
    weather: ClientWeather | None = None


class GeocodeResult(BaseModel):
    """One city match from the geocoder."""

    name: str
    admin1: str | None = None
    country: str | None = None
    latitude: float
    longitude: float


# --- Air data (data/) ------------------------------------------------------------------------


class PollutantReadings(BaseModel):
    """Concentrations in µg/m³ (Open-Meteo units, including CO). None when unavailable."""

    pm2_5: float | None = None
    pm10: float | None = None
    no2: float | None = None
    o3: float | None = None
    so2: float | None = None
    co: float | None = None


class HourPoint(BaseModel):
    """Air and weather for one forecast hour (local time of the location)."""

    time: datetime
    readings: PollutantReadings
    us_aqi: int | None = None
    wind_kmh: float | None = None
    boundary_layer_m: float | None = None
    temperature_c: float | None = None


class AirSnapshot(BaseModel):
    """Recent history, current conditions and the hourly forecast for one rounded location."""

    latitude: float
    longitude: float
    timezone: str
    history: list[HourPoint] = Field(default_factory=list, description="Past hours, oldest first.")
    current: HourPoint
    hourly: list[HourPoint] = Field(description="Forecast starting with the current hour.")


# --- Engine output (engine/) -----------------------------------------------------------------


class AqiReading(BaseModel):
    """Indian NAQI result, with the US AQI reported alongside for reference."""

    naqi: int = Field(ge=0, le=500)
    category: NaqiCategory
    dominant: Pollutant
    sub_indices: dict[Pollutant, int]
    us_aqi: int | None = None


class MemberRisk(BaseModel):
    """Risk tier for one group present in the household."""

    group: MemberGroup
    count: int
    tier: RiskTier


class TimeWindow(BaseModel):
    """A contiguous block of forecast hours, with its average NAQI."""

    start: datetime
    end: datetime
    mean_naqi: int


class ForecastPoint(BaseModel):
    """One bar of the 24-hour forecast strip."""

    time: datetime
    naqi: int
    category: NaqiCategory


class Situation(BaseModel):
    """What is driving pollution right now, as detected by the rules engine."""

    sources: list[PollutionSource]
    inversion: bool = Field(description="Low mixing height and weak wind will trap pollution near the ground.")
    inversion_hours: int = Field(default=0, ge=0, description="Forecast hours in the next 24 h with trapped air.")
    pm_ratio: float | None = Field(default=None, description="PM2.5/PM10; low means coarse dust, high means smoke.")


class Impact(BaseModel):
    """One server-computed effect of an action, e.g. -68 % inhaled PM2.5."""

    metric: str
    value: float
    unit: str
    label: str


class Action(BaseModel):
    """A candidate action from the engine's catalog. The LLM may only choose from these."""

    action_id: str = Field(pattern=r"^[a-z0-9_]{2,40}$")
    category: ActionCategory
    hint: str = Field(description="Plain fact the LLM personalises; never shown verbatim.")
    impacts: list[Impact] = Field(default_factory=list)


class Analysis(BaseModel):
    """Everything the rules engine concludes, before any AI is involved."""

    aqi: AqiReading
    situation: Situation
    risks: list[MemberRisk]
    forecast: list[ForecastPoint]
    best_outdoor: TimeWindow | None = None
    airing: TimeWindow | None = None
    catalog: list[Action]


# --- LLM output (ai/) ------------------------------------------------------------------------


class LLMItem(BaseModel):
    """One plan item as written by the model. It references the catalog and carries no numbers."""

    action_id: str
    title: str = Field(min_length=1, max_length=90)
    why: str = Field(min_length=1, max_length=240)
    time_slot: str | None = Field(default=None, max_length=40)


class LLMPlan(BaseModel):
    """Exactly what the model must return."""

    summary: str = Field(min_length=1, max_length=600)
    routine: list[LLMItem] = Field(default_factory=list, max_length=MAX_ROUTINE_ITEMS)
    indoor: list[LLMItem] = Field(default_factory=list, max_length=MAX_INDOOR_ITEMS)
    swaps: list[LLMItem] = Field(default_factory=list, max_length=MAX_SWAP_ITEMS)
    community: list[LLMItem] = Field(default_factory=list, max_length=MAX_COMMUNITY_ITEMS)


# --- API response ----------------------------------------------------------------------------


class PlanItem(LLMItem):
    """A plan item after grounding: the server has verified its id and attached the impacts."""

    category: ActionCategory
    impacts: list[Impact] = Field(default_factory=list)


class PlanResponse(BaseModel):
    """Response of POST /api/plan and GET /api/plan/sample."""

    location: Location
    timezone: str
    generated_at: datetime
    language: Language
    aqi: AqiReading
    situation: Situation
    risks: list[MemberRisk]
    forecast: list[ForecastPoint]
    best_outdoor: TimeWindow | None = None
    airing: TimeWindow | None = None
    summary: str
    routine: list[PlanItem]
    indoor: list[PlanItem]
    swaps: list[PlanItem]
    community: list[PlanItem]
    urgent_note: str | None = None
    disclaimer: str = DISCLAIMER
    is_demo: bool = False
    is_mock: bool = False


class ClientConfig(BaseModel):
    """Limits, enums and mode the frontend needs, so UI copy always matches the server."""

    llm_mode: str
    geocode_min_chars: int
    geocode_max_chars: int
    max_members_per_group: int
    max_commute_km: float
    min_room_m2: float
    max_room_m2: float
    options: dict[str, list[str]]
