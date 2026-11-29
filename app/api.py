"""HTTP routes. Handlers only coordinate; the work lives in the pipeline, data and engine modules."""

import logging
from functools import lru_cache
from typing import get_args

from fastapi import APIRouter, Depends, Request
from pydantic import ValidationError

from app.ai.llm_client import PlanGenerator, get_plan_generator
from app.config import SAMPLE_PLAN_PATH, Settings, get_settings
from app.data.air_quality import AirProvider
from app.data.geocode import Geocoder
from app.errors import InvalidRequestError, SampleUnavailableError
from app.pipeline import build_plan
from app.rate_limit import limit_geocode, limit_plans
from app.schemas import (
    MAX_COMMUTE_KM,
    MAX_MEMBERS_PER_GROUP,
    MAX_ROOM_M2,
    MIN_ROOM_M2,
    ClientConfig,
    CommuteMode,
    CookingFuel,
    ExerciseTime,
    GeocodeResult,
    Heating,
    Language,
    PlanRequest,
    PlanResponse,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api")


def get_air_provider(request: Request) -> AirProvider:
    """The air provider created at startup (shared HTTP client, cache)."""
    return request.app.state.air_provider


def get_geocoder(request: Request) -> Geocoder:
    """The geocoder created at startup (shared HTTP client, cache)."""
    return request.app.state.geocoder


@router.get("/health")
def health() -> dict[str, str]:
    """Liveness check for the hosting platform."""
    return {"status": "ok"}


@router.get("/config", response_model=ClientConfig)
def client_config(settings: Settings = Depends(get_settings)) -> ClientConfig:
    """Limits and choices the UI needs, so its copy always matches what the server enforces."""
    return ClientConfig(
        llm_mode=settings.llm_mode,
        geocode_min_chars=settings.geocode_min_chars,
        geocode_max_chars=settings.geocode_max_chars,
        max_members_per_group=MAX_MEMBERS_PER_GROUP,
        max_commute_km=MAX_COMMUTE_KM,
        min_room_m2=MIN_ROOM_M2,
        max_room_m2=MAX_ROOM_M2,
        options={
            "commute_mode": list(get_args(CommuteMode)),
            "exercise": list(get_args(ExerciseTime)),
            "cooking_fuel": list(get_args(CookingFuel)),
            "heating": list(get_args(Heating)),
            "language": list(get_args(Language)),
        },
    )


@router.get("/geocode", response_model=list[GeocodeResult], dependencies=[Depends(limit_geocode)])
async def geocode(
    q: str = "", settings: Settings = Depends(get_settings), geocoder: Geocoder = Depends(get_geocoder)
) -> list[GeocodeResult]:
    """Search cities by name."""
    query = " ".join(q.split())
    if not settings.geocode_min_chars <= len(query) <= settings.geocode_max_chars:
        raise InvalidRequestError(
            f"Enter between {settings.geocode_min_chars} and {settings.geocode_max_chars} characters to search."
        )
    return await geocoder.search(query)


@router.post("/plan", response_model=PlanResponse, dependencies=[Depends(limit_plans)])
async def create_plan(
    body: PlanRequest,
    air: AirProvider = Depends(get_air_provider),
    generator: PlanGenerator = Depends(get_plan_generator),
) -> PlanResponse:
    """Build a grounded, personalised plan for a location and household."""
    return await build_plan(body, air, generator)


@router.get("/plan/sample", response_model=PlanResponse)
def sample_plan() -> PlanResponse:
    """The committed Delhi winter demo plan. Never calls the air service or the AI."""
    return load_sample_plan()


@lru_cache(maxsize=1)
def load_sample_plan() -> PlanResponse:
    """Parse the sample plan once."""
    try:
        return PlanResponse.model_validate_json(SAMPLE_PLAN_PATH.read_text(encoding="utf-8"))
    except (OSError, ValidationError) as exc:
        logger.error("Sample plan unavailable: %s", type(exc).__name__)
        raise SampleUnavailableError("The sample plan is not available right now.") from exc
