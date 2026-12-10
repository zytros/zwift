import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
import pytest
from src.workout.recorder import RideRecording, normalized_power, TCX_NS, EXT_NS

T0 = datetime(2026, 12, 10, 9, 0, 0, tzinfo=timezone.utc)
NS = {"t": TCX_NS, "x": EXT_NS}


def ride(samples, ftp=200, simulated=False):
    rec = RideRecording("Test ride", ftp, simulated=simulated)
    for i, (power, cad, hr, speed, block) in enumerate(samples):
        rec.add_sample(power, cad, hr, speed, block, now=T0 + timedelta(seconds=i))
    return rec


def test_distance_integrates_speed():
    rec = ride([(200, 90, 140, 36.0, 0)] * 100)  # 36 km/h = 10 m/s
    assert rec.samples[-1].distance == pytest.approx(1000)
    assert rec.stats()["distance_km"] == pytest.approx(1.0)


def test_stats_steady_ride_at_ftp():
    rec = ride([(200, 90, 150, 30.0, 0)] * 3600)
    s = rec.stats()
    assert s["duration"] == 3600
    assert s["avg_power"] == s["np"] == 200
    assert s["intensity"] == pytest.approx(1.0)
    assert s["tss"] == 100
    assert s["kj"] == 720
    assert s["avg_hr"] == 150 and s["avg_cadence"] == 90


def test_stats_ignore_missing_heart_rate_and_coasting_cadence():
    rec = ride([(0, 0, 0, 0.0, 0), (200, 90, 0, 30.0, 0)])
    s = rec.stats()
    assert s["avg_hr"] == 0 and s["max_hr"] == 0
    assert s["avg_cadence"] == 90


def test_normalized_power_exceeds_average_for_intervals():
    powers = ([300] * 60 + [100] * 60) * 10
    assert normalized_power(powers) > sum(powers) / len(powers)
    assert normalized_power([]) == 0


def test_laps_follow_blocks():
    rec = ride([(150, 90, 0, 30.0, 0)] * 5 + [(250, 95, 0, 35.0, 1)] * 3 + [(150, 90, 0, 30.0, 2)] * 2)
    assert [len(lap) for lap in rec.laps()] == [5, 3, 2]


def test_tcx_contents():
    rec = ride([(150, 90, 140, 36.0, 0)] * 3 + [(250, 95, 0, 36.0, 1)] * 2)
    root = ET.fromstring(rec.to_tcx())
    activity = root.find("t:Activities/t:Activity", NS)
    assert activity.get("Sport") == "Biking"
    assert activity.find("t:Id", NS).text == "2026-12-10T09:00:00Z"

    laps = activity.findall("t:Lap", NS)
    assert len(laps) == 2
    assert laps[0].find("t:TotalTimeSeconds", NS).text == "3"
    assert laps[1].find("t:DistanceMeters", NS).text == "20.0"  # 2 s at 10 m/s
    assert laps[1].find("t:AverageHeartRateBpm", NS) is None    # no HR in that lap

    points = activity.findall(".//t:Trackpoint", NS)
    assert len(points) == 5
    first = points[0]
    assert [c.tag.split("}")[1] for c in first] == ["Time", "DistanceMeters", "HeartRateBpm", "Cadence", "Extensions"]
    assert first.find("t:HeartRateBpm/t:Value", NS).text == "140"
    assert first.find("t:Extensions/x:TPX/x:Watts", NS).text == "150"
    assert first.find("t:Extensions/x:TPX/x:Speed", NS).text == "10.00"
    assert points[-1].find("t:HeartRateBpm", NS) is None


def test_tcx_requires_samples():
    with pytest.raises(ValueError):
        RideRecording("Empty", 200).to_tcx()


def test_save_and_filename(tmp_path):
    rec = ride([(150, 90, 0, 30.0, 0)] * 2)
    name = rec.default_filename()
    assert name.endswith("_Test_ride.tcx")
    path = rec.save_tcx(tmp_path / "rides" / name)
    assert path.read_bytes().startswith(b"<?xml")
