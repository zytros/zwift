from dataclasses import dataclass, field
from typing import List, Optional

@dataclass
class WorkoutSegment:
    name: str
    duration: int  # in seconds
    power_low: float  # fraction of FTP (e.g. 0.75 for 75%)
    power_high: float = 0.75  # for ramps or range
    cadence: Optional[int] = None
    description: str = ""

@dataclass
class Workout:
    name: str
    author: str = "User"
    description: str = ""
    segments: List[WorkoutSegment] = field(default_factory=list)

    @property
    def total_duration(self) -> int:
        return sum(seg.duration for seg in self.segments)
