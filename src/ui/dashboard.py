import customtkinter as ctk
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from typing import Optional
from src.workout.engine import WorkoutEngine
from src.ble.trainer import D500Trainer

class DashboardView(ctk.CTkFrame):
    def __init__(self, master, engine: WorkoutEngine, trainer: D500Trainer, on_back_callback):
        super().__init__(master)
        self.engine = engine
        self.trainer = trainer
        self.on_back_callback = on_back_callback

        self.grid_columnconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=0)
        self.grid_rowconfigure(1, weight=1)
        self.grid_rowconfigure(2, weight=0)

        # Top bar: Workout Title & Back button
        top_frame = ctk.CTkFrame(self, fg_color="transparent")
        top_frame.grid(row=0, column=0, columnspan=2, sticky="ew", padx=20, pady=10)
        
        self.back_btn = ctk.CTkButton(top_frame, text="< Back to Workouts", command=self.on_back_callback, width=140)
        self.back_btn.pack(side="left")

        self.title_lbl = ctk.CTkLabel(top_frame, text=f"Workout: {self.engine.workout.name}", font=("Helvetica", 18, "bold"))
        self.title_lbl.pack(side="left", padx=20)

        # Left Column: Telemetry & Controls
        left_panel = ctk.CTkFrame(self)
        left_panel.grid(row=1, column=0, sticky="nsew", padx=20, pady=10)
        
        # Telemetry Labels
        self.power_val_lbl = ctk.CTkLabel(left_panel, text="0 W", font=("Helvetica", 36, "bold"))
        self.power_lbl = ctk.CTkLabel(left_panel, text="Actual Power", font=("Helvetica", 12))
        self.power_lbl.pack(pady=(20, 0))
        self.power_val_lbl.pack(pady=(0, 10))

        self.target_val_lbl = ctk.CTkLabel(left_panel, text="0 W", font=("Helvetica", 28, "bold", "italic"), text_color="#1f538d")
        self.target_lbl = ctk.CTkLabel(left_panel, text="Target Power (ERG)", font=("Helvetica", 12))
        self.target_lbl.pack(pady=(10, 0))
        self.target_val_lbl.pack(pady=(0, 10))

        cad_hr_frame = ctk.CTkFrame(left_panel, fg_color="transparent")
        cad_hr_frame.pack(pady=10, fill="x", padx=20)
        
        self.cadence_lbl = ctk.CTkLabel(cad_hr_frame, text="Cadence: 0 RPM", font=("Helvetica", 14))
        self.cadence_lbl.pack(side="left", expand=True)
        
        self.hr_lbl = ctk.CTkLabel(cad_hr_frame, text="HR: 0 BPM", font=("Helvetica", 14))
        self.hr_lbl.pack(side="right", expand=True)

        self.time_lbl = ctk.CTkLabel(left_panel, text="Time: 00:00 / 00:00", font=("Helvetica", 16, "bold"))
        self.time_lbl.pack(pady=20)

        # Controls
        ctrl_frame = ctk.CTkFrame(left_panel, fg_color="transparent")
        ctrl_frame.pack(pady=10, fill="x", padx=20)

        self.start_btn = ctk.CTkButton(ctrl_frame, text="Start", fg_color="green", command=self.toggle_start_pause)
        self.start_btn.pack(side="left", expand=True, padx=5)

        self.skip_btn = ctk.CTkButton(ctrl_frame, text="Skip Segment", command=self.engine.skip_segment)
        self.skip_btn.pack(side="right", expand=True, padx=5)

        intensity_frame = ctk.CTkFrame(left_panel, fg_color="transparent")
        intensity_frame.pack(pady=10)
        
        ctk.CTkLabel(intensity_frame, text="Intensity:").pack(side="left", padx=5)
        ctk.CTkButton(intensity_frame, text="-5%", width=50, command=lambda: self.engine.adjust_intensity(-0.05)).pack(side="left", padx=2)
        ctk.CTkButton(intensity_frame, text="+5%", width=50, command=lambda: self.engine.adjust_intensity(0.05)).pack(side="left", padx=2)

        # Right Column: Workout Profile Chart
        right_panel = ctk.CTkFrame(self)
        right_panel.grid(row=1, column=1, sticky="nsew", padx=20, pady=10)
        
        self.fig, self.ax = plt.subplots(figsize=(5, 4), dpi=100)
        self.fig.patch.set_facecolor('#242424')
        self.ax.set_facecolor('#2b2b2b')
        self.ax.tick_params(colors='white')
        self.ax.xaxis.label.set_color('white')
        self.ax.yaxis.label.set_color('white')
        self.ax.title.set_color('white')
        
        self.canvas = FigureCanvasTkAgg(self.fig, master=right_panel)
        self.canvas.get_tk_widget().pack(fill="both", expand=True, padx=10, pady=10)
        self.plot_workout_profile()

        # Wire up trainer telemetry
        self.trainer.on_telemetry = self.update_telemetry
        self.engine.on_target_power_change = self.on_target_power_changed

    def plot_workout_profile(self):
        self.ax.clear()
        times = []
        powers = []
        t = 0
        for seg in self.engine.workout.segments:
            times.extend([t, t + seg.duration])
            powers.extend([seg.power_low * self.engine.ftp, seg.power_high * self.engine.ftp])
            t += seg.duration

        self.ax.plot(times, powers, color="#1f538d", linewidth=2)
        self.ax.fill_between(times, powers, color="#1f538d", alpha=0.3)
        self.ax.set_title("Workout Profile (Power vs Time)")
        self.ax.set_xlabel("Time (s)")
        self.ax.set_ylabel("Power (W)")
        self.canvas.draw()

    def toggle_start_pause(self):
        if not self.engine.is_running:
            self.engine.is_running = True
            self.engine.is_paused = False
            self.start_btn.configure(text="Pause", fg_color="orange")
        else:
            if not self.engine.is_paused:
                self.engine.is_paused = True
                self.start_btn.configure(text="Resume", fg_color="green")
            else:
                self.engine.is_paused = False
                self.start_btn.configure(text="Pause", fg_color="orange")

    def update_telemetry(self, power: int, cadence: int, speed: float, hr: int):
        self.power_val_lbl.configure(text=f"{power} W")
        self.cadence_lbl.configure(text=f"Cadence: {cadence} RPM")
        self.hr_lbl.configure(text=f"HR: {hr} BPM")

    def on_target_power_changed(self, target_watts: int):
        self.target_val_lbl.configure(text=f"{target_watts} W")
        # Send to trainer async or via event loop if needed
        # asyncio.run_coroutine_threadsafe(self.trainer.set_target_power(target_watts), asyncio.get_event_loop())

    def tick(self):
        if self.engine.is_running and not self.engine.is_paused:
            target = self.engine.tick()
            if target is not None:
                # Async set target power on trainer
                pass
            
            _, seg_elapsed, seg_rem = self.engine.get_current_segment_and_time()
            cur_min = self.engine.current_time // 60
            cur_sec = self.engine.current_time % 60
            tot_min = self.engine.total_duration // 60
            tot_sec = self.engine.total_duration % 60
            self.time_lbl.configure(text=f"Time: {cur_min:02d}:{cur_sec:02d} / {tot_min:02d}:{tot_sec:02d}")
