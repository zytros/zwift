import copy
import os
import re
from tkinter import filedialog
from typing import Callable, Optional
import customtkinter as ctk
from src.workout.model import Workout, WorkoutSegment
from src.workout.parser import ZWOParser
from src.workout import designer as d
from src.ble.click import B
from src.ui import theme as t
from src.ui.profile import ProfileStrip


def _entry(master, var: ctk.StringVar, width: int = 120, **kw) -> ctk.CTkEntry:
    opts = dict(width=width, height=38, corner_radius=10, font=t.font(14), fg_color=t.SURFACE_2,
                border_color=t.BORDER, text_color=t.TEXT, textvariable=var)
    opts.update(kw)
    return ctk.CTkEntry(master, **opts)


def _field(master, label: str, widget_factory, hint: str = "") -> tuple[ctk.CTkFrame, ctk.CTkLabel]:
    """Caption above an input, with an optional hint line underneath."""
    box = ctk.CTkFrame(master, fg_color="transparent")
    t.eyebrow(box, label).pack(anchor="w")
    widget_factory(box).pack(anchor="w", fill="x", pady=(2, 0))
    hint_lbl = ctk.CTkLabel(box, text=hint, font=t.font(11), text_color=t.TEXT_DIM, height=16)
    hint_lbl.pack(anchor="w")
    return box, hint_lbl


def _power_text(seg: WorkoutSegment, ftp: int) -> str:
    lo, hi = round(seg.power_low * 100), round(seg.power_high * 100)
    if lo == hi:
        return f"{lo}%  ·  {round(seg.power_low * ftp)} W"
    return f"{lo}→{hi}%  ·  {round(seg.power_low * ftp)}–{round(seg.power_high * ftp)} W"


