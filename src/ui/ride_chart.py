"""The ride chart: the workout's target power as zone-coloured blocks, actual power on top.

Used on the ride summary screen and for the shareable PNG saved next to each ride
(e.g. to add as a photo to the Strava activity).
"""
from pathlib import Path
from typing import List, Tuple
from matplotlib.axes import Axes
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.patches import Patch
from matplotlib.ticker import FuncFormatter, MultipleLocator
from src.workout.recorder import RideRecording
from src.ui import theme as t

IMAGE_SIZE_PX = (1600, 900)
IMAGE_DPI = 200
# Power is averaged over this many seconds so the line reads as effort, not sensor noise.
SMOOTH_S = 5
TICK_STEPS_S = (30, 60, 120, 300, 600, 900, 1200, 1800, 3600)


def zone_runs(targets: List[int], ftp: int) -> List[Tuple[int, int, str]]:
    """Split the per-second targets into (start, end, colour) runs of the same power zone.

    `end` is exclusive. Seconds without a target (0) are left out.
    """
    runs: List[Tuple[int, int, str]] = []
    start, color = 0, None
    for i, target in enumerate(targets + [0]):  # the trailing 0 closes the last run
        c = t.zone_for(target / ftp)[2] if target > 0 and ftp else None
        if c != color:
            if color is not None:
                runs.append((start, i, color))
            start, color = i, c
    return runs


def smooth(values: List[int], window: int = SMOOTH_S) -> List[float]:
    """Centred moving average; the window shrinks at the ends."""
    half = window // 2
    out = []
    for i in range(len(values)):
        chunk = values[max(0, i - half):i + half + 1]
        out.append(sum(chunk) / len(chunk))
    return out


def time_tick_step(duration_s: int, max_ticks: int = 8) -> int:
    """A round tick spacing (1 min, 5 min, 10 min...) giving at most max_ticks labels."""
    for step in TICK_STEPS_S:
        if duration_s / step <= max_ticks:
            return step
    return TICK_STEPS_S[-1] * (duration_s // (TICK_STEPS_S[-1] * max_ticks) + 1)


def draw_ride_chart(ax: Axes, recording: RideRecording, background: str = t.SURFACE,
                    label_size: float = 9, line_width: float = 1.4) -> None:
    """Draw the target blocks, FTP line and actual power trace of a ride on `ax`."""
    ax.set_facecolor(background)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(t.BORDER)
    ax.tick_params(colors=t.TEXT_MUTED, labelsize=label_size, length=0)
    ax.grid(axis="y", color=t.BORDER, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.xaxis.set_major_formatter(FuncFormatter(lambda x, _: t.fmt_time(x)))

    samples = recording.samples
    n = len(samples)
    powers = [s.power for s in samples]
    targets = [s.target for s in samples]
    ftp = recording.ftp

    for start, end, color in zone_runs(targets, ftp):
        # Second i covers [i, i + 1): step "post" holds each target across its second.
        xs = list(range(start, end + 1))
        ys = targets[start:end] + [targets[end - 1]]
        # Not antialiased, so neighbouring blocks meet without a hairline seam.
        ax.fill_between(xs, 0, ys, step="post", color=color, alpha=0.9, linewidth=0, antialiased=False)

    if n:
        ax.plot([i + 0.5 for i in range(n)], smooth(powers), color=t.TEXT, linewidth=line_width)
    ax.set_xlim(0, max(1, n))
    ax.xaxis.set_major_locator(MultipleLocator(time_tick_step(n)))
    ax.set_ylim(0, max(powers + targets + [ftp]) * 1.15)
    ax.axhline(ftp, color=t.TEXT_DIM, linewidth=1, linestyle=(0, (4, 4)))
    ax.text(max(1, n), ftp, " FTP", color=t.TEXT_DIM, fontsize=label_size - 1, va="center", ha="left",
            clip_on=False)


def ride_image(recording: RideRecording) -> Figure:
    """A shareable picture of the ride: title, key numbers and the ride chart."""
    w, h = IMAGE_SIZE_PX
    fig = Figure(figsize=(w / IMAGE_DPI, h / IMAGE_DPI), dpi=IMAGE_DPI, facecolor=t.BG)
    FigureCanvasAgg(fig)  # off-screen canvas, needed to measure text

    title = recording.workout_name + ("  [Simulated]" if recording.simulated else "")
    fig.text(0.05, 0.92, title, color=t.TEXT, fontsize=15, fontweight="bold", va="top")
    if recording.start_time:
        when = recording.start_time.astimezone().strftime("%a %d %b %Y, %H:%M")
        fig.text(0.05, 0.835, f"{when}  ·  FTP {recording.ftp} W", color=t.TEXT_MUTED, fontsize=8, va="top")

    s = recording.stats()
    numbers = [("Time", t.fmt_time(s["duration"]), ""),
               ("Avg power", s["avg_power"], "W"),
               ("NP", s["np"], "W"),
               ("TSS", s["tss"], ""),
               ("Energy", s["kj"], "kJ"),
               ("Avg HR", s["avg_hr"] or "--", "bpm" if s["avg_hr"] else "")]
    renderer = fig.canvas.get_renderer()
    to_fig = fig.transFigure.inverted()
    for i, (label, value, unit) in enumerate(numbers):
        x = 0.05 + i * 0.155
        fig.text(x, 0.75, label.upper(), color=t.TEXT_MUTED, fontsize=6, fontweight="bold", va="top")
        number = fig.text(x, 0.70, f"{value}", color=t.HR_COLOR if label == "Avg HR" else t.TEXT,
                          fontsize=14, fontweight="bold", va="top")
        if unit:  # right after the number, on its baseline
            box = number.get_window_extent(renderer).transformed(to_fig)
            fig.text(box.x1 + 0.005, box.y0 + 0.008, unit, color=t.TEXT_MUTED, fontsize=7, va="bottom")

    ax = fig.add_axes((0.05, 0.13, 0.88, 0.48))
    draw_ride_chart(ax, recording, background=t.BG, label_size=7, line_width=0.9)

    used = {color for _, _, color in zone_runs([s.target for s in recording.samples], recording.ftp)}
    handles = [Patch(color=color, label=label) for _, label, color in t.ZONES if color in used]
    if handles:
        fig.legend(handles=handles, loc="lower center", ncol=len(handles), frameon=False, fontsize=6,
                   labelcolor=t.TEXT_MUTED, handlelength=1, handleheight=1, bbox_to_anchor=(0.5, 0.0))
    return fig


def save_ride_image(recording: RideRecording, path) -> Path:
    """Save the ride picture as a PNG and return its path."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    ride_image(recording).savefig(path, facecolor=t.BG)
    return path
