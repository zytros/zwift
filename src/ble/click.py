"""Zwift Click remote: connect over BLE and turn button presses into "UP" / "DOWN".

The protocol is not public; this follows the community reverse engineering
(Zwift Click / Play / Ride share it):

* A custom service (00000001-19ca-... on the Click, 0xFC82 on newer devices)
  with three characteristics: async notifications (button state), sync RX
  (we write) and sync TX (indications back).
* After subscribing, the app writes "RideOn". The device answers "RideOn" and
  starts sending messages on the async characteristic, unencrypted.
* Each message is one type byte followed by a protobuf body:
  0x37  Click keypad: field 1 = plus button, field 2 = minus button,
        0 = pressed, 1 = released.
  0x23  Ride keypad (Click v2): field 1 = bit map of all buttons, bit clear = pressed.
  0x19  Battery: field 2 = level in percent.
  0x15  Keep-alive, no content.

Notifications arrive on the BLE thread, so presses are queued and the UI
collects them with pop_presses() on the Tk thread.
"""
import queue
import time
from typing import Dict, List, Optional, Tuple
from bleak import BleakClient

ASYNC_UUID = "00000002-19ca-4651-86e5-fa29dcdd09d1"
SYNC_RX_UUID = "00000003-19ca-4651-86e5-fa29dcdd09d1"
SYNC_TX_UUID = "00000004-19ca-4651-86e5-fa29dcdd09d1"
RIDE_ON = b"RideOn"

CLICK_KEYPAD = 0x37
RIDE_KEYPAD = 0x23
BATTERY = 0x19
KEEP_ALIVE = 0x15

UP, DOWN = "UP", "DOWN"

# The same press arriving again within this time is a duplicate, not a second press.
DUPLICATE_WINDOW_S = 0.3

# Ride keypad bit map (Zwift Ride, Click v2), as decoded by the open-source BikeControl app.
RIDE_BUTTONS = {
    0x0001: "left", 0x0002: "up", 0x0004: "right", 0x0008: "down",
    0x0010: "A", 0x0020: "B", 0x0040: "Y", 0x0080: "Z",
    0x0100: "minus",            # shift up left; on the Click v2 the left puck's minus
    0x0200: "shift down left", 0x0400: "power-up left", 0x0800: "on/off left",
    0x1000: "plus",             # shift up right; on the Click v2 the right puck's plus
    0x2000: "shift down right", 0x4000: "power-up right", 0x8000: "on/off right",
}
RIDE_ALL_BITS = 0xFFFF
# Buttons that steer the workout; every other press is only printed for now.
RIDE_ACTIONS = {"plus": "UP", "minus": "DOWN"}


def parse_protobuf(data: bytes) -> Dict[int, int]:
    """Decode the varint fields of a flat protobuf message; other wire types are skipped."""
    fields: Dict[int, int] = {}
    i = 0

    def varint() -> int:
        nonlocal i
        value = shift = 0
        while True:
            if i >= len(data):
                raise ValueError("truncated varint")
            b = data[i]
            i += 1
            value |= (b & 0x7F) << shift
            shift += 7
            if not b & 0x80:
                return value

    while i < len(data):
        key = varint()
        field, wire = key >> 3, key & 0x07
        if wire == 0:
            fields[field] = varint()
        elif wire == 1:
            i += 8
        elif wire == 2:
            length = varint()  # not "i += varint()": that reads i before varint() advances it
            i += length
        elif wire == 5:
            i += 4
        else:
            raise ValueError(f"unsupported wire type {wire}")
    return fields


