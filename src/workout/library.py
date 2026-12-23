"""Premade workouts, three per length (easy, moderate, hard) for 20 to 60 minutes.

Powers are fractions of FTP, so every workout scales to the rider. Each call to
`library()` builds fresh Workout objects, so editing one can't change the library.
"""
from dataclasses import dataclass
from typing import Dict, List, Optional
from src.workout.model import Workout, WorkoutSegment

AUTHOR = "Workout library"
DURATIONS_MIN = (20, 30, 40, 50, 60)
LEVELS = ("Easy", "Moderate", "Hard")
# Normalized power is computed from power averaged over this many seconds.
NP_WINDOW_S = 30


@dataclass
class LibraryEntry:
    minutes: int
    level: str  # one of LEVELS
    workout: Workout


# --- Building blocks --------------------------------------------------------------
def _seg(name: str, seconds: int, low: float, high: Optional[float] = None,
         cadence: Optional[int] = None, description: str = "") -> WorkoutSegment:
    return WorkoutSegment(name, seconds, low, high, cadence=cadence, description=description)


def _warmup(seconds: int, top: float = 0.70) -> WorkoutSegment:
    return _seg("Warmup", seconds, 0.45, top, description="Ramp up gently")


def _cooldown(seconds: int) -> WorkoutSegment:
    return _seg("Cooldown", seconds, 0.60, 0.45, description="Spin easy")


def _repeats(count: int, on: WorkoutSegment, off: WorkoutSegment, last_rest: bool = False) -> List[WorkoutSegment]:
    """`count` on/off pairs, numbered; the rest after the final effort is left out unless last_rest."""
    out: List[WorkoutSegment] = []
    for i in range(1, count + 1):
        out.append(_seg(f"{on.name} {i}/{count}", on.duration, on.power_low, on.power_high,
                        on.cadence, on.description))
        if i < count or last_rest:
            out.append(_seg(off.name, off.duration, off.power_low, off.power_high, off.cadence, off.description))
    return out


def _rest(seconds: int) -> WorkoutSegment:
    return _seg("Recover", seconds, 0.55, description="Easy spin")


def _workout(name: str, description: str, segments: List[WorkoutSegment]) -> Workout:
    return Workout(name=name, author=AUTHOR, description=description, segments=segments)


# --- The workouts ----------------------------------------------------------------
def _twenty() -> Dict[str, Workout]:
    return {
        "Easy": _workout("Recovery Spin", "Easy Z1–Z2 spinning to loosen the legs on a rest day.", [
            _warmup(300, 0.60),
            _seg("Easy spin", 720, 0.60, cadence=90, description="Light and smooth"),
            _cooldown(180),
        ]),
        "Moderate": _workout("Sweet Spot Express", "Two 5-minute sweet spot efforts: a lot of fitness in little time.", [
            _warmup(300),
            *_repeats(2, _seg("Sweet spot", 300, 0.90, description="Firm but sustainable"), _rest(120)),
            _cooldown(180),
        ]),
        "Hard": _workout("VO2 Max Kick", "Five 1-minute VO2 max efforts with equal recovery.", [
            _warmup(300),
            *_repeats(5, _seg("VO2", 60, 1.20, cadence=95, description="Hard: high cadence"),
                      _seg("Recover", 60, 0.50, description="Easy spin"), last_rest=True),
            _cooldown(300),
        ]),
    }


def _thirty() -> Dict[str, Workout]:
    return {
        "Easy": _workout("Endurance Cadence Mix", "Steady Z2 riding, changing cadence every 5 minutes.", [
            _warmup(300),
            _seg("Endurance", 300, 0.68, cadence=85, description="Steady, normal cadence"),
            _seg("Endurance", 300, 0.68, cadence=95, description="Same power, quicker legs"),
            _seg("Endurance", 300, 0.68, cadence=85, description="Steady, normal cadence"),
            _seg("Endurance", 300, 0.68, cadence=100, description="Spin fast and smooth"),
            _cooldown(300),
        ]),
        "Moderate": _workout("Tempo Builder", "Three 6-minute tempo blocks to build aerobic strength.", [
            _warmup(300),
            *_repeats(3, _seg("Tempo", 360, 0.82, description="Comfortably hard"), _rest(120)),
            _cooldown(180),
        ]),
        "Hard": _workout("Over-Unders", "Alternate just under and just over threshold to learn to clear fatigue.", [
            _warmup(300),
            *_over_unders(3, reps=3),
            _cooldown(180),
        ]),
    }


def _over_unders(sets: int, reps: int) -> List[WorkoutSegment]:
    out: List[WorkoutSegment] = []
    for s in range(1, sets + 1):
        for _ in range(reps):
            out.append(_seg(f"Under {s}/{sets}", 60, 0.95, description="Just below threshold"))
            out.append(_seg(f"Over {s}/{sets}", 60, 1.08, description="Just above threshold"))
        if s < sets:
            out.append(_rest(120))
    return out


