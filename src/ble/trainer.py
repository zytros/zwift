import asyncio
import struct
import random
from typing import Optional, Callable
from bleak import BleakClient

# UUIDs
CYCLING_POWER_MEASUREMENT_UUID = "00002a63-0000-1000-8000-00805f9b34fb"
FITNESS_MACHINE_CONTROL_POINT_UUID = "00002ad9-0000-1000-8000-00805f9b34fb"
INDOOR_BIKE_DATA_UUID = "00002ad2-0000-1000-8000-00805f9b34fb"

class D500Trainer:
    def __init__(self, address_or_name: str, simulation_mode: bool = True):
        self.address = address_or_name
        self.simulation_mode = simulation_mode
        self.client: Optional[BleakClient] = None
        self.is_connected = False
        
        # Telemetry
        self.power = 0
        self.cadence = 0
        self.speed = 0.0
        self.heart_rate = 120
        self.target_power = 150

        self.on_telemetry: Optional[Callable[[int, int, float, int], None]] = None

    async def connect(self):
        if self.simulation_mode:
            self.is_connected = True
            return True

        try:
            self.client = BleakClient(self.address)
            await self.client.connect()
            self.is_connected = self.client.is_connected
            if self.is_connected:
                await self._setup_notifications()
            return self.is_connected
        except Exception as e:
            print(f"Failed to connect to trainer: {e}")
            self.is_connected = False
            return False

    async def disconnect(self):
        if self.client and self.client.is_connected:
            await self.client.disconnect()
        self.is_connected = False

    async def _setup_notifications(self):
        if not self.client:
            return
        try:
            await self.client.start_notify(CYCLING_POWER_MEASUREMENT_UUID, self._handle_power_notification)
        except Exception as e:
            print(f"Could not subscribe to Power Measurement: {e}")

    def _handle_power_notification(self, sender, data: bytearray):
        if len(data) >= 4:
            flags = struct.unpack("<H", data[0:2])[0]
            power = struct.unpack("<h", data[2:4])[0]
            self.power = max(0, power)

        if self.on_telemetry:
            self.on_telemetry(self.power, self.cadence, self.speed, self.heart_rate)

    async def set_target_power(self, watts: int):
        self.target_power = watts
        if self.simulation_mode:
            print(f"[SIMULATION] Trainer Target Power set to {watts}W")
            return

        if not self.client or not self.client.is_connected:
            return

        try:
            command = struct.pack("<Bh", 0x05, int(watts))
            await self.client.write_gatt_char(FITNESS_MACHINE_CONTROL_POINT_UUID, command, response=True)
        except Exception as e:
            print(f"Failed to set target power on trainer: {e}")

    def update_simulation(self, is_running: bool, is_paused: bool):
        """Generates realistic telemetry when running in simulation mode."""
        if not self.simulation_mode:
            return
        
        if is_running and not is_paused:
            # Power hovers around target power with small random jitter (+/- 5W)
            noise = random.randint(-4, 4)
            self.power = max(0, self.target_power + noise)
            # Cadence hovers around 90 RPM (+/- 3)
            self.cadence = max(60, min(110, 90 + random.randint(-3, 3)))
            # Speed roughly proportional to power (e.g. 20 - 45 km/h)
            self.speed = round(15.0 + (self.power / 10.0), 1)
            # Heart rate gradually adjusts based on power effort
            target_hr = 110 + int(self.power / 4.0)
            if self.heart_rate < target_hr:
                self.heart_rate += 1
            elif self.heart_rate > target_hr:
                self.heart_rate -= 1
        else:
            # At rest or paused, power and cadence drop to 0
            self.power = 0
            self.cadence = 0
            self.speed = 0.0
            if self.heart_rate > 80:
                self.heart_rate -= 1

        if self.on_telemetry:
            self.on_telemetry(self.power, self.cadence, self.speed, self.heart_rate)
