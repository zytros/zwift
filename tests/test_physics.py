import pytest
from src.workout.physics import AIR_DENSITY, BIKE_KG, CDA, CRR, G, flat_road_speed


def power_needed(speed_kmh: float, rider_kg: float) -> float:
    v = speed_kmh / 3.6
    return (CRR * (rider_kg + BIKE_KG) * G + 0.5 * AIR_DENSITY * CDA * v * v) * v


@pytest.mark.parametrize("watts", [1, 50, 150, 250, 400, 1200])
def test_speed_balances_resistance(watts):
    speed = flat_road_speed(watts, 75)
    assert power_needed(speed, 75) == pytest.approx(watts, rel=1e-6)


def test_no_power_means_standing_still():
    assert flat_road_speed(0) == 0.0
    assert flat_road_speed(-20) == 0.0


def test_typical_values():
    assert flat_road_speed(200, 75) == pytest.approx(34.3, abs=0.1)
    # On the flat a heavier rider is only slightly slower (more rolling resistance).
    assert flat_road_speed(200, 100) < flat_road_speed(200, 60)
    assert flat_road_speed(200, 60) - flat_road_speed(200, 100) < 1.5
    # Doubling power gives far less than double the speed: drag grows with v^3.
    assert flat_road_speed(400) / flat_road_speed(200) < 1.3
