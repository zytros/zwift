"""Rider settings (FTP and weight) kept between runs.

Saved as JSON in the user's config directory, next to the Strava and phone
remote files. A missing, unreadable or out-of-range value falls back to the
default, so a damaged file never stops the app from starting.
"""
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from src.workout.physics import DEFAULT_RIDER_KG

DEFAULT_FTP = 200
FTP_RANGE = (50, 500)       # W
WEIGHT_RANGE = (30, 200)    # kg


def config_path() -> Path:
    base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "d500-trainer" / "settings.json"


def valid_ftp(ftp) -> bool:
    return isinstance(ftp, int) and not isinstance(ftp, bool) and FTP_RANGE[0] <= ftp <= FTP_RANGE[1]


def valid_weight(kg) -> bool:
    return isinstance(kg, (int, float)) and not isinstance(kg, bool) and WEIGHT_RANGE[0] <= kg <= WEIGHT_RANGE[1]


@dataclass
class RiderSettings:
    ftp: int = DEFAULT_FTP
    rider_kg: float = DEFAULT_RIDER_KG

    @classmethod
    def load(cls, path: Optional[Path] = None) -> "RiderSettings":
        path = Path(path) if path else config_path()
        try:
            data = json.loads(path.read_text())
        except (OSError, ValueError):
            return cls()
        if not isinstance(data, dict):
            return cls()
        settings = cls()
        if valid_ftp(data.get("ftp")):
            settings.ftp = data["ftp"]
        if valid_weight(data.get("rider_kg")):
            settings.rider_kg = float(data["rider_kg"])
        return settings

    def save(self, path: Optional[Path] = None) -> None:
        """Write the settings; raises OSError if the file can't be written."""
        path = Path(path) if path else config_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"ftp": self.ftp, "rider_kg": self.rider_kg}))
        os.replace(tmp, path)  # never leave a half-written file behind
