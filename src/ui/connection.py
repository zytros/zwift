import asyncio
import customtkinter as ctk
from typing import Callable, Optional
from src.ble.scanner import BLEScanner
from src.ble.trainer import D500Trainer
from src.ble.click import ZwiftClick

class ConnectionView(ctk.CTkFrame):
    def __init__(self, master, trainer: D500Trainer, click: ZwiftClick, on_back_callback: Callable[[], None]):
        super().__init__(master, fg_color="transparent")
        self.trainer = trainer
        self.click = click
        self.on_back_callback = on_back_callback

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        # Top Bar
        top_frame = ctk.CTkFrame(self, fg_color="transparent")
        top_frame.grid(row=0, column=0, sticky="ew", padx=30, pady=(20, 10))

        back_btn = ctk.CTkButton(top_frame, text="← Back to Hub", corner_radius=10, command=self.on_back_callback, width=130, height=38, font=("Segoe UI", 13, "bold"))
        back_btn.pack(side="left")

        ctk.CTkLabel(top_frame, text="Bluetooth Device Connection", font=("Segoe UI", 22, "bold")).pack(side="left", padx=20)

        # Mode Selection Card
        mode_card = ctk.CTkFrame(self, corner_radius=16)
        mode_card.grid(row=1, column=0, sticky="ew", padx=30, pady=10, ipadx=20, ipady=15)

        ctk.CTkLabel(mode_card, text="Connection Mode", font=("Segoe UI", 16, "bold")).pack(anchor="w", padx=10, pady=(5, 10))

        mode_box = ctk.CTkFrame(mode_card, fg_color="transparent")
        mode_box.pack(fill="x", padx=10, pady=5)

        self.sim_switch = ctk.CTkSwitch(mode_box, text="Enable Simulation Mode (No Hardware Required)", font=("Segoe UI", 14, "bold"), command=self.toggle_simulation)
        if self.trainer.simulation_mode:
            self.sim_switch.select()
        self.sim_switch.pack(side="left", padx=5)

        # Devices List & Scan Card
        devices_card = ctk.CTkFrame(self, corner_radius=20)
        devices_card.grid(row=2, column=0, sticky="nsew", padx=30, pady=15)

        devices_card.grid_columnconfigure(0, weight=1)
        devices_card.grid_rowconfigure(1, weight=1)

        scan_box = ctk.CTkFrame(devices_card, fg_color="transparent")
        scan_box.grid(row=0, column=0, sticky="ew", padx=20, pady=15)

        ctk.CTkLabel(scan_box, text="Discovered BLE Devices", font=("Segoe UI", 16, "bold")).pack(side="left")
        
        self.scan_btn = ctk.CTkButton(scan_box, text="Scan Devices", fg_color="#2fa572", hover_color="#248a5e", corner_radius=10, height=38, font=("Segoe UI", 13, "bold"), command=self.start_scan)
        self.scan_btn.pack(side="right")

        # Scrollable device list frame
        self.device_list_frame = ctk.CTkScrollableFrame(devices_card, corner_radius=12)
        self.device_list_frame.grid(row=1, column=0, sticky="nsew", padx=20, pady=(0, 20))

        # Status Footer
        self.status_lbl = ctk.CTkLabel(devices_card, text="Status: Ready to scan or use simulation mode.", font=("Segoe UI", 13, "italic"), text_color=("gray40", "gray60"))
        self.status_lbl.grid(row=2, column=0, pady=10)

    def toggle_simulation(self):
        is_sim = self.sim_switch.get() == 1
        self.trainer.simulation_mode = is_sim
        self.click.simulation_mode = is_sim
        status_text = "Simulation Mode Enabled." if is_sim else "Real BLE Mode Enabled. Click 'Scan Devices' to connect."
        self.status_lbl.configure(text=status_text)

    def start_scan(self):
        self.status_lbl.configure(text="Scanning for BLE devices (5 seconds)...")
        self.scan_btn.configure(state="disabled")
        
        # Run async scan in event loop or thread
        import threading
        def run_async_scan():
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                devices = loop.run_until_complete(BLEScanner.scan(timeout=3.0))
                self.after(0, lambda: self.display_devices(devices))
            except Exception as e:
                err_msg = str(e)
                self.after(0, lambda msg=err_msg: self.status_lbl.configure(text=f"Scan error: {msg}"))
            finally:
                self.after(0, lambda: self.scan_btn.configure(state="normal"))
                loop.close()

        threading.Thread(target=run_async_scan, daemon=True).start()

    def display_devices(self, devices):
        # Clear existing widgets in device list
        for widget in self.device_list_frame.winfo_children():
            widget.destroy()

        if not devices:
            ctk.CTkLabel(self.device_list_frame, text="No BLE devices found. Ensure Bluetooth is enabled.", font=("Segoe UI", 13)).pack(pady=20)
            self.status_lbl.configure(text="Scan complete. No devices found.")
            return

        self.status_lbl.configure(text=f"Scan complete. Found {len(devices)} devices.")

        for d in devices:
            row = ctk.CTkFrame(self.device_list_frame, corner_radius=10)
            row.pack(fill="x", padx=10, pady=5, ipadx=10, ipady=8)

            name = d["name"]
            addr = d["address"]
            rssi = d["rssi"]
            is_trainer = d["is_trainer"]
            is_click = d["is_click"]

            label_text = f"{name} ({addr}) [RSSI: {rssi} dBm]"
            if is_trainer:
                label_text += " — [Trainer]"
            elif is_click:
                label_text += " — [Zwift Click]"

            ctk.CTkLabel(row, text=label_text, font=("Segoe UI", 13)).pack(side="left", padx=10)

            if is_trainer:
                connect_btn = ctk.CTkButton(row, text="Connect Trainer", fg_color="#2fa572", width=120, height=30, command=lambda a=addr: self.connect_trainer(a))
                connect_btn.pack(side="right", padx=5)
            elif is_click:
                connect_btn = ctk.CTkButton(row, text="Connect Click", fg_color="#2fa572", width=120, height=30, command=lambda a=addr: self.connect_click(a))
                connect_btn.pack(side="right", padx=5)
            else:
                connect_btn = ctk.CTkButton(row, text="Connect", width=90, height=30, command=lambda a=addr: self.connect_generic(a))
                connect_btn.pack(side="right", padx=5)

    def connect_trainer(self, address: str):
        self.status_lbl.configure(text=f"Connecting to Trainer ({address})...")
        def run_connect():
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                self.trainer.address = address
                self.trainer.simulation_mode = False
                success = loop.run_until_complete(self.trainer.connect())
                msg = "Trainer Connected Successfully!" if success else "Failed to connect to Trainer."
                self.after(0, lambda: self.status_lbl.configure(text=msg))
            except Exception as e:
                self.after(0, lambda: self.status_lbl.configure(text=f"Trainer connection error: {str(e)}"))
            finally:
                loop.close()
        import threading
        threading.Thread(target=run_connect, daemon=True).start()

    def connect_click(self, address: str):
        self.status_lbl.configure(text=f"Connecting to Zwift Click ({address})...")
        def run_connect():
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                self.click.address = address
                self.click.simulation_mode = False
                success = loop.run_until_complete(self.click.connect())
                msg = "Zwift Click Connected Successfully!" if success else "Failed to connect to Zwift Click."
                self.after(0, lambda: self.status_lbl.configure(text=msg))
            except Exception as e:
                self.after(0, lambda: self.status_lbl.configure(text=f"Click connection error: {str(e)}"))
            finally:
                loop.close()
        import threading
        threading.Thread(target=run_connect, daemon=True).start()

    def connect_generic(self, address: str):
        self.status_lbl.configure(text=f"Connected to {address}")
