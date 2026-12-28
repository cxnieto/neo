"""Paleta de NEO: una línea para pedir cualquier cosa sin hablar y sin cambiar de ventana."""
from __future__ import annotations

from collections.abc import Callable

import customtkinter as ctk

from neo.ui import theme

WIDTH, ROW, ROWS = 660, 46, 7
Suggest = Callable[[str], list[tuple[str, str]]]


class Palette:
    def __init__(self, root: ctk.CTk, suggest: Suggest, submit: Callable[[str], None]) -> None:
        self.root, self.suggest, self.submit = root, suggest, submit
        self.found: list[tuple[str, str]] = []
        self.at = 0
        win = self.win = ctk.CTkToplevel(root, fg_color=theme.SURFACE)
        win.withdraw()
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        box = ctk.CTkFrame(win, fg_color=theme.SURFACE, corner_radius=0, border_width=1, border_color=theme.SKY)
        box.pack(fill="both", expand=True)
        self.entry = ctk.CTkEntry(box, height=62, border_width=0, fg_color=theme.SURFACE, text_color=theme.TEXT,
                                  font=ctk.CTkFont(theme.FONT_DISPLAY, 21),
                                  placeholder_text="Pídele algo a NEO", placeholder_text_color=theme.MUTED)
        self.entry.pack(fill="x", padx=18, pady=(4, 2))
        self.rows = []
        for i in range(ROWS):
            row = ctk.CTkFrame(box, height=ROW, fg_color=theme.SURFACE, corner_radius=8)
            row.pack_propagate(False)
            text = ctk.CTkLabel(row, text="", anchor="w", text_color=theme.TEXT,
                                font=ctk.CTkFont(theme.FONT_FAMILY, 15))
            text.pack(side="left", padx=14)
            origin = ctk.CTkLabel(row, text="", text_color=theme.MUTED, font=ctk.CTkFont(theme.FONT_FAMILY, 13))
            origin.pack(side="right", padx=14)
            for part in (row, text, origin):
                part.bind("<Button-1>", lambda _e, i=i: self._pick(i))
                part.bind("<Enter>", lambda _e, i=i: self._select(i))
            self.rows.append((row, text, origin))
        self.entry.bind("<KeyRelease>", self._typed)
        for key, step in (("<Down>", 1), ("<Up>", -1)):
            self.entry.bind(key, lambda _e, step=step: self._select(self.at + step))
        self.entry.bind("<Tab>", self._complete)
        self.entry.bind("<Return>", lambda _e: self._enter())
        self.entry.bind("<Escape>", lambda _e: self.hide())
        win.bind("<FocusOut>", lambda _e: win.after(80, self._left))
        self._last = None

    @property
    def visible(self) -> bool:
        return self.win.state() != "withdrawn"

    def toggle(self) -> None:
        self.hide() if self.visible else self.show()

    def show(self) -> None:
        self.entry.delete(0, "end")
        self._last = None
        self._refresh()
        self.win.deiconify()
        self.win.lift()
        self.win.focus_force()
        self.entry.focus_set()

    def hide(self) -> None:
        self.win.withdraw()

    def _left(self) -> None:
        try:
            inside = self.win.focus_get()
        except KeyError:  # Tk no conoce la ventana de otro programa
            inside = None
        if inside is None and self.visible:
            self.hide()

    def _typed(self, _event) -> None:
        if self.entry.get() != self._last:
            self._refresh()

    def _refresh(self) -> None:
        self._last = self.entry.get()
        typed = self._last.strip()
        found = self.suggest(typed)
        if typed and not (found and found[0][0].startswith("= ")):
            # Enter manda lo que escribiste. Una sugerencia solo sale si la eliges tú.
            found = [(typed, "Enter"), *(f for f in found if f[0].strip().lower() != typed.lower())]
        self.found = found[:ROWS]
        for i, (row, text, origin) in enumerate(self.rows):
            row.pack_forget()
            if i < len(self.found):
                text.configure(text=self.found[i][0].strip())
                origin.configure(text=self.found[i][1])
                row.pack(fill="x", padx=8, pady=(0, 2))
        self._select(0)
        scale = self.win._get_window_scaling()  # CTk multiplica el tamaño, no la posición
        height = 76 + len(self.found) * (ROW + 2) + (8 if self.found else 0)
        x = round((self.root.winfo_screenwidth() - WIDTH * scale) / 2)
        self.win.geometry(f"{WIDTH}x{height}+{x}+{self.root.winfo_screenheight() // 5}")

    def _select(self, i: int) -> None:
        self.at = i % len(self.found) if self.found else 0
        for k, (row, _text, _origin) in enumerate(self.rows):
            row.configure(fg_color=theme.RAISED if k == self.at and self.found else theme.SURFACE)

    def _complete(self, _event=None) -> str:
        if self.found:
            self.entry.delete(0, "end")
            self.entry.insert(0, self.found[self.at][0])
            self._refresh()
        return "break"

    def _pick(self, i: int) -> None:
        self.at = i
        self._enter()

    def _enter(self) -> None:
        if not self.found:
            return self.hide()
        chosen = self.found[self.at][0]
        if chosen.startswith("= "):
            self.root.clipboard_clear()
            self.root.clipboard_append(chosen[2:])
            return self.hide()
        if chosen.endswith(" "):   # "Toma nota: " necesita que escribas el resto
            self._complete()
            return None
        self.hide()
        self.submit(chosen)
        return None