class DesignerView(ctk.CTkFrame):
    """Build a workout block by block, preview it, save it as .zwo or ride it."""

    def __init__(self, master, workout: Workout, ftp: int,
                 on_use: Callable[[Workout], None], on_back: Callable[[Workout], None]):
        super().__init__(master, fg_color=t.BG, corner_radius=0)
        self.workout = workout
        self.ftp = ftp
        self.on_use = on_use
        self.on_back = on_back
        self.selected: Optional[int] = 0 if workout.segments else None
        self._loading = False
        self._rows: list[dict] = []

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(3, weight=1)

        self._build_top_bar()
        self._build_details()
        self._build_profile()
        self._build_body()

        self.rebuild_list()
        self.show_editor()
        self.refresh_summary()

    def handle_button(self, button: str):
        """A Zwift Click press: B goes back, keeping the draft like the Hub button."""
        if button == B:
            self.on_back(self.workout)

    # --- Layout -------------------------------------------------------------------
    def _build_top_bar(self):
        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.grid(row=0, column=0, sticky="ew", padx=24, pady=(20, 10))
        bar.grid_columnconfigure(1, weight=1)

        t.button(bar, "←  Hub", lambda: self.on_back(self.workout), kind="ghost", width=90, height=36,
                 font=t.font(13, "bold")).grid(row=0, column=0, sticky="w")
        titles = ctk.CTkFrame(bar, fg_color="transparent")
        titles.grid(row=0, column=1, sticky="w", padx=18)
        ctk.CTkLabel(titles, text="Workout designer", font=t.font(22, "bold"), text_color=t.TEXT).pack(anchor="w")
        self.status_lbl = ctk.CTkLabel(titles, text="Build your session block by block",
                                       font=t.font(12), text_color=t.TEXT_MUTED)
        self.status_lbl.pack(anchor="w")

        actions = ctk.CTkFrame(bar, fg_color="transparent")
        actions.grid(row=0, column=2, sticky="e")
        t.button(actions, "New", self.new_workout, kind="ghost", width=80, height=42).pack(side="left", padx=(0, 8))
        t.button(actions, "Save .zwo", self.save_zwo, kind="ghost", width=110, height=42).pack(side="left", padx=(0, 8))
        t.button(actions, "Use workout", self.use_workout, kind="success", width=150, height=42,
                 font=t.font(15, "bold")).pack(side="left")

    def _build_details(self):
        card = t.card(self)
        card.grid(row=1, column=0, sticky="ew", padx=24, pady=6)
        card.grid_columnconfigure(2, weight=1)

        self.name_var = ctk.StringVar(value=self.workout.name)
        self.author_var = ctk.StringVar(value=self.workout.author)
        self.desc_var = ctk.StringVar(value=self.workout.description)
        for var, attr in ((self.name_var, "name"), (self.author_var, "author"), (self.desc_var, "description")):
            var.trace_add("write", lambda *_a, v=var, a=attr: setattr(self.workout, a, v.get()))

        _field(card, "Name", lambda m: _entry(m, self.name_var, width=260, font=t.font(15, "bold"))
               )[0].grid(row=0, column=0, sticky="w", padx=(18, 10), pady=(14, 6))
        _field(card, "Author", lambda m: _entry(m, self.author_var, width=150)
               )[0].grid(row=0, column=1, sticky="w", padx=10, pady=(14, 6))
        _field(card, "Description", lambda m: _entry(m, self.desc_var, width=200)
               )[0].grid(row=0, column=2, sticky="ew", padx=10, pady=(14, 6))

        stats = ctk.CTkFrame(card, fg_color="transparent")
        stats.grid(row=0, column=3, sticky="e", padx=(10, 18))
        self.stat_lbls = {}
        for key, caption in (("duration", "Duration"), ("intensity", "Avg intensity"), ("tss", "Est. TSS")):
            box = ctk.CTkFrame(stats, fg_color="transparent")
            box.pack(side="left", padx=12)
            t.eyebrow(box, caption).pack(anchor="w")
            lbl = ctk.CTkLabel(box, text="--", font=t.font(24, "bold"), text_color=t.TEXT)
            lbl.pack(anchor="w")
            self.stat_lbls[key] = lbl

    def _build_profile(self):
        card = t.card(self)
        card.grid(row=2, column=0, sticky="ew", padx=24, pady=6)
        self.strip = ProfileStrip(card, self.workout, height=140, on_select=self.select)
        self.strip.pack(fill="x", padx=18, pady=(16, 10))

        tools = ctk.CTkFrame(card, fg_color="transparent")
        tools.pack(fill="x", padx=18, pady=(0, 14))
        t.eyebrow(tools, "Add").pack(side="left", padx=(0, 10))
        for label, kind in (("Warmup", "warmup"), ("Steady", "steady"), ("Ramp", "ramp")):
            t.button(tools, f"+  {label}", lambda k=kind: self.add_block(k), kind="subtle",
                     width=110, height=36, font=t.font(13, "bold")).pack(side="left", padx=(0, 8))
        t.button(tools, "+  Intervals", self.show_interval_builder, kind="subtle",
                 width=120, height=36, font=t.font(13, "bold")).pack(side="left", padx=(0, 8))
        t.button(tools, "+  Cooldown", lambda: self.add_block("cooldown"), kind="subtle",
                 width=120, height=36, font=t.font(13, "bold")).pack(side="left")
        ctk.CTkLabel(tools, text="Click a block to edit it", font=t.font(12),
                     text_color=t.TEXT_DIM).pack(side="right")

    def _build_body(self):
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.grid(row=3, column=0, sticky="nsew", padx=24, pady=(6, 20))
        body.grid_columnconfigure(0, weight=3, uniform="body")
        body.grid_columnconfigure(1, weight=2, uniform="body")
        body.grid_rowconfigure(0, weight=1)

        list_card = t.card(body)
        list_card.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        head = ctk.CTkFrame(list_card, fg_color="transparent")
        head.pack(fill="x", padx=18, pady=(14, 4))
        ctk.CTkLabel(head, text="Blocks", font=t.font(16, "bold"), text_color=t.TEXT).pack(side="left")
        self.count_lbl = ctk.CTkLabel(head, text="", font=t.font(12), text_color=t.TEXT_MUTED)
        self.count_lbl.pack(side="left", padx=10)
        self.list_frame = ctk.CTkScrollableFrame(list_card, fg_color="transparent", corner_radius=0)
        self.list_frame.pack(fill="both", expand=True, padx=8, pady=(0, 10))

        self.editor = t.card(body)
        self.editor.grid(row=0, column=1, sticky="nsew", padx=(8, 0))

    # --- Block list ---------------------------------------------------------------
    def rebuild_list(self):
        for w in self.list_frame.winfo_children():
            w.destroy()
        self._rows = []
        segs = self.workout.segments
        self.count_lbl.configure(text=f"{len(segs)} block{'s' if len(segs) != 1 else ''}")
        if not segs:
            ctk.CTkLabel(self.list_frame, text="No blocks yet. Use the Add buttons above.",
                         font=t.font(13), text_color=t.TEXT_MUTED).pack(pady=30)
            return
        for i, seg in enumerate(segs):
            self._rows.append(self._make_row(i, seg))
        self._highlight_rows()

    def _make_row(self, i: int, seg: WorkoutSegment) -> dict:
        row = ctk.CTkFrame(self.list_frame, fg_color="transparent", corner_radius=12,
                           border_width=1, border_color=t.SURFACE)
        row.pack(fill="x", padx=4, pady=2)
        swatch = ctk.CTkFrame(row, width=6, height=34, corner_radius=3,
                              fg_color=t.zone_for(d.segment_intensity(seg))[2])
        swatch.pack(side="left", padx=(10, 10), pady=8)
        info = ctk.CTkFrame(row, fg_color="transparent")
        info.pack(side="left", fill="x", expand=True, pady=6)
        name = ctk.CTkLabel(info, text=seg.name, font=t.font(14, "bold"), text_color=t.TEXT, anchor="w")
        name.pack(anchor="w")
        sub = ctk.CTkLabel(info, text="", font=t.font(12), text_color=t.TEXT_MUTED, anchor="w")
        sub.pack(anchor="w")

        btns = ctk.CTkFrame(row, fg_color="transparent")
        btns.pack(side="right", padx=8, pady=6)
        for text, cmd in (("↑", lambda: self.move(i, -1)), ("↓", lambda: self.move(i, 1)),
                          ("×", lambda: self.delete(i))):
            t.button(btns, text, cmd, kind="ghost", width=32, height=30, corner_radius=8,
                     font=t.font(14, "bold")).pack(side="left", padx=2)

        for widget in (row, swatch, info, name, sub):
            widget.bind("<Button-1>", lambda _e, idx=i: self.select(idx))
        r = {"frame": row, "swatch": swatch, "name": name, "sub": sub}
        self._update_row(r, seg)
        return r

    def _update_row(self, r: dict, seg: WorkoutSegment):
        r["name"].configure(text=seg.name or "Untitled")
        cad = f"  ·  {seg.cadence} rpm" if seg.cadence else ""
        r["sub"].configure(text=f"{t.fmt_time(seg.duration)}  ·  {_power_text(seg, self.ftp)}{cad}")
        r["swatch"].configure(fg_color=t.zone_for(d.segment_intensity(seg))[2])

    def _highlight_rows(self):
        for i, r in enumerate(self._rows):
            selected = i == self.selected
            r["frame"].configure(fg_color=t.SURFACE_2 if selected else "transparent",
                                 border_color=t.ACCENT if selected else t.SURFACE)

    # --- Selection & structure edits ----------------------------------------------
    def select(self, index: Optional[int]):
        self.selected = index
        self._highlight_rows()
        self.strip.set_workout(self.workout, self.selected)
        self.show_editor()

    def _insert(self, segments: list[WorkoutSegment]):
        at = self.selected + 1 if self.selected is not None else len(self.workout.segments)
        self.workout.segments[at:at] = segments
        self.selected = at
        self.rebuild_list()
        self.select(at)
        self.refresh_summary()

    def add_block(self, kind: str):
        self._insert([d.make_block(kind)])

    def move(self, index: int, delta: int):
        segs = self.workout.segments
        j = index + delta
        if 0 <= j < len(segs):
            segs[index], segs[j] = segs[j], segs[index]
            self.selected = j
            self.rebuild_list()
            self.select(j)
            self.refresh_summary()

    def delete(self, index: int):
        segs = self.workout.segments
        del segs[index]
        self.selected = min(index, len(segs) - 1) if segs else None
        self.rebuild_list()
        self.select(self.selected)
        self.refresh_summary()

    def duplicate(self):
        if self.selected is not None:
            self._insert([copy.deepcopy(self.workout.segments[self.selected])])

    def refresh_summary(self):
        stats = d.workout_stats(self.workout)
        self.stat_lbls["duration"].configure(text=t.fmt_time(stats["duration"]))
        self.stat_lbls["intensity"].configure(text=f"{round(stats['avg_intensity'] * 100)}%")
        self.stat_lbls["tss"].configure(text=str(stats["tss"]))
        self.strip.set_workout(self.workout, self.selected)

    # --- Editor panel ------------------------------------------------------------
    def _clear_editor(self):
        for w in self.editor.winfo_children():
            w.destroy()

    def show_editor(self):
        self._clear_editor()
        if self.selected is None:
            ctk.CTkLabel(self.editor, text="Select a block to edit it,\nor add one above.",
                         font=t.font(14), text_color=t.TEXT_MUTED, justify="center").pack(expand=True)
            return
        seg = self.workout.segments[self.selected]
        ramp = seg.power_low != seg.power_high

        head = ctk.CTkFrame(self.editor, fg_color="transparent")
        head.pack(fill="x", padx=18, pady=(14, 8))
        ctk.CTkLabel(head, text=f"Block {self.selected + 1}", font=t.font(16, "bold"),
                     text_color=t.TEXT).pack(side="left")
        self.mode = ctk.CTkSegmentedButton(head, values=["Steady", "Ramp"], command=self._mode_changed,
                                           font=t.font(12, "bold"), selected_color=t.ACCENT,
                                           selected_hover_color=t.ACCENT_HOVER, fg_color=t.SURFACE_2,
                                           unselected_color=t.SURFACE_2, text_color=t.TEXT)
        self.mode.set("Ramp" if ramp else "Steady")
        self.mode.pack(side="right")

        actions = ctk.CTkFrame(self.editor, fg_color="transparent")
        actions.pack(fill="x", padx=18, pady=(6, 16), side="bottom")
        t.button(actions, "Duplicate", self.duplicate, kind="ghost", height=38).pack(side="left", expand=True,
                                                                                    fill="x", padx=(0, 6))
        t.button(actions, "Delete", lambda: self.delete(self.selected), kind="ghost", height=38,
                 text_color=t.DANGER).pack(side="left", expand=True, fill="x", padx=(6, 0))

        form = self._scroll_body()

        self._loading = True
        self.v_name = ctk.StringVar(value=seg.name)
        self.v_dur = ctk.StringVar(value=t.fmt_time(seg.duration))
        self.v_lo = ctk.StringVar(value=str(round(seg.power_low * 100)))
        self.v_hi = ctk.StringVar(value=str(round(seg.power_high * 100)))
        self.v_cad = ctk.StringVar(value=str(seg.cadence) if seg.cadence else "")
        self.v_text = ctk.StringVar(value=seg.description)
        self._loading = False

        self.entries = {}

        def make(key, var, width=120):
            def factory(m):
                e = _entry(m, var, width=width)
                self.entries[key] = e
                return e
            return factory

        box, _ = _field(form, "Name", make("name", self.v_name, 260))
        box.grid(row=0, column=0, columnspan=2, sticky="ew", pady=4)
        box, self.dur_hint = _field(form, "Duration", make("dur", self.v_dur), "m:ss or minutes")
        box.grid(row=1, column=0, sticky="ew", pady=4, padx=(0, 6))
        box, _ = _field(form, "Target cadence (rpm)", make("cad", self.v_cad), "optional · shown while riding")
        box.grid(row=1, column=1, sticky="ew", pady=4, padx=(6, 0))
        box, self.lo_hint = _field(form, "Start power (% FTP)" if ramp else "Power (% FTP)", make("lo", self.v_lo))
        box.grid(row=2, column=0, sticky="ew", pady=4, padx=(0, 6))
        self.lo_caption = box.winfo_children()[0]
        self.hi_box, self.hi_hint = _field(form, "End power (% FTP)", make("hi", self.v_hi))
        self.hi_box.grid(row=2, column=1, sticky="ew", pady=4, padx=(6, 0))
        box, _ = _field(form, "On-screen message", make("text", self.v_text, 260), "optional")
        box.grid(row=3, column=0, columnspan=2, sticky="ew", pady=4)
        if not ramp:
            self.hi_box.grid_remove()

        for var in (self.v_name, self.v_dur, self.v_lo, self.v_hi, self.v_cad, self.v_text):
            var.trace_add("write", lambda *_a: self._apply_edits())
        self._update_hints(seg)

    def _scroll_body(self) -> ctk.CTkScrollableFrame:
        """Scrollable two-column form area; keeps pinned buttons visible on small windows."""
        form = ctk.CTkScrollableFrame(self.editor, fg_color="transparent", corner_radius=0)
        form.pack(fill="both", expand=True, padx=(18, 6))
        form.grid_columnconfigure((0, 1), weight=1, uniform="form")
        return form

    def _mode_changed(self, mode: str):
        seg = self.workout.segments[self.selected]
        if mode == "Steady":
            self.hi_box.grid_remove()
            self.lo_caption.configure(text="POWER (% FTP)")
            seg.power_high = seg.power_low
        else:
            self.hi_box.grid()
            self.lo_caption.configure(text="START POWER (% FTP)")
            if seg.power_high == seg.power_low:
                seg.power_high = round(seg.power_low + 0.2, 2)
        self._loading = True
        self.v_hi.set(str(round(seg.power_high * 100)))
        self._loading = False
        self._after_edit(seg)

    def _mark(self, key: str, ok: bool):
        self.entries[key].configure(border_color=t.BORDER if ok else t.DANGER)

    def _apply_edits(self):
        if self._loading or self.selected is None:
            return
        seg = self.workout.segments[self.selected]
        seg.name = self.v_name.get()
        seg.description = self.v_text.get()

        dur = d.parse_duration(self.v_dur.get())
        self._mark("dur", dur is not None)
        if dur is not None:
            seg.duration = dur

        lo = d.parse_percent(self.v_lo.get(), low=1)
        self._mark("lo", lo is not None)
        if lo is not None:
            seg.power_low = lo
        if self.mode.get() == "Steady":
            seg.power_high = seg.power_low
        else:
            hi = d.parse_percent(self.v_hi.get(), low=1)
            self._mark("hi", hi is not None)
            if hi is not None:
                seg.power_high = hi

        cad_text = self.v_cad.get().strip()
        cad_ok = cad_text == "" or (cad_text.isdigit() and 30 <= int(cad_text) <= 200)
        self._mark("cad", cad_ok)
        if cad_ok:
            seg.cadence = int(cad_text) if cad_text else None

        self._after_edit(seg)

    def _after_edit(self, seg: WorkoutSegment):
        if self.selected < len(self._rows):
            self._update_row(self._rows[self.selected], seg)
        self._update_hints(seg)
        self.refresh_summary()

    def _update_hints(self, seg: WorkoutSegment):
        self.lo_hint.configure(text=f"= {round(seg.power_low * self.ftp)} W  ·  {t.zone_for(seg.power_low)[1]}")
        self.hi_hint.configure(text=f"= {round(seg.power_high * self.ftp)} W  ·  {t.zone_for(seg.power_high)[1]}")
        self.dur_hint.configure(text=f"{t.fmt_time(seg.duration)}  (m:ss or minutes)")

    # --- Interval builder ----------------------------------------------------------
    def show_interval_builder(self):
        self._clear_editor()
        ctk.CTkLabel(self.editor, text="Add intervals", font=t.font(16, "bold"),
                     text_color=t.TEXT).pack(anchor="w", padx=18, pady=(14, 2))
        ctk.CTkLabel(self.editor, text="Repeated work and recovery blocks", font=t.font(12),
                     text_color=t.TEXT_MUTED).pack(anchor="w", padx=18, pady=(0, 8))

        actions = ctk.CTkFrame(self.editor, fg_color="transparent")
        actions.pack(fill="x", padx=18, pady=(6, 16), side="bottom")
        form = self._scroll_body()
        v = {k: ctk.StringVar(value=val) for k, val in
             (("reps", "5"), ("on_dur", "3:00"), ("on_pow", "105"), ("off_dur", "3:00"), ("off_pow", "55"))}
        entries = {}

        def make(key):
            def factory(m):
                entries[key] = _entry(m, v[key])
                return entries[key]
            return factory

        _field(form, "Repeats", make("reps"))[0].grid(row=0, column=0, sticky="ew", pady=4, padx=(0, 6))
        _field(form, "Work duration", make("on_dur"))[0].grid(row=1, column=0, sticky="ew", pady=4, padx=(0, 6))
        _field(form, "Work power (% FTP)", make("on_pow"))[0].grid(row=1, column=1, sticky="ew", pady=4, padx=(6, 0))
        _field(form, "Recovery duration", make("off_dur"), "0 for none")[0].grid(row=2, column=0, sticky="ew", pady=4, padx=(0, 6))
        _field(form, "Recovery power (% FTP)", make("off_pow"))[0].grid(row=2, column=1, sticky="ew", pady=4, padx=(6, 0))

        summary = ctk.CTkLabel(form, text="", font=t.font(12), text_color=t.TEXT_MUTED)
        summary.grid(row=3, column=0, columnspan=2, sticky="w", pady=(6, 0))

        def parse():
            reps = int(v["reps"].get()) if v["reps"].get().strip().isdigit() else None
            off_text = v["off_dur"].get().strip()
            values = {
                "reps": reps if reps and 1 <= reps <= 50 else None,
                "on_dur": d.parse_duration(v["on_dur"].get()),
                "on_pow": d.parse_percent(v["on_pow"].get(), low=1),
                "off_dur": 0 if off_text in ("0", "0:00") else d.parse_duration(off_text),
                "off_pow": d.parse_percent(v["off_pow"].get(), low=1),
            }
            for key, val in values.items():
                entries[key].configure(border_color=t.BORDER if val is not None else t.DANGER)
            return None if any(val is None for val in values.values()) else values

        def update_summary(*_a):
            p = parse()
            if p:
                total = p["reps"] * (p["on_dur"] + p["off_dur"])
                summary.configure(text=f"{p['reps']} × {t.fmt_time(p['on_dur'])} @ {round(p['on_pow'] * self.ftp)} W"
                                       f"  ·  adds {t.fmt_time(total)}")
            else:
                summary.configure(text="Fix the highlighted fields")

        for var in v.values():
            var.trace_add("write", update_summary)
        update_summary()

        def add():
            p = parse()
            if p:
                self._insert(d.make_intervals(p["reps"], p["on_dur"], p["on_pow"], p["off_dur"], p["off_pow"]))

        t.button(actions, "Cancel", self.show_editor, kind="ghost", height=38).pack(side="left", expand=True,
                                                                                   fill="x", padx=(0, 6))
        t.button(actions, "Add intervals", add, kind="primary", height=38).pack(side="left", expand=True,
                                                                                fill="x", padx=(6, 0))

    # --- Workout-level actions -----------------------------------------------------
    def _status(self, text: str, color: str = t.TEXT_MUTED):
        self.status_lbl.configure(text=text, text_color=color)

    def new_workout(self):
        self.workout = Workout(name="My workout", author=self.author_var.get() or "Me")
        self.name_var.set(self.workout.name)
        self.desc_var.set("")
        self.selected = None
        self.rebuild_list()
        self.select(None)
        self.refresh_summary()
        self._status("Started a new workout")

    def _check_ready(self) -> bool:
        if not self.workout.segments:
            self._status("Add at least one block first", t.DANGER)
            return False
        if not self.workout.name.strip():
            self._status("Give the workout a name first", t.DANGER)
            return False
        return True

    def save_zwo(self):
        if not self._check_ready():
            return
        default = re.sub(r"[^\w\- ]+", "", self.workout.name).strip().replace(" ", "_") or "workout"
        path = filedialog.asksaveasfilename(title="Save workout", defaultextension=".zwo",
                                            initialfile=f"{default}.zwo",
                                            filetypes=[("Zwift workout", "*.zwo")])
        if not path:
            return
        try:
            ZWOParser.export_to_zwo(self.workout, path)
            self._status(f"Saved to {os.path.basename(path)}", t.SUCCESS)
        except OSError as e:
            self._status(f"Could not save: {e}", t.DANGER)

    def use_workout(self):
        if self._check_ready():
            self.on_use(copy.deepcopy(self.workout))
