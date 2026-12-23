import customtkinter as ctk
import copy
from tkinter import filedialog
from typing import List, Optional
from src.workout.model import Workout, WorkoutSegment
from src.workout.parser import ZWOParser
from src.workout.engine import WorkoutEngine
from src.ble.trainer import D500Trainer
from src.ble.click import A, DOWN, LEFT, RIGHT, UP, ZwiftControllers
from src.ble.heart_rate import HeartRateMonitor
from src.ble import loop as ble_loop
from src.ui.dashboard import DashboardView
from src.ui.connection import ConnectionView
from src.ui import theme as t
from src.ui.profile import ProfileStrip
from src.ui.focus import FocusNavigator
from src.ui.designer import DesignerView
from src.ui.library import LibraryView
from src.ui.summary import SummaryView
from src.ui.ride_chart import save_ride_image
from src.workout.recorder import RideRecording, rides_dir
from src.strava.client import StravaClient
from src.system.keep_awake import KeepAwake
from src.system.settings import FTP_RANGE, WEIGHT_RANGE, RiderSettings
from src.remote.server import RemoteServer, load_token, new_token, save_token
from src.ui.remote import RemoteView

ctk.set_appearance_mode("Dark")
ctk.set_default_color_theme("blue")

CONTROLLER_POLL_MS = 50


class ZwiftTrainerApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        t.configure_rendering()
        self.title("Van Rysel D500 Trainer - Standalone App")
        self.geometry("1280x900")
        self.minsize(1000, 720)
        self.configure(fg_color=t.BG)

        # FTP and weight as last saved on the home screen.
        settings = RiderSettings.load()
        self.ftp = settings.ftp
        self.rider_kg = settings.rider_kg
        self.trainer = D500Trainer("D500-Trainer", simulation_mode=True)
        self.click = ZwiftControllers(simulation_mode=True)
        self.hrm = HeartRateMonitor()
        
        self.current_workout: Workout = self.get_default_workout()
        self.engine: WorkoutEngine = WorkoutEngine(self.current_workout, ftp=self.ftp)
        
        self.current_view = None
        self.home_view = None
        self.focus = FocusNavigator()
        self.designer_draft: Optional[Workout] = None
        self.library_minutes = 30  # the length the library last showed
        self.strava = StravaClient()
        # Rides outlast the desktop's idle timeout: keep the screen on.
        self.keep_awake = KeepAwake()
        self.keep_awake.start()
        # Phone remote: a web page on the home network that presses buttons like the Click.
        self.remote = RemoteServer(load_token())
        self.remote.start()
        self.show_home_view()

        # Start timer tick loop (every 1000ms)
        self.after(1000, self.app_tick)
        self.after(CONTROLLER_POLL_MS, self.poll_controller)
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
        self.current_view = self.home_view = view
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
        meta = f"{t.fmt_time(w.total_duration)}  ·  {len(w.segments)} blocks  ·  by {w.author}"
        ctk.CTkLabel(workout_card, text=meta, font=t.font(13), text_color=t.TEXT_MUTED
                     ).grid(row=2, column=0, sticky="w", padx=22)

        actions = ctk.CTkFrame(workout_card, fg_color="transparent")
        actions.grid(row=0, column=1, rowspan=3, sticky="e", padx=22, pady=(18, 0))
        t.button(actions, "Library", self.show_library, kind="ghost", width=110, height=46).pack(side="left", padx=(0, 10))
        t.button(actions, "Import .zwo", self.import_zwo, kind="ghost", width=130, height=46).pack(side="left", padx=(0, 10))
        t.button(actions, "Design", self.show_designer, kind="ghost", width=110, height=46).pack(side="left", padx=(0, 10))
        view.default_focus = t.button(actions, "Start workout", self.show_dashboard, kind="success",
                                      width=190, height=46, font=t.font(16, "bold"))
        view.default_focus.pack(side="left")

        self.profile_strip = ProfileStrip(workout_card, w, height=90)
        self.profile_strip.grid(row=3, column=0, columnspan=2, sticky="ew", padx=22, pady=(14, 20))

        # Rider card
        rider = t.card(view)
        rider.grid(row=2, column=0, sticky="nsew", padx=(36, 8), pady=(8, 32))
        t.eyebrow(rider, "Rider").pack(anchor="w", padx=22, pady=(18, 0))
        ctk.CTkLabel(rider, text="Functional Threshold Power", font=t.font(16, "bold"), text_color=t.TEXT
                     ).pack(anchor="w", padx=22)
        ctk.CTkLabel(rider, text="Workout targets scale with FTP; weight sets your flat-road speed.", font=t.font(12),
                     text_color=t.TEXT_MUTED).pack(anchor="w", padx=22)
        ftp_row = ctk.CTkFrame(rider, fg_color="transparent")
        ftp_row.pack(anchor="w", padx=22, pady=16)
        self.ftp_entry = ctk.CTkEntry(ftp_row, width=110, height=46, corner_radius=12, font=t.font(22, "bold"),
                                      fg_color=t.SURFACE_2, border_color=t.BORDER, text_color=t.TEXT, justify="center")
        self.ftp_entry.insert(0, str(self.ftp))
        self.ftp_entry.pack(side="left")
        self.ftp_entry.bind("<Return>", lambda _e: self.update_ftp())
        ctk.CTkLabel(ftp_row, text="W", font=t.font(16, "bold"), text_color=t.TEXT_MUTED).pack(side="left", padx=(8, 16))
        self.weight_entry = ctk.CTkEntry(ftp_row, width=90, height=46, corner_radius=12, font=t.font(22, "bold"),
                                         fg_color=t.SURFACE_2, border_color=t.BORDER, text_color=t.TEXT,
                                         justify="center")
        self.weight_entry.insert(0, f"{self.rider_kg:g}")
        self.weight_entry.pack(side="left")
        self.weight_entry.bind("<Return>", lambda _e: self.update_ftp())
        ctk.CTkLabel(ftp_row, text="kg", font=t.font(16, "bold"), text_color=t.TEXT_MUTED
                     ).pack(side="left", padx=(8, 16))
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
        for label, dev in (("Van Rysel D500", self.trainer), ("Zwift Click", self.click),
                           ("Heart rate monitor", self.hrm)):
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
        # Packed bottom-up: the last one packed sits on top.
        t.button(devices, "Phone remote", self.show_remote_view, kind="ghost", height=42
                 ).pack(fill="x", padx=22, pady=(0, 18), side="bottom")
        t.button(devices, "Pair devices", self.show_connection_view, kind="ghost", height=42
                 ).pack(fill="x", padx=22, pady=(18, 10), side="bottom")

    def _refresh_zone_labels(self):
        for lower, upper, lbl in self.zone_labels:
            lo = round(lower * self.ftp)
            lbl.configure(text=f"{lo}+ W" if upper == float("inf") else f"{lo}–{round(upper * self.ftp) - 1} W")

    def update_ftp(self):
        try:
            val = int(self.ftp_entry.get())
        except ValueError:
            val = 0
        try:
            kg = float(self.weight_entry.get().replace(",", "."))
        except ValueError:
            kg = 0.0
        if not FTP_RANGE[0] <= val <= FTP_RANGE[1]:
            self.ftp_msg.configure(text=f"Enter an FTP between {FTP_RANGE[0]} and {FTP_RANGE[1]} W",
                                   text_color=t.DANGER)
        elif not WEIGHT_RANGE[0] <= kg <= WEIGHT_RANGE[1]:
            self.ftp_msg.configure(text=f"Enter a weight between {WEIGHT_RANGE[0]} and {WEIGHT_RANGE[1]} kg",
                                   text_color=t.DANGER)
        else:
            self.ftp = val
            self.engine.ftp = val
            self.rider_kg = kg
            self._refresh_zone_labels()
            try:
                RiderSettings(val, kg).save()
                self.ftp_msg.configure(text=f"Saved: {val} W, {kg:g} kg", text_color=t.SUCCESS)
            except OSError as e:
                self.ftp_msg.configure(text=f"Using {val} W, {kg:g} kg, but could not save them: {e}",
                                       text_color=t.WARNING)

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

    def show_library(self):
        self.clear_view()
        self.current_view = LibraryView(self, self.ftp, on_select=self.use_library_workout,
                                        on_back=self.leave_library, minutes=self.library_minutes)
        self.current_view.pack(fill="both", expand=True)

    def leave_library(self):
        self.library_minutes = self.current_view.minutes
        self.show_home_view()

    def use_library_workout(self, workout: Workout):
        self.library_minutes = self.current_view.minutes
        self.current_workout = workout
        self.engine = WorkoutEngine(workout, ftp=self.ftp)
        self.show_home_view()

    def show_designer(self):
        # Reopen an unfinished design if there is one, else edit a copy of the current workout.
        workout = self.designer_draft or copy.deepcopy(self.current_workout)
        self.clear_view()
        self.current_view = DesignerView(self, workout, self.ftp, on_use=self.use_designed_workout,
                                         on_back=self.leave_designer)
        self.current_view.pack(fill="both", expand=True)

    def leave_designer(self, draft: Workout):
        self.designer_draft = draft
        self.show_home_view()

    def use_designed_workout(self, workout: Workout):
        self.current_workout = workout
        self.engine = WorkoutEngine(workout, ftp=self.ftp)
        self.designer_draft = None
        self.show_home_view()

    def show_dashboard(self):
        self.clear_view()
        self.current_view = DashboardView(self, self.engine, self.trainer, self.show_home_view, hrm=self.hrm,
                                          on_finish=self.show_summary, rider_kg=self.rider_kg)
        self.current_view.pack(fill="both", expand=True)

    def show_summary(self, recording: RideRecording):
        # Save every ride straight away so nothing is lost, whatever happens next.
        saved_path, save_error, image_path = None, "", None
        try:
            saved_path = recording.save_tcx(rides_dir() / recording.default_filename())
        except OSError as e:
            save_error = str(e)
        if saved_path:
            # A picture of the ride next to it, to add as a photo on Strava.
            try:
                image_path = save_ride_image(recording, saved_path.with_suffix(".png"))
            except Exception as e:  # the ride itself is safe; don't lose the summary over a picture
                print(f"Could not save the ride image: {e}")
        self.engine.reset()  # so the workout can be ridden again from the start
        self.clear_view()
        self.current_view = SummaryView(self, recording, saved_path, save_error, self.strava,
                                        on_done=self.show_home_view, image_path=image_path)
        self.current_view.pack(fill="both", expand=True)

    def show_connection_view(self):
        self.clear_view()
        self.current_view = ConnectionView(self, self.trainer, self.click, self.hrm, self.show_home_view)
        self.current_view.pack(fill="both", expand=True)

    def show_remote_view(self):
        self.clear_view()
        self.current_view = RemoteView(self, self.remote, self.show_home_view, self.new_remote_link)
        self.current_view.pack(fill="both", expand=True)

    def new_remote_link(self):
        self.remote.token = new_token()
        save_token(self.remote.token)

    def app_tick(self):
        if isinstance(self.current_view, DashboardView):
            self.current_view.tick()
        self.publish_remote_state()
        self.after(1000, self.app_tick)

    def poll_controller(self):
        # Presses are queued on the BLE and phone-remote threads; handle them here on the Tk thread.
        for button in self.click.pop_presses():
            self.handle_press(button)
        commands = self.remote.pop_commands()
        for command in commands:
            self.handle_remote(command)
        if commands:
            self.publish_remote_state()  # so the phone shows the result straight away
        self.after(CONTROLLER_POLL_MS, self.poll_controller)

    def handle_press(self, button: str):
        # Arrows move the highlight between buttons and A presses it, on every
        # screen. Other buttons are shortcuts a screen handles in handle_button().
        if button in (LEFT, RIGHT, UP, DOWN):
            self.focus.move(self.current_view, button)
        elif button == A:
            self.focus.activate(self.current_view)
        else:
            handler = getattr(self.current_view, "handle_button", None)
            if handler:
                handler(button)

    def handle_remote(self, command: str):
        """A button pressed on the phone remote."""
        if command == "ok":
            self.handle_press(A)
        elif command in (LEFT, RIGHT, UP, DOWN):
            self.handle_press(command)
        elif isinstance(self.current_view, DashboardView):
            self.current_view.handle_remote(command)

    def screen_name(self) -> str:
        names = {DashboardView: "dashboard", LibraryView: "library", DesignerView: "designer",
                 SummaryView: "summary", ConnectionView: "connection", RemoteView: "remote"}
        if self.current_view is self.home_view:
            return "home"
        return names.get(type(self.current_view), "home")

    def publish_remote_state(self):
        view = self.current_view
        ride = view.remote_state() if isinstance(view, DashboardView) and view.winfo_exists() else None
        self.remote.publish({"screen": self.screen_name(), "ride": ride})

    def on_close(self):
        async def disconnect_all():
            await self.trainer.disconnect()
            await self.click.disconnect()
            await self.hrm.disconnect()
            await self.keep_awake.release_async()
        ble_loop.shutdown(cleanup=disconnect_all())
        self.keep_awake.release()
        self.remote.stop()
        self.destroy()
