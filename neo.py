from __future__ import annotations

import logging
import queue
import sys
import threading
import time
import unicodedata

import customtkinter as ctk
import numpy as np
import pystray
from PIL import Image, ImageDraw

import agent
import config
import intents
import learning
import logsetup
import safety
import theme
from brain import Brain
from listener import Listener
from orb import Orb
from stt import Transcriber
from tts import Speaker

log = logging.getLogger("neo")

FONT = ("Segoe UI", 13)


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    text = text.encode("ascii", "ignore").decode("ascii")
    return text.strip()


# Segundos que NEO espera un "sí/no" hablado tras pedir confirmación (sin repetir "Neo").
CONFIRM_SECONDS = 12


class NeoApp:
    def __init__(self, root: ctk.CTk, start_hidden: bool) -> None:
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
        ctk.set_appearance_mode("dark")
        self.root.title("NEO")
        self.root.configure(fg_color=theme.BG)
        self.root.geometry("760x560")
        self.root.minsize(560, 440)

        # Header: orbe + (título + estado).
        header = ctk.CTkFrame(self.root, fg_color="transparent")
        header.pack(fill="x", padx=20, pady=(18, 8))

        self.orb = Orb(header)
        self.orb.canvas.pack(side="left", padx=(0, 16))

        titles = ctk.CTkFrame(header, fg_color="transparent")
        titles.pack(side="left", anchor="center")
        ctk.CTkLabel(
            titles, text="NEO", font=("Segoe UI Semibold", 30),
            text_color=theme.PURPLE,
        ).pack(anchor="w")
        self.status = ctk.CTkLabel(
            titles, text="Iniciando...", font=("Segoe UI", 13),
            text_color=theme.COMMENT,
        )
        self.status.pack(anchor="w")

        # Chat: contenedor desplazable con burbujas redondeadas.
        self.chat = ctk.CTkScrollableFrame(self.root, fg_color=theme.PANEL, corner_radius=14)
        self.chat.pack(fill="both", expand=True, padx=20, pady=8)

        ctk.CTkLabel(
            self.root, text='Escucha activa · di  "Neo, ..."  para hablarle',
            font=("Segoe UI", 12), text_color=theme.COMMENT,
        ).pack(pady=(0, 16))

    def _append(self, who: str, text: str, role: str) -> None:
        style = theme.bubble_style(role)
        row = ctk.CTkFrame(self.chat, fg_color="transparent")
        row.pack(fill="x", padx=6, pady=4)

        label = f"{who} {text}".strip() if who else text
        if role == "sys":
            bubble = ctk.CTkLabel(
                row, text=label, font=("Segoe UI", 11, "italic"),
                text_color=style["fg"], wraplength=520, justify="center",
            )
            bubble.pack(anchor="center")
            self._scroll_to_end()
            return

        bubble = ctk.CTkFrame(row, fg_color=style["bg"], corner_radius=14)
        bubble.pack(side="right" if style["anchor"] == "e" else "left")
        ctk.CTkLabel(
            bubble, text=label, font=FONT, text_color=style["fg"],
            wraplength=440, justify="left",
        ).pack(padx=14, pady=10)
        self._scroll_to_end()

    def _scroll_to_end(self) -> None:
        self.chat.update_idletasks()
        self.chat._parent_canvas.yview_moveto(1.0)

    def _set_status(self, text: str, color: str = theme.COMMENT) -> None:
        self.status.configure(text=text, text_color=color)

    def _emit_state(self, name: str) -> None:
        """Encola una transición de estado del orbe (thread-safe)."""
        self.events.put(("state", name))

    def _rest_state(self) -> str:
        """Estado de reposo: 'listening' si hay ventana de follow-up activa, si no 'idle'."""
        return "listening" if time.monotonic() < self.active_until else "idle"

    # ---------- bandeja ----------
    def _build_tray(self) -> pystray.Icon:
        image = Image.new("RGB", (64, 64), theme.BG)
        draw = ImageDraw.Draw(image)
        draw.ellipse((8, 8, 56, 56), outline=(189, 147, 249), width=4)  # morado Dracula
        draw.text((24, 22), "N", fill=(189, 147, 249))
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
            self._emit_state("idle")
        else:
            self.listener.pause()
            self._emit_state("paused")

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
        self._emit_state("transcribing")
        text = self.transcriber.transcribe(audio)
        if not text:
            self._emit_state(self._rest_state())
            return

        directed, command = self._resolve(text)
        if not directed:
            self._emit_state(self._rest_state())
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
            self._emit_state(self._rest_state())
            return

        self.events.put(("user", command or text))

        # 1) ¿hay algo esperando confirmación (acción sensible o plan del agente)?
        if self.pending_action is not None or self.pending_plan is not None:
            if self._answer_confirmation(command or text):
                return
            # No fue sí/no: se trata como petición nueva.
            self.pending_action = None
            self.pending_plan = None

        self._emit_state("thinking")
        reply = self._run_command(command) if command else "¿Dime, Mr. C?"

        self.events.put(("neo", reply))
        self._speak(reply)
        # Si quedó algo esperando "sí/no", abre una ventana corta para oírlo sin
        # repetir "Neo". Si no, exige el wake word (no interrumpe conversaciones).
        awaiting = self.pending_action is not None or self.pending_plan is not None
        window = CONFIRM_SECONDS if awaiting else config.FOLLOWUP_SECONDS
        self.active_until = time.monotonic() + window
        self._emit_state("awaiting" if awaiting else self._rest_state())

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
            self._emit_state(self._rest_state())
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
            self._emit_state(self._rest_state())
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
        self._emit_state("speaking")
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
        if kind == "state":
            self.orb.set_state(payload)
            self._set_status(theme.state_label(payload), theme.state_color(payload))
        elif kind == "ready":
            brain_desc = self.brain.describe() if self.brain else config.OLLAMA_MODEL
            self.orb.set_state("idle")
            self._set_status(f"En reposo · STT en {payload} · {brain_desc}", theme.COMMENT)
            self._append("", "NEO en línea. Aquí estoy, Mr. C.", "neo")
            self.tray.notify("NEO está activa y escuchando.", "NEO")
        elif kind == "fatal":
            self.orb.set_state("error")
            self._set_status("Error de arranque", theme.RED)
            self._append("[Sistema]", payload, "sys")
        elif kind == "user":
            self._append("Mr. C:", payload, "user")
        elif kind == "neo":
            self._append("NEO:", payload, "neo")
        elif kind == "error":
            self.orb.set_state("error")
            self._append("[Error]", payload, "sys")
            # Tras el parpadeo de error, vuelve al reposo.
            self.root.after(900, lambda: self.orb.set_state(self._rest_state()))


def main() -> None:
    logsetup.configure()
    start_hidden = "--hidden" in sys.argv
    root = ctk.CTk()
    NeoApp(root, start_hidden)
    root.mainloop()


if __name__ == "__main__":
    main()
