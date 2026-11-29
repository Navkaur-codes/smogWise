"""Application settings and file paths.

Every operational limit lives here once. The frontend reads the user-facing ones from
GET /api/config, so UI copy can never drift from what the server enforces.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"
SAMPLES_DIR = BASE_DIR / "samples"
AIR_FIXTURE_PATH = SAMPLES_DIR / "delhi_air.json"
MOCK_LLM_OUTPUT_PATH = SAMPLES_DIR / "mock_llm_output.json"
SAMPLE_PLAN_PATH = SAMPLES_DIR / "sample_plan.json"

OPEN_METEO_AIR_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"
OPEN_METEO_WEATHER_URL = "https://api.open-meteo.com/v1/forecast"
OPEN_METEO_GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"


class Settings(BaseSettings):
    """Runtime configuration, read from environment variables or a local .env file."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # LLM: mock is the default so development and tests never spend Groq quota.
    llm_mode: Literal["mock", "groq"] = "mock"
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"
    # For reasoning models (gpt-oss): low effort leaves most of the token budget for the JSON plan.
    # Set to an empty value for models that do not accept this parameter.
    groq_reasoning_effort: str | None = "low"
    groq_max_tokens: int = 3500
    groq_temperature: float = 0.3
    groq_timeout_s: float = 45.0

    # Air data: live Open-Meteo in production, recorded fixture in tests and CI (no network).
    aq_mode: Literal["live", "fixture"] = "live"
    http_timeout_s: float = 10.0
    upstream_retries: int = 1
    upstream_retry_delay_s: float = 1.0
    forecast_hours: int = 48
    # Past hours fetched so the headline NAQI can use CPCB's 24 h / 8 h averages (23 past + current).
    history_hours: int = 23
    air_cache_ttl_s: int = 900
    geocode_cache_ttl_s: int = 86_400
    cache_max_entries: int = 512

    # Request limits.
    # Room for the optional browser-supplied weather (~4 KB for 71 hours).
    max_body_bytes: int = 16_384
    geocode_min_chars: int = 2
    geocode_max_chars: int = 80
    geocode_max_results: int = 5

    # Per-IP rate limits (sliding window).
    # Header holding the real visitor IP, set by a proxy that overwrites any client-sent value
    # (Render sits behind Cloudflare: "cf-connecting-ip"). Empty: use the TCP peer address.
    # Never X-Forwarded-For: visitors can put anything in it.
    client_ip_header: str = ""
    plan_rate_limit_requests: int = 6
    plan_rate_limit_window_s: int = 600
    geocode_rate_limit_requests: int = 30
    geocode_rate_limit_window_s: int = 60


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide settings, parsed once."""
    return Settings()
