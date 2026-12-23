import asyncio

from src.system.keep_awake import DBusInhibitor


class FakeBus:
    def __init__(self):
        self.disconnected = False

    def disconnect(self):
        self.disconnected = True


def make(replies):
    bus = FakeBus()
    calls = []

    async def connect():
        return bus

    async def call(b, dest, path, iface, member, sig, body):
        calls.append((dest, member, body))
        return replies.get((dest, member))

    return DBusInhibitor(connect=connect, call=call), bus, calls


def test_takes_every_inhibitor_and_releases_them():
    inh, bus, calls = make({("org.freedesktop.ScreenSaver", "Inhibit"): [7],
                            ("org.gnome.SessionManager", "Inhibit"): [9]})
    assert asyncio.run(inh.acquire()) is True
    assert len(inh.cookies) == 2 and not bus.disconnected
    asyncio.run(inh.release())
    assert ("org.freedesktop.ScreenSaver", "UnInhibit", [7]) in calls
    assert ("org.gnome.SessionManager", "Uninhibit", [9]) in calls
    assert bus.disconnected and inh.cookies == []


def test_one_inhibitor_is_enough():
    inh, bus, _ = make({("org.gnome.SessionManager", "Inhibit"): [3]})
    assert asyncio.run(inh.acquire()) is True
    assert [c[-1] for c in inh.cookies] == [3]


def test_no_inhibitor_disconnects():
    inh, bus, _ = make({})
    assert asyncio.run(inh.acquire()) is False
    assert bus.disconnected


def test_no_session_bus():
    async def connect():
        raise OSError("no bus")
    inh = DBusInhibitor(connect=connect)
    assert asyncio.run(inh.acquire()) is False
