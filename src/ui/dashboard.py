import customtkinter as ctk
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from typing import Optional
from src.workout.engine import WorkoutEngine
from src.ble.trainer import D500Trainer
from src.ble import loop as ble_loop

class DashboardView(ctk.CTkFrame):
    def __init__(self, master, engine: WorkoutEngine, trainer: D500Trainer, on_back_callback):
        super().__init__(master, fg_color="transparent")
        self.engine = engine
        self.trainer = trainer
        self.on_back_callback = on_back_callback

        self.grid_columnconfigure(0, weight=4)
        self.grid_columnconfigure(1, weight=5)
        self.grid_rowconfigure(0, weight=0)
        self.grid_rowconfigure(1, weight=1)

        # Top Bar
        top_frame = ctk.CTkFrame(self, fg_color="transparent")
        top_frame.grid(row=0, column=0, columnspan=2, sticky="ew", padx=20, pady=(15, 10))
        
        self.back_btn = ctk.CTkButton(top_frame, text="← Back to Hub", corner_radius=10, command=self.on_back_callback, width=130, height=38, font=("Segoe UI", 13, "bold"))
        self.back_btn.pack(side="left")

        self.title_lbl = ctk.CTkLabel(top_frame, text=f"Workout: {self.engine.workout.name}", font=("Segoe UI", 18, "bold"))
        self.title_lbl.pack(side="left", padx=20)

        # Left Column: Telemetry & Controls Card (Rounded corners 20)
        left_panel = ctk.CTkFrame(self, corner_radius=20)
        left_panel.grid(row=1, column=0, sticky="nsew", padx=20, pady=10)
        
        # Power Telemetry
        self.power_val_lbl = ctk.CTkLabel(left_panel, text="0 W", font=("Segoe UI", 48, "bold"))
        self.power_lbl = ctk.CTkLabel(left_panel, text="ACTUAL POWER", font=("Segoe UI", 12, "bold"), text_color=("gray40", "gray60"))
        self.power_lbl.pack(pady=(25, 0))
        self.power_val_lbl.pack(pady=(0, 10))

        # Target Power (ERG)
        self.target_val_lbl = ctk.CTkLabel(left_panel, text="0 W", font=("Segoe UI", 34, "bold"), text_color="#2fa572")
        self.target_lbl = ctk.CTkLabel(left_panel, text="TARGET POWER (ERG)", font=("Segoe UI", 11, "bold"), text_color=("gray40", "gray60"))
        self.target_lbl.pack(pady=(5, 0))
        self.target_val_lbl.pack(pady=(0, 15))

        # Secondary Metrics Card (Rounded corners 12)
        metrics_frame = ctk.CTkFrame(left_panel, fg_color=("gray90", "gray20"), corner_radius=14)
        metrics_frame.pack(fill="x", padx=25, pady=10, ipady=10)
        
        self.cadence_lbl = ctk.CTkLabel(metrics_frame, text="Cadence: 0 RPM", font=("Segoe UI", 14, "bold"))
        self.cadence_lbl.pack(side="left", expand=True)
        
        self.hr_lbl = ctk.CTkLabel(metrics_frame, text="HR: 0 BPM", font=("Segoe UI", 14, "bold"))
        self.hr_lbl.pack(side="right", expand=True)

        self.time_lbl = ctk.CTkLabel(left_panel, text="Time: 00:00 / 00:00", font=("Segoe UI", 18, "bold"))
        self.time_lbl.pack(pady=15)

        # Controls
        ctrl_frame = ctk.CTkFrame(left_panel, fg_color="transparent")
        ctrl_frame.pack(pady=10, fill="x", padx=25)

        self.start_btn = ctk.CTkButton(ctrl_frame, text="Start Session", fg_color="#2fa572", hover_color="#248a5e", font=("Segoe UI", 14, "bold"), corner_radius=12, height=44, command=self.toggle_start_pause)
        self.start_btn.pack(side="left", expand=True, padx=5)

        self.skip_btn = ctk.CTkButton(ctrl_frame, text="Skip Segment", font=("Segoe UI", 14, "bold"), corner_radius=12, height=44, command=self.engine.skip_segment)
        self.skip_btn.pack(side="right", expand=True, padx=5)

        intensity_frame = ctk.CTkFrame(left_panel, fg_color="transparent")
        intensity_frame.pack(pady=15)
        
        ctk.CTkLabel(intensity_frame, text="Intensity Bias:", font=("Segoe UI", 13, "bold")).pack(side="left", padx=5)
        ctk.CTkButton(intensity_frame, text="-5%", width=65, height=35, corner_radius=10, font=("Segoe UI", 13, "bold"), command=lambda: self.engine.adjust_intensity(-0.05)).pack(side="left", padx=4)
        ctk.CTkButton(intensity_frame, text="+5%", width=65, height=35, corner_radius=10, font=("Segoe UI", 13, "bold"), command=lambda: self.engine.adjust_intensity(0.05)).pack(side="left", padx=4)

        # Right Column: Workout Profile Chart Card (Rounded corners 20)
        right_panel = ctk.CTkFrame(self, corner_radius=20)
        right_panel.grid(row=1, column=1, sticky="nsew", padx=20, pady=10)
        
        self.fig, self.ax = plt.subplots(figsize=(6, 4.5), dpi=100)
        self.update_chart_theme()
        
        self.canvas = FigureCanvasTkAgg(self.fig, master=right_panel)
        self.canvas.get_tk_widget().pack(fill="both", expand=True, padx=15, pady=15)
        self.plot_workout_profile()

        # Telemetry is read from the trainer in tick() on the Tk thread; BLE
        # notifications arrive on the BLE thread and must not touch widgets.
        self.engine.on_target_power_change = self.on_target_power_changed

    def update_chart_theme(self):
        is_dark = ctk.get_appearance_mode() == "Dark"
        bg_color = '#2a2a2a' if is_dark else '#e4e4e4'
        text_color = 'white' if is_dark else 'black'
        
        self.fig.patch.set_facecolor(bg_color)
        self.ax.set_facecolor(bg_color)
        self.ax.tick_params(colors=text_color, labelsize=10)
        self.ax.xaxis.label.set_color(text_color)
        self.ax.yaxis.label.set_color(text_color)
        self.ax.title.set_color(text_color)
        for spine in self.ax.spines.values():
            spine.set_color(text_color)

    def plot_workout_profile(self):
        self.ax.clear()
        self.update_chart_theme()
        
        times = []
        powers = []
        t = 0
        for seg in self.engine.workout.segments:
            times.extend([t, t + seg.duration])
            powers.extend([seg.power_low * self.engine.ftp, seg.power_high * self.engine.ftp])
            t += seg.duration

        line_color = "#2fa572" if ctk.get_appearance_mode() == "Dark" else "#1f7a50"
        self.ax.plot(times, powers, color=line_color, linewidth=2.5)
        self.ax.fill_between(times, powers, color=line_color, alpha=0.25)
        self.ax.set_title("Workout Power Profile", fontsize=14, fontweight='bold', pad=12)
        self.ax.set_xlabel("Time (seconds)", fontsize=11)
        self.ax.set_ylabel("Power (Watts)", fontsize=11)
        self.canvas.draw()

    def toggle_start_pause(self):
        if not self.engine.is_running:
            self.engine.is_running = True
            self.engine.is_paused = False
            self.start_btn.configure(text="Pause Session", fg_color="#d97706", hover_color="#b45309")
        else:
            if not self.engine.is_paused:
                self.engine.is_paused = True
                self.start_btn.configure(text="Resume Session", fg_color="#2fa572", hover_color="#248a5e")
            else:
                self.engine.is_paused = False
                self.start_btn.configure(text="Pause Session", fg_color="#d97706", hover_color="#b45309")

    def update_telemetry(self, power: int, cadence: int, speed: float, hr: int):
        self.power_val_lbl.configure(text=f"{power} W")
        self.cadence_lbl.configure(text=f"Cadence: {cadence} RPM")
        self.hr_lbl.configure(text=f"HR: {hr} BPM")

    def on_target_power_changed(self, target_watts: int):
        self.target_val_lbl.configure(text=f"{target_watts} W")

    def tick(self):
        if self.engine.is_running and not self.engine.is_paused:
            target = self.engine.tick()
            if target is not None:
                ble_loop.submit(self.trainer.set_target_power(target))

        self.trainer.update_simulation(self.engine.is_running, self.engine.is_paused)
        self.update_telemetry(self.trainer.power, self.trainer.cadence, self.trainer.speed, self.trainer.heart_rate)

        if self.engine.is_running:
            _, seg_elapsed, seg_rem = self.engine.get_current_segment_and_time()
            cur_min = self.engine.current_time // 60
            cur_sec = self.engine.current_time % 60
            tot_min = self.engine.total_duration // 60
            tot_sec = self.engine.total_duration % 60
            self.time_lbl.configure(text=f"Time: {cur_min:02d}:{cur_sec:02d} / {tot_min:02d}:{tot_sec:02d}")
