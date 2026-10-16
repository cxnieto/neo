"""Arranque de NEO: conecta el Assistant (lógica) con la ventana y la bandeja."""
from __future__ import annotations

import queue
import sys
import threading

import customtkinter as ctk

from neo import config, logsetup
from neo.assistant import Assistant
from neo.ui.tray import build_tray
from neo.ui.window import MainWindow


def main() -> None:
    logsetup.configure()
    events: queue.Queue[tuple[str, str]] = queue.Queue()
    root = ctk.CTk()
    assistant = Assistant(lambda kind, payload: events.put((kind, payload)))

    tray = None

    def on_ready() -> None:
        tray.notify("NEO está activa y escuchando.", "NEO")

    window = MainWindow(root, events, overlay=config.OVERLAY_ENABLED, on_ready=on_ready)

    def quit_app() -> None:
        assistant.stop()
        tray.stop()
        root.after(0, window.destroy)

    tray = build_tray(
        on_toggle=lambda: root.after(0, window.toggle),
        on_pause=assistant.toggle_pause,
        is_paused=lambda: assistant.paused,
        on_overlay=lambda: root.after(0, lambda: window.set_overlay(not window.overlay_visible)),
        overlay_visible=lambda: window.overlay_visible,
        on_quit=quit_app,
    )
    threading.Thread(target=tray.run, name="neo-tray", daemon=True).start()
    assistant.start()

    if "--hidden" in sys.argv:
        window.hide()
    root.mainloop()


if __name__ == "__main__":
    main()
