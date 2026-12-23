"""Keep the screen on (no screensaver, blanking or sleep) while the app runs.

A ride can last well over the desktop's idle timeout, and the rider only
touches the pedals and the Zwift Click, never the keyboard or mouse, so the
desktop would think the computer is idle and blank the screen.

- Linux: ask the desktop over the D-Bus session bus. Both the freedesktop
  ScreenSaver interface (Cinnamon, KDE, XFCE, ...) and the GNOME session
  manager (GNOME, Cinnamon) are tried. An inhibitor lasts as long as the bus
  connection that took it, so the connection is kept open until release().
  The bus runs on the shared asyncio loop of src/ble/loop.py.
- Windows: SetThreadExecutionState on the Tk thread.
- macOS: a `caffeinate` child process that exits with the app.
"""
import os
import subprocess
import sys
from typing import Any, Awaitable, Callable, List, Optional

APP_NAME = "Van Rysel D500 Trainer"
REASON = "Training ride in progress"

# GNOME SessionManager.Inhibit flags: 4 = suspend, 8 = idle (screensaver/blank).
GNOME_INHIBIT_SUSPEND = 4
GNOME_INHIBIT_IDLE = 8


async def _connect_session_bus():
    from dbus_fast import BusType
    from dbus_fast.aio import MessageBus
    return await MessageBus(bus_type=BusType.SESSION).connect()


async def _call(bus, destination: str, path: str, interface: str, member: str,
                signature: str, body: List[Any]) -> Optional[List[Any]]:
    """Call a D-Bus method; return its reply body, or None if it failed."""
    from dbus_fast import Message, MessageType
    try:
        reply = await bus.call(Message(destination=destination, path=path, interface=interface,
                                       member=member, signature=signature, body=body))
    except Exception:
        return None
    if reply is None or reply.message_type == MessageType.ERROR:
        return None
    return reply.body


class DBusInhibitor:
    """Hold screensaver/idle inhibitors on the D-Bus session bus."""

    def __init__(self, connect: Callable[[], Awaitable[Any]] = _connect_session_bus,
                 call: Callable[..., Awaitable[Optional[List[Any]]]] = _call):
        self._connect = connect
        self._call = call
        self.bus = None
        self.cookies: List[tuple] = []  # (destination, path, interface, release member, cookie)

    async def acquire(self) -> bool:
        """Take every inhibitor the desktop offers; True if at least one held."""
        try:
            self.bus = await self._connect()
        except Exception as e:
            print(f"Keep awake: no D-Bus session bus ({e})")
            return False

        attempts = [
            ("org.freedesktop.ScreenSaver", "/org/freedesktop/ScreenSaver",
             "org.freedesktop.ScreenSaver", "Inhibit", "ss", [APP_NAME, REASON], "UnInhibit"),
            ("org.gnome.SessionManager", "/org/gnome/SessionManager",
             "org.gnome.SessionManager", "Inhibit", "susu",
             [APP_NAME, 0, REASON, GNOME_INHIBIT_IDLE | GNOME_INHIBIT_SUSPEND], "Uninhibit"),
        ]
        for dest, path, iface, member, sig, body, release in attempts:
            reply = await self._call(self.bus, dest, path, iface, member, sig, body)
            if reply:
                self.cookies.append((dest, path, iface, release, reply[0]))
        if not self.cookies:
            print("Keep awake: the desktop offers no screensaver inhibitor")
            self._disconnect()
            return False
        return True

    async def release(self) -> None:
        if self.bus is None:
            return
        for dest, path, iface, member, cookie in self.cookies:
            await self._call(self.bus, dest, path, iface, member, "u", [cookie])
        self.cookies = []
        self._disconnect()

    def _disconnect(self) -> None:
        if self.bus is not None:
            try:
                self.bus.disconnect()
            except Exception:
                pass
            self.bus = None


class KeepAwake:
    """Stop the screen from blanking from start() until release()."""

    def __init__(self):
        self._dbus: Optional[DBusInhibitor] = None
        self._caffeinate: Optional[subprocess.Popen] = None
        self._windows = False

    def start(self) -> None:
        """Call from the Tk thread."""
        try:
            if sys.platform.startswith("linux"):
                from src.ble import loop as ble_loop
                self._dbus = DBusInhibitor()
                ble_loop.submit(self._dbus.acquire())
            elif sys.platform == "win32":
                import ctypes
                es_continuous, es_system, es_display = 0x80000000, 0x00000001, 0x00000002
                ctypes.windll.kernel32.SetThreadExecutionState(
                    es_continuous | es_system | es_display)
                self._windows = True
            elif sys.platform == "darwin":
                self._caffeinate = subprocess.Popen(
                    ["caffeinate", "-d", "-i", "-w", str(os.getpid())],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception as e:
            print(f"Keep awake failed: {e}")

    async def release_async(self) -> None:
        """Release the Linux inhibitors; run on the shared BLE loop."""
        if self._dbus is not None:
            await self._dbus.release()
            self._dbus = None

    def release(self) -> None:
        """Release the Windows/macOS hold; call from the Tk thread."""
        if self._windows:
            try:
                import ctypes
                ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
            except Exception:
                pass
            self._windows = False
        if self._caffeinate is not None:
            self._caffeinate.terminate()
            self._caffeinate = None
