"""Bluetooth heart rate monitor (standard Heart Rate Service, 0x180D).

Works with any strap that speaks the standard BLE profile: Garmin HRM-Dual /
HRM-Pro / HRM-Fit, Polar H9/H10, Wahoo TICKR and so on.

Heart Rate Measurement (0x2A37) notifications are:
  flags (uint8)
    bit 0     heart rate is uint16 (else uint8)
    bits 1-2  sensor contact: 0b10 = supported, not touching; 0b11 = touching
    bit 3     energy expended (uint16) present
    bit 4     RR intervals (uint16 each, 1/1024 s) present
  heart rate, [energy expended], [RR intervals...]

Notifications arrive on the BLE thread; the UI reads `heart_rate` on the Tk thread.
"""
import struct
import time
from typing import List, Optional
from bleak import BleakClient

HEART_RATE_SERVICE_UUID = "0000180d-0000-1000-8000-00805f9b34fb"
HEART_RATE_MEASUREMENT_UUID = "00002a37-0000-1000-8000-00805f9b34fb"
BATTERY_LEVEL_UUID = "00002a19-0000-1000-8000-00805f9b34fb"

# Without a reading for this long the value is out of date (strap off, out of range).
STALE_AFTER_S = 5.0


def parse_heart_rate_measurement(data: bytes) -> dict:
    """Decode a Heart Rate Measurement into bpm, contact (True/False/None) and RR intervals (s)."""
    if len(data) < 2:
        raise ValueError("heart rate measurement too short")
    flags = data[0]
    if flags & 0x01:
        bpm = struct.unpack_from("<H", data, 1)[0]
        offset = 3
    else:
        bpm = data[1]
        offset = 2
    contact = bool(flags & 0x02) if flags & 0x04 else None  # None: the strap cannot tell
    if flags & 0x08:
        offset += 2  # energy expended
    rr: List[float] = []
    if flags & 0x10:
        while offset + 2 <= len(data):
            rr.append(struct.unpack_from("<H", data, offset)[0] / 1024.0)
            offset += 2
    return {"bpm": bpm, "contact": contact, "rr": rr}


class HeartRateMonitor:
    # Never simulated: in simulation mode the dashboard falls back to the trainer's
    # generated heart rate, but a real strap still wins when one is connected.
    simulation_mode = False

    def __init__(self, address: str = ""):
        self.address = address
        self.client: Optional[BleakClient] = None
        self.is_connected = False
        self.battery: Optional[int] = None
        self._bpm = 0
        self._updated_at = 0.0  # time.monotonic() of the last reading

    @property
    def heart_rate(self) -> int:
        """Current bpm, or 0 with no recent reading or no skin contact."""
        if not self.is_connected or time.monotonic() - self._updated_at > STALE_AFTER_S:
            return 0
        return self._bpm

    @property
    def summary(self) -> str:
        """Short status for the pairing screen, e.g. "142 bpm · 80% battery"."""
        bpm = self.heart_rate
        text = f"{bpm} bpm" if bpm else "Waiting for heart rate"
        return f"{text} · {self.battery}% battery" if self.battery is not None else text

    async def connect(self, address: Optional[str] = None) -> bool:
        if address:
            self.address = address
        if self.is_connected and self.client and self.client.is_connected:
            if self.client.address == self.address:
                return True
            await self.disconnect()  # switching to another strap
        try:
            self.client = BleakClient(self.address, disconnected_callback=self._on_disconnected)
            await self.client.connect()
            self.is_connected = self.client.is_connected
            if self.is_connected:
                self._bpm = 0
                await self.client.start_notify(HEART_RATE_MEASUREMENT_UUID, self._handle_measurement)
                await self._read_battery()
            return self.is_connected
        except Exception as e:
            print(f"Failed to connect to heart rate monitor: {e}")
            self.is_connected = False
            return False

    async def _read_battery(self):
        try:
            data = await self.client.read_gatt_char(BATTERY_LEVEL_UUID)
            if data:
                self.battery = data[0]
        except Exception:
            pass  # Battery Service is optional.

    def _on_disconnected(self, client):
        print("Heart rate monitor disconnected.")
        self.is_connected = False

    async def disconnect(self):
        if self.client and self.client.is_connected:
            await self.client.disconnect()
        self.is_connected = False

    def _handle_measurement(self, sender, data: bytearray):
        try:
            m = parse_heart_rate_measurement(bytes(data))
        except (ValueError, struct.error):
            return
        # Straps that report contact send a stale or zero value while off the skin.
        self._bpm = 0 if m["contact"] is False else m["bpm"]
        self._updated_at = time.monotonic()
