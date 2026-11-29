"""Regenerate samples/sample_plan.json: the Delhi winter demo served by GET /api/plan/sample.

Uses the recorded Delhi air fixture (no network for air data). The plan text comes from the
mock generator by default; pass --live to write it with Groq (needs GROQ_API_KEY, uses quota).

    python -m scripts.make_sample_plan [--live] [--language hi]
"""

import argparse
import asyncio

from app.ai.llm_client import GroqPlanGenerator, MockPlanGenerator, PlanGenerator
from app.config import SAMPLE_PLAN_PATH, get_settings
from app.data.air_quality import FixtureAirProvider
from app.pipeline import build_plan
from app.schemas import Household, Location, PlanRequest, Profile

SAMPLE_REQUEST = PlanRequest(
    location=Location(latitude=28.61, longitude=77.21, name="New Delhi, Delhi, India"),
    profile=Profile(
        household=Household(adults=2, children=1, elderly=1, respiratory=1),
        commute_mode="car_petrol",
        commute_km=12,
        exercise="morning",
        cooking_fuel="lpg_png",
        heating="wood_coal",
        indoor_smoke=True,
        has_purifier=False,
        room_m2=14,
        has_n95=False,
    ),
)


def main() -> None:
    """Build the demo plan and write it to samples/."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--live", action="store_true", help="write the plan text with Groq instead of the mock")
    parser.add_argument("--language", choices=["en", "hi"], default="en")
    args = parser.parse_args()

    settings = get_settings()
    if args.live and not settings.groq_api_key:
        parser.error("--live needs GROQ_API_KEY in the environment or .env")
    generator: PlanGenerator = GroqPlanGenerator(settings) if args.live else MockPlanGenerator()
    request = SAMPLE_REQUEST.model_copy(update={"language": args.language})

    plan = asyncio.run(build_plan(request, FixtureAirProvider(), generator, is_demo=True))
    SAMPLE_PLAN_PATH.write_text(plan.model_dump_json(indent=2) + "\n", encoding="utf-8")
    items = len(plan.routine) + len(plan.indoor) + len(plan.swaps)
    print(
        f"Wrote {SAMPLE_PLAN_PATH.name}: NAQI {plan.aqi.naqi} ({plan.aqi.category}), {items} items, mock={plan.is_mock}"
    )


if __name__ == "__main__":
    main()
