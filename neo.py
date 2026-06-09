from __future__ import annotations

import logging
import queue
import sys
import threading
import time
import tkinter as tk
import unicodedata
from tkinter import scrolledtext

import numpy as np
import pystray
from PIL import Image, ImageDraw

import agent
import config
import intents
import learning
import logsetup
import safety
from brain import Brain
from listener import Listener
from stt import Transcriber
from tts import Speaker

log = logging.getLogger("neo")

BG = "#0a0e14"
PANEL = "#10161f"
ACCENT = "#33c4ff"
USER_FG = "#8be9fd"
NEO_FG = "#adf0c0"
DIM = "#5a6b7a"
WARN = "#ffb86c"
ERR = "#ff5f56"
FONT = ("Consolas", 12)


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    text = text.encode("ascii", "ignore").decode("ascii")
    return text.strip()


# Segundos que NEO espera un "sí/no" hablado tras pedir confirmación (sin repetir "Neo").
CONFIRM_SECONDS = 12


class NeoApp:
    def __init__(self, root: tk.Tk, start_hidden: bool) -> None:
        self.root = root
        self.events: queue.Queue[tuple[str, str]] = queue.Queue()
        self.utterances: queue.Queue[np.ndarray] = queue.Queue()

        self.transcriber: Transcriber | None = None
        self.brain: Brain | None = None
        self.speaker: Speaker | None = None
        self.listener = Listener(self._on_utterance)

        self.active_until = 0.0
        self.speaking = False
        self.pending_action = None
        self.pending_plan: agent.Plan | None = None
        self.pending_tier: str = safety.CONFIRM
        self._pending_action_name: str = ""
        self._pending_args: dict = {}
        self._pending_request = ""
        self._wake_set = {_normalize(w) for w in config.WAKE_WORDS}

        self._build_ui()
        self.tray = self._build_tray()
        threading.Thread(target=self.tray.run, daemon=True).start()
        threading.Thread(target=self._worker, daemon=True).start()
        self.root.after(50, self._drain_events)

        self.root.protocol("WM_DELETE_WINDOW", self.hide_window)
        if start_hidden:
            self.root.withdraw()

    # ---------- UI ----------
    def _build_ui(self) -> None:
        self.root.title("NEO")
        self.root.configure(bg=BG)
        self.root.geometry("760x520")
        self.root.minsize(560, 400)

        tk.Label(
            self.root, text="N E O", font=("Consolas", 22, "bold"), fg=ACCENT, bg=BG
        ).pack(pady=(16, 4))

        self.status = tk.Label(
            self.root, text="Iniciando...", font=("Consolas", 10), fg=DIM, bg=BG
        )
        self.status.pack()

        box = tk.Frame(self.root, bg=ACCENT)
        box.pack(fill="both", expand=True, padx=16, pady=12)
        self.transcript = scrolledtext.ScrolledText(
            box, wrap="word", font=FONT, bg=PANEL, fg="#e6edf3",
            insertbackground="#e6edf3", relief="flat", padx=14, pady=14,
            state="disabled", borderwidth=0,
        )
        self.transcript.pack(fill="both", expand=True, padx=2, pady=2)
        self.transcript.tag_config("user", foreground=USER_FG, font=("Consolas", 12, "bold"))
        self.transcript.tag_config("neo", foreground=NEO_FG)
        self.transcript.tag_config("sys", foreground=DIM, font=("Consolas", 10, "italic"))

        tk.Label(
            self.root, text='Escucha activa · di  "Neo, ..."  para hablarle',
            font=("Consolas", 11), fg=DIM, bg=BG,
        ).pack(pady=(0, 14))

    def _append(self, who: str, text: str, tag: str) -> None:
        self.transcript.configure(state="normal")
        if who:
            self.transcript.insert("end", f"{who} ", tag)
        self.transcript.insert("end", f"{text}\n\n", tag)
        self.transcript.see("end")
        self.transcript.configure(state="disabled")

    def _set_status(self, text: str, color: str = DIM) -> None:
        self.status.configure(text=text, fg=color)

    # ---------- bandeja ----------
    def _build_tray(self) -> pystray.Icon:
        image = Image.new("RGB", (64, 64), BG)
        draw = ImageDraw.Draw(image)
        draw.ellipse((8, 8, 56, 56), outline=(51, 196, 255), width=4)
        draw.text((24, 22), "N", fill=(51, 196, 255))
        menu = pystray.Menu(
            pystray.MenuItem("Mostrar / Ocultar", self._tray_toggle, default=True),
            pystray.MenuItem("Pausar escucha", self._tray_pause, checked=lambda i: self.listener_paused()),
            pystray.MenuItem("Salir", self._tray_quit),
        )
        return pystray.Icon("neo", image, "NEO", menu)

    def listener_paused(self) -> bool:
        return self.listener._paused.is_set()

    def _tray_toggle(self, _icon=None, _item=None) -> None:
        self.root.after(0, self._toggle_window)

    def _tray_pause(self, _icon=None, _item=None) -> None:
        if self.listener_paused():
            self.listener.resume()
            self.root.after(0, lambda: self._set_status("Escuchando...", NEO_FG))
        else:
            self.listener.pause()
            self.root.after(0, lambda: self._set_status("Escucha en pausa", WARN))

    def _tray_quit(self, _icon=None, _item=None) -> None:
        self.listener.stop()
        self.tray.stop()
        self.root.after(0, self.root.destroy)

    def _toggle_window(self) -> None:
        if self.root.state() == "withdrawn":
            self.show_window()
        else:
            self.hide_window()

    def show_window(self) -> None:
        self.root.deiconify()
        self.root.lift()

    def hide_window(self) -> None:
        self.root.withdraw()

    # ---------- audio ----------
    def _on_utterance(self, audio: np.ndarray) -> None:
        if not self.speaking:
            self.utterances.put(audio)

    def _worker(self) -> None:
        try:
            transcriber = Transcriber()
            brain = Brain()
            speaker = Speaker()
        except Exception as exc:  # noqa: BLE001
            log.exception("Fallo de arranque de NEO")
            self.events.put(("fatal", str(exc)))
            return
        self.transcriber, self.brain, self.speaker = transcriber, brain, speaker
        self.listener.start()
        self.events.put(("ready", transcriber.device))
        log.info("NEO listo · STT en %s · %s", transcriber.device, brain.describe())

        while True:
            audio = self.utterances.get()
            try:
                self._handle_utterance(audio)
            except Exception as exc:  # noqa: BLE001
                log.exception("Error procesando un turno de voz")
                self.events.put(("error", str(exc)))

    def _handle_utterance(self, audio: np.ndarray) -> None:
        assert self.transcriber and self.brain and self.speaker
        text = self.transcriber.transcribe(audio)
        if not text:
            return

        directed, command = self._resolve(text)
        if not directed:
            return

        # 0) Freno de pánico: cancela lo pendiente y se detiene (sigue escuchando).
        if config.PANIC_ENABLED and safety.is_panic(command or text):
            self.events.put(("user", command or text))
            self.pending_action = None
            self.pending_plan = None
            safety.audit("PANIC", "panic", safety.HIGH, outcome="abortado")
            msg = "Cancelado, Mr. C. Aquí me detengo."
            self.events.put(("neo", msg))
            self._speak(msg)
            self.active_until = time.monotonic() + config.FOLLOWUP_SECONDS
            return

        self.events.put(("user", command or text))

        # 1) ¿hay algo esperando confirmación (acción sensible o plan del agente)?
        if self.pending_action is not None or self.pending_plan is not None:
            if self._answer_confirmation(command or text):
                return
            # No fue sí/no: se trata como petición nueva.
            self.pending_action = None
            self.pending_plan = None

        reply = self._run_command(command) if command else "¿Dime, Mr. C?"

        self.events.put(("neo", reply))
        self._speak(reply)
        # Si quedó algo esperando "sí/no", abre una ventana corta para oírlo sin
        # repetir "Neo". Si no, exige el wake word (no interrumpe conversaciones).
        awaiting = self.pending_action is not None or self.pending_plan is not None
        window = CONFIRM_SECONDS if awaiting else config.FOLLOWUP_SECONDS
        self.active_until = time.monotonic() + window

    def _run_command(self, command: str) -> str:
        """Resuelve un turno y devuelve la respuesta hablada.

        Deja en ``pending_action``/``pending_plan`` lo que quede esperando un "sí".
        """
        if not config.AGENT_ENABLED:
            return self._classic(command)

        # Órdenes simples → regex (instantáneo). Lo compuesto/objetivo → agente.
        if not agent.looks_compound(command):
            cmd = intents.parse(command)
            if cmd is not None:
                return self._dispatch_command(cmd)
        return self._agent(command)

    def _dispatch_command(self, cmd: intents.Command) -> str:
        """Aplica la política de seguridad a un Command de intents."""
        t = safety.tier(cmd.action) if cmd.action else safety.LOW
        if safety.needs_confirm(t):
            self.pending_action = cmd.run
            self.pending_tier = t
            self._pending_action_name = cmd.action
            self._pending_args = cmd.args
            desc = agent.ACTIONS[cmd.action]["phrase"](cmd.args) \
                if cmd.action in agent.ACTIONS else "esa acción"
            return safety.confirm_prompt(t, desc)
        result = cmd.run()
        if cmd.action:
            safety.audit("EXEC", cmd.action, t, confirmed=False, outcome="ok", args=cmd.args)
        return result

    def _classic(self, command: str) -> str:
        assert self.brain
        cmd = intents.parse(command)
        if cmd is not None:
            return self._dispatch_command(cmd)
        reply = self.brain.ask(command)
        if self.brain.pending is not None:
            self.pending_action = self.brain.pending[0]
            self.pending_tier = safety.CONFIRM
        return reply

    def _agent(self, command: str) -> str:
        assert self.brain
        result = agent.propose(self.brain, command)
        if result.plan is not None:
            self.pending_plan = result.plan
            self.pending_tier = result.plan.tier()
            self._pending_request = command  # para registrar la experiencia con el sí/no
            return result.plan.summary()
        return result.speech or "¿Me lo repites, Mr. C?"

    @staticmethod
    def _plan_steps(plan: agent.Plan) -> list[dict]:
        return [{"name": s.name, "args": s.args} for s in plan.steps]

    def _answer_confirmation(self, text: str) -> bool:
        """Resuelve un sí/no pendiente. Devuelve True si ya gestionó el turno."""
        if safety.affirm_ok(text, self.pending_tier):
            if self.pending_plan is not None:
                plan = self.pending_plan
                request = self._pending_request
                self.pending_plan = None
                outcome = "ok"
                try:
                    result = plan.execute()
                except Exception as exc:  # noqa: BLE001
                    result = f"No pude completar el plan: {exc}"
                    outcome = "failed"
                learning.record(request, self._plan_steps(plan), outcome)
            else:
                action = self.pending_action
                name = self._pending_action_name
                args = self._pending_args
                self.pending_action = None
                outcome = "ok"
                try:
                    result = action()
                except Exception as exc:  # noqa: BLE001
                    result = f"No pude completar la acción: {exc}"
                    outcome = f"error: {exc}"
                if name:
                    safety.audit("EXEC", name, self.pending_tier,
                                 confirmed=True, outcome=outcome, args=args)
            self.events.put(("neo", result))
            self._speak(result)
            self.active_until = time.monotonic() + config.FOLLOWUP_SECONDS
            return True
        if safety.is_negate(text):
            if self.pending_plan is not None:
                learning.record(
                    self._pending_request, self._plan_steps(self.pending_plan), "rejected"
                )
            else:
                safety.audit("REJECT", self._pending_action_name or "accion",
                             self.pending_tier, confirmed=False, outcome="rechazado")
            self.pending_action = None
            self.pending_plan = None
            msg = "Entendido, Mr. C. Lo dejo así."
            self.events.put(("neo", msg))
            self._speak(msg)
            self.active_until = time.monotonic() + config.FOLLOWUP_SECONDS
            return True
        return False

    def _resolve(self, text: str) -> tuple[bool, str]:
        if time.monotonic() < self.active_until:
            return True, text.strip()
        words = text.strip().split()
        if not words:
            return False, ""
        first = _normalize(words[0]).strip(".,!?¿¡-")
        if first in self._wake_set:
            return True, " ".join(words[1:]).strip()
        return False, ""

    def _speak(self, text: str) -> None:
        self.speaking = True
        self.listener.pause()
        try:
            self.speaker.say(text)
        finally:
            self.listener.resume()
            self.speaking = False

    # ---------- eventos GUI ----------
    def _drain_events(self) -> None:
        try:
            while True:
                kind, payload = self.events.get_nowait()
                self._handle_event(kind, payload)
        except queue.Empty:
            pass
        self.root.after(50, self._drain_events)

    def _handle_event(self, kind: str, payload: str) -> None:
        if kind == "ready":
            brain_desc = self.brain.describe() if self.brain else config.OLLAMA_MODEL
            self._set_status(f"Escuchando... · STT en {payload} · {brain_desc}", NEO_FG)
            self._append("", "NEO en línea. Aquí estoy, Mr. C.", "neo")
            self.tray.notify("NEO está activa y escuchando.", "NEO")
        elif kind == "fatal":
            self._set_status("Error de arranque", ERR)
            self._append("[Sistema]", payload, "sys")
        elif kind == "user":
            self._append("Mr. C:", payload, "user")
        elif kind == "neo":
            self._append("NEO:", payload, "neo")
        elif kind == "error":
            self._append("[Error]", payload, "sys")


def main() -> None:
    logsetup.configure()
    start_hidden = "--hidden" in sys.argv
    root = tk.Tk()
    NeoApp(root, start_hidden)
    root.mainloop()


if __name__ == "__main__":
    main()
