"""Record a ride at 1 Hz and export it as TCX (which Strava accepts with power)."""
import os
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

TCX_NS = "http://www.garmin.com/xmlschemas/TrainingCenterDatabase/v2"
EXT_NS = "http://www.garmin.com/xmlschemas/ActivityExtension/v2"


@dataclass
class Sample:
    time: datetime          # wall-clock time (UTC) of the sample
    power: int              # W
    cadence: int            # rpm
    heart_rate: int         # bpm, 0 = no sensor
    speed: float            # km/h
    distance: float         # cumulative metres
    block: int              # index of the workout block, used for laps
    target: int = 0         # W the workout asked for in this second (0 = none)


@dataclass
class RideRecording:
    workout_name: str
    ftp: int
    simulated: bool = False
    samples: List[Sample] = field(default_factory=list)

    # --- Recording --------------------------------------------------------------
    def add_sample(self, power: int, cadence: int, heart_rate: int, speed_kmh: float,
                   block: int, now: Optional[datetime] = None, target: int = 0) -> None:
        """Append one sample. Call once per second of riding (not while paused)."""
        now = now or datetime.now(timezone.utc)
        distance = self.samples[-1].distance if self.samples else 0.0
        distance += max(0.0, speed_kmh) / 3.6  # metres covered in this second
        self.samples.append(Sample(now, max(0, int(power)), max(0, int(cadence)),
                                   max(0, int(heart_rate)), max(0.0, speed_kmh), distance, block,
                                   max(0, int(target))))

    @property
    def start_time(self) -> Optional[datetime]:
        return self.samples[0].time if self.samples else None

    # --- Stats ---------------------------------------------------------------------
    def stats(self) -> dict:
        n = len(self.samples)
        if n == 0:
            return {"duration": 0, "distance_km": 0.0, "avg_power": 0, "max_power": 0, "np": 0,
                    "intensity": 0.0, "tss": 0, "kj": 0, "avg_cadence": 0, "avg_hr": 0, "max_hr": 0,
                    "avg_speed": 0.0}
        powers = [s.power for s in self.samples]
        cadences = [s.cadence for s in self.samples if s.cadence > 0]
        hrs = [s.heart_rate for s in self.samples if s.heart_rate > 0]
        np_ = normalized_power(powers)
        intensity = np_ / self.ftp if self.ftp else 0.0
        distance_km = self.samples[-1].distance / 1000
        return {
            "duration": n,
            "distance_km": distance_km,
            "avg_power": round(sum(powers) / n),
            "max_power": max(powers),
            "np": round(np_),
            "intensity": intensity,
            # TSS = (seconds * NP * IF) / (FTP * 3600) * 100
            "tss": round(n * np_ * intensity / (self.ftp * 3600) * 100) if self.ftp else 0,
            "kj": round(sum(powers) / 1000),
            "avg_cadence": round(sum(cadences) / len(cadences)) if cadences else 0,
            "avg_hr": round(sum(hrs) / len(hrs)) if hrs else 0,
            "max_hr": max(hrs) if hrs else 0,
            "avg_speed": distance_km / (n / 3600),
        }

    # --- Export ----------------------------------------------------------------------
    def laps(self) -> List[List[Sample]]:
        """Consecutive samples grouped by workout block."""
        laps: List[List[Sample]] = []
        for s in self.samples:
            if not laps or laps[-1][-1].block != s.block:
                laps.append([])
            laps[-1].append(s)
        return laps

    def to_tcx(self) -> bytes:
        if not self.samples:
            raise ValueError("Nothing recorded")
        ET.register_namespace("", TCX_NS)
        ET.register_namespace("tpx", EXT_NS)
        q = lambda tag: f"{{{TCX_NS}}}{tag}"
        x = lambda tag: f"{{{EXT_NS}}}{tag}"

        root = ET.Element(q("TrainingCenterDatabase"))
        activity = ET.SubElement(ET.SubElement(root, q("Activities")), q("Activity"), Sport="Biking")
        ET.SubElement(activity, q("Id")).text = _iso(self.start_time)

        # Element order inside Lap and Trackpoint is fixed by the TCX schema.
        for lap_samples in self.laps():
            lap = ET.SubElement(activity, q("Lap"), StartTime=_iso(lap_samples[0].time))
            prev_distance = self._distance_before(lap_samples[0])
            ET.SubElement(lap, q("TotalTimeSeconds")).text = str(len(lap_samples))
            ET.SubElement(lap, q("DistanceMeters")).text = f"{lap_samples[-1].distance - prev_distance:.1f}"
            ET.SubElement(lap, q("MaximumSpeed")).text = f"{max(s.speed for s in lap_samples) / 3.6:.2f}"
            # Cycling: kcal burned ~ kJ of work (≈24% efficiency cancels the 4.184 factor).
            ET.SubElement(lap, q("Calories")).text = str(round(sum(s.power for s in lap_samples) / 1000))
            hrs = [s.heart_rate for s in lap_samples if s.heart_rate]
            if hrs:
                avg = ET.SubElement(lap, q("AverageHeartRateBpm"))
                ET.SubElement(avg, q("Value")).text = str(round(sum(hrs) / len(hrs)))
                mx = ET.SubElement(lap, q("MaximumHeartRateBpm"))
                ET.SubElement(mx, q("Value")).text = str(max(hrs))
            ET.SubElement(lap, q("Intensity")).text = "Active"
            cads = [s.cadence for s in lap_samples if s.cadence]
            if cads:
                ET.SubElement(lap, q("Cadence")).text = str(round(sum(cads) / len(cads)))
            ET.SubElement(lap, q("TriggerMethod")).text = "Manual"

            track = ET.SubElement(lap, q("Track"))
            for s in lap_samples:
                tp = ET.SubElement(track, q("Trackpoint"))
                ET.SubElement(tp, q("Time")).text = _iso(s.time)
                ET.SubElement(tp, q("DistanceMeters")).text = f"{s.distance:.1f}"
                if s.heart_rate:
                    hr = ET.SubElement(tp, q("HeartRateBpm"))
                    ET.SubElement(hr, q("Value")).text = str(s.heart_rate)
                ET.SubElement(tp, q("Cadence")).text = str(min(s.cadence, 254))
                tpx = ET.SubElement(ET.SubElement(tp, q("Extensions")), x("TPX"))
                ET.SubElement(tpx, x("Speed")).text = f"{s.speed / 3.6:.2f}"
                ET.SubElement(tpx, x("Watts")).text = str(s.power)

        return ET.tostring(root, encoding="UTF-8", xml_declaration=True)

    def _distance_before(self, sample: Sample) -> float:
        i = self.samples.index(sample)
        return self.samples[i - 1].distance if i else 0.0

    def save_tcx(self, path: os.PathLike) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(self.to_tcx())
        return path

    def default_filename(self) -> str:
        stamp = self.start_time.astimezone().strftime("%Y-%m-%d_%H%M")
        safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in self.workout_name).strip("_")
        return f"{stamp}_{safe or 'ride'}.tcx"


def normalized_power(powers: List[int], window: int = 30) -> float:
    """NP: 4th root of the mean of the 4th powers of the 30 s rolling average."""
    if not powers:
        return 0.0
    if len(powers) < window:
        return sum(powers) / len(powers)
    rolling = []
    acc = sum(powers[:window])
    rolling.append(acc / window)
    for i in range(window, len(powers)):
        acc += powers[i] - powers[i - window]
        rolling.append(acc / window)
    return (sum(r ** 4 for r in rolling) / len(rolling)) ** 0.25


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def rides_dir() -> Path:
    """Where finished rides are saved automatically."""
    base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return base / "d500-trainer" / "rides"
