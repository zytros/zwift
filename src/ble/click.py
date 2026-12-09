import asyncio
from typing import Optional, Callable
from bleak import BleakClient

class ZwiftClick:
    def __init__(self, address_or_name: str, simulation_mode: bool = False):
        self.address = address_or_name
        self.simulation_mode = simulation_mode
        self.client: Optional[BleakClient] = None
        self.is_connected = False
        
        self.on_button_press: Optional[Callable[[str], None]] = None  # e.g., "UP", "DOWN", "ACTION"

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
            print(f"Failed to connect to Zwift Click: {e}")
            self.is_connected = False
            return False

    async def disconnect(self):
        if self.client and self.client.is_connected:
            await self.client.disconnect()
        self.is_connected = False

    async def _setup_notifications(self):
        # Setup GATT notifications for button presses on Zwift Click
        # Specific characteristic UUIDs for Zwift Click can be hooked here
        pass

    def simulate_button(self, action: str):
        """Action can be 'UP', 'DOWN', 'ACTION'"""
        if self.on_button_press:
            self.on_button_press(action)
