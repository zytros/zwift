from typing import Optional, Callable
from src.workout.model import Workout, WorkoutSegment

# How far live cadence may drift from the target (rpm) and still count as on target.
CADENCE_TOLERANCE = 5


def cadence_status(actual: int, target: Optional[int], tolerance: int = CADENCE_TOLERANCE) -> Optional[str]:
    """'on' / 'low' / 'high' versus a target cadence, or None when there's nothing to compare."""
    if not target or not actual:
        return None
    if actual < target - tolerance:
        return "low"
    if actual > target + tolerance:
        return "high"
    return "on"

class WorkoutEngine:
    def __init__(self, workout: Workout, ftp: int = 200):
        self.workout = workout
        self.ftp = ftp
        self.current_time = 0  # elapsed seconds in workout
        self.is_running = False
        self.is_paused = False
        self.intensity_bias = 1.0  # multiplier e.g. 1.0 = 100%, 1.05 = 105%
        self.on_target_power_change: Optional[Callable[[int], None]] = None
        self.on_segment_change: Optional[Callable[[WorkoutSegment, int], None]] = None
        self.on_workout_complete: Optional[Callable[[], None]] = None

    @property
    def total_duration(self) -> int:
        return self.workout.total_duration

    def get_current_segment_and_time(self) -> tuple[Optional[WorkoutSegment], int, int]:
        """Returns (current_segment, segment_elapsed_time, segment_remaining_time)"""
        elapsed = 0
        for seg in self.workout.segments:
            if self.current_time < elapsed + seg.duration:
                seg_elapsed = self.current_time - elapsed
                seg_remaining = seg.duration - seg_elapsed
                return seg, seg_elapsed, seg_remaining
            elapsed += seg.duration
        return None, 0, 0

    def current_segment_index(self, at: Optional[int] = None) -> Optional[int]:
        """Index of the block at second `at` (default: now), by position so identical blocks stay distinct."""
        at = self.current_time if at is None else at
        elapsed = 0
        for i, seg in enumerate(self.workout.segments):
            if at < elapsed + seg.duration:
                return i
            elapsed += seg.duration
        return None

    def get_target_cadence(self) -> Optional[int]:
        seg, _, _ = self.get_current_segment_and_time()
        return seg.cadence if seg else None

    @property
    def is_overtime(self) -> bool:
        """The planned workout is done and the rider keeps riding (until they end the ride)."""
        return self.total_duration > 0 and self.current_time >= self.total_duration

    def get_target_power(self) -> int:
        seg, seg_elapsed, _ = self.get_current_segment_and_time()
        if not seg:
            # Past the end: hold where the workout finished (e.g. the end of the cool-down).
            last = self.workout.segments[-1] if self.workout.segments else None
            power_fraction = last.power_high if last else 0.5
            return int(power_fraction * self.ftp * self.intensity_bias)
        
        # Handle ramp if power_low != power_high
        if seg.duration > 0 and seg.power_low != seg.power_high:
            fraction = seg_elapsed / seg.duration
            power_fraction = seg.power_low + (seg.power_high - seg.power_low) * fraction
        else:
            power_fraction = seg.power_low

        return int(power_fraction * self.ftp * self.intensity_bias)

    def tick(self) -> Optional[int]:
        """Advances the ride by 1 second. Returns the current target power, or None when not running.

        The ride doesn't stop when the planned workout ends: time keeps counting and the
        target holds at the workout's final power until the rider ends the ride.
        """
        if not self.is_running or self.is_paused:
            return None

        was_overtime = self.is_overtime
        prev_seg, _, _ = self.get_current_segment_and_time()
        self.current_time += 1
        curr_seg, _, _ = self.get_current_segment_and_time()

        if self.is_overtime and not was_overtime and self.on_workout_complete:
            self.on_workout_complete()

        if prev_seg != curr_seg and curr_seg and self.on_segment_change:
            self.on_segment_change(curr_seg, self.current_time)

        target_power = self.get_target_power()
        if self.on_target_power_change:
            self.on_target_power_change(target_power)

        return target_power

    def adjust_intensity(self, delta: float):
        self.intensity_bias = max(0.5, min(1.5, self.intensity_bias + delta))

    def skip_segment(self):
        elapsed = 0
        for seg in self.workout.segments:
            if self.current_time < elapsed + seg.duration:
                self.current_time = elapsed + seg.duration
                break
            elapsed += seg.duration

    def reset(self):
        self.current_time = 0
        self.is_running = False
        self.is_paused = False
        self.intensity_bias = 1.0
