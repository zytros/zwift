import struct
import time
import pytest
from src.ble import heart_rate
from src.ble.heart_rate import HEART_RATE_SERVICE_UUID, HeartRateMonitor, parse_heart_rate_measurement
from src.ble.scanner import classify


def connected_monitor() -> HeartRateMonitor:
    hrm = HeartRateMonitor("AA:BB:CC:DD:EE:FF")
    hrm.is_connected = True
    return hrm


def test_parse_uint8_heart_rate():
    assert parse_heart_rate_measurement(bytes([0x00, 72])) == {"bpm": 72, "contact": None, "rr": []}


def test_parse_uint16_heart_rate():
    assert parse_heart_rate_measurement(bytes([0x01]) + struct.pack("<H", 260))["bpm"] == 260


def test_parse_contact_energy_and_rr_intervals():
    # Contact supported + detected, energy expended, two RR intervals (1024 = 1 s).
    data = bytes([0x02 | 0x04 | 0x08 | 0x10, 150]) + struct.pack("<HHH", 500, 1024, 512)
    m = parse_heart_rate_measurement(data)
    assert m == {"bpm": 150, "contact": True, "rr": [1.0, 0.5]}


def test_parse_contact_supported_but_lost():
    assert parse_heart_rate_measurement(bytes([0x04, 80]))["contact"] is False


def test_parse_rejects_short_packets():
    with pytest.raises(ValueError):
        parse_heart_rate_measurement(bytes([0x00]))


def test_monitor_reports_latest_reading():
    hrm = connected_monitor()
    assert hrm.heart_rate == 0
    hrm._handle_measurement(None, bytearray([0x06, 135]))
    assert hrm.heart_rate == 135
    assert hrm.summary == "135 bpm"
    hrm.battery = 80
    assert hrm.summary == "135 bpm · 80% battery"


def test_monitor_ignores_garbage():
    hrm = connected_monitor()
    hrm._handle_measurement(None, bytearray([0x06, 120]))
    hrm._handle_measurement(None, bytearray([0x01, 0x05]))  # uint16 flag but one byte
    assert hrm.heart_rate == 120


def test_monitor_reports_zero_without_skin_contact():
    hrm = connected_monitor()
    hrm._handle_measurement(None, bytearray([0x06, 120]))
    hrm._handle_measurement(None, bytearray([0x04, 120]))  # contact lost, stale value
    assert hrm.heart_rate == 0


def test_monitor_reading_goes_stale(monkeypatch):
    hrm = connected_monitor()
    hrm._handle_measurement(None, bytearray([0x00, 140]))
    later = time.monotonic() + heart_rate.STALE_AFTER_S + 1
    monkeypatch.setattr(heart_rate.time, "monotonic", lambda: later)
    assert hrm.heart_rate == 0


def test_monitor_reports_zero_when_disconnected():
    hrm = connected_monitor()
    hrm._handle_measurement(None, bytearray([0x00, 140]))
    hrm._on_disconnected(None)
    assert hrm.heart_rate == 0


def test_scanner_flags_garmin_strap_by_name_and_service():
    assert classify("HRM-Dual:123456", "A", -60, [])["is_hrm"]
    assert classify("HRM-Pro+:987", "A", -60, [])["is_hrm"]
    assert classify("Unknown Device", "A", -60, [HEART_RATE_SERVICE_UUID])["is_hrm"]
    assert not classify("Unknown Device", "A", -60, [])["is_hrm"]


def test_scanner_keeps_trainers_that_relay_heart_rate_as_trainers():
    d = classify("Van Rysel D500", "A", -60, [HEART_RATE_SERVICE_UUID])
    assert d["is_trainer"] and not d["is_hrm"]
