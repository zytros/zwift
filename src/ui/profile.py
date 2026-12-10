from typing import Callable, Optional
import customtkinter as ctk
from src.workout.model import Workout
from src.ui import theme as t


class ProfileStrip(ctk.CTkCanvas):
    """Zone-coloured bar chart of a workout, drawn on a plain Tk canvas.

    Optionally highlights one segment and reports clicks with on_select(index).
    """

    def __init__(self, master, workout: Workout, height: int = 90,
                 on_select: Optional[Callable[[int], None]] = None, bg: str = t.SURFACE):
        super().__init__(master, height=height, bg=bg, highlightthickness=0)
        self.workout = workout
        self.selected: Optional[int] = None
        self.on_select = on_select
        self._spans: list[tuple[float, float]] = []  # x range of each segment
        self.bind("<Configure>", lambda _e: self.redraw())
        if on_select:
            self.bind("<Button-1>", self._click)
            self.configure(cursor="hand2")

    def set_workout(self, workout: Workout, selected: Optional[int] = None):
        self.workout = workout
        self.selected = selected
        self.redraw()

    def _click(self, event):
        for i, (x0, x1) in enumerate(self._spans):
            if x0 <= event.x < x1:
                self.on_select(i)
                return

    def redraw(self):
        self.delete("all")
        self._spans = []
        w, h = self.winfo_width(), self.winfo_height()
        total = self.workout.total_duration
        if total <= 0 or w <= 1:
            self.create_text(w / 2, h / 2, text="Add a block to start designing", fill=t.TEXT_DIM,
                             font=t.font(13))
            return
        top_pad = 6
        peak = max(max(s.power_low, s.power_high) for s in self.workout.segments)
        scale = (h - top_pad) / max(peak, 1.0)
        x = 0.0
        for idx, seg in enumerate(self.workout.segments):
            seg_w = seg.duration / total * w
            dimmed = self.selected is not None and idx != self.selected
            steps = max(1, int(seg_w // 6)) if seg.power_low != seg.power_high else 1
            for i in range(steps):
                frac = seg.power_low + (seg.power_high - seg.power_low) * ((i + 0.5) / steps)
                x0 = x + i * seg_w / steps
                x1 = x0 + seg_w / steps
                color = t.zone_for(frac)[2]
                if dimmed:
                    color = t.mix(color, self["bg"], 0.55)
                self.create_rectangle(x0, h - frac * scale, x1 + 0.5, h, width=0, fill=color)
            # A thin gap between segments keeps neighbouring blocks readable.
            if idx and seg_w > 3:
                self.create_line(x, 0, x, h, fill=self["bg"])
            self._spans.append((x, x + seg_w))
            x += seg_w

        if self.selected is not None and self.selected < len(self._spans):
            x0, x1 = self._spans[self.selected]
            self.create_rectangle(x0 + 1, 1, x1 - 1, h - 1, outline=t.ACCENT, width=2)

        ftp_y = h - scale
        self.create_line(0, ftp_y, w, ftp_y, fill=t.TEXT_DIM, dash=(4, 4))
