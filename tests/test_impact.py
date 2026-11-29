"""Impact formulas: hand-checked numbers for each documented equation."""

import pytest

from app.engine import impact as fx
from app.engine.actions.context import PRIVATE_MOTOR_MODES
from app.engine.constants import CIGARETTE_PM25_UGM3, COMMUTE_CO2_KG_PER_KM


def test_inhaled_dose() -> None:
    assert fx.inhaled_ug(100, 0.5, 2) == 100


def test_cigarette_equivalence() -> None:
    assert fx.cigarettes_per_day(CIGARETTE_PM25_UGM3) == pytest.approx(1.0)
    assert fx.cigarettes_per_day(44, hours=12) == pytest.approx(1.0)


def test_purifier_reduction_falls_with_room_size() -> None:
    small, large = fx.purifier_reduction(10), fx.purifier_reduction(60)
    assert 0 < large < small < 1
    # 250 m³/h in a 10 m² × 2.7 m room = 9.26 ACH; 9.26 / (9.26 + 0.5 + 0.2)
    assert small == pytest.approx(0.93, abs=0.01)


def test_commute_time_and_co2() -> None:
    assert fx.commute_hours_per_day(10) == pytest.approx(1.0)
    assert fx.commute_co2_kg("car_petrol", 10) == pytest.approx(0.13 * 20 * 5)
    assert fx.commute_co2_kg("walk", 10) == 0


def test_every_private_vehicle_emits_more_than_public_transport() -> None:
    assert all(COMMUTE_CO2_KG_PER_KM[m] > COMMUTE_CO2_KG_PER_KM["bus_metro"] for m in PRIVATE_MOTOR_MODES)


def test_impact_builders_round_and_label() -> None:
    assert fx.percent_less("x", 0.333, "less").value == 33
    assert fx.dose_avoided(12.6).value == 13
    assert fx.cigarettes_avoided(22, hours=24).value == 1.0
    assert fx.co2_saved(3.14159).value == 3.1
    assert fx.exposure_now(44).value == 2.0
    level = fx.level("window_naqi", 164.4, "AQI", "avg")
    assert (level.value, level.unit) == (164, "AQI")
