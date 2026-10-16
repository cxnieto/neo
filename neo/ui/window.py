"""Ventana principal de NEO (customtkinter). Solo pinta eventos del Assistant."""
from __future__ import annotations

import logging
import queue

import customtkinter as ctk

from neo.paths import BASE_DIR
from neo.ui import theme
from neo.ui.orb import Orb
from neo.ui.overlay import Overlay

log = logging.getLogger("neo.ui")

FONT = ("Segoe UI", 13)
POLL_MS = 50


class MainWindow:
    def __init__(self, root: ctk.CTk, events: queue.Queue[tuple[str, str]],
                 *, overlay: bool = False, on_ready=None) -> None:
        self.root = root
        self.events = events
        self.on_ready = on_ready
        self.overlay: Overlay | None = None
        self._live: ctk.CTkLabel | None = None  # burbuja de NEO que crece en streaming

        self._build()
        if overlay:
            self.overlay = Overlay(root)
        root.protocol("WM_DELETE_WINDOW", self.hide)
        root.after(POLL_MS, self._drain)

    # ---------- construcción ----------
    def _build(self) -> None:
        ctk.set_appearance_mode("dark")
        self.root.title("NEO")
        icon = BASE_DIR / "neo.ico"
        if icon.exists():
            try:
                self.root.iconbitmap(str(icon))
            except Exception:  # noqa: BLE001
                log.debug("No se pudo aplicar el icono de la ventana", exc_info=True)
        self.root.configure(fg_color=theme.BG)
        self.root.geometry("760x560")
        self.root.minsize(560, 440)

        header = ctk.CTkFrame(self.root, fg_color="transparent")
        header.pack(fill="x", padx=20, pady=(18, 8))
        self.orb = Orb(header)
        self.orb.canvas.pack(side="left", padx=(0, 16))

        titles = ctk.CTkFrame(header, fg_color="transparent")
        titles.pack(side="left", anchor="center")
        ctk.CTkLabel(titles, text="NEO", font=("Segoe UI Semibold", 30),
                     text_color=theme.PURPLE).pack(anchor="w")
        self.status = ctk.CTkLabel(titles, text="Iniciando...", font=("Segoe UI", 13),
                                   text_color=theme.COMMENT)
        self.status.pack(anchor="w")

        self.chat = ctk.CTkScrollableFrame(self.root, fg_color=theme.PANEL, corner_radius=14)
        self.chat.pack(fill="both", expand=True, padx=20, pady=8)

        ctk.CTkLabel(self.root, text='Escucha activa · di  "Neo, ..."  para hablarle',
                     font=("Segoe UI", 12), text_color=theme.COMMENT).pack(pady=(0, 16))

    # ---------- chat ----------
    def append(self, who: str, text: str, role: str) -> ctk.CTkLabel:
        style = theme.bubble_style(role)
        row = ctk.CTkFrame(self.chat, fg_color="transparent")
        row.pack(fill="x", padx=6, pady=4)
        label = f"{who} {text}".strip() if who else text

        if role == "sys":
            bubble = ctk.CTkLabel(row, text=label, font=("Segoe UI", 11, "italic"),
                                  text_color=style["fg"], wraplength=520, justify="center")
            bubble.pack(anchor="center")
        else:
            frame = ctk.CTkFrame(row, fg_color=style["bg"], corner_radius=14)
            frame.pack(side="right" if style["anchor"] == "e" else "left")
            bubble = ctk.CTkLabel(frame, text=label, font=FONT, text_color=style["fg"],
                                  wraplength=440, justify="left")
            bubble.pack(padx=14, pady=10)
        self._scroll_to_end()
        return bubble

    def _scroll_to_end(self) -> None:
        self.chat.update_idletasks()
        self.chat._parent_canvas.yview_moveto(1.0)

    def _stream(self, chunk: str) -> None:
        if self._live is None:
            self._live = self.append("NEO:", chunk, "neo")
            return
        self._live.configure(text=f"{self._live.cget('text')} {chunk}")
        self._scroll_to_end()

    # ---------- ventana / overlay ----------
    def toggle(self) -> None:
        self.show() if self.root.state() == "withdrawn" else self.hide()

    def show(self) -> None:
        self.root.deiconify()
        self.root.lift()

    def hide(self) -> None:
        self.root.withdraw()

    @property
    def overlay_visible(self) -> bool:
        return self.overlay is not None and self.overlay.visible

    def set_overlay(self, show: bool) -> None:
        if self.overlay is None:
            self.overlay = Overlay(self.root)
        self.overlay.show() if show else self.overlay.hide()

    def destroy(self) -> None:
        if self.overlay is not None:
            self.overlay.destroy()
        self.root.destroy()

    # ---------- eventos ----------
    def _drain(self) -> None:
        try:
            while True:
                self._handle(*self.events.get_nowait())
        except queue.Empty:
            pass
        self.root.after(POLL_MS, self._drain)

    def _set_state(self, state: str) -> None:
        self.orb.set_state(state)
        if self.overlay is not None:
            self.overlay.set_state(state)
        self.status.configure(text=theme.state_label(state), text_color=theme.state_color(state))

    def _handle(self, kind: str, payload: str) -> None:
        if kind == "state":
            self._set_state(payload)
        elif kind == "ready":
            self.orb.set_state("idle")
            self.status.configure(text=f"En reposo · {payload}", text_color=theme.COMMENT)
            self.append("", "NEO en línea. Aquí estoy, Mr. C.", "neo")
            if self.on_ready is not None:
                self.on_ready()
        elif kind == "fatal":
            self.orb.set_state("error")
            self.status.configure(text="Error de arranque", text_color=theme.RED)
            self.append("[Sistema]", payload, "sys")
        elif kind == "user":
            self._live = None
            self.append("Mr. C:", payload, "user")
        elif kind == "neo_chunk":
            self._stream(payload)
        elif kind == "neo":
            if self._live is not None:
                self._live.configure(text=f"NEO: {payload}")
                self._live = None
            else:
                self.append("NEO:", payload, "neo")
        elif kind == "overlay":
            self.set_overlay(payload == "show")
        elif kind == "error":
            self._live = None
            self.orb.set_state("error")
            self.append("[Error]", payload, "sys")
            self.root.after(900, lambda: self.orb.set_state("idle"))