class ZwiftClick:
    def __init__(self, address_or_name: str, simulation_mode: bool = False):
        self.address = address_or_name
        self.simulation_mode = simulation_mode
        self.client: Optional[BleakClient] = None
        self.is_connected = False
        self.battery: Optional[int] = None
        # (time.monotonic() on arrival, action), so duplicates can be told apart later.
        self._presses: "queue.SimpleQueue[Tuple[float, str]]" = queue.SimpleQueue()
        self._held = {UP: False, DOWN: False}
        self._ride_held = 0  # bit map of Ride keypad buttons currently held

    async def connect(self):
        if self.simulation_mode:
            self.is_connected = True
            return True

        try:
            self.client = BleakClient(self.address, disconnected_callback=self._on_disconnected)
            await self.client.connect()
            self.is_connected = self.client.is_connected
            if self.is_connected:
                await self._setup_notifications()
            return self.is_connected
        except Exception as e:
            print(f"Failed to connect to Zwift Click: {e}")
            self.is_connected = False
            return False

    def _on_disconnected(self, client):
        print("Zwift Click disconnected.")
        self.is_connected = False
        self._held = {UP: False, DOWN: False}
        self._ride_held = 0

    async def disconnect(self):
        if self.client and self.client.is_connected:
            await self.client.disconnect()
        self.is_connected = False

    async def _setup_notifications(self):
        await self.client.start_notify(ASYNC_UUID, self._handle_notification)
        await self.client.start_notify(SYNC_TX_UUID, self._handle_sync)
        await self.client.write_gatt_char(SYNC_RX_UUID, RIDE_ON, response=True)

    def _handle_sync(self, sender, data: bytearray):
        if not bytes(data).startswith(RIDE_ON):
            print(f"Zwift Click sync message: {bytes(data).hex()}")

    # --- Messages (BLE thread) ------------------------------------------------------
    def _handle_notification(self, sender, data: bytearray):
        data = bytes(data)
        if not data:
            return
        kind, body = data[0], data[1:]
        try:
            fields = parse_protobuf(body)
        except (ValueError, IndexError):
            print(f"Zwift Click: unreadable message {data.hex()}")
            return
        if kind == CLICK_KEYPAD:
            # A missing field means "no news" for that button, not pressed.
            if 1 in fields:
                self._set_held(UP, fields[1] == 0)
            if 2 in fields:
                self._set_held(DOWN, fields[2] == 0)
        elif kind == RIDE_KEYPAD:
            if 1 in fields:
                self._ride_keypad(~fields[1] & RIDE_ALL_BITS)
        elif kind == BATTERY:
            if 2 in fields:
                self.battery = fields[2]
        elif kind != KEEP_ALIVE:
            print(f"Zwift Click: unknown message {data.hex()}")

    def _ride_keypad(self, held: int):
        # Only buttons that went down since the last message count as presses.
        for bit in range(16):
            mask = 1 << bit
            if held & mask and not self._ride_held & mask:
                name = RIDE_BUTTONS.get(mask, f"button 0x{mask:04x}")
                action = RIDE_ACTIONS.get(name)
                if action:
                    self._press(action)
                else:
                    print(f"Zwift Click: {name} pressed")
        self._ride_held = held

    def _set_held(self, button: str, held: bool):
        # Fire once per press, on the press itself, however long it is held.
        if held and not self._held[button]:
            self._press(button)
        self._held[button] = held

    # --- UI side (Tk thread) ------------------------------------------------------------
    def _press(self, action: str):
        self._presses.put((time.monotonic(), action))

    def pop_timed_presses(self) -> List[Tuple[float, str]]:
        """Return (arrival time, action) for presses since the last call, oldest first."""
        presses = []
        while True:
            try:
                presses.append(self._presses.get_nowait())
            except queue.Empty:
                return presses

    def pop_presses(self) -> List[str]:
        """Return the presses that arrived since the last call, oldest first."""
        return [action for _, action in self.pop_timed_presses()]

    def simulate_button(self, action: str):
        """Queue a press as if it came from the remote ('UP' or 'DOWN')."""
        self._press(action)


class ZwiftControllers:
    """All paired Zwift controllers, used as one remote.

    The Click v2 is two pucks (arrows and minus; A/B/Y/Z and plus), and each is
    its own BLE device with its own connection. Presses from all of them are
    merged.
    """

    def __init__(self, simulation_mode: bool = False):
        self.simulation_mode = simulation_mode
        self.devices: Dict[str, ZwiftClick] = {}
        self._simulated = ZwiftClick("simulated", simulation_mode=True)
        self._last_press: Dict[str, float] = {}  # action -> arrival time of its last press

    @property
    def connected(self) -> List[ZwiftClick]:
        # list(): connect() adds devices on the BLE thread while the UI reads them.
        return [d for d in list(self.devices.values()) if d.is_connected]

    @property
    def is_connected(self) -> bool:
        return self.simulation_mode or bool(self.connected)

    @property
    def summary(self) -> str:
        """Short status for the pairing screen, e.g. "2 connected · 85%, 80% battery"."""
        connected = self.connected
        if not connected:
            return "Not paired"
        text = f"{len(connected)} connected"
        batteries = [f"{d.battery}%" for d in connected if d.battery is not None]
        return f"{text} · {', '.join(batteries)} battery" if batteries else text

    async def connect(self, address: str) -> bool:
        """Connect one controller; ones already connected stay connected."""
        device = self.devices.get(address)
        if device is None:
            device = self.devices[address] = ZwiftClick(address)
        if device.is_connected:
            return True
        return await device.connect()

    async def disconnect(self):
        for device in list(self.devices.values()):
            await device.disconnect()

    def pop_presses(self) -> List[str]:
        """Merged presses, oldest first, with duplicates dropped.

        One physical press can arrive twice (the right puck's presses seem to be
        reported over both pucks' connections), so the same action again within
        DUPLICATE_WINDOW_S counts once.
        """
        timed = self._simulated.pop_timed_presses()
        for device in list(self.devices.values()):
            timed.extend(device.pop_timed_presses())
        presses = []
        for when, action in sorted(timed):
            last = self._last_press.get(action)
            if last is None or when - last >= DUPLICATE_WINDOW_S:
                presses.append(action)
            self._last_press[action] = when
        return presses

    def simulate_button(self, action: str):
        self._simulated.simulate_button(action)
