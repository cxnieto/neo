"""Overlay flotante de NEO: una "isla" en la parte superior de la pantalla.

En reposo es un círculo con el orbe; cuando NEO escucha, piensa o habla se estira en
una cápsula que muestra el estado y la última frase (inspirado en la Dynamic Island).
Siempre encima, sin bordes, arrastrable; doble clic abre la ventana principal.
"""
from __future__ import annotations

import logging
import time
from collections.abc import Callable

from neo.ui import theme

log = logging.getLogger("neo.overlay")

HEIGHT = 64
COLLAPSED = 64
EXPANDED = 400
ORB = 52
KEY = "#010203"        # color que Windows vuelve transparente
FRAME_MS = 16
CAPTION_SECONDS = 6.0  # cuánto queda visible la última frase de NEO
_ACTIVE = {"listening", "transcribing", "thinking", "speaking", "awaiting", "error"}


def pill_image(width: int, height: int = HEIGHT):
    """Cápsula antialiased sobre el color clave (se dibuja a 3× y se reduce)."""
    from PIL import Image, ImageDraw

    s = 3
    img = Image.new("RGB", (width * s, height * s), KEY)
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle((0, 0, width * s - 1, height * s - 1), radius=height * s // 2,
                           fill=theme.SURFACE, outline=theme.BORDER, width=s)
    return img.resize((width, height), Image.LANCZOS)


class Overlay:
    def __init__(self, root, on_open: Callable[[], None] | None = None) -> None:
        import tkinter as tk

        from neo.ui.orb import Orb

        self.root = root
        self.on_open = on_open
        self.win = tk.Toplevel(root)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        try:
            self.win.attributes("-transparentcolor", KEY)
        except Exception:  # noqa: BLE001
            log.warning("transparentcolor no soportado; overlay con fondo opaco.")
        self.win.configure(bg=KEY)

        self.canvas = tk.Canvas(self.win, width=EXPANDED, height=HEIGHT, bg=KEY,
                                highlightthickness=0, borderwidth=0)
        self.canvas.pack()
        self._pill = self.canvas.create_image(0, 0, anchor="nw")
        self._title = self.canvas.create_text(
            ORB + 18, HEIGHT // 2 - 9, anchor="w", fill=theme.TEXT,
            font=(theme.FONT_FAMILY, 11, "bold"), text="")
        self._text = self.canvas.create_text(
            ORB + 18, HEIGHT // 2 + 10, anchor="w", fill=theme.MUTED,
            font=(theme.FONT_FAMILY, 10), text="")

        pad = (HEIGHT - ORB) // 2
        self.orb = Orb(self.canvas, size=ORB, bg=theme.SURFACE, hud=False)
        self.orb.canvas.place(x=pad, y=pad)

        self._photos: dict[int, object] = {}
        self._width = float(COLLAPSED)
        self._state = "idle"
        self._caption = ""
        self._caption_at = 0.0
        self._center_x: int | None = None
        self._y = 14
        self._drag = (0, 0)
        for widget in (self.canvas, self.orb.canvas):
            widget.bind("<Button-1>", self._press)
            widget.bind("<B1-Motion>", self._move)
            widget.bind("<Double-Button-1>", lambda _e: self.on_open and self.on_open())

        self._last: tuple = ()
        self.visible = True
        self._animate()

    # ---------- API ----------
    def set_state(self, name: str) -> None:
        self._state = name
        try:
            self.orb.set_state(name)
        except Exception:  # noqa: BLE001
            pass

    def caption(self, text: str) -> None:
        self._caption = " ".join(text.split())
        self._caption_at = time.monotonic()

    def show(self) -> None:
        self.win.deiconify()
        self.win.attributes("-topmost", True)
        self.visible = True

    def hide(self) -> None:
        self.win.withdraw()
        self.visible = False

    def toggle(self) -> None:
        self.hide() if self.visible else self.show()

    def destroy(self) -> None:
        try:
            self.win.destroy()
        except Exception:  # noqa: BLE001
            pass

    # ---------- animación ----------
    def _texts(self) -> tuple[str, str]:
        recent = time.monotonic() - self._caption_at < CAPTION_SECONDS
        if self._state in _ACTIVE:
            return theme.state_label(self._state), self._caption if recent else ""
        if recent and self._caption:
            return "NEO", self._caption
        return "", ""

    def _animate(self) -> None:
        try:
            title, body = self._texts()
            target = EXPANDED if title else COLLAPSED
            self._width += (target - self._width) * 0.22
            width = round(self._width)
            if abs(width - target) <= 1:
                width = target
            frame = (width, title, body, self._state)
            if frame != self._last:
                self._last = frame
                self._draw(width, title, body)
        except Exception:  # noqa: BLE001  (ventana destruida)
            return
        self.win.after(FRAME_MS, self._animate)

    def _draw(self, width: int, title: str, body: str) -> None:
        from PIL import ImageTk

        if width not in self._photos:
            if len(self._photos) > 400:
                self._photos.clear()
            self._photos[width] = ImageTk.PhotoImage(pill_image(width))
        self.canvas.itemconfigure(self._pill, image=self._photos[width])
        self.canvas.configure(width=width)

        show_text = width > EXPANDED * 0.8
        room = max(0, (width - ORB - 36) // 7)
        self.canvas.itemconfigure(self._title, text=title if show_text else "",
                                  fill=theme.state_color(self._state))
        self.canvas.itemconfigure(self._text, text=_clip(body, room) if show_text else "")

        if self._center_x is None:
            self._center_x = self.win.winfo_screenwidth() // 2
        self.win.geometry(f"{width}x{HEIGHT}+{self._center_x - width // 2}+{self._y}")

    # ---------- arrastre ----------
    def _press(self, event) -> None:
        self._drag = (event.x_root, event.y_root)

    def _move(self, event) -> None:
        dx, dy = event.x_root - self._drag[0], event.y_root - self._drag[1]
        self._drag = (event.x_root, event.y_root)
        self._center_x = (self._center_x or 0) + dx
        self._y += dy
        self._last = ()


def _clip(text: str, chars: int) -> str:
    if len(text) <= chars:
        return text
    return "…" + text[-(chars - 1):] if chars > 1 else ""
