import customtkinter as ctk
import os
from typing import List
from src.workout.model import Workout, WorkoutSegment
from src.workout.parser import ZWOParser
from src.workout.engine import WorkoutEngine
from src.ble.trainer import D500Trainer
from src.ble.click import ZwiftClick
from src.ui.dashboard import DashboardView

ctk.set_appearance_mode("Dark")
ctk.set_default_color_theme("blue")

class ZwiftTrainerApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("Van Rysel D500 Trainer - Standalone App")
        self.geometry("1000x650")

        self.ftp = 200
        self.trainer = D500Trainer("D500-Trainer", simulation_mode=True)
        self.click = ZwiftClick("Zwift-Click", simulation_mode=True)
        
        self.current_workout: Workout = self.get_default_workout()
        self.engine: WorkoutEngine = WorkoutEngine(self.current_workout, ftp=self.ftp)
        
        self.current_view = None
        self.show_home_view()

        # Start timer tick loop (every 1000ms)
        self.after(1000, self.app_tick)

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
        self.current_view = ctk.CTkFrame(self)
        self.current_view.pack(fill="both", expand=True)

        # Title
        title = ctk.CTkLabel(self.current_view, text="Van Rysel D500 Training Hub", font=("Helvetica", 24, "bold"))
        title.pack(pady=30)

        # Settings / FTP Frame
        settings_frame = ctk.CTkFrame(self.current_view, fg_color="transparent")
        settings_frame.pack(pady=10)
        ctk.CTkLabel(settings_frame, text="Rider FTP (W):", font=("Helvetica", 14)).pack(side="left", padx=10)
        
        self.ftp_entry = ctk.CTkEntry(settings_frame, width=80)
        self.ftp_entry.insert(0, str(self.ftp))
        self.ftp_entry.pack(side="left", padx=10)
        
        save_ftp_btn = ctk.CTkButton(settings_frame, text="Update FTP", command=self.update_ftp)
        save_ftp_btn.pack(side="left", padx=10)

        # Actions Frame
        actions_frame = ctk.CTkFrame(self.current_view, fg_color="transparent")
        actions_frame.pack(pady=30)

        start_workout_btn = ctk.CTkButton(actions_frame, text="Start Selected Workout", fg_color="green", font=("Helvetica", 16, "bold"), width=220, height=50, command=self.show_dashboard)
        start_workout_btn.pack(pady=15)

        load_zwo_btn = ctk.CTkButton(actions_frame, text="Import .ZWO Workout File", font=("Helvetica", 14), width=220, height=40, command=self.import_zwo)
        load_zwo_btn.pack(pady=15)

        # Connection status
        status_lbl = ctk.CTkLabel(self.current_view, text="Trainer: Simulated (D500) | Click: Simulated", text_color="green", font=("Helvetica", 12))
        status_lbl.pack(side="bottom", pady=20)

    def update_ftp(self):
        try:
            val = int(self.ftp_entry.get())
            if 50 <= val <= 500:
                self.ftp = val
                self.engine.ftp = val
        except ValueError:
            pass

    def import_zwo(self):
        # For simplicity in desktop UI or test demo
        default_path = "sample_workout.zwo"
        if not os.path.exists(default_path):
            # Create a sample zwo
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

    def app_tick(self):
        if isinstance(self.current_view, DashboardView):
            self.current_view.tick()
        self.after(1000, self.app_tick)
