import json

from src.system.settings import DEFAULT_FTP, RiderSettings
from src.workout.physics import DEFAULT_RIDER_KG


def test_saved_settings_come_back(tmp_path):
    path = tmp_path / "d500-trainer" / "settings.json"
    RiderSettings(ftp=265, rider_kg=71.5).save(path)
    loaded = RiderSettings.load(path)
    assert (loaded.ftp, loaded.rider_kg) == (265, 71.5)


def test_no_file_gives_defaults(tmp_path):
    loaded = RiderSettings.load(tmp_path / "missing.json")
    assert (loaded.ftp, loaded.rider_kg) == (DEFAULT_FTP, DEFAULT_RIDER_KG)


def test_damaged_file_gives_defaults(tmp_path):
    path = tmp_path / "settings.json"
    for content in ("not json", "[1, 2]", "null"):
        path.write_text(content)
        loaded = RiderSettings.load(path)
        assert (loaded.ftp, loaded.rider_kg) == (DEFAULT_FTP, DEFAULT_RIDER_KG)


def test_bad_values_fall_back_one_by_one(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"ftp": 9000, "rider_kg": 68}))
    loaded = RiderSettings.load(path)
    assert (loaded.ftp, loaded.rider_kg) == (DEFAULT_FTP, 68.0)
    path.write_text(json.dumps({"ftp": 240, "rider_kg": "heavy"}))
    loaded = RiderSettings.load(path)
    assert (loaded.ftp, loaded.rider_kg) == (240, DEFAULT_RIDER_KG)
