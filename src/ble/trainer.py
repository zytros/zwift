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
        self.has_control = False

        self.on_telemetry: Optional[Callable[[int, int, float, int], None]] = None

    async def connect(self):
        if self.simulation_mode:
            self.is_connected = True
            return True

        try:
            self.client = BleakClient(self.address, disconnected_callback=self._on_disconnected)
            await self.client.connect()
            self.is_connected = self.client.is_connected
            if self.is_connected:
                # Clear simulated defaults: real values come from notifications.
                self.power = 0
                self.cadence = 0
                self.speed = 0.0
                self.heart_rate = 0
                self.has_control = False
                await self._setup_notifications()
            return self.is_connected
        except Exception as e:
            print(f"Failed to connect to trainer: {e}")
            self.is_connected = False
            return False

    def _on_disconnected(self, client):
        print("Trainer disconnected.")
        self.is_connected = False
        self.has_control = False

    async def disconnect(self):
        if self.client and self.client.is_connected:
            await self.client.disconnect()
        self.is_connected = False
        self.has_control = False

    async def _setup_notifications(self):
        if not self.client:
            return
        subscriptions = [
            (INDOOR_BIKE_DATA_UUID, self._handle_bike_data_notification, "Indoor Bike Data"),
            (CYCLING_POWER_MEASUREMENT_UUID, self._handle_power_notification, "Power Measurement"),
            # FTMS requires indications on the control point before it accepts commands.
            (FITNESS_MACHINE_CONTROL_POINT_UUID, self._handle_control_point_response, "Control Point"),
        ]
        for uuid, handler, label in subscriptions:
            try:
                await self.client.start_notify(uuid, handler)
            except Exception as e:
                print(f"Could not subscribe to {label}: {e}")

    def _emit_telemetry(self):
        if self.on_telemetry:
            self.on_telemetry(self.power, self.cadence, self.speed, self.heart_rate)

    def _handle_power_notification(self, sender, data: bytearray):
        # Cycling Power Measurement: flags (uint16), instantaneous power (sint16), ...
        if len(data) >= 4:
            power = struct.unpack_from("<h", data, 2)[0]
            self.power = max(0, power)
        self._emit_telemetry()

    def _handle_bike_data_notification(self, sender, data: bytearray):
        """Parse FTMS Indoor Bike Data (0x2AD2): flags then optional fields in order."""
        if len(data) < 2:
            return
        flags = struct.unpack_from("<H", data, 0)[0]
        offset = 2
        try:
            # Bit 0 ("More Data") is inverted: 0 means Instantaneous Speed is present.
            if not flags & 0x0001:
                self.speed = struct.unpack_from("<H", data, offset)[0] / 100.0
                offset += 2
            if flags & 0x0002:  # Average Speed
                offset += 2
            if flags & 0x0004:  # Instantaneous Cadence, 0.5 rpm resolution
                self.cadence = struct.unpack_from("<H", data, offset)[0] // 2
                offset += 2
            if flags & 0x0008:  # Average Cadence
                offset += 2
            if flags & 0x0010:  # Total Distance (uint24)
                offset += 3
            if flags & 0x0020:  # Resistance Level
                offset += 2
            if flags & 0x0040:  # Instantaneous Power
                self.power = max(0, struct.unpack_from("<h", data, offset)[0])
                offset += 2
            if flags & 0x0080:  # Average Power
                offset += 2
            if flags & 0x0100:  # Expended Energy: total, per hour, per minute
                offset += 5
            if flags & 0x0200:  # Heart Rate
                self.heart_rate = data[offset]
                offset += 1
        except (struct.error, IndexError):
            pass  # Truncated packet: keep whatever was parsed.
        self._emit_telemetry()

    def _handle_control_point_response(self, sender, data: bytearray):
        # Response format: 0x80, request opcode, result code (0x01 = success)
        if len(data) >= 3 and data[0] == 0x80:
            opcode, result = data[1], data[2]
            if result != 0x01:
                print(f"Trainer rejected control command 0x{opcode:02x} (result 0x{result:02x})")
            elif opcode == 0x00:
                self.has_control = True

    async def _request_control(self):
        # Opcode 0x00 Request Control, then 0x07 Start or Resume.
        await self.client.write_gatt_char(FITNESS_MACHINE_CONTROL_POINT_UUID, bytes([0x00]), response=True)
        await self.client.write_gatt_char(FITNESS_MACHINE_CONTROL_POINT_UUID, bytes([0x07]), response=True)
        self.has_control = True

    async def set_target_power(self, watts: int):
        self.target_power = watts
        if self.simulation_mode:
            print(f"[SIMULATION] Trainer Target Power set to {watts}W")
            return

        if not self.client or not self.client.is_connected:
            return

        try:
            if not self.has_control:
                await self._request_control()
            # Opcode 0x05 Set Target Power, sint16 watts.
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
