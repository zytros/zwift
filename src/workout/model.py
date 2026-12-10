from dataclasses import dataclass, field
from typing import List, Optional

@dataclass
class WorkoutSegment:
    name: str
    duration: int  # in seconds
    power_low: float  # fraction of FTP (e.g. 0.75 for 75%)
    power_high: Optional[float] = None  # end power for ramps; defaults to power_low (steady)
    cadence: Optional[int] = None
    description: str = ""

    def __post_init__(self):
        if self.power_high is None:
            self.power_high = self.power_low

@dataclass
class Workout:
    name: str
    author: str = "User"
    description: str = ""
    segments: List[WorkoutSegment] = field(default_factory=list)

    @property
    def total_duration(self) -> int:
        return sum(seg.duration for seg in self.segments)
