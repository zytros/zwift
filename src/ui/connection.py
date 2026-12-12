import customtkinter as ctk
from typing import Callable
from src.ble.scanner import BLEScanner
from src.ble.trainer import D500Trainer
from src.ble.click import B, ZwiftControllers
from src.ble.heart_rate import HeartRateMonitor
from src.ble.loop import run_in_ui
from src.ui import theme as t


STATUS_POLL_MS = 1000


def _signal_bars(rssi: int) -> str:
    """Four-step signal indicator from RSSI (dBm)."""
    level = 4 if rssi >= -55 else 3 if rssi >= -67 else 2 if rssi >= -80 else 1
    return "▂▄▆█"[:level].ljust(4, "·")


def _is_relevant(d: dict) -> bool:
    return d["is_trainer"] or d["is_click"] or d["is_hrm"]


class ConnectionView(ctk.CTkFrame):
    def __init__(self, master, trainer: D500Trainer, click: ZwiftControllers, hrm: HeartRateMonitor,
                 on_back_callback: Callable[[], None]):
        super().__init__(master, fg_color=t.BG, corner_radius=0)
        self.trainer = trainer
        self.click = click
        self.hrm = hrm
        self.on_back_callback = on_back_callback
        self._connect_buttons: dict = {}  # address -> Connect button of that device's row
        self._connecting: set = set()     # addresses with a connection attempt in progress

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        # Top bar
        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.grid(row=0, column=0, sticky="ew", padx=32, pady=(24, 12))
        t.button(bar, "←  Hub", self.on_back_callback, kind="ghost", width=90, height=36,
                 font=t.font(13, "bold")).pack(side="left")
        titles = ctk.CTkFrame(bar, fg_color="transparent")
        titles.pack(side="left", padx=18)
        ctk.CTkLabel(titles, text="Pair devices", font=t.font(22, "bold"), text_color=t.TEXT).pack(anchor="w")
        ctk.CTkLabel(titles, text="Connect your smart trainer, controller and heart rate monitor over Bluetooth",
                     font=t.font(12), text_color=t.TEXT_MUTED).pack(anchor="w")

        # Device status + simulation switch
        status_row = ctk.CTkFrame(self, fg_color="transparent")
        status_row.grid(row=1, column=0, sticky="ew", padx=32, pady=6)
        status_row.grid_columnconfigure((0, 1, 2, 3), weight=1, uniform="st")

        self.trainer_card = self._device_status_card(status_row, "Smart trainer", 0)
        self.click_card = self._device_status_card(status_row, "Controller", 1)
        self.hrm_card = self._device_status_card(status_row, "Heart rate", 2)

        sim = t.card(status_row)
        sim.grid(row=0, column=3, sticky="nsew", padx=(8, 0))
        t.eyebrow(sim, "Simulation mode").pack(anchor="w", padx=18, pady=(14, 2))
        ctk.CTkLabel(sim, text="Ride without hardware using generated data",
                     font=t.font(12), text_color=t.TEXT_MUTED).pack(anchor="w", padx=18)
        self.sim_switch = ctk.CTkSwitch(sim, text="Enabled", font=t.font(13, "bold"), text_color=t.TEXT,
                                        progress_color=t.ACCENT, command=self.toggle_simulation)
        if self.trainer.simulation_mode:
            self.sim_switch.select()
        self.sim_switch.pack(anchor="w", padx=18, pady=(8, 14))

        # Device list
        devices_card = t.card(self)
        devices_card.grid(row=2, column=0, sticky="nsew", padx=32, pady=(6, 24))
        devices_card.grid_columnconfigure(0, weight=1)
        devices_card.grid_rowconfigure(1, weight=1)

        head = ctk.CTkFrame(devices_card, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", padx=20, pady=(16, 8))
        ctk.CTkLabel(head, text="Nearby devices", font=t.font(16, "bold"), text_color=t.TEXT).pack(side="left")
        self.scan_btn = t.button(head, "Scan", self.start_scan, kind="primary", width=110, height=36)
        self.scan_btn.pack(side="right")

        self.device_list_frame = ctk.CTkScrollableFrame(devices_card, fg_color="transparent", corner_radius=0)
        self.device_list_frame.grid(row=1, column=0, sticky="nsew", padx=12, pady=(0, 8))
        self._empty_state("Press Scan to look for your trainer, controller and heart rate monitor.")

        self.status_lbl = ctk.CTkLabel(devices_card, text="", font=t.font(12), text_color=t.TEXT_MUTED)
        self.status_lbl.grid(row=2, column=0, sticky="w", padx=20, pady=(0, 14))

        self.refresh_device_status()
        self._poll_status()

    def handle_button(self, button: str):
        """A Zwift Click press: B goes back."""
        if button == B:
            self.on_back_callback()

    def _poll_status(self):
        # Devices can drop out on the BLE thread at any time; keep the screen in step.
        if not self.winfo_exists():
            return
        self.refresh_device_status()
        self.after(STATUS_POLL_MS, self._poll_status)

    # --- Status cards -------------------------------------------------------------
    def _device_status_card(self, master, caption: str, col: int) -> dict:
        c = t.card(master)
        c.grid(row=0, column=col, sticky="nsew", padx=(0 if col == 0 else 8, 8))
        t.eyebrow(c, caption).pack(anchor="w", padx=18, pady=(14, 2))
        name = ctk.CTkLabel(c, text="", font=t.font(16, "bold"), text_color=t.TEXT)
        name.pack(anchor="w", padx=18)
        pill = t.StatusPill(c)
        pill.pack(anchor="w", padx=18, pady=(8, 14))
        return {"name": name, "pill": pill}

    def _set_status_card(self, card: dict, device, label: str):
        if device.simulation_mode:
            card["name"].configure(text=f"{label} (simulated)")
            card["pill"].set("Simulation", t.ACCENT)
        elif device.is_connected:
            card["name"].configure(text=getattr(device, "summary", None) or device.address)
            card["pill"].set("Connected", t.SUCCESS)
        else:
            card["name"].configure(text="Not paired")
            card["pill"].set("Disconnected", t.TEXT_DIM)

    def refresh_device_status(self):
        self._set_status_card(self.trainer_card, self.trainer, "Trainer")
        self._set_status_card(self.click_card, self.click, "Controller")
        self._set_status_card(self.hrm_card, self.hrm, "Heart rate")
        self._refresh_connect_buttons()

    def _is_connected(self, address: str) -> bool:
        if self.trainer.address == address and not self.trainer.simulation_mode and self.trainer.is_connected:
            return True
        if self.hrm.address == address and self.hrm.is_connected:
            return True
        device = self.click.devices.get(address)
        return device is not None and not self.click.simulation_mode and device.is_connected

    def _refresh_connect_buttons(self):
        for address, btn in list(self._connect_buttons.items()):
            if not btn.winfo_exists():
                del self._connect_buttons[address]
            elif self._is_connected(address):
                btn.configure(text="Connected", state="disabled", fg_color=t.SUCCESS,
                              text_color_disabled=t.ON_SUCCESS)
            elif address in self._connecting:
                btn.configure(text="Connecting…", state="disabled", fg_color=t.ACCENT,
                              text_color_disabled=t.ON_ACCENT)
            else:
                btn.configure(text="Connect", state="normal", fg_color=t.ACCENT)

    def toggle_simulation(self):
        is_sim = self.sim_switch.get() == 1
        self.trainer.simulation_mode = is_sim
        self.click.simulation_mode = is_sim
        self.status_lbl.configure(text="Simulation enabled." if is_sim
                                  else "Real Bluetooth mode. Press Scan to find your devices.")
        self.refresh_device_status()

    # --- Scanning -----------------------------------------------------------------
    def _empty_state(self, text: str):
        self._connect_buttons.clear()
        for widget in self.device_list_frame.winfo_children():
            widget.destroy()
        ctk.CTkLabel(self.device_list_frame, text=text, font=t.font(13), text_color=t.TEXT_MUTED).pack(pady=40)

    def start_scan(self):
        self.status_lbl.configure(text="Scanning…")
        self.scan_btn.configure(state="disabled", text="Scanning…")
        self._empty_state("Looking for Bluetooth devices…")

        def finish():
            self.scan_btn.configure(state="normal", text="Scan")

        def on_error(e):
            finish()
            self.status_lbl.configure(text=f"Scan error: {e}")
            self._empty_state("Scan failed. Is Bluetooth turned on?")

        def on_done(devices):
            finish()
            self.display_devices(devices)

        run_in_ui(self, BLEScanner.scan(timeout=3.0), on_done, on_error)

    def display_devices(self, devices):
        if not devices:
            self._empty_state("No devices found. Make sure Bluetooth is on and the trainer is awake.")
            self.status_lbl.configure(text="Scan complete.")
            return

        for widget in self.device_list_frame.winfo_children():
            widget.destroy()
        self._connect_buttons.clear()
        self.status_lbl.configure(text=f"Found {len(devices)} devices.")

        # Trainers, controllers and heart rate monitors first, then by signal strength.
        devices = sorted(devices, key=lambda d: (not _is_relevant(d), -d["rssi"]))
        for d in devices:
            self._device_row(d)

    def _device_row(self, d: dict):
        relevant = _is_relevant(d)
        row = ctk.CTkFrame(self.device_list_frame, fg_color=t.SURFACE_2 if relevant else "transparent",
                           corner_radius=12)
        row.pack(fill="x", padx=8, pady=3)

        kind = ("Trainer" if d["is_trainer"] else "Controller" if d["is_click"]
                else "Heart rate monitor" if d["is_hrm"] else "")
        info = ctk.CTkFrame(row, fg_color="transparent")
        info.pack(side="left", padx=14, pady=8)
        ctk.CTkLabel(info, text=d["name"], font=t.font(14, "bold"),
                     text_color=t.TEXT if relevant else t.TEXT_MUTED).pack(anchor="w")
        sub = f"{kind}  ·  {d['address']}" if kind else d["address"]
        ctk.CTkLabel(info, text=sub, font=t.font(11), text_color=t.TEXT_DIM).pack(anchor="w")

        if relevant:
            connect = (self.connect_trainer if d["is_trainer"] else self.connect_click if d["is_click"]
                       else self.connect_hrm)
            btn = t.button(row, "Connect", lambda a=d["address"]: connect(a), kind="primary",
                           width=120, height=32, font=t.font(13, "bold"))
            btn.pack(side="right", padx=12)
            self._connect_buttons[d["address"]] = btn
            self._refresh_connect_buttons()

        ctk.CTkLabel(row, text=f"{_signal_bars(d['rssi'])}  {d['rssi']} dBm", font=t.font(11),
                     text_color=t.TEXT_DIM).pack(side="right", padx=8)

    # --- Connecting ---------------------------------------------------------------
    def connect_trainer(self, address: str):
        self.status_lbl.configure(text=f"Connecting to trainer ({address})…")
        self.trainer.address = address
        self.trainer.simulation_mode = False
        self.sim_switch.deselect()
        self._connecting.add(address)

        def done(ok):
            self._connecting.discard(address)
            self.status_lbl.configure(text="Trainer connected." if ok else "Could not connect to the trainer.")
            self.refresh_device_status()

        def error(e):
            self._connecting.discard(address)
            self.status_lbl.configure(text=f"Trainer connection error: {e}")
            self.refresh_device_status()

        run_in_ui(self, self.trainer.connect(), done, error)
        self.refresh_device_status()

    def connect_click(self, address: str):
        self.status_lbl.configure(text=f"Connecting to controller ({address})…")
        self.click.simulation_mode = False
        self._connecting.add(address)

        def done(ok):
            self._connecting.discard(address)
            # Each Click v2 puck is its own device: connect both, one after the other.
            self.status_lbl.configure(
                text=f"Controller connected ({len(self.click.connected)} in total)." if ok
                else "Could not connect to the controller.")
            self.refresh_device_status()

        def error(e):
            self._connecting.discard(address)
            self.status_lbl.configure(text=f"Controller connection error: {e}")
            self.refresh_device_status()

        run_in_ui(self, self.click.connect(address), done, error)
        self.refresh_device_status()

    def connect_hrm(self, address: str):
        self.status_lbl.configure(text=f"Connecting to heart rate monitor ({address})…")
        self._connecting.add(address)

        def done(ok):
            self._connecting.discard(address)
            self.status_lbl.configure(
                text="Heart rate monitor connected." if ok
                else "Could not connect to the heart rate monitor. Is the strap on and damp?")
            self.refresh_device_status()

        def error(e):
            self._connecting.discard(address)
            self.status_lbl.configure(text=f"Heart rate monitor connection error: {e}")
            self.refresh_device_status()

        run_in_ui(self, self.hrm.connect(address), done, error)
        self.refresh_device_status()
