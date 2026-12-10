import asyncio
from typing import List, Dict, Any
from bleak import BleakScanner

class BLEScanner:
    @staticmethod
    async def scan(timeout: float = 5.0) -> List[Dict[str, Any]]:
        devices_dict = await BleakScanner.discover(return_adv=True, timeout=timeout)
        found = []
        for address, (d, adv_data) in devices_dict.items():
            name = d.name or adv_data.local_name or "Unknown Device"
            rssi = adv_data.rssi if hasattr(adv_data, 'rssi') else -70
            found.append({
                "name": name,
                "address": address,
                "rssi": rssi,
                "is_trainer": any(kw in name.lower() for kw in ["van rysel", "d500", "trainer", "kickr", "tacx", "smart"]),
                "is_click": any(kw in name.lower() for kw in ["zwift click", "click", "play"])
            })
        return found
