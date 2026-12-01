"""Ventana principal de NEO (customtkinter). Solo pinta eventos del Assistant.

Layout: barra lateral (orbe, estado, telemetría, acciones) + conversación con entrada
de texto. Los eventos llegan por una cola y se drenan en el hilo de Tk.
"""
from __future__ import annotations

import logging
import queue
import sys
from collections.abc import Callable
from datetime import datetime

import customtkinter as ctk

from neo.paths import BASE_DIR
from neo.ui import theme
from neo.ui.orb import Orb
from neo.ui.overlay import Overlay

log = logging.getLogger("neo.ui")

POLL_MS = 50
MAX_ROWS = 200  # mensajes en pantalla; los viejos siguen en conversation.db
SUGGESTIONS = ("¿Qué hora es?", "Abre Spotify", "¿Qué clima hace en Panamá?",
               "¿Qué recuerdas de mí?")


def _font(size: int, weight: str = "normal", family: str = theme.FONT_FAMILY) -> ctk.CTkFont:
    return ctk.CTkFont(family=family, size=size, weight=weight)


def dark_title_bar(root) -> None:
    """Barra de título oscura y del color del fondo (Windows 11; en 10 solo oscura)."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        root.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(root.winfo_id())
        dwm = ctypes.windll.dwmapi.DwmSetWindowAttribute
        on = ctypes.c_int(1)
        dwm(hwnd, 20, ctypes.byref(on), ctypes.sizeof(on))  # DWMWA_USE_IMMERSIVE_DARK_MODE
        r, g, b = theme.hex_rgb(theme.BG)
        color = ctypes.c_int(r | g << 8 | b << 16)
        dwm(hwnd, 35, ctypes.byref(color), ctypes.sizeof(color))  # DWMWA_CAPTION_COLOR
    except Exception:  # noqa: BLE001
        log.debug("Sin barra de título oscura", exc_info=True)


class MainWindow:
    def __init__(self, root: ctk.CTk, events: queue.Queue[tuple[str, str]], *,
                 overlay: bool = False, on_ready: Callable[[], None] | None = None,
                 on_submit: Callable[[str], None] | None = None,
                 on_pause: Callable[[], None] | None = None,
                 on_state: Callable[[str], None] | None = None) -> None:
        self.root = root
        self.events = events
        self.on_ready = on_ready
        self.on_submit = on_submit
        self.on_pause = on_pause
        self.on_state = on_state
        self.overlay: Overlay | None = None
        self._live: ctk.CTkLabel | None = None   # burbuja de NEO que crece en streaming
        self._typing: ctk.CTkFrame | None = None
        self._welcome: ctk.CTkFrame | None = None
        self._rows: list[ctk.CTkFrame] = []
        self._state = "starting"

        self._build()
        if overlay:
            self.overlay = Overlay(root, on_open=self.show)
        root.protocol("WM_DELETE_WINDOW", self.hide)
        root.after(POLL_MS, self._drain)

    # ---------- construcción ----------
    def _build(self) -> None:
        ctk.set_appearance_mode("dark")
        root = self.root
        root.title("NEO")
        icon = BASE_DIR / "neo.ico"
        if icon.exists() and sys.platform == "win32":
            try:
                root.iconbitmap(str(icon))
            except Exception:  # noqa: BLE001
                log.debug("No se pudo aplicar el icono de la ventana", exc_info=True)
        root.configure(fg_color=theme.BG)
        root.geometry("1040x680")
        root.minsize(820, 560)
        dark_title_bar(root)
        root.grid_columnconfigure(1, weight=1)
        root.grid_rowconfigure(0, weight=1)
        root.bind("<Escape>", lambda _e: self.hide())
        root.bind("<Control-l>", lambda _e: self.clear())

        self._build_sidebar()
        self._build_main()

    def _build_sidebar(self) -> None:
        side = ctk.CTkFrame(self.root, width=300, fg_color=theme.SURFACE, corner_radius=20,
                            border_width=1, border_color=theme.BORDER)
        side.grid(row=0, column=0, sticky="ns", padx=(16, 8), pady=16)
        side.grid_propagate(False)
        side.grid_columnconfigure(0, weight=1)

        self.orb = Orb(side, bg=theme.SURFACE)
        self.orb.canvas.grid(row=0, column=0, pady=(22, 4))

        ctk.CTkLabel(side, text="NEO", font=_font(34, "bold", theme.FONT_DISPLAY),
                     text_color=theme.TEXT).grid(row=1, column=0)
        ctk.CTkLabel(side, text="Asistente local · sin nube", font=_font(12),
                     text_color=theme.MUTED).grid(row=2, column=0, pady=(0, 12))

        pill = ctk.CTkFrame(side, fg_color=theme.RAISED, corner_radius=999,
                            border_width=1, border_color=theme.BORDER)
        pill.grid(row=3, column=0, padx=22, sticky="ew")
        self.status_dot = ctk.CTkLabel(pill, text="●", font=_font(14),
                                       text_color=theme.COMMENT, width=14)
        self.status_dot.pack(side="left", padx=(14, 6), pady=7)
        self.status = ctk.CTkLabel(pill, text=theme.state_label("starting"), font=_font(13),
                                   text_color=theme.TEXT, anchor="w")
        self.status.pack(side="left", fill="x", expand=True, padx=(0, 12))

        info = ctk.CTkFrame(side, fg_color="transparent")
        info.grid(row=4, column=0, padx=24, pady=(18, 0), sticky="ew")
        info.grid_columnconfigure(1, weight=1)
        self._info: dict[str, ctk.CTkLabel] = {}
        for i, (key, label) in enumerate((("stt", "Oído"), ("brain", "Cerebro"),
                                          ("latency", "Latencia"), ("mic", "Micrófono"))):
            ctk.CTkLabel(info, text=label, font=_font(12), text_color=theme.MUTED,
                         anchor="w").grid(row=i, column=0, sticky="w", pady=3)
            value = ctk.CTkLabel(info, text="—", font=_font(12, family=theme.FONT_MONO),
                                 text_color=theme.TEXT, anchor="e")
            value.grid(row=i, column=1, sticky="e", pady=3)
            self._info[key] = value

        side.grid_rowconfigure(5, weight=1)
        actions = ctk.CTkFrame(side, fg_color="transparent")
        actions.grid(row=6, column=0, padx=20, pady=20, sticky="ew")
        actions.grid_columnconfigure((0, 1), weight=1)
        self.pause_btn = self._button(actions, "Pausar escucha", self._toggle_pause)
        self.pause_btn.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        self._button(actions, "Overlay", lambda: self.set_overlay(not self.overlay_visible)
                     ).grid(row=1, column=0, sticky="ew", padx=(0, 4))
        self._button(actions, "A la bandeja", self.hide).grid(row=1, column=1, sticky="ew",
                                                              padx=(4, 0))

    def _build_main(self) -> None:
        main = ctk.CTkFrame(self.root, fg_color="transparent")
        main.grid(row=0, column=1, sticky="nsew", padx=(8, 16), pady=16)
        main.grid_columnconfigure(0, weight=1)
        main.grid_rowconfigure(1, weight=1)

        head = ctk.CTkFrame(main, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", pady=(4, 10))
        ctk.CTkLabel(head, text="Conversación", font=_font(20, "bold", theme.FONT_DISPLAY),
                     text_color=theme.TEXT).pack(side="left", padx=(4, 10))
        ctk.CTkLabel(head, text='di "Neo, …" o escribe abajo', font=_font(12),
                     text_color=theme.MUTED).pack(side="left", pady=(4, 0))
        self._button(head, "Limpiar", self.clear, width=84).pack(side="right")

        self.chat = ctk.CTkScrollableFrame(
            main, fg_color=theme.SURFACE, corner_radius=20, border_width=1,
            border_color=theme.BORDER, scrollbar_button_color=theme.BORDER,
            scrollbar_button_hover_color=theme.HOVER)
        self.chat.grid(row=1, column=0, sticky="nsew")
        self._show_welcome()

        bar = ctk.CTkFrame(main, fg_color=theme.RAISED, corner_radius=16, border_width=1,
                           border_color=theme.BORDER)
        bar.grid(row=2, column=0, sticky="ew", pady=(12, 0))
        bar.grid_columnconfigure(0, weight=1)
        self.entry = ctk.CTkEntry(bar, placeholder_text="Escribe a NEO…  (Enter para enviar)",
                                  font=_font(14), fg_color=theme.RAISED, border_width=0,
                                  text_color=theme.TEXT,
                                  placeholder_text_color=theme.MUTED, height=44)
        self.entry.grid(row=0, column=0, sticky="ew", padx=(14, 6), pady=6)
        self.entry.bind("<Return>", lambda _e: self._submit())
        ctk.CTkButton(bar, text="Enviar", width=92, height=36, corner_radius=12,
                      font=_font(13, "bold"), fg_color=theme.PURPLE, hover_color=theme.PINK,
                      text_color=theme.BG, command=self._submit
                      ).grid(row=0, column=1, padx=(0, 8), pady=8)

    @staticmethod
    def _button(master, text: str, command, width: int = 0) -> ctk.CTkButton:
        return ctk.CTkButton(master, text=text, command=command, height=34, corner_radius=12,
                             width=width or 140, font=_font(12), fg_color=theme.RAISED,
                             hover_color=theme.HOVER, border_width=1,
                             border_color=theme.BORDER, text_color=theme.TEXT)

    # ---------- chat ----------
    def _show_welcome(self) -> None:
        card = ctk.CTkFrame(self.chat, fg_color="transparent")
        card.pack(fill="x", pady=(70, 10))
        ctk.CTkLabel(card, text="¿En qué te ayudo, Mr. C?",
                     font=_font(22, "bold", theme.FONT_DISPLAY),
                     text_color=theme.TEXT).pack()
        ctk.CTkLabel(card, text="Habla con naturalidad o toca una sugerencia.",
                     font=_font(13), text_color=theme.MUTED).pack(pady=(4, 16))
        chips = ctk.CTkFrame(card, fg_color="transparent")
        chips.pack()
        for i, text in enumerate(SUGGESTIONS):
            ctk.CTkButton(chips, text=text, height=34, corner_radius=999, font=_font(12),
                          fg_color=theme.RAISED, hover_color=theme.HOVER, border_width=1,
                          border_color=theme.BORDER, text_color=theme.TEXT, width=0,
                          command=lambda t=text: self._submit(t)
                          ).grid(row=i // 2, column=i % 2, padx=5, pady=5, sticky="ew")
        self._welcome = card

    def _hide_welcome(self) -> None:
        if self._welcome is not None:
            self._welcome.destroy()
            self._welcome = None

    def append(self, text: str, role: str) -> ctk.CTkLabel:
        self._hide_welcome()
        self._hide_typing()
        style = theme.bubble_style(role)
        row = ctk.CTkFrame(self.chat, fg_color="transparent")
        row.pack(fill="x", padx=10, pady=(8, 0))
        self._rows.append(row)
        if len(self._rows) > MAX_ROWS:
            self._rows.pop(0).destroy()

        if role == "sys":
            label = ctk.CTkLabel(row, text=text, font=_font(12), text_color=style["fg"],
                                 wraplength=520, justify="center")
            label.pack(anchor="center", pady=4)
            self._scroll_to_end()
            return label

        side = "right" if style["anchor"] == "e" else "left"
        bubble = ctk.CTkFrame(row, fg_color=style["bg"], corner_radius=16, border_width=1,
                              border_color=style["border"])
        bubble.pack(side=side, anchor="e" if side == "right" else "w")
        if role == "neo":
            ctk.CTkLabel(bubble, text="NEO", font=_font(10, "bold"), text_color=theme.PURPLE,
                         height=14).pack(anchor="w", padx=14, pady=(8, 0))
        label = ctk.CTkLabel(bubble, text=text, font=_font(14), text_color=style["fg"],
                             wraplength=480, justify="left", anchor="w")
        label.pack(padx=14, pady=(2 if role == "neo" else 9, 9), anchor="w")
        ctk.CTkLabel(row, text=datetime.now().strftime("%H:%M"), font=_font(10),
                     text_color=theme.MUTED, height=12).pack(side=side, anchor="s", padx=6)
        self._scroll_to_end()
        return label

    def clear(self) -> None:
        for row in self._rows:
            row.destroy()
        self._rows.clear()
        self._live = None
        self._hide_typing()
        if self._welcome is None:
            self._show_welcome()

    def _scroll_to_end(self) -> None:
        self.chat.update_idletasks()
        self.chat._parent_canvas.yview_moveto(1.0)

    def _stream(self, chunk: str) -> None:
        if self._live is None:
            self._live = self.append(chunk, "neo")
            return
        self._live.configure(text=f"{self._live.cget('text')} {chunk}")
        self._scroll_to_end()

    # "NEO está pensando": tres puntos que laten mientras no hay respuesta.
    def _show_typing(self) -> None:
        if self._typing is not None or self._live is not None:
            return
        self._hide_welcome()
        row = ctk.CTkFrame(self.chat, fg_color="transparent")
        row.pack(fill="x", padx=10, pady=(8, 0))
        bubble = ctk.CTkFrame(row, fg_color=theme.RAISED, corner_radius=16, border_width=1,
                              border_color=theme.BORDER)
        bubble.pack(side="left")
        dots = [ctk.CTkLabel(bubble, text="●", font=_font(11), text_color=theme.BORDER,
                             width=10) for _ in range(3)]
        for i, d in enumerate(dots):
            d.pack(side="left", padx=(14 if i == 0 else 2, 14 if i == 2 else 2), pady=8)
        self._typing = row
        self._scroll_to_end()

        def pulse(step: int = 0) -> None:
            if self._typing is not row:
                return
            for i, d in enumerate(dots):
                d.configure(text_color=theme.PURPLE if i == step % 3 else theme.BORDER)
            row.after(220, pulse, step + 1)

        pulse()

    def _hide_typing(self) -> None:
        if self._typing is not None:
            self._typing.destroy()
            self._typing = None

    def _submit(self, text: str | None = None) -> None:
        if text is None:
            text = self.entry.get()
            self.entry.delete(0, "end")
        if text.strip() and self.on_submit is not None:
            self.on_submit(text.strip())

    def _toggle_pause(self) -> None:
        if self.on_pause is not None:
            self.on_pause()

    # ---------- ventana / overlay ----------
    def toggle(self) -> None:
        self.show() if self.root.state() == "withdrawn" else self.hide()

    def show(self) -> None:
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()
        self.entry.focus_set()

    def hide(self) -> None:
        self.root.withdraw()

    @property
    def overlay_visible(self) -> bool:
        return self.overlay is not None and self.overlay.visible

    def set_overlay(self, show: bool) -> None:
        if self.overlay is None:
            self.overlay = Overlay(self.root, on_open=self.show)
            self.overlay.set_state(self._state)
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
        self._state = state
        self.orb.set_state(state)
        if self.overlay is not None:
            self.overlay.set_state(state)
        color = theme.state_color(state)
        self.status.configure(text=theme.state_label(state))
        self.status_dot.configure(text_color=color)
        paused = state == "paused"
        self._info["mic"].configure(text="en pausa" if paused else "activo",
                                    text_color=theme.MUTED if paused else theme.GREEN)
        self.pause_btn.configure(text="Reanudar escucha" if paused else "Pausar escucha")
        if state == "thinking":
            self._show_typing()
        elif state != "speaking":
            self._hide_typing()
        if self.on_state is not None:
            self.on_state(state)

    def _handle(self, kind: str, payload: str) -> None:
        if kind == "state":
            self._set_state(payload)
        elif kind == "ready":
            stt, _, brain = payload.partition(" · ")
            self._info["stt"].configure(text=stt.replace("STT en ", "").upper())
            self._info["brain"].configure(text=_short(brain.rsplit(" · ", 1)[-1]))
            self._set_state("idle")
            if self.on_ready is not None:
                self.on_ready()
        elif kind == "fatal":
            self._set_state("error")
            self.status.configure(text="Error de arranque")
            self.append(payload, "sys")
        elif kind == "user":
            self._live = None
            self.append(payload, "user")
        elif kind == "neo_chunk":
            self._hide_typing()
            self._stream(payload)
            if self.overlay is not None:
                self.overlay.caption(payload)
        elif kind == "neo":
            if self._live is not None:
                self._live.configure(text=payload)
                self._live = None
            else:
                self.append(payload, "neo")
            if self.overlay is not None:
                self.overlay.caption(payload)
        elif kind == "latency":
            self._info["latency"].configure(text=f"{int(payload):,} ms".replace(",", " "))
        elif kind == "overlay":
            self.set_overlay(payload == "show")
        elif kind == "error":
            self._live = None
            self._set_state("error")
            self.append(payload, "sys")
            self.root.after(900, lambda: self._set_state("idle"))


def _short(text: str, limit: int = 22) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"
