import asyncio
import struct
from typing import Optional, Callable
from bleak import BleakClient

# UUIDs
CYCLING_POWER_MEASUREMENT_UUID = "00002a63-0000-1000-8000-00805f9b34fb"
FITNESS_MACHINE_CONTROL_POINT_UUID = "00002ad9-0000-1000-8000-00805f9b34fb"
INDOOR_BIKE_DATA_UUID = "00002ad2-0000-1000-8000-00805f9b34fb"

class D500Trainer:
    def __init__(self, address_or_name: str, simulation_mode: bool = False):
        self.address = address_or_name
        self.simulation_mode = simulation_mode
        self.client: Optional[BleakClient] = None
        self.is_connected = False
        
        # Telemetry
        self.power = 0
        self.cadence = 0
        self.speed = 0.0
        self.heart_rate = 0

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
        # Try subscribing to Cycling Power Measurement
        try:
            await self.client.start_notify(CYCLING_POWER_MEASUREMENT_UUID, self._handle_power_notification)
        except Exception as e:
            print(f"Could not subscribe to Power Measurement: {e}")

        try:
            await self.client.start_notify(INDOOR_BIKE_DATA_UUID, self._handle_bike_data_notification)
        except Exception as e:
            print(f"Could not subscribe to Indoor Bike Data: {e}")

    def _handle_power_notification(self, sender, data: bytearray):
        # Cycling Power Measurement parsing (Flags 2 bytes, Instant Power 2 bytes int16, Optional Cadence)
        if len(data) >= 4:
            flags = struct.unpack("<H", data[0:2])[0]
            power = struct.unpack("<h", data[2:4])[0]
            self.power = max(0, power)
            
            offset = 4
            # Check flag for pedal power balance, accumulated torque, wheel revolution, cadence
            # Simplified parser for standard power meter specs
            if len(data) >= offset + 2 and (flags & 0x0020): # Cadence present flag approx
                cadence_byte = data[offset]
                self.cadence = cadence_byte
                offset += 2

        if self.on_telemetry:
            self.on_telemetry(self.power, self.cadence, self.speed, self.heart_rate)

    def _handle_bike_data_notification(self, sender, data: bytearray):
        # FTMS Indoor Bike Data parsing
        if len(data) >= 4:
            # Basic parsing
            pass
        if self.on_telemetry:
            self.on_telemetry(self.power, self.cadence, self.speed, self.heart_rate)

    async def set_target_power(self, watts: int):
        if self.simulation_mode:
            print(f"[SIMULATION] Trainer Target Power set to {watts}W")
            return

        if not self.client or not self.client.is_connected:
            return

        # FTMS Control Point: Opcode 0x05 (Set Target Power) + 2 bytes int16 watts
        try:
            command = struct.pack("<Bh", 0x05, int(watts))
            await self.client.write_gatt_char(FITNESS_MACHINE_CONTROL_POINT_UUID, command, response=True)
        except Exception as e:
            print(f"Failed to set target power on trainer: {e}")
