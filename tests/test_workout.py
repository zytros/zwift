import os
import pytest
from src.workout.model import Workout, WorkoutSegment
from src.workout.parser import ZWOParser
from src.workout.engine import WorkoutEngine

def test_workout_duration():
    w = Workout(
        name="Test Workout",
        segments=[
            WorkoutSegment("Warmup", 300, 0.5),
            WorkoutSegment("Interval", 600, 1.0)
        ]
    )
    assert w.total_duration == 900

def test_workout_engine_target_power():
    w = Workout(
        name="Test",
        segments=[
            WorkoutSegment("Steady", 100, 0.8)
        ]
    )
    engine = WorkoutEngine(w, ftp=250)
    assert engine.get_target_power() == int(0.8 * 250)

def test_zwo_parser_export_import(tmp_path):
    w = Workout(
        name="Export Test",
        author="Tester",
        description="A test workout",
        segments=[
            WorkoutSegment("Warmup", 300, 0.5, 0.7, cadence=90, description="Easy spin")
        ]
    )
    file_path = tmp_path / "test.zwo"
    ZWOParser.export_to_zwo(w, str(file_path))
    
    parsed = ZWOParser.parse_file(str(file_path))
    assert parsed.name == "Export Test"
    assert parsed.author == "Tester"
    assert len(parsed.segments) == 1
    assert parsed.segments[0].duration == 300
    assert parsed.segments[0].power_low == 0.5
    assert parsed.segments[0].cadence == 90


def test_segment_without_power_high_is_steady():
    from src.workout.model import WorkoutSegment
    seg = WorkoutSegment("Steady", 300, 0.8)
    assert seg.power_high == 0.8


def test_target_cadence_follows_current_segment():
    w = Workout("Cadence", segments=[
        WorkoutSegment("Spin-up", 60, 0.6, cadence=100),
        WorkoutSegment("Free", 60, 0.6),
    ])
    engine = WorkoutEngine(w, ftp=200)
    assert engine.get_target_cadence() == 100
    engine.current_time = 60
    assert engine.get_target_cadence() is None


def test_cadence_status():
    from src.workout.engine import cadence_status
    assert cadence_status(90, 90) == "on"
    assert cadence_status(95, 90) == "on"
    assert cadence_status(84, 90) == "low"
    assert cadence_status(96, 90) == "high"
    assert cadence_status(90, None) is None
    assert cadence_status(0, 90) is None  # not pedalling


def test_current_segment_index_distinguishes_identical_blocks():
    seg = WorkoutSegment("Same", 60, 0.8)
    w = Workout("Dupes", segments=[seg, WorkoutSegment("Same", 60, 0.8)])
    engine = WorkoutEngine(w, ftp=200)
    engine.current_time = 90
    assert engine.current_segment_index() == 1
    assert engine.current_segment_index(at=59) == 0
    assert engine.current_segment_index(at=120) is None


def test_ride_continues_after_workout_ends():
    w = Workout(name="Short", segments=[WorkoutSegment("Ramp down", 3, 0.6, power_high=0.4)])
    engine = WorkoutEngine(w, ftp=200)
    completed = []
    engine.on_workout_complete = lambda: completed.append(engine.current_time)
    engine.is_running = True

    for _ in range(3):
        engine.tick()
    assert engine.is_overtime and completed == [3]

    # Keeps running and counting, holding the workout's final power, until the ride is ended.
    for _ in range(5):
        assert engine.tick() == int(0.4 * 200)
    assert engine.is_running and engine.current_time == 8
    assert completed == [3]  # fired once

    engine.adjust_intensity(0.05)
    assert engine.get_target_power() == int(0.4 * 200 * 1.05)
