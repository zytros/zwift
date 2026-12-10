import xml.etree.ElementTree as ET
import pytest
from src.workout.model import Workout, WorkoutSegment
from src.workout.parser import ZWOParser
from src.workout import designer as d


@pytest.mark.parametrize("text,expected", [
    ("5:00", 300), ("1:02:03", 3723), ("0:45", 45), ("5", 300), ("2.5", 150), (" 3:30 ", 210),
])
def test_parse_duration_valid(text, expected):
    assert d.parse_duration(text) == expected


@pytest.mark.parametrize("text", ["", "abc", "0", "0:00", "5:60", "-1", "1:2:3:4", "nan", "inf"])
def test_parse_duration_invalid(text):
    assert d.parse_duration(text) is None


def test_parse_percent():
    assert d.parse_percent("85") == 0.85
    assert d.parse_percent("120%") == 1.2
    assert d.parse_percent("abc") is None
    assert d.parse_percent("0", low=1) is None
    assert d.parse_percent("400") is None


def test_make_intervals_alternates_work_and_recovery():
    segs = d.make_intervals(3, 180, 1.05, 120, 0.55)
    assert [s.duration for s in segs] == [180, 120] * 3
    assert [s.power_low for s in segs] == [1.05, 0.55] * 3
    assert all(s.power_low == s.power_high for s in segs)
    assert segs[0].name == "Interval 1/3"


def test_make_intervals_without_recovery():
    segs = d.make_intervals(4, 60, 1.2, 0, 0.5)
    assert len(segs) == 4


def test_make_intervals_rejects_bad_input():
    with pytest.raises(ValueError):
        d.make_intervals(0, 60, 1.0, 60, 0.5)


def test_workout_stats_steady_hour_at_ftp_is_100_tss():
    w = Workout("FTP hour", segments=[WorkoutSegment("Steady", 3600, 1.0)])
    stats = d.workout_stats(w)
    assert stats["tss"] == 100
    assert stats["avg_intensity"] == 1.0


def test_workout_stats_ramp_uses_mean_square():
    # Ramp 0 -> 1 for an hour: mean IF^2 = 1/3
    w = Workout("Ramp", segments=[WorkoutSegment("Ramp", 3600, 0.0, 1.0)])
    assert d.workout_stats(w)["tss"] == 33


def test_workout_stats_empty():
    assert d.workout_stats(Workout("Empty"))["tss"] == 0


def test_export_uses_zwo_tag_names(tmp_path):
    w = Workout("Tags", segments=[
        WorkoutSegment("Warmup", 300, 0.4, 0.7),
        WorkoutSegment("Interval 1/2", 60, 1.1),
        WorkoutSegment("Build", 120, 0.8, 1.0),
        WorkoutSegment("Cooldown", 300, 0.6, 0.4),
    ])
    path = tmp_path / "tags.zwo"
    ZWOParser.export_to_zwo(w, str(path))

    tags = [e.tag for e in ET.parse(path).getroot().find("workout")]
    assert tags == ["Warmup", "SteadyState", "Ramp", "Cooldown"]

    parsed = ZWOParser.parse_file(str(path))
    assert [(s.duration, s.power_low, s.power_high) for s in parsed.segments] == [
        (300, 0.4, 0.7), (60, 1.1, 1.1), (120, 0.8, 1.0), (300, 0.6, 0.4)]
