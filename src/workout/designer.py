"""UI-independent helpers for building workouts in the designer."""
import math
from typing import List, Optional
from src.workout.model import Workout, WorkoutSegment

# Defaults for the "add block" buttons: (name, seconds, start %FTP, end %FTP)
BLOCK_PRESETS = {
    "warmup": ("Warmup", 600, 0.45, 0.75),
    "steady": ("Steady State", 300, 0.85, 0.85),
    "ramp": ("Ramp", 300, 0.70, 1.00),
    "cooldown": ("Cooldown", 300, 0.65, 0.40),
}


def make_block(kind: str) -> WorkoutSegment:
    name, duration, low, high = BLOCK_PRESETS[kind]
    return WorkoutSegment(name, duration, low, high)


def make_intervals(repeats: int, on_duration: int, on_power: float,
                   off_duration: int, off_power: float) -> List[WorkoutSegment]:
    """Expand a repeat set into alternating work/recovery segments."""
    if repeats < 1 or on_duration <= 0:
        raise ValueError("Need at least one repeat with a positive work duration")
    segments: List[WorkoutSegment] = []
    for i in range(1, repeats + 1):
        segments.append(WorkoutSegment(f"Interval {i}/{repeats}", on_duration, on_power))
        if off_duration > 0:
            segments.append(WorkoutSegment(f"Recovery {i}/{repeats}", off_duration, off_power))
    return segments


def parse_duration(text: str) -> Optional[int]:
    """Parse "m:ss", "h:mm:ss" or plain minutes ("5", "2.5") into seconds."""
    text = text.strip()
    if not text:
        return None
    try:
        if ":" in text:
            parts = [int(p) for p in text.split(":")]
            if len(parts) > 3 or any(p < 0 for p in parts) or any(p >= 60 for p in parts[1:]):
                return None
            seconds = 0
            for p in parts:
                seconds = seconds * 60 + p
        else:
            minutes = float(text)
            if not math.isfinite(minutes) or minutes < 0:
                return None
            seconds = round(minutes * 60)
    except ValueError:
        return None
    return seconds if seconds > 0 else None


def parse_percent(text: str, low: float = 0.0, high: float = 300.0) -> Optional[float]:
    """Parse a whole-number percentage of FTP ("85" or "85%") into a fraction."""
    text = text.strip().rstrip("%").strip()
    try:
        value = float(text)
    except ValueError:
        return None
    if not math.isfinite(value) or not low <= value <= high:
        return None
    return value / 100.0


def segment_intensity(seg: WorkoutSegment) -> float:
    """Average intensity (fraction of FTP) of a segment; ramps are linear."""
    return (seg.power_low + seg.power_high) / 2


def workout_stats(workout: Workout) -> dict:
    """Duration, average intensity and an estimated Training Stress Score.

    TSS = sum(seconds * IF^2) / 3600 * 100, with IF taken per second. For a
    linear ramp the mean of IF^2 is (a^2 + ab + b^2) / 3.
    """
    total = workout.total_duration
    if total <= 0:
        return {"duration": 0, "avg_intensity": 0.0, "tss": 0}
    weighted = sum(seg.duration * segment_intensity(seg) for seg in workout.segments)
    stress = sum(
        seg.duration * (seg.power_low ** 2 + seg.power_low * seg.power_high + seg.power_high ** 2) / 3
        for seg in workout.segments
    )
    return {
        "duration": total,
        "avg_intensity": weighted / total,
        "tss": round(stress / 3600 * 100),
    }
