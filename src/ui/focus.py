"""Console-style navigation: the controller's arrows move a highlight between
the buttons on screen and A presses the highlighted one.

Buttons are found by walking the current screen's widgets, so screens need no
changes to take part. A screen can set `default_focus` to the button the
highlight starts on; otherwise it starts on the top-left button.
"""
from typing import List, Optional, Sequence, Tuple
import customtkinter as ctk
from src.ui import theme as t

Rect = Tuple[float, float, float, float]  # left, top, width, height

# How much sideways offset counts against a candidate, relative to distance
# along the arrow's direction. Higher keeps movement in straight lines.
SIDEWAYS_WEIGHT = 3.0
RING_WIDTH = 3


def pick(current: Rect, candidates: Sequence[Rect], direction: str) -> Optional[int]:
    """Index of the candidate the arrow moves to from `current`, or None."""
    cx, cy = current[0] + current[2] / 2, current[1] + current[3] / 2
    best, best_score = None, float("inf")
    for i, (x, y, w, h) in enumerate(candidates):
        dx, dy = x + w / 2 - cx, y + h / 2 - cy
        along, sideways = {"right": (dx, dy), "left": (-dx, dy),
                           "down": (dy, dx), "up": (-dy, dx)}[direction]
        # Only buttons within 45° of the arrow count, so "right" never jumps upwards.
        if along <= 1 or abs(sideways) > along:
            continue
        score = along + SIDEWAYS_WEIGHT * abs(sideways)
        if score < best_score:
            best, best_score = i, score
    return best


def _rect(widget) -> Rect:
    return (widget.winfo_rootx(), widget.winfo_rooty(), widget.winfo_width(), widget.winfo_height())


class FocusNavigator:
    def __init__(self):
        self.focused: Optional[ctk.CTkButton] = None
        self._saved_border: Tuple[int, str] = (0, "")

    def buttons(self, view) -> List[ctk.CTkButton]:
        """Buttons on the screen that can be pressed right now, top-left first."""
        found = []
        stack = [view]
        while stack:
            widget = stack.pop()
            if isinstance(widget, ctk.CTkButton):
                if widget.winfo_viewable() and widget.cget("state") != "disabled":
                    found.append(widget)
            else:
                stack.extend(widget.winfo_children())
        return sorted(found, key=lambda b: (b.winfo_rooty(), b.winfo_rootx()))

    def _valid(self, view) -> Optional[ctk.CTkButton]:
        b = self.focused
        if b is not None and b.winfo_exists() and b.winfo_viewable() and b.cget("state") != "disabled" \
                and str(b).startswith(str(view) + "."):
            return b
        return None

    def _start(self, view) -> Optional[ctk.CTkButton]:
        default = getattr(view, "default_focus", None)
        if default is not None and default.winfo_exists() and default.winfo_viewable() \
                and default.cget("state") != "disabled":
            return default
        buttons = self.buttons(view)
        return buttons[0] if buttons else None

    def move(self, view, direction: str):
        current = self._valid(view)
        if current is None:
            # First arrow press on this screen: just show where the highlight is.
            self._set(self._start(view))
            return
        others = [b for b in self.buttons(view) if b is not current]
        i = pick(_rect(current), [_rect(b) for b in others], direction)
        if i is not None:
            self._set(others[i])

    def activate(self, view):
        button = self._valid(view) or self._start(view)
        if button is not None:
            self._set(button)
            button.invoke()

    def _set(self, button: Optional[ctk.CTkButton]):
        old = self.focused
        if old is not None and old is not button and old.winfo_exists():
            old.configure(border_width=self._saved_border[0], border_color=self._saved_border[1])
        if button is not None and button is not old:
            self._saved_border = (button.cget("border_width"), button.cget("border_color"))
            button.configure(border_width=RING_WIDTH, border_color=t.FOCUS_RING)
        self.focused = button
