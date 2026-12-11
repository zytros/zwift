import asyncio
from src.ble.click import (ASYNC_UUID, MINUS, PLUS, RIDE_ON, SYNC_RX_UUID, SYNC_TX_UUID, ZwiftClick,
                           parse_protobuf)


def click_msg(plus: int, minus: int) -> bytes:
    """Click keypad message: field 1 = plus, field 2 = minus (0 pressed, 1 released)."""
    return bytes([0x37, 0x08, plus, 0x10, minus])


def ride_msg(button_map: int) -> bytes:
    body = bytearray([0x08])
    while True:  # varint
        b = button_map & 0x7F
        button_map >>= 7
        body.append(b | (0x80 if button_map else 0))
        if not button_map:
            break
    return bytes([0x23]) + bytes(body)


def feed(click: ZwiftClick, *messages: bytes):
    for m in messages:
        click._handle_notification(None, bytearray(m))


def test_parse_protobuf_varints_and_skips_other_types():
    # field 1 = 150 (two-byte varint), field 3 = bytes "ab" (skipped), field 2 = 1
    data = bytes([0x08, 0x96, 0x01, 0x1A, 0x02, 0x61, 0x62, 0x10, 0x01])
    assert parse_protobuf(data) == {1: 150, 2: 1}


def test_click_press_fires_once_until_released():
    click = ZwiftClick("addr")
    feed(click, click_msg(1, 1), click_msg(0, 1), click_msg(0, 1))  # plus held
    assert click.pop_presses() == [PLUS]
    feed(click, click_msg(1, 1), click_msg(0, 1))  # released and pressed again
    feed(click, click_msg(1, 0))  # minus
    assert click.pop_presses() == [PLUS, MINUS]
    assert click.pop_presses() == []


def test_missing_field_does_not_count_as_press():
    click = ZwiftClick("addr")
    feed(click, bytes([0x37, 0x08, 0x01]))  # plus released, minus absent
    assert click.pop_presses() == []


def test_ride_keypad_reports_each_new_press_by_name():
    click = ZwiftClick("addr")
    released = 0xFFFFFFFF
    feed(click, ride_msg(released))
    assert click.pop_presses() == []
    feed(click, ride_msg(released & ~0x1000), ride_msg(released & ~0x1000))  # plus, held
    feed(click, ride_msg(released), ride_msg(released & ~0x0100))  # minus
    feed(click, ride_msg(released & ~0x0002), ride_msg(released & ~0x0002 & ~0x0010))  # up, then A too
    feed(click, ride_msg(released & ~0x10000))  # bit outside the 16 known buttons: ignored
    assert click.pop_presses() == [PLUS, MINUS, "up", "A"]


def test_battery_keepalive_and_junk():
    click = ZwiftClick("addr")
    feed(click, bytes([0x19, 0x08, 0x00, 0x10, 0x55]), bytes([0x15]), bytes([0x37, 0x08]), b"")
    assert click.battery == 0x55
    assert click.pop_presses() == []


def test_disconnect_clears_held_buttons():
    click = ZwiftClick("addr")
    feed(click, click_msg(0, 1))
    click._on_disconnected(None)
    feed(click, click_msg(0, 1))  # still held after reconnecting counts as a new press
    assert click.pop_presses() == [PLUS, PLUS]


def test_handshake_subscribes_then_says_ride_on():
    calls = []

    class FakeClient:
        async def start_notify(self, uuid, callback):
            calls.append(("notify", uuid))

        async def write_gatt_char(self, uuid, data, response=None):
            calls.append(("write", uuid, bytes(data)))

    click = ZwiftClick("addr")
    click.client = FakeClient()
    asyncio.run(click._setup_notifications())
    assert calls == [("notify", ASYNC_UUID), ("notify", SYNC_TX_UUID), ("write", SYNC_RX_UUID, RIDE_ON)]


def test_simulated_press_is_queued():
    click = ZwiftClick("addr", simulation_mode=True)
    click.simulate_button(MINUS)
    assert click.pop_presses() == [MINUS]


def test_two_controllers_connect_and_merge_presses(monkeypatch):
    from src.ble.click import ZwiftControllers

    async def fake_connect(self):
        self.is_connected = True
        return True

    monkeypatch.setattr(ZwiftClick, "connect", fake_connect)
    controllers = ZwiftControllers()
    assert not controllers.is_connected and controllers.summary == "Not paired"

    assert asyncio.run(controllers.connect("left"))
    assert asyncio.run(controllers.connect("right"))
    assert asyncio.run(controllers.connect("left"))  # already connected: kept, not duplicated
    assert len(controllers.connected) == 2

    left, right = controllers.devices["left"], controllers.devices["right"]
    feed(left, ride_msg(0xFFFFFFFF & ~0x0100))   # minus on the left puck
    feed(right, ride_msg(0xFFFFFFFF & ~0x1000))  # plus on the right puck
    right.battery = 80
    assert sorted(controllers.pop_presses()) == [MINUS, PLUS]
    assert controllers.summary == "2 connected · 80% battery"

    left._on_disconnected(None)
    assert controllers.is_connected and controllers.summary == "1 connected · 80% battery"


def test_simulated_controllers():
    from src.ble.click import ZwiftControllers
    controllers = ZwiftControllers(simulation_mode=True)
    assert controllers.is_connected
    controllers.simulate_button(PLUS)
    assert controllers.pop_presses() == [PLUS]


def test_duplicate_press_from_both_pucks_counts_once(monkeypatch):
    import src.ble.click as click_mod
    clock = [100.0]
    monkeypatch.setattr(click_mod.time, "monotonic", lambda: clock[0])

    controllers = click_mod.ZwiftControllers()
    left = controllers.devices["left"] = ZwiftClick("left")
    right = controllers.devices["right"] = ZwiftClick("right")
    plus = ride_msg(0xFFFFFFFF & ~0x1000)
    released = ride_msg(0xFFFFFFFF)

    feed(right, plus)
    clock[0] += 0.02
    feed(left, plus)  # the same press reported over the other connection
    assert controllers.pop_presses() == [PLUS]

    clock[0] += 0.02
    feed(right, released)
    feed(left, released)
    clock[0] += 0.5  # a real second press, well after the first
    feed(right, plus)
    assert controllers.pop_presses() == [PLUS]


def test_relayed_letter_button_counts_once(monkeypatch):
    import src.ble.click as click_mod
    monkeypatch.setattr(click_mod.time, "monotonic", lambda: 7.0)
    controllers = click_mod.ZwiftControllers()
    left = controllers.devices["left"] = ZwiftClick("left")
    right = controllers.devices["right"] = ZwiftClick("right")
    a = ride_msg(0xFFFFFFFF & ~0x0010)
    feed(right, a)
    feed(left, a)
    assert controllers.pop_presses() == ["A"]


def test_quick_presses_of_different_buttons_both_count(monkeypatch):
    import src.ble.click as click_mod
    monkeypatch.setattr(click_mod.time, "monotonic", lambda: 5.0)
    controllers = click_mod.ZwiftControllers()
    controllers.simulate_button(PLUS)
    controllers.simulate_button(MINUS)
    assert sorted(controllers.pop_presses()) == [MINUS, PLUS]
