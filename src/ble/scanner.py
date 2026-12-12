from typing import List, Dict, Any
from bleak import BleakScanner
from src.ble.heart_rate import HEART_RATE_SERVICE_UUID

HRM_NAME_KEYWORDS = ["hrm", "heart", "polar h", "tickr", "chest"]


class BLEScanner:
    @staticmethod
    async def scan(timeout: float = 5.0) -> List[Dict[str, Any]]:
        devices_dict = await BleakScanner.discover(return_adv=True, timeout=timeout)
        found = []
        for address, (d, adv_data) in devices_dict.items():
            name = d.name or adv_data.local_name or "Unknown Device"
            rssi = adv_data.rssi if hasattr(adv_data, 'rssi') else -70
            services = [u.lower() for u in (getattr(adv_data, "service_uuids", None) or [])]
            found.append(classify(name, address, rssi, services))
        return found


def classify(name: str, address: str, rssi: int, service_uuids: List[str]) -> Dict[str, Any]:
    """Device entry for the pairing list, flagged as trainer, controller or heart rate monitor."""
    lower = name.lower()
    is_trainer = any(kw in lower for kw in ["van rysel", "d500", "trainer", "kickr", "tacx", "smart"])
    is_click = any(kw in lower for kw in ["zwift click", "click", "play"])
    # Heart rate straps (e.g. Garmin "HRM-Dual:123456") advertise the Heart Rate Service.
    # Some trainers do too, to relay a strap's heart rate, so a trainer name wins.
    is_hrm = not (is_trainer or is_click) and (
        HEART_RATE_SERVICE_UUID in service_uuids or any(kw in lower for kw in HRM_NAME_KEYWORDS))
    return {"name": name, "address": address, "rssi": rssi,
            "is_trainer": is_trainer, "is_click": is_click, "is_hrm": is_hrm}
