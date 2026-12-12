import os
import webbrowser
from pathlib import Path
from tkinter import filedialog
from typing import Callable, Optional
import customtkinter as ctk
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from src.workout.recorder import RideRecording
from src.strava.client import StravaClient, StravaError, DuplicateActivity, activity_url
from src.ble.click import B
from src.ui import theme as t
from src.ui.background import run_in_background
from src.ui.files import open_file, reveal_in_file_manager
from src.ui.ride_chart import draw_ride_chart

STRAVA_API_SETTINGS = "https://www.strava.com/settings/api"


class SummaryView(ctk.CTkFrame):
    """Shown when a ride ends: stats, power chart, saved file and Strava upload."""

    def __init__(self, master, recording: RideRecording, saved_path: Optional[Path], save_error: str,
                 strava: StravaClient, on_done: Callable[[], None], image_path: Optional[Path] = None):
        super().__init__(master, fg_color=t.BG, corner_radius=0)
        self.recording = recording
        self.saved_path = saved_path
        self.image_path = image_path
        self.strava = strava
        self.on_done = on_done
        self.stats = recording.stats()
        self._busy = False
        self._confirm_delete = False

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(3, weight=1)

        self._build_top_bar()
        self._build_tiles()
        self._build_chart()
        self._build_share(save_error)

    def handle_button(self, button: str):
        """A Zwift Click press: B is Done, like going back."""
        if button == B:
            self.on_done()

    # --- Layout -------------------------------------------------------------------
    def _build_top_bar(self):
        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.grid(row=0, column=0, sticky="ew", padx=24, pady=(20, 10))
        bar.grid_columnconfigure(0, weight=1)
        titles = ctk.CTkFrame(bar, fg_color="transparent")
        titles.grid(row=0, column=0, sticky="w")
        ctk.CTkLabel(titles, text="Ride complete", font=t.font(28, "bold"), text_color=t.TEXT).pack(anchor="w")
        start = self.recording.start_time.astimezone().strftime("%a %d %b %Y, %H:%M")
        ctk.CTkLabel(titles, text=f"{self.recording.workout_name}  ·  {start}", font=t.font(14),
                     text_color=t.TEXT_MUTED).pack(anchor="w")
        if self.recording.simulated:
            ctk.CTkLabel(titles, text="Recorded in simulation mode: this is generated data, not a real ride",
                         font=t.font(13, "bold"), text_color=t.WARNING).pack(anchor="w", pady=(4, 0))
        self.default_focus = t.button(bar, "Done", self.on_done, kind="success", width=140, height=46,
                                      font=t.font(16, "bold"))
        self.default_focus.grid(row=0, column=1, sticky="e")

    def _build_tiles(self):
        s = self.stats
        rows = [
            [("Duration", t.fmt_time(s["duration"]), "", ""),
             ("Distance", f"{s['distance_km']:.1f}", "km", f"{s['avg_speed']:.1f} km/h avg"),
             ("Avg power", s["avg_power"], "W", f"Max {s['max_power']} W"),
             ("Normalized power", s["np"], "W", f"IF {s['intensity']:.2f}")],
            [("Training stress", s["tss"], "TSS", ""),
             ("Energy", s["kj"], "kJ", f"≈ {s['kj']} kcal"),
             ("Avg heart rate", s["avg_hr"] or "--", "bpm", f"Max {s['max_hr']} bpm" if s["max_hr"] else "No sensor"),
             ("Avg cadence", s["avg_cadence"] or "--", "rpm", "")],
        ]
        for r, items in enumerate(rows, start=1):
            row = ctk.CTkFrame(self, fg_color="transparent")
            row.grid(row=r, column=0, sticky="ew", padx=24, pady=5)
            row.grid_columnconfigure((0, 1, 2, 3), weight=1, uniform="sum")
            for c, (caption, value, unit, sub) in enumerate(items):
                tile = t.StatTile(row, caption, unit, value_size=44, sub_size=16,
                                  value_color=t.HR_COLOR if "heart" in caption.lower() else t.TEXT)
                tile.grid(row=0, column=c, sticky="nsew", padx=(0 if c == 0 else 6, 0 if c == 3 else 6))
                tile.set(value, sub=sub)

    def _build_chart(self):
        card = t.card(self)
        card.grid(row=3, column=0, sticky="nsew", padx=24, pady=5)
        fig, ax = plt.subplots(figsize=(8, 1.6), dpi=100, layout="constrained")
        self.fig = fig
        fig.patch.set_facecolor(t.SURFACE)
        # Like the workout screen: target blocks in zone colours, your power on top.
        draw_ride_chart(ax, self.recording)

        self.canvas = FigureCanvasTkAgg(fig, master=card)
        widget = self.canvas.get_tk_widget()
        widget.configure(bg=t.SURFACE, highlightthickness=0)
        widget.pack(fill="both", expand=True, padx=14, pady=10)
        widget.bind("<Map>", lambda _e: self.after_idle(self._fit_chart), add="+")
        self.canvas.draw_idle()

    def _fit_chart(self):
        # Same DPI-ratio fix as the dashboard chart.
        from types import SimpleNamespace
        widget = self.canvas.get_tk_widget()
        if widget.winfo_exists() and widget.winfo_width() > 1:
            self.canvas.resize(SimpleNamespace(width=widget.winfo_width(), height=widget.winfo_height()))

    def _build_share(self, save_error: str):
        row = ctk.CTkFrame(self, fg_color="transparent")
        row.grid(row=4, column=0, sticky="ew", padx=24, pady=(5, 20))
        row.grid_columnconfigure(0, weight=2, uniform="share")
        row.grid_columnconfigure(1, weight=3, uniform="share")

        # Saved file
        file_card = t.card(row)
        file_card.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        t.eyebrow(file_card, "Ride file").pack(anchor="w", padx=18, pady=(14, 2))
        if self.saved_path:
            text, color = f"Saved as {self.saved_path.name}", t.TEXT
        else:
            text, color = f"Could not save automatically: {save_error}", t.DANGER
        self.file_lbl = ctk.CTkLabel(file_card, text=text, font=t.font(13, "bold"), text_color=color,
                                     wraplength=360, justify="left")
        self.file_lbl.pack(anchor="w", padx=18)
        if self.saved_path:
            ctk.CTkLabel(file_card, text=str(self.saved_path.parent), font=t.font(11), text_color=t.TEXT_DIM,
                         wraplength=360, justify="left").pack(anchor="w", padx=18)
        if self.image_path:
            ctk.CTkLabel(file_card, text="Chart image saved alongside (.png): add it as a photo on Strava",
                         font=t.font(11), text_color=t.TEXT_MUTED, wraplength=300, justify="left"
                         ).pack(anchor="w", padx=18, pady=(4, 0))
        # Two rows of buttons, so they fit the card on narrow windows too.
        manage = ctk.CTkFrame(file_card, fg_color="transparent")
        manage.pack(fill="x", padx=18, pady=(0, 14), side="bottom")
        t.button(manage, "Save copy…", self.save_copy, kind="ghost", height=38).pack(side="left", padx=(0, 8))
        self.delete_btn = t.button(manage, "Delete ride", self.delete_ride, kind="ghost", height=38,
                                   text_color=t.DANGER)
        self.delete_btn.pack(side="left")
        if self.saved_path:
            view = ctk.CTkFrame(file_card, fg_color="transparent")
            view.pack(fill="x", padx=18, pady=(10, 8), side="bottom")
            t.button(view, "Open folder", self.open_folder, kind="primary", height=38
                     ).pack(side="left", padx=(0, 8))
            if self.image_path:
                t.button(view, "Open image", self.open_image, kind="ghost", height=38).pack(side="left")

        # Strava
        self.strava_card = t.card(row)
        self.strava_card.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        self.show_strava_panel()

    # --- Strava panel --------------------------------------------------------------
    def _clear_strava(self):
        for w in self.strava_card.winfo_children():
            w.destroy()

    def show_strava_panel(self, status: str = "", status_color: str = t.TEXT_MUTED):
        self._clear_strava()
        card = self.strava_card
        head = ctk.CTkFrame(card, fg_color="transparent")
        head.pack(fill="x", padx=18, pady=(14, 6))
        t.eyebrow(head, "Strava").pack(side="left")
        if self.strava.is_connected:
            who = self.strava.athlete_name or "your account"
            ctk.CTkLabel(head, text=f"Connected as {who}", font=t.font(12), text_color=t.TEXT_MUTED
                         ).pack(side="left", padx=10)
            ctk.CTkButton(head, text="Disconnect", width=80, height=24, fg_color="transparent",
                          hover_color=t.SURFACE_2, text_color=t.TEXT_DIM, font=t.font(11),
                          command=self.disconnect).pack(side="right")

        form = ctk.CTkFrame(card, fg_color="transparent")
        form.pack(fill="x", padx=18)
        form.grid_columnconfigure(1, weight=1)
        default_name = self.recording.workout_name
        if self.recording.simulated:
            default_name = f"[Simulated] {default_name}"
        if not hasattr(self, "name_var"):
            self.name_var = ctk.StringVar(value=default_name)
            self.desc_var = ctk.StringVar(value=f"Indoor ERG workout · TSS {self.stats['tss']}")
        for r, (label, var) in enumerate((("Title", self.name_var), ("Description", self.desc_var))):
            ctk.CTkLabel(form, text=label, font=t.font(12, "bold"), text_color=t.TEXT_MUTED
                         ).grid(row=r, column=0, sticky="w", padx=(0, 10), pady=3)
            ctk.CTkEntry(form, textvariable=var, height=34, corner_radius=10, font=t.font(13),
                         fg_color=t.SURFACE_2, border_color=t.BORDER, text_color=t.TEXT
                         ).grid(row=r, column=1, sticky="ew", pady=3)

        bottom = ctk.CTkFrame(card, fg_color="transparent")
        bottom.pack(fill="x", padx=18, pady=(10, 14), side="bottom")
        self.strava_status = ctk.CTkLabel(bottom, text=status, font=t.font(13, "bold"),
                                          text_color=status_color, wraplength=420, justify="left")
        self.strava_status.pack(side="left")
        if self.strava.is_connected:
            label = "Upload to Strava"
        elif self.strava.has_app:
            label = "Connect & upload"
        else:
            label = "Set up Strava"
        self.upload_btn = t.button(bottom, label, self.upload, kind="primary", width=170, height=40)
        self.upload_btn.pack(side="right")

    def show_setup(self):
        """One-time setup: the user creates their own Strava API app and pastes its keys."""
        self._clear_strava()
        card = self.strava_card
        t.eyebrow(card, "Connect Strava (one-time setup)").pack(anchor="w", padx=18, pady=(14, 4))
        steps = ("1. Open Strava's API settings and create an app (any name and website).\n"
                 "2. Set \"Authorization Callback Domain\" to  localhost\n"
                 "3. Paste the Client ID and Client Secret below.")
        ctk.CTkLabel(card, text=steps, font=t.font(12), text_color=t.TEXT, justify="left"
                     ).pack(anchor="w", padx=18)
        form = ctk.CTkFrame(card, fg_color="transparent")
        form.pack(fill="x", padx=18, pady=(6, 0))
        form.grid_columnconfigure((1, 3), weight=1)
        id_var, secret_var = ctk.StringVar(), ctk.StringVar()
        for c, (label, var, show) in enumerate((("Client ID", id_var, ""), ("Client Secret", secret_var, "•"))):
            ctk.CTkLabel(form, text=label, font=t.font(12, "bold"), text_color=t.TEXT_MUTED
                         ).grid(row=0, column=c * 2, sticky="w", padx=(0 if c == 0 else 12, 8))
            ctk.CTkEntry(form, textvariable=var, show=show, height=34, corner_radius=10, font=t.font(13),
                         fg_color=t.SURFACE_2, border_color=t.BORDER, text_color=t.TEXT
                         ).grid(row=0, column=c * 2 + 1, sticky="ew")

        bottom = ctk.CTkFrame(card, fg_color="transparent")
        bottom.pack(fill="x", padx=18, pady=(10, 14), side="bottom")
        msg = ctk.CTkLabel(bottom, text="", font=t.font(12, "bold"), text_color=t.DANGER)
        msg.pack(side="left")

        def save():
            cid, secret = id_var.get().strip(), secret_var.get().strip()
            if not cid.isdigit() or not secret:
                msg.configure(text="Enter the numeric Client ID and the secret")
                return
            self.strava.set_app(cid, secret)
            self.show_strava_panel()
            self.upload()

        t.button(bottom, "Save and connect", save, kind="primary", width=160, height=38).pack(side="right")
        t.button(bottom, "Cancel", self.show_strava_panel, kind="ghost", width=90, height=38
                 ).pack(side="right", padx=8)
        t.button(bottom, "Open Strava API settings", lambda: webbrowser.open(STRAVA_API_SETTINGS),
                 kind="subtle", height=38).pack(side="right", padx=(0, 8))

    def _set_busy(self, busy: bool, status: str = ""):
        self._busy = busy
        self.upload_btn.configure(state="disabled" if busy else "normal")
        if status:
            self.strava_status.configure(text=status, text_color=t.TEXT_MUTED)

    def upload(self):
        if self._busy:
            return
        if not self.strava.has_app:
            self.show_setup()
            return
        if not self.strava.is_connected:
            self._set_busy(True, "Approve access in your browser…")
            run_in_background(self, self.strava.login,
                              on_done=lambda _name: (self.show_strava_panel(), self.upload()),
                              on_error=self._upload_failed)
            return

        name = self.name_var.get().strip() or self.recording.workout_name
        description = self.desc_var.get().strip()
        data = self.recording.to_tcx()
        filename = self.saved_path.name if self.saved_path else self.recording.default_filename()
        external_id = filename  # lets Strava spot accidental double uploads
        self._set_busy(True, "Uploading to Strava…")
        run_in_background(self, lambda: self.strava.upload(data, filename, name, description, external_id),
                          on_done=self._uploaded, on_error=self._upload_failed)

    def _uploaded(self, activity_id: int):
        self._busy = False
        self.show_strava_panel("Uploaded to Strava", t.SUCCESS)
        self.upload_btn.configure(text="View on Strava", command=lambda: webbrowser.open(activity_url(activity_id)))

    def _upload_failed(self, error: BaseException):
        if isinstance(error, DuplicateActivity):
            text = "Strava already has this ride"
        elif isinstance(error, StravaError):
            text = str(error)
        else:
            text = f"Upload failed: {error}"
        self._busy = False
        self.show_strava_panel(text, t.DANGER)

    def disconnect(self):
        self.strava.disconnect()
        self.show_strava_panel("Disconnected from Strava")

    # --- File actions ---------------------------------------------------------------
    def open_folder(self):
        """Show the saved .tcx in the file manager, e.g. to upload it to Strava by hand."""
        try:
            reveal_in_file_manager(self.saved_path)
        except OSError as e:
            self.file_lbl.configure(text=f"Could not open the folder: {e}", text_color=t.DANGER)

    def open_image(self):
        try:
            open_file(self.image_path)
        except OSError as e:
            self.file_lbl.configure(text=f"Could not open the image: {e}", text_color=t.DANGER)

    def save_copy(self):
        path = filedialog.asksaveasfilename(title="Save ride", defaultextension=".tcx",
                                            initialfile=self.recording.default_filename(),
                                            filetypes=[("Training Center XML", "*.tcx")])
        if not path:
            return
        try:
            self.recording.save_tcx(path)
            self.file_lbl.configure(text=f"Copy saved as {os.path.basename(path)}", text_color=t.SUCCESS)
        except OSError as e:
            self.file_lbl.configure(text=f"Could not save: {e}", text_color=t.DANGER)

    def delete_ride(self):
        if not self._confirm_delete:
            self._confirm_delete = True
            self.delete_btn.configure(text="Click again to delete")
            return
        for path in (self.saved_path, self.image_path):
            if path and path.exists():
                path.unlink()
        self.on_done()

    def destroy(self):
        plt.close(self.fig)
        super().destroy()