def _forty() -> Dict[str, Workout]:
    return {
        "Easy": _workout("Steady Endurance", "Half an hour of Z2: the base everything else is built on.", [
            _warmup(360, 0.65),
            _seg("Endurance", 600, 0.65, description="Settle in"),
            _seg("Endurance", 600, 0.70, description="Steady"),
            _seg("Endurance", 600, 0.72, description="Top of Z2"),
            _cooldown(240),
        ]),
        "Moderate": _workout("Sweet Spot 3×8", "Three 8-minute sweet spot intervals.", [
            _warmup(360),
            *_repeats(3, _seg("Sweet spot", 480, 0.90, description="Firm but sustainable"), _rest(180)),
            _cooldown(240),
        ]),
        "Hard": _workout("Threshold 2×10", "Two 10-minute efforts at FTP after short openers.", [
            _warmup(300, 0.75),
            *_repeats(3, _seg("Opener", 30, 1.10, cadence=100, description="Wake the legs up"),
                      _seg("Recover", 30, 0.55, description="Easy spin"), last_rest=True),
            *_repeats(2, _seg("Threshold", 600, 1.00, description="Right at FTP"), _rest(240)),
            _cooldown(480),
        ]),
    }


def _fifty() -> Dict[str, Workout]:
    return {
        "Easy": _workout("Endurance Spin-Ups", "Z2 riding with 1-minute high-cadence spin-ups for pedalling form.", [
            _warmup(480),
            *_repeats(4, _seg("Endurance", 300, 0.70, cadence=85, description="Steady"),
                      _seg("Spin-up", 60, 0.70, cadence=105, description="Same power, fast feet"),
                      last_rest=True),
            _seg("Endurance", 900, 0.72, description="Steady to finish"),
            _cooldown(180),
        ]),
        "Moderate": _workout("Sweet Spot 2×15", "Two long sweet spot efforts for sustained power.", [
            _warmup(480),
            _seg("Sweet spot 1/2", 900, 0.88, description="Firm but sustainable"),
            _rest(300),
            _seg("Sweet spot 2/2", 900, 0.90, description="A touch harder"),
            _cooldown(420),
        ]),
        "Hard": _workout("VO2 Max 5×3", "Five 3-minute VO2 max intervals with equal recovery.", [
            _warmup(480),
            *_repeats(2, _seg("Opener", 30, 1.10, description="Wake the legs up"),
                      _seg("Recover", 90, 0.55, description="Easy spin"), last_rest=True),
            *_repeats(5, _seg("VO2", 180, 1.15, cadence=95, description="Hard: high cadence"),
                      _seg("Recover", 180, 0.50, description="Easy spin")),
            _seg("Endurance", 480, 0.70, description="Flush the legs"),
            _cooldown(180),
        ]),
    }


def _sixty() -> Dict[str, Workout]:
    return {
        "Easy": _workout("Endurance Hour", "An hour of steady Z2 riding.", [
            _warmup(600, 0.68),
            _seg("Endurance", 900, 0.68, description="Settle in"),
            _seg("Endurance", 900, 0.72, description="Top of Z2"),
            _seg("Endurance", 900, 0.70, description="Steady"),
            _cooldown(300),
        ]),
        "Moderate": _workout("Sweet Spot 3×12", "Three 12-minute sweet spot intervals.", [
            _warmup(600),
            *_repeats(3, _seg("Sweet spot", 720, 0.90, description="Firm but sustainable"), _rest(240)),
            _cooldown(360),
        ]),
        "Hard": _workout("Threshold Ladder", "Threshold steps of 8, 10 and 12 minutes, then short sprints.", [
            _warmup(600, 0.75),
            _seg("Threshold 8 min", 480, 0.95, description="Just below FTP"),
            _rest(180),
            _seg("Threshold 10 min", 600, 0.98, description="Nearly FTP"),
            _rest(180),
            _seg("Threshold 12 min", 720, 1.00, description="Right at FTP"),
            _rest(300),
            *_repeats(4, _seg("Sprint", 30, 1.30, cadence=105, description="Go hard"),
                      _seg("Recover", 60, 0.50, description="Easy spin"), last_rest=True),
            _cooldown(180),
        ]),
    }


_BUILDERS = {20: _twenty, 30: _thirty, 40: _forty, 50: _fifty, 60: _sixty}


def library(minutes: Optional[int] = None) -> List[LibraryEntry]:
    """The premade workouts, easiest first within each length; only one length if `minutes` is given."""
    lengths = DURATIONS_MIN if minutes is None else (minutes,)
    return [LibraryEntry(m, level, _BUILDERS[m]()[level]) for m in lengths for level in LEVELS]


# --- Stats ---------------------------------------------------------------------
def per_second_targets(workout: Workout) -> List[float]:
    """Target power each second as a fraction of FTP."""
    out: List[float] = []
    for seg in workout.segments:
        for s in range(seg.duration):
            out.append(seg.power_low + (seg.power_high - seg.power_low) * (s / seg.duration))
    return out


def intensity_factor(workout: Workout) -> float:
    """Normalized power of the workout's targets as a fraction of FTP (assumes you hit them)."""
    powers = per_second_targets(workout)
    if not powers:
        return 0.0
    window = min(NP_WINDOW_S, len(powers))
    rolling, total = [], sum(powers[:window])
    rolling.append(total / window)
    for i in range(window, len(powers)):
        total += powers[i] - powers[i - window]
        rolling.append(total / window)
    return (sum(p ** 4 for p in rolling) / len(rolling)) ** 0.25


def training_stress(workout: Workout) -> int:
    """Estimated TSS: hours × IF² × 100."""
    return round(workout.total_duration / 3600 * intensity_factor(workout) ** 2 * 100)
