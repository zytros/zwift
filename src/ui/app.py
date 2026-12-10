import customtkinter as ctk
import os
from typing import List
from src.workout.model import Workout, WorkoutSegment
from src.workout.parser import ZWOParser
from src.workout.engine import WorkoutEngine
from src.ble.trainer import D500Trainer
from src.ble.click import ZwiftClick
from src.ble import loop as ble_loop
from src.ui.dashboard import DashboardView
from src.ui.connection import ConnectionView

ctk.set_appearance_mode("Dark")
ctk.set_default_color_theme("blue")

class ZwiftTrainerApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("Van Rysel D500 Trainer - Standalone App")
        self.geometry("1100x720")

        self.ftp = 200
        self.trainer = D500Trainer("D500-Trainer", simulation_mode=True)
        self.click = ZwiftClick("Zwift-Click", simulation_mode=True)
        
        self.current_workout: Workout = self.get_default_workout()
        self.engine: WorkoutEngine = WorkoutEngine(self.current_workout, ftp=self.ftp)
        
        self.current_view = None
        self.show_home_view()

        # Start timer tick loop (every 1000ms)
        self.after(1000, self.app_tick)
        self.protocol("WM_DELETE_WINDOW", self.on_close)

    def get_default_workout(self) -> Workout:
        return Workout(
            name="Quick Ramp Test / Warmup",
            author="Van Rysel App",
            description="Simple warmup and steady state workout",
            segments=[
                WorkoutSegment("Warmup", 180, 0.5, 0.7, description="Easy warmup spin"),
                WorkoutSegment("Steady State", 300, 0.8, description="Sweetspot effort"),
                WorkoutSegment("Cooldown", 120, 0.5, description="Easy cooldown")
            ]
        )

    def clear_view(self):
        if self.current_view:
            self.current_view.destroy()

    def show_home_view(self):
        self.clear_view()
        self.current_view = ctk.CTkFrame(self, fg_color="transparent")
        self.current_view.pack(fill="both", expand=True, padx=35, pady=35)

        # Top Bar with Theme Switch
        top_bar = ctk.CTkFrame(self.current_view, fg_color="transparent")
        top_bar.pack(fill="x", pady=(0, 15))

        connect_devices_btn = ctk.CTkButton(top_bar, text="Bluetooth Devices", fg_color="#1f538d", hover_color="#143c6d", font=("Segoe UI", 13, "bold"), corner_radius=10, command=self.show_connection_view)
        connect_devices_btn.pack(side="left")

        theme_switch = ctk.CTkSwitch(top_bar, text="Dark Mode", font=("Segoe UI", 13, "bold"), command=self.toggle_theme)
        if ctk.get_appearance_mode() == "Dark":
            theme_switch.select()
        theme_switch.pack(side="right")

        # Title & Subtitle Card
        header_card = ctk.CTkFrame(self.current_view, corner_radius=20)
        header_card.pack(fill="x", pady=(0, 25), ipadx=25, ipady=22)

        title = ctk.CTkLabel(header_card, text="Van Rysel D500 Training Hub", font=("Segoe UI", 28, "bold"))
        title.pack(anchor="w", padx=10, pady=(5, 5))
        
        subtitle = ctk.CTkLabel(header_card, text="Standalone ERG workout companion for Van Rysel trainer and Zwift Click", font=("Segoe UI", 14), text_color=("gray30", "gray70"))
        subtitle.pack(anchor="w", padx=10, pady=(0, 5))

        # Main Content Grid Frame
        content_frame = ctk.CTkFrame(self.current_view, fg_color="transparent")
        content_frame.pack(fill="both", expand=True)

        content_frame.grid_columnconfigure(0, weight=1)
        content_frame.grid_columnconfigure(1, weight=1)

        # Left Column: Settings & FTP Card
        left_card = ctk.CTkFrame(content_frame, corner_radius=20)
        left_card.grid(row=0, column=0, sticky="nsew", padx=(0, 12), pady=10)

        ctk.CTkLabel(left_card, text="Rider Settings", font=("Segoe UI", 18, "bold")).pack(anchor="w", padx=25, pady=(25, 15))

        ftp_box = ctk.CTkFrame(left_card, fg_color="transparent")
        ftp_box.pack(fill="x", padx=25, pady=10)
        ctk.CTkLabel(ftp_box, text="Functional Threshold Power (FTP):", font=("Segoe UI", 14)).pack(side="left")
        
        self.ftp_entry = ctk.CTkEntry(ftp_box, width=90, height=38, corner_radius=10, font=("Segoe UI", 15, "bold"))
        self.ftp_entry.insert(0, str(self.ftp))
        self.ftp_entry.pack(side="right", padx=5)

        save_ftp_btn = ctk.CTkButton(left_card, text="Update FTP", font=("Segoe UI", 14, "bold"), corner_radius=12, command=self.update_ftp, height=42)
        save_ftp_btn.pack(padx=25, pady=25, fill="x")

        # Right Column: Workout Actions Card
        right_card = ctk.CTkFrame(content_frame, corner_radius=20)
        right_card.grid(row=0, column=1, sticky="nsew", padx=(12, 0), pady=10)

        ctk.CTkLabel(right_card, text="Workout Selection", font=("Segoe UI", 18, "bold")).pack(anchor="w", padx=25, pady=(25, 15))

        current_w_lbl = ctk.CTkLabel(right_card, text=f"Loaded: {self.current_workout.name}", font=("Segoe UI", 14, "italic"), text_color=("gray30", "gray70"))
        current_w_lbl.pack(anchor="w", padx=25, pady=5)

        start_workout_btn = ctk.CTkButton(right_card, text="Start Workout Session", fg_color="#2fa572", hover_color="#248a5e", font=("Segoe UI", 16, "bold"), corner_radius=12, height=48, command=self.show_dashboard)
        start_workout_btn.pack(padx=25, pady=15, fill="x")

        load_zwo_btn = ctk.CTkButton(right_card, text="Import .ZWO Workout File", font=("Segoe UI", 14), corner_radius=12, height=42, command=self.import_zwo)
        load_zwo_btn.pack(padx=25, pady=10, fill="x")

        # Bottom Connection Status Card
        status_card = ctk.CTkFrame(self.current_view, corner_radius=16)
        status_card.pack(fill="x", pady=(25, 0), ipady=8)
        
        mode_str = "Simulation Mode Active" if self.trainer.simulation_mode else ("Connected" if self.trainer.is_connected else "Disconnected")
        status_lbl = ctk.CTkLabel(status_card, text=f"● Trainer: Van Rysel D500 ({mode_str})  |  ● Click Remote: Connected", text_color="#2fa572", font=("Segoe UI", 13, "bold"))
        status_lbl.pack(pady=10)

    def toggle_theme(self):
        current = ctk.get_appearance_mode()
        if current == "Dark":
            ctk.set_appearance_mode("Light")
        else:
            ctk.set_appearance_mode("Dark")

    def update_ftp(self):
        try:
            val = int(self.ftp_entry.get())
            if 50 <= val <= 500:
                self.ftp = val
                self.engine.ftp = val
        except ValueError:
            pass

    def import_zwo(self):
        default_path = "sample_workout.zwo"
        if not os.path.exists(default_path):
            ZWOParser.export_to_zwo(self.current_workout, default_path)
        
        try:
            self.current_workout = ZWOParser.parse_file(default_path)
            self.engine = WorkoutEngine(self.current_workout, ftp=self.ftp)
            print(f"Loaded workout: {self.current_workout.name}")
        except Exception as e:
            print(f"Error loading ZWO: {e}")

    def show_dashboard(self):
        self.clear_view()
        self.current_view = DashboardView(self, self.engine, self.trainer, self.show_home_view)
        self.current_view.pack(fill="both", expand=True)

    def show_connection_view(self):
        self.clear_view()
        self.current_view = ConnectionView(self, self.trainer, self.click, self.show_home_view)
        self.current_view.pack(fill="both", expand=True)

    def app_tick(self):
        if isinstance(self.current_view, DashboardView):
            self.current_view.tick()
        self.after(1000, self.app_tick)

    def on_close(self):
        async def disconnect_all():
            await self.trainer.disconnect()
            await self.click.disconnect()
        ble_loop.shutdown(cleanup=disconnect_all())
        self.destroy()
