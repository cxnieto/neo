"""Orquestador de NEO: oído → transcripción → decisión → voz.

No conoce la GUI. Publica lo que pasa con ``emit(kind, payload)`` y la vista
(``neo.ui.window``) lo pinta. Así la lógica de voz se prueba sin Tk.

Eventos: ``state`` (estado del orbe), ``ready``, ``fatal``, ``error``, ``user``,
``neo_chunk`` (una frase en streaming), ``neo`` (respuesta completa),
``overlay`` ("show"/"hide"), ``latency`` (ms hasta el primer audio del turno).

Entrada: voz (``Listener``) o texto escrito en la ventana (``submit_text``).
"""
from __future__ import annotations

import logging
import queue
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field

import numpy as np

from neo import config, safety
from neo.audio import voiceid
from neo.audio.listener import Listener
from neo.brain import agent, intents
from neo.memory import learning
from neo.metrics import TurnTimer
from neo.proactive import Monitor, Proactive
from neo.system import vision
from neo.text import normalize

log = logging.getLogger("neo")

Emit = Callable[[str, str], None]
Reply = str | Iterator[str]  # texto listo o frases que llegan en streaming

# Segundos que NEO espera un "sí/no" hablado tras pedir confirmación (sin repetir "Neo").
CONFIRM_SECONDS = 12

# Techo de seguridad: si el TTS se cuelga y is_playing() nunca baja, cortamos para
# que el worker no quede atrapado en el loop de habla y NEO siga escuchando.
MAX_SPEAK_SECONDS = 90

_PUNCT = ".,!?¿¡-"


@dataclass
class Pending:
    """Algo que espera un "sí/no": una acción suelta o un plan del agente."""

    tier: str
    run: Callable[[], str] | None = None
    plan: agent.Plan | None = None
    action: str = ""
    args: dict = field(default_factory=dict)
    request: str = ""


