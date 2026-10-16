from __future__ import annotations

import logging

from neo.ui import theme
from neo.ui.orb import SIZE, Orb

log = logging.getLogger("neo.overlay")


class Overlay:
    """Orbe flotante always-on-top, sin bordes y con fondo transparente.

    Lo más cercano realista a un 'holograma' de JARVIS sobre el escritorio.
    El color exacto ``theme.BG`` del Canvas se declara transparente, así solo
    se ve el orbe. Se puede arrastrar con el mouse y refleja el estado de NEO.
    """

    def __init__(self, root) -> None:
        import tkinter as tk

        self.root = root
        self.win = tk.Toplevel(root)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        try:
            self.win.attributes("-transparentcolor", theme.BG)
        except Exception:  # noqa: BLE001
            log.warning("transparentcolor no soportado; overlay con fondo opaco.")
        self.win.configure(bg=theme.BG)

        self.orb = Orb(self.win)
        self.orb.canvas.pack()

        # Esquina inferior derecha por defecto.
        self.win.update_idletasks()
        sw = self.win.winfo_screenwidth()
        sh = self.win.winfo_screenheight()
        self.win.geometry(f"{SIZE}x{SIZE}+{sw - SIZE - 30}+{sh - SIZE - 80}")

        # Arrastrable.
        self.orb.canvas.bind("<Button-1>", self._press)
        self.orb.canvas.bind("<B1-Motion>", self._drag)
        self._dx = self._dy = 0

        self._visible = True

    def _press(self, event) -> None:
        self._dx, self._dy = event.x, event.y

    def _drag(self, event) -> None:
        x = self.win.winfo_x() + event.x - self._dx
        y = self.win.winfo_y() + event.y - self._dy
        self.win.geometry(f"+{x}+{y}")

    def set_state(self, name: str) -> None:
        try:
            self.orb.set_state(name)
        except Exception:  # noqa: BLE001
            pass

    def show(self) -> None:
        self.win.deiconify()
        self.win.attributes("-topmost", True)
        self._visible = True

    def hide(self) -> None:
        self.win.withdraw()
        self._visible = False

    def toggle(self) -> None:
        self.hide() if self._visible else self.show()

    def destroy(self) -> None:
        try:
            self.win.destroy()
        except Exception:  # noqa: BLE001
            pass
