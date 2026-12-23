"""Phone remote screen: the QR code and link that open the remote on a phone."""
import tkinter as tk
from typing import Callable, List, Optional

import customtkinter as ctk

from src.remote.server import RemoteServer
from src.ui import theme as t

QR_PIXELS = 300   # the drawn code's size, quiet zone included
QR_BORDER = 4     # quiet-zone modules around the code, as the QR standard asks


def qr_matrix(text: str) -> Optional[List[List[bool]]]:
    """The QR code for text as rows of dark (True) / light modules, or None without segno."""
    try:
        import segno
    except ImportError:
        return None
    return [[bool(cell) for cell in row] for row in segno.make(text, error="m").matrix]


class RemoteView(ctk.CTkFrame):
    def __init__(self, master, server: RemoteServer, on_back_callback: Callable[[], None],
                 on_new_link: Callable[[], None]):
        super().__init__(master, fg_color=t.BG, corner_radius=0)
        self.server = server
        self.on_new_link = on_new_link

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.grid(row=0, column=0, sticky="ew", padx=32, pady=(24, 12))
        self.default_focus = t.button(bar, "←  Hub", on_back_callback, kind="ghost", width=90, height=36,
                                      font=t.font(13, "bold"))
        self.default_focus.pack(side="left")
        titles = ctk.CTkFrame(bar, fg_color="transparent")
        titles.pack(side="left", padx=18)
        ctk.CTkLabel(titles, text="Phone remote", font=t.font(22, "bold"), text_color=t.TEXT).pack(anchor="w")
        ctk.CTkLabel(titles, text="Start, pause, change intensity and see your numbers from your phone",
                     font=t.font(12), text_color=t.TEXT_MUTED).pack(anchor="w")

        body = t.card(self)
        body.grid(row=1, column=0, sticky="nsew", padx=32, pady=(6, 32))
        body.grid_columnconfigure(1, weight=1)

        qr_box = ctk.CTkFrame(body, fg_color="transparent")
        qr_box.grid(row=0, column=0, sticky="n", padx=(28, 12), pady=28)
        # White canvas: phone cameras read dark-on-light codes most reliably.
        self.qr = tk.Canvas(qr_box, width=QR_PIXELS, height=QR_PIXELS, bg="#ffffff", highlightthickness=0)
        self.qr.pack()

        info = ctk.CTkFrame(body, fg_color="transparent")
        info.grid(row=0, column=1, sticky="nsew", padx=(12, 28), pady=28)
        t.eyebrow(info, "How to connect").pack(anchor="w")
        steps = ("1.  Put your phone on the same Wi-Fi as this computer.",
                 "2.  Scan the code with the phone's camera and open the link.",
                 "3.  Optional: add the page to your home screen. The link stays the same next time.")
        for step in steps:
            ctk.CTkLabel(info, text=step, font=t.font(15), text_color=t.TEXT, justify="left",
                         wraplength=520).pack(anchor="w", pady=(8, 0))

        t.eyebrow(info, "Or type this address").pack(anchor="w", pady=(24, 4))
        self.url_entry = ctk.CTkEntry(info, height=42, corner_radius=12, font=t.font(14, "bold"),
                                      fg_color=t.SURFACE_2, border_color=t.BORDER, text_color=t.TEXT)
        self.url_entry.pack(fill="x")

        self.status = ctk.CTkLabel(info, text="", font=t.font(12), text_color=t.TEXT_MUTED, justify="left",
                                   wraplength=520)
        self.status.pack(anchor="w", pady=(10, 0))

        ctk.CTkLabel(info, text="Anyone on your Wi-Fi with this link can control the trainer. "
                                "Make a new link to lock out phones that had the old one.",
                     font=t.font(12), text_color=t.TEXT_MUTED, justify="left", wraplength=520
                     ).pack(anchor="w", pady=(24, 8))
        t.button(info, "New link", self._new_link, kind="ghost", width=130, height=40).pack(anchor="w")

        self.refresh()

    def _new_link(self):
        self.on_new_link()
        self.refresh()

    def refresh(self):
        url = self.server.url()
        self.url_entry.configure(state="normal")
        self.url_entry.delete(0, "end")
        self.url_entry.insert(0, url)
        self.url_entry.configure(state="readonly")
        if self.server.running:
            self.status.configure(text=f"Remote is on (port {self.server.port}).", text_color=t.SUCCESS)
        else:
            self.status.configure(text=f"The remote could not start. {self.server.error or ''}",
                                  text_color=t.DANGER)
        self._draw_qr(url)

    def _draw_qr(self, url: str):
        self.qr.delete("all")
        matrix = qr_matrix(url)
        if matrix is None:
            self.qr.create_text(QR_PIXELS / 2, QR_PIXELS / 2, width=QR_PIXELS - 40, fill="#000000",
                                text="Install the 'segno' package to show a QR code.\nType the address instead.")
            return
        modules = len(matrix) + 2 * QR_BORDER
        cell = QR_PIXELS // modules
        offset = (QR_PIXELS - cell * modules) // 2 + QR_BORDER * cell
        for y, row in enumerate(matrix):
            for x, dark in enumerate(row):
                if dark:
                    x0, y0 = offset + x * cell, offset + y * cell
                    self.qr.create_rectangle(x0, y0, x0 + cell, y0 + cell, fill="#000000", width=0)
