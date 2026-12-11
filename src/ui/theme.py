"""Shared visual language: colours, fonts, power zones and small reusable widgets."""
import sys
import tkinter.font as tkfont
from typing import Optional
import customtkinter as ctk

# --- Palette (dark HUD) -------------------------------------------------------
BG = "#0b0d12"          # window background
SURFACE = "#141821"     # cards
SURFACE_2 = "#1c212c"   # raised elements inside cards
BORDER = "#262c38"
TEXT = "#f2f4f8"
TEXT_MUTED = "#8a93a6"
TEXT_DIM = "#5b6475"

ACCENT = "#00c2ff"      # primary action
ACCENT_HOVER = "#00a3d6"
SUCCESS = "#22c55e"
SUCCESS_HOVER = "#16a34a"
# Dark label colours for text on the accent and success buttons.
ON_ACCENT = "#04121a"
ON_SUCCESS = "#04150a"
# Ring around the button the controller's arrows have selected.
FOCUS_RING = "#ffffff"
WARNING = "#f59e0b"
WARNING_HOVER = "#d97706"
DANGER = "#ef4444"
HR_COLOR = "#ff4d6d"

# --- Power zones (% of FTP, Coggan-style 6 zones) -------------------------------
ZONES = [
    # (upper bound as fraction of FTP, label, colour)
    (0.60, "Z1 Recovery", "#7b8494"),
    (0.76, "Z2 Endurance", "#3b82f6"),
    (0.90, "Z3 Tempo", "#22c55e"),
    (1.05, "Z4 Threshold", "#facc15"),
    (1.19, "Z5 VO2max", "#f97316"),
    (float("inf"), "Z6 Anaerobic", "#ef4444"),
]


def mix(color: str, other: str, amount: float) -> str:
    """Blend two #rrggbb colours; amount=0 gives color, 1 gives other."""
    a = [int(color[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(other[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * amount):02x}" for x, y in zip(a, b))


def zone_for(fraction: float) -> tuple[int, str, str]:
    """Return (zone number, label, colour) for a power expressed as fraction of FTP."""
    for i, (upper, label, color) in enumerate(ZONES, start=1):
        if fraction < upper:
            return i, label, color
    return len(ZONES), ZONES[-1][1], ZONES[-1][2]


# --- Fonts ----------------------------------------------------------------------
_PREFERRED = ["Inter", "Segoe UI", "SF Pro Display", "Roboto", "Ubuntu Sans", "Ubuntu", "Noto Sans", "DejaVu Sans"]
_family: Optional[str] = None


def family() -> str:
    """First installed font from the preferred list (needs a Tk root to exist)."""
    global _family
    if _family is None:
        installed = set(tkfont.families())
        _family = next((f for f in _PREFERRED if f in installed), "TkDefaultFont")
    return _family


def font(size: int, weight: str = "normal") -> ctk.CTkFont:
    return ctk.CTkFont(family=family(), size=size, weight=weight)


def configure_rendering() -> None:
    """Pick how CustomTkinter draws rounded corners (call once a Tk root exists).

    CustomTkinter's default on Linux draws corners with a bundled shapes font.
    Without Xft (e.g. the default conda `tk`) that font cannot load and corners
    come out notched; even with Xft the right-hand corners are clipped. Canvas
    circles give even, round corners on X11.
    """
    from customtkinter.windows.widgets.core_rendering import DrawEngine
    if sys.platform.startswith("linux"):
        DrawEngine.preferred_drawing_method = "circle_shapes"


def fmt_time(seconds: int) -> str:
    seconds = max(0, int(seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


# --- Widgets --------------------------------------------------------------------
def card(master, **kw) -> ctk.CTkFrame:
    opts = dict(fg_color=SURFACE, corner_radius=18, border_width=1, border_color=BORDER)
    opts.update(kw)
    return ctk.CTkFrame(master, **opts)


def button(master, text, command, kind: str = "primary", **kw) -> ctk.CTkButton:
    styles = {
        "primary": dict(fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color=ON_ACCENT),
        "success": dict(fg_color=SUCCESS, hover_color=SUCCESS_HOVER, text_color=ON_SUCCESS),
        "warning": dict(fg_color=WARNING, hover_color=WARNING_HOVER, text_color="#1a1204"),
        "ghost": dict(fg_color="transparent", hover_color=SURFACE_2, text_color=TEXT,
                      border_width=1, border_color=BORDER),
        "subtle": dict(fg_color=SURFACE_2, hover_color=BORDER, text_color=TEXT),
    }
    opts = dict(corner_radius=12, height=42, font=font(14, "bold"))
    opts.update(styles[kind])
    opts.update(kw)
    return ctk.CTkButton(master, text=text, command=command, **opts)


def eyebrow(master, text: str, **kw) -> ctk.CTkLabel:
    """Small uppercase caption above a value."""
    return ctk.CTkLabel(master, text=text.upper(), font=font(11, "bold"), text_color=TEXT_MUTED, **kw)


class StatTile(ctk.CTkFrame):
    """A caption, a big number and a unit, with an optional sub-line."""

    def __init__(self, master, caption: str, unit: str = "", value_size: int = 40,
                 value_color: str = TEXT, sub_size: int = 12, **kw):
        super().__init__(master, fg_color=SURFACE, corner_radius=18, border_width=1, border_color=BORDER, **kw)
        eyebrow(self, caption).pack(anchor="w", padx=18, pady=(14, 0))
        # The body takes the leftover height and centres the value in it, so
        # tiles stretched to match a taller neighbour still look balanced.
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(expand=True, fill="x")
        row = ctk.CTkFrame(body, fg_color="transparent")
        row.pack(anchor="w", padx=18)
        self.value = ctk.CTkLabel(row, text="--", font=font(value_size, "bold"), text_color=value_color)
        self.value.pack(side="left")
        self.unit = ctk.CTkLabel(row, text=unit, font=font(max(12, value_size // 3), "bold"), text_color=TEXT_MUTED)
        self.unit.pack(side="left", padx=(6, 0), pady=(value_size // 3, 0))
        self.sub = ctk.CTkLabel(body, text="", font=font(sub_size, "bold"), text_color=TEXT_MUTED)
        self.sub.pack(anchor="w", padx=18, pady=(0, 12))

    def set(self, value, sub: Optional[str] = None, color: Optional[str] = None):
        self.value.configure(text=str(value))
        if color:
            self.value.configure(text_color=color)
        if sub is not None:
            self.sub.configure(text=sub)


class StatusPill(ctk.CTkFrame):
    """A rounded "● label" badge used for device connection state."""

    def __init__(self, master, text: str = "", color: str = TEXT_DIM, **kw):
        super().__init__(master, fg_color=SURFACE_2, corner_radius=999, **kw)
        self.dot = ctk.CTkLabel(self, text="●", font=font(12), text_color=color)
        self.dot.pack(side="left", padx=(12, 4), pady=4)
        self.label = ctk.CTkLabel(self, text=text, font=font(12, "bold"), text_color=TEXT)
        self.label.pack(side="left", padx=(0, 12), pady=4)

    def set(self, text: str, color: str):
        self.dot.configure(text_color=color)
        self.label.configure(text=text)
