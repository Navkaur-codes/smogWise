"""End-to-end engine run on the recorded Delhi winter data."""

from app.engine.analysis import analyse
from app.schemas import AirSnapshot, Household, Profile


def test_delhi_winter_analysis(delhi: AirSnapshot) -> None:
    profile = Profile(
        household=Household(adults=2, children=1, respiratory=1),
        commute_mode="car_petrol",
        commute_km=12,
        exercise="morning",
        heating="wood_coal",
    )
    analysis = analyse(delhi, profile)
    assert analysis.aqi.category == "very_poor"
    assert analysis.aqi.dominant == "pm2_5"
    assert "winter_smog" in analysis.situation.sources
    assert analysis.situation.inversion
    assert analysis.risks[0].group == "respiratory"
    assert len(analysis.forecast) == 24
    ids = {action.action_id for action in analysis.catalog}
    assert {"n95_outdoors", "close_windows", "get_purifier", "clean_heating", "public_transport"} <= ids
    assert "walk_or_cycle" not in ids  # never suggest active travel in very poor air
    assert len(ids) == len(analysis.catalog)  # ids are unique
    assert all(action.impacts for action in analysis.catalog)
