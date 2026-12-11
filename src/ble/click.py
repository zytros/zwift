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
from typing import Dict, List, Optional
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

# Ride keypad bit map (Click v2 reports its buttons this way).
RIDE_UP_BITS = 0x0002 | 0x0200 | 0x2000    # up arrow, shift up left, shift up right
RIDE_DOWN_BITS = 0x0008 | 0x0400 | 0x4000  # down arrow, shift down left, shift down right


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
        self._presses: "queue.SimpleQueue[str]" = queue.SimpleQueue()
        self._held = {UP: False, DOWN: False}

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
                pressed = ~fields[1]
                self._set_held(UP, bool(pressed & RIDE_UP_BITS))
                self._set_held(DOWN, bool(pressed & RIDE_DOWN_BITS))
        elif kind == BATTERY:
            if 2 in fields:
                self.battery = fields[2]
        elif kind != KEEP_ALIVE:
            print(f"Zwift Click: unknown message {data.hex()}")

    def _set_held(self, button: str, held: bool):
        # Fire once per press, on the press itself, however long it is held.
        if held and not self._held[button]:
            self._presses.put(button)
        self._held[button] = held

    # --- UI side (Tk thread) ------------------------------------------------------------
    def pop_presses(self) -> List[str]:
        """Return the presses that arrived since the last call, oldest first."""
        presses = []
        while True:
            try:
                presses.append(self._presses.get_nowait())
            except queue.Empty:
                return presses

    def simulate_button(self, action: str):
        """Queue a press as if it came from the remote ('UP' or 'DOWN')."""
        self._presses.put(action)
