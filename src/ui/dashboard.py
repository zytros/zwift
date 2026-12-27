import customtkinter as ctk
from types import SimpleNamespace
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import patheffects
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.ticker import FuncFormatter
from typing import Callable, Optional
from src.workout.engine import WorkoutEngine, cadence_status
from src.workout.recorder import RideRecording
from src.workout.physics import DEFAULT_RIDER_KG, flat_road_speed
from src.ble.trainer import D500Trainer
from src.ble.click import B, MINUS, PLUS, Y
from src.ble.heart_rate import HeartRateMonitor
from src.ble import loop as ble_loop
from src.ui import theme as t


END_CONFIRM_MS = 3000
HR_AXIS_BPM = (40, 200)  # heart rate scale of the chart; the top grows if the rider goes above it

class DashboardView(ctk.CTkFrame):
    def __init__(self, master, engine: WorkoutEngine, trainer: D500Trainer, on_back_callback,
                 on_finish: Callable[[RideRecording], None], rider_kg: float = DEFAULT_RIDER_KG,
                 hrm: Optional[HeartRateMonitor] = None):
        super().__init__(master, fg_color=t.BG, corner_radius=0)
        self.engine = engine
        self.trainer = trainer
        self.hrm = hrm
        self.on_back_callback = on_back_callback
        self.on_finish = on_finish
        self.rider_kg = rider_kg
        self.recording = RideRecording(engine.workout.name, engine.ftp, simulated=trainer.simulation_mode)
        self._ended = False
        self._end_armed = False  # B pressed once; a second press within END_CONFIRM_MS ends the ride
        self.power_trace: list[tuple[int, int]] = []  # (workout second, watts)
        self.hr_trace: list[tuple[int, float]] = []  # (workout second, bpm); NaN = no reading, a gap in the line

        self.grid_columnconfigure(0, weight=1)
        # The two tile rows and the chart split the spare height equally.
        self.grid_rowconfigure((1, 2, 3), weight=1, uniform="rows")

        self._build_top_bar()
        self._build_hero_row()
        self._build_secondary_row()
        self._build_chart()
        self._build_controls()

        # Telemetry is read from the trainer in tick() on the Tk thread; BLE
        # notifications arrive on the BLE thread and must not touch widgets.
        self.engine.on_target_power_change = self.on_target_power_changed
        self.on_target_power_changed(self.engine.get_target_power())
        self.refresh()

    # --- Layout -------------------------------------------------------------------
    def _build_top_bar(self):
        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.grid(row=0, column=0, sticky="ew", padx=24, pady=(20, 12))
        bar.grid_columnconfigure(1, weight=1)

        t.button(bar, "←  Hub", self.leave, kind="ghost", width=90, height=36,
                 font=t.font(13, "bold")).grid(row=0, column=0, rowspan=2, sticky="w")

        titles = ctk.CTkFrame(bar, fg_color="transparent")
        titles.grid(row=0, column=1, sticky="w", padx=18)
        ctk.CTkLabel(titles, text=self.engine.workout.name, font=t.font(20, "bold"),
                     text_color=t.TEXT).pack(anchor="w")
        ctk.CTkLabel(titles, text=f"by {self.engine.workout.author}  ·  FTP {self.engine.ftp} W",
                     font=t.font(12), text_color=t.TEXT_MUTED).pack(anchor="w")

        right = ctk.CTkFrame(bar, fg_color="transparent")
        right.grid(row=0, column=2, sticky="e")
        self.trainer_pill = t.StatusPill(right)
        self.trainer_pill.pack(side="left", padx=(0, 18))
        clock = ctk.CTkFrame(right, fg_color="transparent")
        clock.pack(side="left")
        t.eyebrow(clock, "Elapsed").pack(anchor="e")
        self.time_lbl = ctk.CTkLabel(clock, text="00:00", font=t.font(36, "bold"), text_color=t.TEXT)
        self.time_lbl.pack(anchor="e")
        self.total_lbl = ctk.CTkLabel(clock, text="", font=t.font(28, "bold"), text_color=t.TEXT_MUTED)
        self.total_lbl.pack(anchor="e")

    def _build_hero_row(self):
        row = ctk.CTkFrame(self, fg_color="transparent")
        row.grid(row=1, column=0, sticky="nsew", padx=24, pady=6)
        row.grid_rowconfigure(0, weight=1)
        row.grid_columnconfigure((0, 1, 2), weight=1, uniform="hero")

        self.power_tile = t.StatTile(row, "Power", "W", value_size=96, sub_size=28)
        self.power_tile.grid(row=0, column=0, sticky="nsew", padx=(0, 8))

        # Interval card: name, countdown, progress, next segment
        interval = t.card(row)
        interval.grid(row=0, column=1, sticky="nsew", padx=8)
        t.eyebrow(interval, "Interval").pack(anchor="w", padx=18, pady=(14, 0))
        self.seg_name_lbl = ctk.CTkLabel(interval, text="", font=t.font(28, "bold"), text_color=t.TEXT)
        self.seg_name_lbl.pack(anchor="w", padx=18)
        self.seg_rem_lbl = ctk.CTkLabel(interval, text="--:--", font=t.font(72, "bold"), text_color=t.TEXT)
        self.seg_rem_lbl.pack(anchor="w", padx=18)
        self.seg_progress = ctk.CTkProgressBar(interval, height=8, corner_radius=4,
                                               fg_color=t.SURFACE_2, progress_color=t.ACCENT)
        self.seg_progress.set(0)
        self.seg_progress.pack(fill="x", padx=18, pady=(4, 6))
        self.next_lbl = ctk.CTkLabel(interval, text="", font=t.font(28, "bold"), text_color=t.TEXT_MUTED)
        self.next_lbl.pack(anchor="w", padx=18, pady=(0, 12))

        self.target_tile = t.StatTile(row, "Target · ERG", "W", value_size=96, sub_size=28, value_color=t.ACCENT)
        self.target_tile.grid(row=0, column=2, sticky="nsew", padx=(8, 0))

    def _build_secondary_row(self):
        row = ctk.CTkFrame(self, fg_color="transparent")
        row.grid(row=2, column=0, sticky="nsew", padx=24, pady=6)
        row.grid_rowconfigure(0, weight=1)
        row.grid_columnconfigure((0, 1, 2, 3), weight=1, uniform="sec")

        self.cadence_tile = t.StatTile(row, "Cadence", "rpm", value_size=64, sub_size=28)
        self.hr_tile = t.StatTile(row, "Heart rate", "bpm", value_size=64, sub_size=28, value_color=t.HR_COLOR)
        self.speed_tile = t.StatTile(row, "Speed", "km/h", value_size=64, sub_size=28)
        self.avg_tile = t.StatTile(row, "Avg power", "W", value_size=64, sub_size=28)
        for i, tile in enumerate((self.cadence_tile, self.hr_tile, self.speed_tile, self.avg_tile)):
            tile.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 8, 0 if i == 3 else 8))

    def _build_chart(self):
        chart_card = t.card(self)
        chart_card.grid(row=3, column=0, sticky="nsew", padx=24, pady=6)

        self.fig, self.ax = plt.subplots(figsize=(8, 1.5), dpi=100, layout="constrained")
        self.canvas = FigureCanvasTkAgg(self.fig, master=chart_card)
        widget = self.canvas.get_tk_widget()
        widget.configure(bg=t.SURFACE, highlightthickness=0)
        widget.pack(fill="both", expand=True, padx=14, pady=10)
        # On first map matplotlib applies the screen DPI ratio *after* sizing the
        # figure to the widget, leaving the figure larger than the widget and its
        # x-axis labels clipped. Re-fit once that has happened.
        widget.bind("<Map>", lambda _e: self.after_idle(self._fit_chart), add="+")
        self._cursor = None
        self._done_span = None
        self._trace_line = None
        self._hr_line = None
        self.hr_ax = self.ax.twinx()  # bpm scale on the right, sharing the time axis
        self.plot_workout_profile()

    def _build_controls(self):
        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.grid(row=4, column=0, sticky="ew", padx=24, pady=(6, 20))
        bar.grid_columnconfigure(1, weight=1)

        self.start_btn = t.button(bar, "Start", self.toggle_start_pause, kind="success",
                                  width=170, height=50, font=t.font(16, "bold"))
        self.start_btn.grid(row=0, column=0, sticky="w")
        self.default_focus = self.start_btn

        middle = ctk.CTkFrame(bar, fg_color="transparent")
        middle.grid(row=0, column=1, sticky="w", padx=12)
        self.skip_btn = t.button(middle, "Skip interval  →", self.engine.skip_segment, kind="ghost",
                                 width=150, height=50)
        self.skip_btn.pack(side="left")
        self.end_btn = t.button(middle, "End ride", self.end_ride, kind="ghost", width=120, height=50,
                                text_color=t.DANGER)
        self.end_btn.pack(side="left", padx=(12, 0))

        self.rec_lbl = ctk.CTkLabel(middle, text="", font=t.font(14, "bold"), text_color=t.DANGER)
        self.rec_lbl.pack(side="left", padx=(16, 0))

        intensity = t.card(bar, corner_radius=14)
        intensity.grid(row=0, column=2, sticky="e")
        t.button(intensity, "−", lambda: self.adjust_intensity(-0.05), kind="subtle",
                 width=44, height=40, font=t.font(20, "bold")).pack(side="left", padx=(6, 0), pady=5)
        box = ctk.CTkFrame(intensity, fg_color="transparent")
        box.pack(side="left", padx=14)
        t.eyebrow(box, "Intensity").pack()
        self.intensity_lbl = ctk.CTkLabel(box, text="100%", font=t.font(18, "bold"), text_color=t.TEXT)
        self.intensity_lbl.pack()
        t.button(intensity, "+", lambda: self.adjust_intensity(0.05), kind="subtle",
                 width=44, height=40, font=t.font(20, "bold")).pack(side="left", padx=(0, 6), pady=5)

    # --- Chart ----------------------------------------------------------------------
    def _fit_chart(self):
        widget = self.canvas.get_tk_widget()
        if widget.winfo_exists() and widget.winfo_width() > 1:
            self.canvas.resize(SimpleNamespace(width=widget.winfo_width(), height=widget.winfo_height()))

    def plot_workout_profile(self):
        ax = self.ax
        ax.clear()
        self.fig.patch.set_facecolor(t.SURFACE)
        ax.set_facecolor(t.SURFACE)
        for side in ("top", "right", "left"):
            ax.spines[side].set_visible(False)
        ax.spines["bottom"].set_color(t.BORDER)
        ax.tick_params(colors=t.TEXT_MUTED, labelsize=9, length=0)
        ax.grid(axis="y", color=t.BORDER, linewidth=0.8)
        ax.set_axisbelow(True)
        ax.xaxis.set_major_formatter(FuncFormatter(lambda x, _: t.fmt_time(x)))

        ftp = self.engine.ftp
        start = 0
        peak = 0.0
        for seg in self.engine.workout.segments:
            # Draw ramps as thin steps so each slice gets its own zone colour.
            steps = max(1, min(40, seg.duration // 15)) if seg.power_low != seg.power_high else 1
            step = seg.duration / steps
            for i in range(steps):
                frac = seg.power_low + (seg.power_high - seg.power_low) * ((i + 0.5) / steps)
                x0 = start + i * step
                ax.fill_between([x0, x0 + step], 0, frac * ftp, color=t.zone_for(frac)[2],
                                linewidth=0, alpha=0.9)
                peak = max(peak, frac)
            start += seg.duration

        total = max(1, self.engine.total_duration)
        ax.set_xlim(0, total)
        ax.set_ylim(0, max(peak * ftp, ftp) * 1.15)
        ax.axhline(ftp, color=t.TEXT_DIM, linewidth=1, linestyle=(0, (4, 4)))
        ax.text(total, ftp, " FTP", color=t.TEXT_DIM, fontsize=8, va="center", ha="left", clip_on=False)

        self._done_span = ax.axvspan(0, 0, color=t.BG, alpha=0.55, linewidth=0)
        self._cursor = ax.axvline(0, color=t.TEXT, linewidth=2)
        (self._trace_line,) = ax.plot([], [], color=t.TEXT, linewidth=1.4)
        self._style_hr_axis()
        self.canvas.draw_idle()

    def _style_hr_axis(self):
        ax = self.hr_ax
        for spine in ax.spines.values():
            spine.set_visible(False)
        # The padding leaves room for the FTP label next to the plot.
        ax.tick_params(axis="y", colors=t.HR_COLOR, labelsize=9, length=0, pad=28)
        ax.set_ylim(*HR_AXIS_BPM)
        ax.set_yticks([80, 120, 160, 200])
        ax.yaxis.set_major_formatter(FuncFormatter(lambda y, _: f"{y:.0f} bpm" if y == 200 else f"{y:.0f}"))
        # The dark outline keeps the line readable over the red and orange zones.
        (self._hr_line,) = ax.plot([], [], color=t.HR_COLOR, linewidth=1.8, path_effects=[
            patheffects.Stroke(linewidth=3.6, foreground=t.BG), patheffects.Normal()])
        ax.set_visible(False)  # shown once there is a reading

    def _update_chart_progress(self):
        now = self.engine.current_time
        # Riding on past the plan: stretch the x-axis so the cursor and trace stay in view.
        self.ax.set_xlim(0, max(1, self.engine.total_duration, now))
        self._cursor.set_xdata([now, now])
        if hasattr(self._done_span, "set_width"):  # matplotlib >= 3.9 returns a Rectangle
            self._done_span.set_width(now)
        else:  # older versions return a Polygon
            self._done_span.set_xy([[0, 0], [0, 1], [now, 1], [now, 0]])
        if self.power_trace:
            xs, ys = zip(*self.power_trace)
            self._trace_line.set_data(xs, ys)
        bpms = [bpm for _, bpm in self.hr_trace if bpm == bpm]  # NaN != NaN
        if bpms:
            self._hr_line.set_data(*zip(*self.hr_trace))
            self.hr_ax.set_ylim(HR_AXIS_BPM[0], max(HR_AXIS_BPM[1], max(bpms) + 5))
            self.hr_ax.set_visible(True)
        self.canvas.draw_idle()

    # --- Actions --------------------------------------------------------------------
    def toggle_start_pause(self):
        if not self.engine.is_running:
            self.engine.is_running = True
            self.engine.is_paused = False
        else:
            self.engine.is_paused = not self.engine.is_paused
        self._refresh_start_button()

    def _refresh_start_button(self):
        if self.engine.is_running and not self.engine.is_paused:
            self.start_btn.configure(text="Pause", fg_color=t.WARNING, hover_color=t.WARNING_HOVER)
        else:
            label = "Resume" if self.engine.is_running else "Start"
            self.start_btn.configure(text=label, fg_color=t.SUCCESS, hover_color=t.SUCCESS_HOVER)

    def adjust_intensity(self, delta: float):
        self.engine.adjust_intensity(delta)
        self.intensity_lbl.configure(text=f"{round(self.engine.intensity_bias * 100)}%")
        if self.engine.is_running:
            target = self.engine.get_target_power()
            self.on_target_power_changed(target)
            ble_loop.submit(self.trainer.set_target_power(target))

    def handle_button(self, button: str):
        """A Zwift Click shortcut (A and the arrows are handled by the app's focus navigation).

        B has to be pressed twice, so a stray press can't end the ride.
        """
        if button == PLUS:
            self.adjust_intensity(0.05)
        elif button == MINUS:
            self.adjust_intensity(-0.05)
        elif button == Y:
            self.engine.skip_segment()
        elif button == B:
            if self._end_armed:
                self.leave()
            else:
                self._end_armed = True
                self.end_btn.configure(text="Press B again")
                self.after(END_CONFIRM_MS, self._disarm_end)

    def handle_remote(self, command: str):
        """A ride button pressed on the phone remote (the page asks for End ride twice itself)."""
        if command == "start_pause":
            self.toggle_start_pause()
        elif command == "plus":
            self.adjust_intensity(0.05)
        elif command == "minus":
            self.adjust_intensity(-0.05)
        elif command == "skip":
            self.engine.skip_segment()
            self.refresh()
        elif command == "end":
            self.leave()

    def remote_state(self) -> dict:
        """What the phone remote shows, as plain JSON-ready values."""
        e = self.engine
        power, cadence, hr = self.trainer.power, self.trainer.cadence, self.heart_rate()
        target = e.get_target_power()
        power_sub, power_color = self._power_text(power)
        target_sub, target_color = self._target_text(target)
        cadence_sub, cadence_color = self._cadence_text(cadence)
        interval = self._interval()
        return {
            "workout": e.workout.name,
            "status": "paused" if e.is_running and e.is_paused else "riding" if e.is_running else "ready",
            "elapsed": t.fmt_time(e.current_time),
            "total": self._total_text(),
            "power": power, "power_sub": power_sub, "power_color": power_color,
            "target": target, "target_sub": target_sub, "target_color": target_color,
            "cadence": cadence, "cadence_sub": cadence_sub, "cadence_color": cadence_color,
            "hr": hr,
            "intensity": round(e.intensity_bias * 100),
            "segment": interval["name"], "segment_left": interval["left"],
            "segment_progress": round(interval["progress"], 3), "segment_color": interval["color"],
            "next": interval["next"],
        }

    def _disarm_end(self):
        if not self.winfo_exists():  # the ride already ended and the screen is gone
            return
        self._end_armed = False
        self.end_btn.configure(text="End ride")

    # --- Updates --------------------------------------------------------------------
    # Text and colours shown for each value, shared by the screen and the phone remote.
    def _power_text(self, power: int) -> tuple[str, str]:
        if not power:
            return "Start pedalling", t.TEXT
        frac = power / self.engine.ftp if self.engine.ftp else 0
        zone, _, color = t.zone_for(frac)
        return f"Z{zone}  ·  {round(frac * 100)}% FTP", color

    def _target_text(self, target_watts: int) -> tuple[str, str]:
        frac = target_watts / self.engine.ftp if self.engine.ftp else 0
        zone, _, color = t.zone_for(frac)
        return f"Z{zone}  ·  {round(frac * 100)}% FTP", color

    def _cadence_text(self, cadence: int) -> tuple[str, str]:
        target = self.engine.get_target_cadence()
        status = cadence_status(cadence, target)
        if not target:
            return "No target", t.TEXT
        if status is None:
            return f"Target {target}", t.TEXT
        if status == "on":
            return f"Target {target}  ✓", t.SUCCESS
        arrow = "↑" if status == "low" else "↓"  # which way to change cadence
        return f"Target {target}  {arrow}", t.WARNING

    def _total_text(self) -> str:
        e = self.engine
        if e.is_overtime:
            extra = f"+{t.fmt_time(e.current_time - e.total_duration)} extra"
        else:
            extra = f"{t.fmt_time(e.total_duration - e.current_time)} left"
        return f"/ {t.fmt_time(e.total_duration)}  ·  {extra}"

    def _interval(self) -> dict:
        """The current interval: name, time left, progress (0-1), colour and what comes next."""
        e = self.engine
        seg, seg_elapsed, seg_rem = e.get_current_segment_and_time()
        if not seg:
            # Workout done: the ride carries on until End ride is pressed.
            return dict(name="Workout complete · free ride",
                        left=f"+{t.fmt_time(max(0, e.current_time - e.total_duration))}", progress=1,
                        color=t.zone_for(e.get_target_power() / e.ftp if e.ftp else 0)[2],
                        next="End ride when done")
        segs = e.workout.segments
        idx = e.current_segment_index()
        if idx + 1 < len(segs):
            nxt = segs[idx + 1]
            # Kept short so it fits the tile at 28 pt; cadence shows once the block starts.
            m, sec = divmod(nxt.duration, 60)
            next_text = f"Next  {round(nxt.power_low * e.ftp)} W  ·  {m}:{sec:02d}"
        else:
            next_text = "Last interval"
        return dict(name=seg.name, left=t.fmt_time(seg_rem),
                    progress=seg_elapsed / seg.duration if seg.duration else 0,
                    color=t.zone_for(seg.power_low)[2], next=next_text)

    def update_telemetry(self, power: int, cadence: int, speed: float, hr: int):
        sub, color = self._power_text(power)
        self.power_tile.set(power, sub=sub, color=color)
        sub, color = self._cadence_text(cadence)
        self.cadence_tile.set(cadence or "--", sub=sub, color=color)
        self.hr_tile.set(hr or "--")
        self.speed_tile.set(f"{speed:.1f}" if speed else "--")

    def on_target_power_changed(self, target_watts: int):
        sub, color = self._target_text(target_watts)
        self.target_tile.set(target_watts, sub=sub, color=color)

    def refresh(self):
        """Redraw everything derived from engine state (time, interval, chart)."""
        e = self.engine
        self.time_lbl.configure(text=t.fmt_time(e.current_time))
        self.total_lbl.configure(text=self._total_text())

        interval = self._interval()
        self.seg_name_lbl.configure(text=interval["name"])
        self.seg_rem_lbl.configure(text=interval["left"])
        self.seg_progress.set(interval["progress"])
        self.seg_progress.configure(progress_color=interval["color"])
        self.next_lbl.configure(text=interval["next"])

        if self.power_trace:
            avg = round(sum(p for _, p in self.power_trace) / len(self.power_trace))
            self.avg_tile.set(avg)

        if self.trainer.simulation_mode:
            self.trainer_pill.set("Simulation", t.ACCENT)
        elif self.trainer.is_connected:
            self.trainer_pill.set("Trainer connected", t.SUCCESS)
        else:
            self.trainer_pill.set("Trainer offline", t.DANGER)

        self._update_chart_progress()

    def tick(self):
        # The target in force for the second about to be ridden, before the engine moves on.
        ridden_target = self.engine.get_target_power()
        if self.engine.is_running and not self.engine.is_paused:
            target = self.engine.tick()
            if target is not None:
                ble_loop.submit(self.trainer.set_target_power(target))

        self.trainer.update_simulation(self.engine.is_running, self.engine.is_paused)
        # Speed is virtual (flat road from power), not the trainer's wheel speed, which
        # in ERG mode follows gear and cadence rather than effort.
        speed = flat_road_speed(self.trainer.power, self.rider_kg)
        hr = self.heart_rate()
        self.update_telemetry(self.trainer.power, self.trainer.cadence, speed, hr)

        if self.engine.is_running and not self.engine.is_paused:
            self.power_trace.append((self.engine.current_time, self.trainer.power))
            self.hr_trace.append((self.engine.current_time, hr or float("nan")))
            # The engine has already advanced; the second just ridden is current_time - 1.
            idx = self.engine.current_segment_index(at=self.engine.current_time - 1)
            self.recording.add_sample(self.trainer.power, self.trainer.cadence, hr,
                                      speed, target=ridden_target,
                                      # Riding on after the workout is its own lap.
                                      block=idx if idx is not None else len(self.engine.workout.segments))

        recording_now = self.engine.is_running and not self.engine.is_paused
        self.rec_lbl.configure(text="●  REC" if recording_now else ("Paused" if self.recording.samples else ""))

        self.refresh()

    def heart_rate(self) -> int:
        """bpm from the chest strap when one is connected, else from the trainer (or simulation)."""
        if self.hrm is not None and self.hrm.is_connected:
            return self.hrm.heart_rate
        return self.trainer.heart_rate

    def end_ride(self):
        """Stop the session and hand the recording to the summary screen."""
        if self._ended:
            return
        if not self.recording.samples:
            self.leave()
            return
        self._ended = True
        self.engine.is_running = False
        self.on_finish(self.recording)

    def leave(self):
        # Never drop a ride that has data: leaving mid-ride ends it and shows the summary.
        if self.recording.samples and not self._ended:
            self.end_ride()
        elif not self._ended:
            self._ended = True
            self.on_back_callback()

    def destroy(self):
        plt.close(self.fig)
        super().destroy()
