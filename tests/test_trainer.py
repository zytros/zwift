import pytest
import asyncio
import struct
from src.ble.trainer import D500Trainer, CYCLING_POWER_MEASUREMENT_UUID

def test_trainer_simulation_mode():
    async def run():
        trainer = D500Trainer("AA:BB:CC:DD:EE:FF", simulation_mode=True)
        assert await trainer.connect() is True
        assert trainer.is_connected is True

        # Test simulation power update
        trainer.target_power = 200
        trainer.update_simulation(is_running=True, is_paused=False)
        assert trainer.power >= 0
        assert trainer.cadence > 0
        assert trainer.speed > 0.0

        await trainer.disconnect()
        assert trainer.is_connected is False
    
    asyncio.run(run())

def test_trainer_power_notification_parsing():
    trainer = D500Trainer("AA:BB:CC:DD:EE:FF", simulation_mode=False)
    
    received_telemetry = []
    trainer.on_telemetry = lambda p, c, s, hr: received_telemetry.append((p, c, s, hr))

    # Simulate CPM notification byte array:
    # Flags = 0x0000 (2 bytes), Instant Power = 250 Watts (sint16 -> 0xFA, 0x00 little endian)
    # Total 4 bytes: [0x00, 0x00, 0xFA, 0x00]
    fake_data = bytearray([0x00, 0x00, 0xFA, 0x00])
    
    trainer._handle_power_notification(None, fake_data)

    assert trainer.power == 250
    assert len(received_telemetry) == 1
    assert received_telemetry[0][0] == 250


def test_trainer_indoor_bike_data_parsing():
    trainer = D500Trainer("AA:BB:CC:DD:EE:FF", simulation_mode=False)
    # Flags: speed present (bit0 = 0), cadence (0x04), power (0x40), heart rate (0x200)
    flags = 0x0004 | 0x0040 | 0x0200
    data = bytearray(struct.pack("<HHHhB", flags, 3050, 180, 215, 142))

    trainer._handle_bike_data_notification(None, data)

    assert trainer.speed == 30.5
    assert trainer.cadence == 90
    assert trainer.power == 215
    assert trainer.heart_rate == 142


def test_trainer_indoor_bike_data_skips_optional_fields():
    trainer = D500Trainer("AA:BB:CC:DD:EE:FF", simulation_mode=False)
    # More Data set (no speed), total distance (uint24) and resistance before power
    flags = 0x0001 | 0x0010 | 0x0020 | 0x0040
    data = bytearray(struct.pack("<H", flags)) + bytes([1, 2, 3]) + struct.pack("<hh", 10, 260)

    trainer._handle_bike_data_notification(None, data)

    assert trainer.power == 260


class FakeClient:
    def __init__(self):
        self.is_connected = True
        self.writes = []
        self.loop = None

    async def write_gatt_char(self, uuid, data, response=False):
        # bleak fails when used from a loop other than the one it connected on.
        current = asyncio.get_running_loop()
        if self.loop is None:
            self.loop = current
        assert current is self.loop, "client used from a different event loop"
        self.writes.append(bytes(data))


def test_set_target_power_requests_control_once_on_shared_loop():
    from src.ble import loop as ble_loop

    trainer = D500Trainer("AA:BB:CC:DD:EE:FF", simulation_mode=False)
    trainer.client = FakeClient()
    try:
        ble_loop.submit(trainer.set_target_power(150)).result(2)
        ble_loop.submit(trainer.set_target_power(200)).result(2)
    finally:
        ble_loop.shutdown()

    assert trainer.client.writes == [
        bytes([0x00]),
        bytes([0x07]),
        struct.pack("<Bh", 0x05, 150),
        struct.pack("<Bh", 0x05, 200),
    ]
