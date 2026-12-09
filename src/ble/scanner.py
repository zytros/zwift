import asyncio
from typing import List, Dict, Any
from bleak import BleakScanner

class BLEScanner:
    @staticmethod
    async def scan(timeout: float = 5.0) -> List[Dict[str, Any]]:
        devices = await BleakScanner.discover(timeout=timeout)
        found = []
        for d in devices:
            name = d.name or "Unknown Device"
            found.append({
                "name": name,
                "address": d.address,
                "rssi": d.rssi,
                "is_trainer": any(kw in name.lower() for kw in ["van rysel", "d500", "trainer", "kickr", "tacx", "smart"]),
                "is_click": any(kw in name.lower() for kw in ["zwift click", "click", "play"])
            })
        return found
