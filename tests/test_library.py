import pytest
from src.workout.library import DURATIONS_MIN, LEVELS, library, intensity_factor, training_stress
from src.workout.model import Workout, WorkoutSegment
from src.workout.parser import ZWOParser


def test_every_length_has_one_workout_per_level():
    entries = library()
    assert sorted({e.minutes for e in entries}) == [20, 30, 40, 50, 60]
    for m in DURATIONS_MIN:
        assert [e.level for e in library(m)] == list(LEVELS)


@pytest.mark.parametrize("entry", library(), ids=lambda e: f"{e.minutes}-{e.level}")
def test_workout_lasts_exactly_its_length(entry):
    assert entry.workout.total_duration == entry.minutes * 60
    assert all(seg.duration > 0 and 0 < seg.power_low <= 1.5 and 0 < seg.power_high <= 1.5
               for seg in entry.workout.segments)


def test_names_are_unique():
    names = [e.workout.name for e in library()]
    assert len(names) == len(set(names))


def test_harder_levels_are_more_intense():
    for m in DURATIONS_MIN:
        ifs = [intensity_factor(e.workout) for e in library(m)]
        assert ifs == sorted(ifs)


def test_each_call_returns_fresh_workouts():
    first = library(20)[0].workout
    first.segments[0].power_low = 2.0
    assert library(20)[0].workout.segments[0].power_low != 2.0


def test_intensity_factor_and_tss_of_a_steady_hour_at_ftp():
    w = Workout("FTP hour", segments=[WorkoutSegment("FTP", 3600, 1.0)])
    assert intensity_factor(w) == pytest.approx(1.0)
    assert training_stress(w) == 100
    assert intensity_factor(Workout("Empty")) == 0.0


def test_library_workouts_survive_zwo_export(tmp_path):
    for entry in library():
        path = tmp_path / "w.zwo"
        ZWOParser.export_to_zwo(entry.workout, str(path))
        back = ZWOParser.parse_file(str(path))
        assert back.name == entry.workout.name
        assert back.total_duration == entry.workout.total_duration