class Assistant:
    def __init__(self, emit: Emit) -> None:
        self.emit = emit
        self.utterances: queue.Queue[np.ndarray | str] = queue.Queue()
        self.bargein_q: queue.Queue[np.ndarray] = queue.Queue()
        self.listener = Listener(self._on_utterance)
        self.proactive = Proactive(self._announce)

        self.transcriber = None
        self.brain = None
        self.speaker = None

        self.active_until = 0.0
        self.speaking = False
        self.pending: Pending | None = None
        self._wake_set = {normalize(w) for w in config.WAKE_WORDS}

        # Voz serializada: proactividad y barge-in pueden competir por el audio.
        self._speak_lock = threading.Lock()
        self._last_audio: np.ndarray | None = None  # último turno (para speaker ID)

        self._timer: TurnTimer | None = None          # latencia del turno en curso
        self._enroll: list[np.ndarray] | None = None  # muestras de voz en curso
        self._watch: Monitor | None = None           # vigilancia de pantalla
        self._typed = False                          # el turno en curso llegó escrito

    # ---------- ciclo de vida ----------
    def start(self) -> None:
        threading.Thread(target=self._worker, name="neo-worker", daemon=True).start()

    def stop(self) -> None:
        self.proactive.stop()
        self.listener.stop()
        if self.speaker is not None:
            self.speaker.close()

    @property
    def paused(self) -> bool:
        return self.listener.paused

    def toggle_pause(self) -> None:
        if self.paused:
            self.listener.resume()
            self._state("idle")
        else:
            self.listener.pause()
            self._state("paused")

    def _state(self, name: str) -> None:
        self.emit("state", name)

    def _rest_state(self) -> str:
        """'listening' si hay ventana de follow-up activa, si no 'idle'."""
        return "listening" if time.monotonic() < self.active_until else "idle"

    def _worker(self) -> None:
        # Imports pesados aquí: la ventana aparece antes de cargar Whisper/torch.
        from neo.audio.stt import Transcriber
        from neo.audio.tts import Speaker
        from neo.brain.llm import Brain

        try:
            self.transcriber = Transcriber()
            self.brain = Brain()
            self.speaker = Speaker()
        except Exception as exc:  # noqa: BLE001
            log.exception("Fallo de arranque de NEO")
            self.emit("fatal", str(exc))
            return
        self.listener.start()
        self.proactive.start()
        self.emit("ready", f"STT en {self.transcriber.device} · {self.brain.describe()}")
        log.info("NEO listo · STT en %s · %s", self.transcriber.device, self.brain.describe())

        while True:
            item = self.utterances.get()
            try:
                if isinstance(item, str):
                    self.handle_text(item)
                else:
                    self.handle_utterance(item)
            except Exception as exc:  # noqa: BLE001
                log.exception("Error procesando un turno de voz")
                self.emit("error", str(exc))

    # ---------- entrada ----------
    def submit_text(self, text: str) -> None:
        """Encola un mensaje escrito (lo llama la GUI desde su hilo)."""
        if text.strip():
            self.utterances.put(text.strip())

    def _on_utterance(self, audio: np.ndarray) -> None:
        if self.speaking:
            # Mientras NEO habla: solo escuchamos por si lo interrumpen (barge-in).
            if config.BARGEIN_ENABLED:
                self.bargein_q.put(audio)
            return
        self.utterances.put(audio)

    def _resolve(self, text: str) -> tuple[bool, str]:
        """¿Va dirigido a NEO? Devuelve (dirigido, orden sin la wake word)."""
        if time.monotonic() < self.active_until:
            return True, text.strip()
        words = text.strip().split()
        if words and normalize(words[0]).strip(_PUNCT) in self._wake_set:
            return True, " ".join(words[1:]).strip()
        return False, ""

    def _has_wake(self, text: str) -> bool:
        words = normalize(text).split()
        return bool(words) and words[0].strip(_PUNCT) in self._wake_set

    # ---------- un turno ----------
    def handle_utterance(self, audio: np.ndarray) -> None:
        timer = TurnTimer()
        self._state("transcribing")
        text = self.transcriber.transcribe(audio)
        timer.mark("stt")
        if not text:
            self._state(self._rest_state())
            return

        if self._enroll is not None:
            self._collect_enroll_sample(audio)
            return

        self._last_audio = audio
        directed, command = self._resolve(text)
        if not directed:
            self._state(self._rest_state())
            return
        self._timer = timer
        self._typed = False
        self._turn(command or text, command)

    def handle_text(self, text: str) -> None:
        """Un turno escrito: siempre va dirigido a NEO; la wake word es opcional."""
        if self._enroll is not None:
            self._reply("Ahora mismo estoy aprendiendo tu voz, Mr. C. Háblame en voz alta.")
            return
        directed, command = self._resolve(text)
        command = command if directed and command else text.strip()
        self._timer = TurnTimer()
        self._last_audio = None
        self._typed = True
        self._turn(command, command)

    def _turn(self, heard: str, command: str) -> None:
        self.emit("user", heard)

        if config.PANIC_ENABLED and safety.is_panic(heard):
            self._route("panic")
            self.pending = None
            safety.audit("PANIC", "panic", safety.HIGH, outcome="abortado")
            self._reply("Cancelado, Mr. C. Aquí me detengo.")
            return

        if self.pending is not None:
            self._route("confirm")
            if self._answer_confirmation(heard):
                return
            self.pending = None  # no fue sí/no: es una petición nueva

        self._state("thinking")
        reply = self._run_command(command) if command else "¿Dime, Mr. C?"
        if isinstance(reply, str):
            self._reply(reply)
        else:
            self._reply_stream(reply)

    def _reply(self, text: str) -> None:
        """Muestra y dice la respuesta, y abre la ventana de escucha que toque."""
        self._mark("llm_first")
        self._reset_first_audio()
        self.emit("neo", text)
        self._speak(text)
        self._finish_turn()

    def _reply_stream(self, sentences: Iterator[str]) -> None:
        """Dice cada frase en cuanto el LLM la termina, con el oído abierto."""
        self._reset_first_audio()
        spoken: list[str] = []
        done, cancel, gate = threading.Event(), threading.Event(), threading.Lock()

        def produce() -> None:
            try:
                for sentence in sentences:
                    with gate:  # check+feed atómico frente al corte por barge-in
                        if cancel.is_set():
                            break
                        if not spoken:
                            self._mark("llm_first")
                            self._state("speaking")
                        spoken.append(sentence)
                        self.emit("neo_chunk", sentence)
                        self.speaker.feed(sentence)
            except Exception:  # noqa: BLE001
                log.exception("Error en el streaming de la respuesta")
            finally:
                close = getattr(sentences, "close", None)
                if close is not None:
                    close()
                done.set()

        interrupted = False
        with self._speak_lock:
            self.speaking = True
            try:
                self._clear_bargein()
                if not config.BARGEIN_ENABLED:
                    self.listener.pause()
                threading.Thread(target=produce, name="neo-stream", daemon=True).start()
                if config.BARGEIN_ENABLED:
                    interrupted = self._wait_or_bargein(busy=lambda: not done.is_set())
                else:
                    deadline = time.monotonic() + MAX_SPEAK_SECONDS
                    while not done.wait(0.1) and time.monotonic() < deadline:
                        pass
                    self.speaker.wait(max(0.0, deadline - time.monotonic()))
                with gate:
                    cancel.set()
                    if interrupted or not done.is_set():
                        # Cortado o colgado: una frase encolada entre el corte y este
                        # punto tampoco debe sonar.
                        self.speaker.stop()
            finally:
                if not config.BARGEIN_ENABLED:
                    self.listener.resume()
                self.speaking = False

        if spoken:
            self.emit("neo", " ".join(spoken))
        elif not interrupted:
            self._reply("¿Me lo repites, Mr. C?")
            return
        self._finish_turn()

    def _finish_turn(self) -> None:
        # Si algo espera "sí/no", NEO lo oye sin repetir "Neo" durante un rato corto.
        awaiting = self.pending is not None
        window = CONFIRM_SECONDS if awaiting else config.FOLLOWUP_SECONDS
        self.active_until = time.monotonic() + window
        timer, self._timer = self._timer, None
        if timer is not None:
            if self.speaker is not None and self.speaker.first_audio_at is not None:
                timer.mark("first_audio", self.speaker.first_audio_at)
            row = timer.finish()
            shown = row.get("first_audio_ms") or row.get("total_ms")
            if shown is not None:
                self.emit("latency", str(shown))
        self._state("awaiting" if awaiting else self._rest_state())

    def _mark(self, name: str) -> None:
        if self._timer is not None:
            self._timer.mark(name)

    def _reset_first_audio(self) -> None:
        if self.speaker is not None:
            self.speaker.first_audio_at = None

    # ---------- decidir ----------
    def _run_command(self, command: str) -> Reply:
        """Resuelve un turno y devuelve la respuesta. Deja en ``pending`` lo que espera un "sí"."""
        special = self._special_command(command)
        if special is not None:
            self._route("special")
            return special
        if not config.AGENT_ENABLED:
            return self._classic(command)
        # Órdenes simples → regex (instantáneo). Lo compuesto/objetivo → agente.
        if not agent.looks_compound(command):
            cmd = intents.parse(command)
            if cmd is not None:
                self._route("regex")
                return self._dispatch_command(cmd)
        self._route("agent")
        return self._agent(command)

    def _route(self, name: str) -> None:
        if self._timer is not None:
            self._timer.route = name

    def _dispatch_command(self, cmd: intents.Command) -> str:
        """Aplica la política de seguridad a un Command de intents."""
        t = safety.tier(cmd.action) if cmd.action else safety.LOW
        if safety.needs_confirm(t):
            self.pending = Pending(t, run=cmd.run, action=cmd.action, args=cmd.args)
            spec = agent.ACTIONS.get(cmd.action)
            return safety.confirm_prompt(t, spec["phrase"](cmd.args) if spec else "esa acción")
        result = cmd.run()
        if cmd.action:
            safety.audit("EXEC", cmd.action, t, confirmed=False, outcome="ok", args=cmd.args)
        return result

    def _classic(self, command: str) -> Reply:
        cmd = intents.parse(command)
        if cmd is not None:
            self._route("regex")
            return self._dispatch_command(cmd)
        self._route("chat")
        if config.STREAM_TTS and not config.BRAIN_USE_TOOLS:
            return self.brain.ask_stream(command)
        reply = self.brain.ask(command)
        if self.brain.pending is not None:
            run, name = self.brain.pending
            self.pending = Pending(safety.CONFIRM, run=run, action=name)
        return reply

    def _agent(self, command: str) -> Reply:
        if config.STREAM_TTS:
            result = agent.propose_stream(self.brain, command)
        else:
            result = agent.propose(self.brain, command)
        if result.stream is not None:
            return result.stream
        if result.plan is not None:
            self.pending = Pending(result.plan.tier(), plan=result.plan, request=command)
            return result.plan.summary()
        return result.speech or "¿Me lo repites, Mr. C?"

    # ---------- confirmar ----------
    def _answer_confirmation(self, text: str) -> bool:
        """Resuelve un sí/no pendiente. Devuelve True si ya gestionó el turno."""
        p = self.pending
        if safety.affirm_ok(text, p.tier):
            self.pending = None
            # Acciones de alto riesgo: exige que la voz sea la de Mr. C.
            if p.tier == safety.HIGH and self._typed:
                safety.audit("DENY", p.action or "accion", safety.HIGH, confirmed=False,
                             outcome="confirmación escrita")
                self._reply("Algo tan delicado lo confirmo solo por voz, Mr. C. Pídemelo hablando.")
                return True
            if p.tier == safety.HIGH and not voiceid.is_owner(self._last_audio):
                safety.audit("DENY", p.action or "accion", safety.HIGH, confirmed=False,
                             outcome="voz no reconocida")
                self._reply("No reconozco tu voz para algo tan delicado, Mr. C. Lo dejo así.")
                return True
            self._reply(self._execute(p))
            return True
        if safety.is_negate(text):
            self.pending = None
            if p.plan is not None:
                learning.record(p.request, _plan_steps(p.plan), "rejected")
            else:
                safety.audit("REJECT", p.action or "accion", p.tier,
                             confirmed=False, outcome="rechazado")
            self._reply("Entendido, Mr. C. Lo dejo así.")
            return True
        return False

    @staticmethod
    def _execute(p: Pending) -> str:
        if p.plan is not None:
            try:
                result, outcome = p.plan.execute(), "ok"
            except Exception as exc:  # noqa: BLE001
                result, outcome = f"No pude completar el plan: {exc}", "failed"
            learning.record(p.request, _plan_steps(p.plan), outcome)
            return result
        try:
            result, outcome = p.run(), "ok"
        except Exception as exc:  # noqa: BLE001
            result, outcome = f"No pude completar la acción: {exc}", f"error: {exc}"
        if p.action:
            safety.audit("EXEC", p.action, p.tier, confirmed=True, outcome=outcome, args=p.args)
        return result

    # ---------- comandos que tocan estado de la app ----------
    def _special_command(self, command: str) -> str | None:
        n = normalize(command)
        if "voz" in n and any(v in n for v in ("aprende", "registra", "reconoce", "graba")):
            self._enroll = []
            return (
                f"Voy a aprender tu voz, Mr. C. Háblame con naturalidad; "
                f"necesito {config.VOICEID_ENROLL_SAMPLES} frases. Empieza cuando quieras."
            )
        if "vigila" in n and "pantalla" in n:
            return self._start_watch()
        if ("pantalla" in n or "vigilar" in n) and any(
            p in n for p in ("deja de vigilar", "para de vigilar", "no vigiles", "deja de mirar")
        ):
            return self._stop_watch()
        if "overlay" in n or ("orbe" in n and any(
            w in n for w in ("muestra", "activa", "oculta", "quita", "cierra")
        )):
            hide = any(w in n for w in ("oculta", "quita", "cierra", "apaga", "esconde"))
            self.emit("overlay", "hide" if hide else "show")
            return "Oculto el overlay, Mr. C." if hide else "Aquí tienes el overlay, Mr. C."
        return None

    def _collect_enroll_sample(self, audio: np.ndarray) -> None:
        self._enroll.append(audio)
        got, need = len(self._enroll), config.VOICEID_ENROLL_SAMPLES
        if got < need:
            self._reply(f"Llevo {got} de {need}. Sigue hablándome, Mr. C.")
            return
        samples, self._enroll = self._enroll, None
        ok = voiceid.enroll(samples)
        self._reply("Listo, ya reconozco tu voz, Mr. C." if ok
                    else "No pude aprender tu voz esta vez, Mr. C.")

    def _start_watch(self) -> str:
        if not config.VISION_ENABLED:
            return "Mi visión está desactivada, Mr. C."
        if self._watch is not None:
            return "Ya estoy vigilando la pantalla, Mr. C."
        vision.watch_reset()
        self._watch = Monitor("screen", self._watch_check, config.VISION_WATCH_INTERVAL)
        self.proactive.monitors.append(self._watch)
        return "De acuerdo, vigilaré la pantalla y te aviso si cambia algo, Mr. C."

    def _watch_check(self) -> list[str]:
        if self._watch is None:
            return []
        msg = vision.watch_tick()
        return [msg] if msg else []

    def _stop_watch(self) -> str:
        if self._watch is None:
            return "No estaba vigilando la pantalla, Mr. C."
        try:
            self.proactive.monitors.remove(self._watch)
        except ValueError:
            pass
        self._watch = None
        return "Dejo de vigilar la pantalla, Mr. C."

    # ---------- hablar ----------
    def _announce(self, message: str) -> None:
        """Habla por iniciativa propia (proactividad), sin exigir wake word."""
        if not message:
            return
        with self._speak_lock:
            self.emit("neo", message)
            self.speaking = True
            self._state("speaking")
            self.listener.pause()
            try:
                if self.speaker is not None:
                    self.speaker.say(message)
            finally:
                self.listener.resume()
                self.speaking = False
                self._state(self._rest_state())

    def _speak(self, text: str) -> None:
        with self._speak_lock:
            self.speaking = True
            self._state("speaking")
            try:
                if config.BARGEIN_ENABLED:
                    self._clear_bargein()
                    self.speaker.play_async(text)
                    self._wait_or_bargein()
                else:
                    self.listener.pause()
                    try:
                        self.speaker.say(text)
                    finally:
                        self.listener.resume()
            finally:
                # Pase lo que pase NEO vuelve a escuchar: con 'speaking' en True todo
                # el audio iría a bargein_q y el worker se colgaría.
                self.speaking = False

    def _clear_bargein(self) -> None:
        while True:
            try:
                self.bargein_q.get_nowait()
            except queue.Empty:
                return

    def _wait_or_bargein(self, busy: Callable[[], bool] | None = None) -> bool:
        """Espera a que termine el audio con el oído abierto.

        ``busy`` permite seguir esperando mientras otra fuente (el LLM en streaming)
        todavía produce frases. Si oye la wake word corta la voz, encola el audio como
        turno nuevo y devuelve True.
        """
        deadline = time.monotonic() + MAX_SPEAK_SECONDS
        while self.speaker.is_playing() or (busy is not None and busy()):
            if time.monotonic() > deadline:
                log.warning("TTS excedió %ss; corto para no colgar a NEO", MAX_SPEAK_SECONDS)
                self.speaker.stop()
                return False
            try:
                audio = self.bargein_q.get(timeout=0.1)
            except queue.Empty:
                continue
            try:
                heard = self.transcriber.transcribe(audio)
            except Exception:  # noqa: BLE001
                # Un fragmento de barge-in fallido no debe abortar el habla.
                log.exception("Fallo transcribiendo barge-in (ignorado)")
                continue
            if heard and self._has_wake(heard):
                self.speaker.stop()
                self.utterances.put(audio)
                return True
        return False


def _plan_steps(plan: agent.Plan) -> list[dict]:
    return [{"name": s.name, "args": s.args} for s in plan.steps]
