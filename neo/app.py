"""Arranque de NEO: conecta el Assistant (lógica) con la ventana y la bandeja."""
from __future__ import annotations

import queue
import sys
import threading
import webbrowser

import customtkinter as ctk

from neo import config, logsetup, worker
from neo.assistant import Assistant
from neo.ui import hotkey
from neo.ui import tray as tray_ui
from neo.ui.window import MainWindow


def main() -> None:
    logsetup.configure()
    events: queue.Queue[tuple[str, str]] = queue.Queue()
    root = ctk.CTk()
    assistant = Assistant(lambda kind, payload: events.put((kind, payload)))

    tray = None
    last_state = [""]

    def on_ready() -> None:
        tray.notify("NEO está activa y escuchando.", "NEO")

    def on_state(state: str) -> None:
        if tray is not None and state != last_state[0]:
            last_state[0] = state
            tray_ui.set_state(tray, state)

    window = MainWindow(root, events, overlay=config.OVERLAY_ENABLED, on_ready=on_ready,
                        on_submit=assistant.submit_text, on_pause=assistant.toggle_pause,
                        on_state=on_state, skills=assistant.skills)

    def quit_app() -> None:
        assistant.stop()
        if background is not None:
            background.terminate()  # los trabajos a medias siguen la próxima vez
        tray.stop()
        root.after(0, window.destroy)

    tray = tray_ui.build_tray(
        on_toggle=lambda: root.after(0, window.toggle),
        on_pause=assistant.toggle_pause,
        is_paused=lambda: assistant.paused,
        on_overlay=lambda: root.after(0, lambda: window.set_overlay(not window.overlay_visible)),
        overlay_visible=lambda: window.overlay_visible,
        on_panel=lambda: webbrowser.open(f"http://127.0.0.1:{config.PANEL_PORT}"),
        on_palette=lambda: root.after(0, window.open_palette),
        on_quit=quit_app,
    )
    threading.Thread(target=tray.run, name="neo-tray", daemon=True).start()
    # Un hilo que no es el de Tk solo deja el aviso; la ventana lo recoge.
    hotkey.listen(config.PALETTE_HOTKEY, lambda: events.put(("palette", "")))
    assistant.start()
    background = worker.spawn()

    if "--hidden" in sys.argv:
        window.hide()
    root.mainloop()


if __name__ == "__main__":
    main()
