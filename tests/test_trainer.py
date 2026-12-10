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
