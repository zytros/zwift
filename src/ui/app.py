import customtkinter as ctk
from tkinter import filedialog
from typing import List
from src.workout.model import Workout, WorkoutSegment
from src.workout.parser import ZWOParser
from src.workout.engine import WorkoutEngine
from src.ble.trainer import D500Trainer
from src.ble.click import ZwiftClick
from src.ble import loop as ble_loop
from src.ui.dashboard import DashboardView
from src.ui.connection import ConnectionView
from src.ui import theme as t

ctk.set_appearance_mode("Dark")
ctk.set_default_color_theme("blue")


class ProfileStrip(ctk.CTkCanvas):
    """Compact zone-coloured bar chart of a workout, drawn on a plain Tk canvas."""

    def __init__(self, master, workout: Workout, height: int = 90):
        super().__init__(master, height=height, bg=t.SURFACE, highlightthickness=0)
        self.workout = workout
        self.bind("<Configure>", lambda _e: self.redraw())

    def redraw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        total = self.workout.total_duration
        if total <= 0 or w <= 1:
            return
        peak = max(max(s.power_low, s.power_high) for s in self.workout.segments)
        scale = (h - 4) / max(peak, 1.0)
        x = 0.0
        for seg in self.workout.segments:
            seg_w = seg.duration / total * w
            steps = max(1, int(seg_w // 6)) if seg.power_low != seg.power_high else 1
            for i in range(steps):
                frac = seg.power_low + (seg.power_high - seg.power_low) * ((i + 0.5) / steps)
                x0 = x + i * seg_w / steps
                x1 = x0 + seg_w / steps
                self.create_rectangle(x0, h - frac * scale, x1 + 0.5, h, fill=t.zone_for(frac)[2], width=0)
            x += seg_w
        ftp_y = h - scale
        self.create_line(0, ftp_y, w, ftp_y, fill=t.TEXT_DIM, dash=(4, 4))


class ZwiftTrainerApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        t.configure_rendering()
        self.title("Van Rysel D500 Trainer - Standalone App")
        self.geometry("1200x820")
        self.minsize(1000, 720)
        self.configure(fg_color=t.BG)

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
        view = ctk.CTkFrame(self, fg_color=t.BG, corner_radius=0)
        self.current_view = view
        view.pack(fill="both", expand=True)
        view.grid_columnconfigure((0, 1), weight=1, uniform="home")
        view.grid_rowconfigure(2, weight=1)

        # Header
        header = ctk.CTkFrame(view, fg_color="transparent")
        header.grid(row=0, column=0, columnspan=2, sticky="ew", padx=36, pady=(32, 20))
        t.eyebrow(header, "Indoor training").pack(anchor="w")
        ctk.CTkLabel(header, text="Ready to ride?", font=t.font(34, "bold"), text_color=t.TEXT).pack(anchor="w")
        ctk.CTkLabel(header, text="Structured ERG workouts for your Van Rysel D500 and Zwift Click",
                     font=t.font(14), text_color=t.TEXT_MUTED).pack(anchor="w")

        # Workout card (spans both columns)
        w = self.current_workout
        workout_card = t.card(view)
        workout_card.grid(row=1, column=0, columnspan=2, sticky="ew", padx=36, pady=8)
        workout_card.grid_columnconfigure(0, weight=1)
        t.eyebrow(workout_card, "Selected workout").grid(row=0, column=0, sticky="w", padx=22, pady=(18, 0))
        ctk.CTkLabel(workout_card, text=w.name, font=t.font(22, "bold"), text_color=t.TEXT
                     ).grid(row=1, column=0, sticky="w", padx=22)
        meta = f"{t.fmt_time(w.total_duration)}  ·  {len(w.segments)} intervals  ·  by {w.author}"
        ctk.CTkLabel(workout_card, text=meta, font=t.font(13), text_color=t.TEXT_MUTED
                     ).grid(row=2, column=0, sticky="w", padx=22)

        actions = ctk.CTkFrame(workout_card, fg_color="transparent")
        actions.grid(row=0, column=1, rowspan=3, sticky="e", padx=22, pady=(18, 0))
        t.button(actions, "Import .zwo", self.import_zwo, kind="ghost", width=130, height=46).pack(side="left", padx=(0, 10))
        t.button(actions, "Start workout", self.show_dashboard, kind="success", width=190, height=46,
                 font=t.font(16, "bold")).pack(side="left")

        self.profile_strip = ProfileStrip(workout_card, w, height=90)
        self.profile_strip.grid(row=3, column=0, columnspan=2, sticky="ew", padx=22, pady=(14, 20))

        # Rider card
        rider = t.card(view)
        rider.grid(row=2, column=0, sticky="nsew", padx=(36, 8), pady=(8, 32))
        t.eyebrow(rider, "Rider").pack(anchor="w", padx=22, pady=(18, 0))
        ctk.CTkLabel(rider, text="Functional Threshold Power", font=t.font(16, "bold"), text_color=t.TEXT
                     ).pack(anchor="w", padx=22)
        ctk.CTkLabel(rider, text="All workout targets are scaled to your FTP.", font=t.font(12),
                     text_color=t.TEXT_MUTED).pack(anchor="w", padx=22)
        ftp_row = ctk.CTkFrame(rider, fg_color="transparent")
        ftp_row.pack(anchor="w", padx=22, pady=16)
        self.ftp_entry = ctk.CTkEntry(ftp_row, width=110, height=46, corner_radius=12, font=t.font(22, "bold"),
                                      fg_color=t.SURFACE_2, border_color=t.BORDER, text_color=t.TEXT, justify="center")
        self.ftp_entry.insert(0, str(self.ftp))
        self.ftp_entry.pack(side="left")
        self.ftp_entry.bind("<Return>", lambda _e: self.update_ftp())
        ctk.CTkLabel(ftp_row, text="W", font=t.font(16, "bold"), text_color=t.TEXT_MUTED).pack(side="left", padx=(8, 16))
        t.button(ftp_row, "Save", self.update_ftp, kind="primary", width=90, height=46).pack(side="left")
        self.ftp_msg = ctk.CTkLabel(rider, text="", font=t.font(12), text_color=t.TEXT_MUTED)
        self.ftp_msg.pack(anchor="w", padx=22)

        zones = ctk.CTkFrame(rider, fg_color="transparent")
        zones.pack(fill="x", padx=22, pady=(6, 18))
        self.zone_labels = []
        lower = 0.0
        for upper, label, color in t.ZONES:
            row = ctk.CTkFrame(zones, fg_color="transparent")
            row.pack(fill="x", pady=1)
            ctk.CTkFrame(row, width=10, height=10, corner_radius=3, fg_color=color).pack(side="left", padx=(0, 8))
            ctk.CTkLabel(row, text=label, font=t.font(12), text_color=t.TEXT).pack(side="left")
            rng = ctk.CTkLabel(row, text="", font=t.font(12), text_color=t.TEXT_MUTED)
            rng.pack(side="right")
            self.zone_labels.append((lower, upper, rng))
            lower = upper
        self._refresh_zone_labels()

        # Devices card
        devices = t.card(view)
        devices.grid(row=2, column=1, sticky="nsew", padx=(8, 36), pady=(8, 32))
        t.eyebrow(devices, "Devices").pack(anchor="w", padx=22, pady=(18, 0))
        ctk.CTkLabel(devices, text="Your equipment", font=t.font(16, "bold"), text_color=t.TEXT
                     ).pack(anchor="w", padx=22)
        for label, dev in (("Van Rysel D500", self.trainer), ("Zwift Click", self.click)):
            row = ctk.CTkFrame(devices, fg_color=t.SURFACE_2, corner_radius=12)
            row.pack(fill="x", padx=22, pady=(12, 0))
            ctk.CTkLabel(row, text=label, font=t.font(14, "bold"), text_color=t.TEXT).pack(side="left", padx=14, pady=12)
            pill = t.StatusPill(row)
            pill.configure(fg_color=t.SURFACE)
            pill.pack(side="right", padx=12)
            if dev.simulation_mode:
                pill.set("Simulation", t.ACCENT)
            elif dev.is_connected:
                pill.set("Connected", t.SUCCESS)
            else:
                pill.set("Disconnected", t.TEXT_DIM)
        t.button(devices, "Pair devices", self.show_connection_view, kind="ghost", height=42
                 ).pack(fill="x", padx=22, pady=18, side="bottom")

    def _refresh_zone_labels(self):
        for lower, upper, lbl in self.zone_labels:
            lo = round(lower * self.ftp)
            lbl.configure(text=f"{lo}+ W" if upper == float("inf") else f"{lo}–{round(upper * self.ftp) - 1} W")

    def update_ftp(self):
        try:
            val = int(self.ftp_entry.get())
        except ValueError:
            val = 0
        if 50 <= val <= 500:
            self.ftp = val
            self.engine.ftp = val
            self.ftp_msg.configure(text=f"FTP saved: {val} W", text_color=t.SUCCESS)
            self._refresh_zone_labels()
        else:
            self.ftp_msg.configure(text="Enter a value between 50 and 500 W", text_color=t.DANGER)

    def import_zwo(self):
        path = filedialog.askopenfilename(
            title="Import workout",
            filetypes=[("Zwift workout", "*.zwo"), ("All files", "*.*")],
        )
        if not path:
            return
        try:
            self.current_workout = ZWOParser.parse_file(path)
            self.engine = WorkoutEngine(self.current_workout, ftp=self.ftp)
            print(f"Loaded workout: {self.current_workout.name}")
        except Exception as e:
            print(f"Error loading ZWO: {e}")
        self.show_home_view()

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
