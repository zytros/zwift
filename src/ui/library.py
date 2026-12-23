from typing import Callable, Optional
import customtkinter as ctk
from src.workout.model import Workout
from src.workout.library import DURATIONS_MIN, library, intensity_factor, per_second_targets, training_stress
from src.ble.click import B
from src.ui import theme as t
from src.ui.profile import ProfileStrip

LEVEL_COLORS = {"Easy": t.zone_for(0.65)[2], "Moderate": t.zone_for(0.88)[2], "Hard": t.zone_for(1.1)[2]}


class LibraryView(ctk.CTkFrame):
    """Premade workouts by length: pick a length, then one of its workouts to ride."""

    def __init__(self, master, ftp: int, on_select: Callable[[Workout], None], on_back: Callable[[], None],
                 minutes: int = 30):
        super().__init__(master, fg_color=t.BG, corner_radius=0)
        self.ftp = ftp
        self.on_select = on_select
        self.on_back = on_back
        self.minutes = minutes if minutes in DURATIONS_MIN else DURATIONS_MIN[0]
        self.tabs: dict[int, ctk.CTkButton] = {}
        self.cards_frame: Optional[ctk.CTkFrame] = None

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)
        self._build_top_bar()
        self._build_tabs()
        self.show_length(self.minutes)

    def handle_button(self, button: str):
        """A Zwift Click press: B goes back to the Hub."""
        if button == B:
            self.on_back()

    # --- Layout -------------------------------------------------------------------
    def _build_top_bar(self):
        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.grid(row=0, column=0, sticky="ew", padx=36, pady=(28, 12))
        t.button(bar, "←  Hub", self.on_back, kind="ghost", width=90, height=36,
                 font=t.font(13, "bold")).pack(side="left", anchor="n")
        titles = ctk.CTkFrame(bar, fg_color="transparent")
        titles.pack(side="left", padx=18)
        ctk.CTkLabel(titles, text="Workout library", font=t.font(28, "bold"), text_color=t.TEXT).pack(anchor="w")
        ctk.CTkLabel(titles, text=f"Pick a length, then a workout. Targets are set from your FTP ({self.ftp} W).",
                     font=t.font(13), text_color=t.TEXT_MUTED).pack(anchor="w")

    def _build_tabs(self):
        row = ctk.CTkFrame(self, fg_color="transparent")
        row.grid(row=1, column=0, sticky="w", padx=36, pady=(4, 12))
        for m in DURATIONS_MIN:
            btn = t.button(row, f"{m} min", lambda m=m: self.show_length(m), kind="ghost", width=110, height=44)
            btn.pack(side="left", padx=(0, 10))
            self.tabs[m] = btn

    def show_length(self, minutes: int):
        self.minutes = minutes
        for m, btn in self.tabs.items():
            if m == minutes:
                btn.configure(fg_color=t.ACCENT, hover_color=t.ACCENT_HOVER, text_color=t.ON_ACCENT)
            else:
                btn.configure(fg_color="transparent", hover_color=t.SURFACE_2, text_color=t.TEXT)
        self.default_focus = self.tabs[minutes]

        if self.cards_frame is not None:
            self.cards_frame.destroy()
        self.cards_frame = frame = ctk.CTkFrame(self, fg_color="transparent")
        frame.grid(row=2, column=0, sticky="nsew", padx=36, pady=(0, 32))
        frame.grid_rowconfigure(0, weight=1)
        entries = library(minutes)
        frame.grid_columnconfigure(tuple(range(len(entries))), weight=1, uniform="lib")
        for i, entry in enumerate(entries):
            self._workout_card(frame, entry.level, entry.workout).grid(
                row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 8, 0 if i == len(entries) - 1 else 8))

    def _workout_card(self, master, level: str, workout: Workout) -> ctk.CTkFrame:
        card = t.card(master)
        card.grid_columnconfigure(0, weight=1)
        card.grid_rowconfigure(5, weight=1)

        ctk.CTkLabel(card, text=level.upper(), font=t.font(11, "bold"), text_color=LEVEL_COLORS[level]
                     ).grid(row=0, column=0, sticky="w", padx=20, pady=(18, 0))
        ctk.CTkLabel(card, text=workout.name, font=t.font(20, "bold"), text_color=t.TEXT
                     ).grid(row=1, column=0, sticky="w", padx=20)
        if_ = intensity_factor(workout)
        meta = (f"{t.fmt_time(workout.total_duration)}  ·  {len(workout.segments)} blocks  ·  "
                f"IF {if_:.2f}  ·  TSS {training_stress(workout)}")
        ctk.CTkLabel(card, text=meta, font=t.font(12), text_color=t.TEXT_MUTED
                     ).grid(row=2, column=0, sticky="w", padx=20)

        desc = ctk.CTkLabel(card, text=workout.description, font=t.font(13), text_color=t.TEXT,
                            justify="left", anchor="w", wraplength=300)
        desc.grid(row=3, column=0, sticky="ew", padx=20, pady=(10, 0))
        # Wrap the description to the card's width as the window resizes. The event width
        # is in screen pixels; CustomTkinter scales wraplength itself.
        card.bind("<Configure>", lambda e, d=desc: d.configure(
            wraplength=max(120, e.width / card._get_widget_scaling() - 40)), add="+")

        strip = ProfileStrip(card, workout, height=150)
        strip.grid(row=4, column=0, sticky="ew", padx=20, pady=(14, 14))

        self._time_in_zones(card, workout).grid(row=5, column=0, sticky="new", padx=20)

        t.button(card, "Ride this workout", lambda w=workout: self.on_select(w), kind="success", height=46,
                 font=t.font(15, "bold")).grid(row=6, column=0, sticky="ew", padx=20, pady=(12, 20))
        return card

    def _time_in_zones(self, master, workout: Workout) -> ctk.CTkFrame:
        """Minutes planned in each power zone, as zone-coloured bars."""
        seconds = [0] * len(t.ZONES)
        for frac in per_second_targets(workout):
            seconds[t.zone_for(frac)[0] - 1] += 1
        total = max(1, sum(seconds))

        box = ctk.CTkFrame(master, fg_color="transparent")
        box.grid_columnconfigure(1, weight=1)
        t.eyebrow(box, "Time in zone").grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 4))
        for i, ((_, label, color), secs) in enumerate(zip(t.ZONES, seconds), start=1):
            ctk.CTkLabel(box, text=label.split()[0], font=t.font(12, "bold"), text_color=t.TEXT_MUTED,
                         width=28, anchor="w").grid(row=i, column=0, sticky="w")
            # An empty bar still draws a rounded stub, so hide its colour when there's no time.
            bar = ctk.CTkProgressBar(box, height=8, corner_radius=4, fg_color=t.SURFACE_2,
                                     progress_color=color if secs else t.SURFACE_2)
            bar.set(secs / total)
            bar.grid(row=i, column=1, sticky="ew", padx=10, pady=3)
            minutes = round(secs / 60)
            text = "–" if not secs else (f"{minutes} min" if minutes else "<1 min")
            ctk.CTkLabel(box, text=text, font=t.font(12), text_color=t.TEXT_MUTED,
                         width=50, anchor="e").grid(row=i, column=2, sticky="e")
        return box
