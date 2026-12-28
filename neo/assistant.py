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
import re
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field

import numpy as np

from neo import config, safety
from neo.audio import recordings, voiceid
from neo.audio.listener import Listener, Utterance
from neo.brain import agent, intents, router
from neo.brain.intents import Command
from neo.guard import ALLOW, ASK, DENY, Guard
from neo.memory import learning
from neo.metrics import TurnTimer
from neo.proactive import Monitor, Proactive
from neo.skills import Skills
from neo.store import Store
from neo.study import agenda, library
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

# Palabras que callan a NEO sin abrir un turno: solo piden silencio.
HUSH = {"para", "parale", "basta", "callate", "silencio", "espera", "detente", "stop", "ya", "por", "favor"}

# Órdenes que se cumplen sin esperar el silencio completo: no llevan datos que puedan venir
# después ("abre..." sí los lleva) y equivocarse se arregla con otra orden.
EARLY = {"set_volume", "media_control", "take_screenshot", "show_desktop", "snap_window"}


@dataclass
class Pending:
    """Algo que espera un "sí/no": una acción suelta o un plan del agente."""

    tier: str
    run: Callable[[], str] | None = None
    plan: agent.Plan | None = None
    action: str = ""
    args: dict = field(default_factory=dict)
    request: str = ""


@dataclass
class Decision:
    """Lo que NEO va a hacer. Decidir no tiene efectos; ``run`` sí."""

    route: str
    run: Callable[[], Reply]
    early: bool = False


class Assistant:
    def __init__(self, emit: Emit, store: Store | None = None) -> None:
        self.emit = emit
        self.store = store or Store()
        self.guard = Guard()
        self.skills = Skills(self.store)
        self.router: router.IntentRouter | None = None
        self.library: library.Library | None = None
        self.utterances: queue.Queue[Utterance | str | threading.Event | None] = queue.Queue()
        self.bargein_q: queue.Queue[Utterance] = queue.Queue()
        self.listener = Listener(self._on_utterance)
        self.proactive = Proactive(self._announce)
        self.proactive.monitors += [
            Monitor("focus", self.skills.focus_check, 0.0),
            Monitor("distraction", self.skills.distraction_check, 300.0),
            Monitor("routines", self._due_routines, 0.0),
        ]

        self.transcriber = None
        self.brain = None
        self.speaker = None

        self.active_until = 0.0
        self.speaking = False
        self._saying: list[str] = []  # palabras de esta respuesta: así NEO reconoce su propio eco
        self._cut_in = False          # lo interrumpieron hablando: el turno que viene va dirigido a él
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

    def load(self) -> None:
        """Carga los modelos. Imports pesados aquí: la ventana aparece antes que Whisper."""
        from neo.audio.stt import Transcriber
        from neo.audio.tts import Speaker
        from neo.brain.llm import Brain

        self.transcriber = Transcriber()
        self.brain = Brain()
        self.speaker = Speaker()
        self.router = router.load()
        self.skills.ask = self.brain.stream_private

    def _worker(self) -> None:
        try:
            self.load()
        except Exception as exc:  # noqa: BLE001
            log.exception("Fallo de arranque de NEO")
            self._error("start", str(exc))
            self.emit("fatal", str(exc))
            return
        recordings.clean()
        self.listener.start()
        self.proactive.start()
        self.emit("ready", f"STT en {self.transcriber.device} · {self.brain.describe()}")
        log.info("NEO listo · STT en %s · %s", self.transcriber.device, self.brain.describe())

        if self.brain.trouble:
            self._error("llm", self.brain.trouble)
            self._announce(self.brain.trouble)

        self.work()

    def work(self) -> None:
        """Atiende turnos hasta recibir None."""
        while (item := self.utterances.get()) is not None:
            if isinstance(item, threading.Event):
                item.set()  # quien mide sabe así que la cola se vació
                continue
            try:
                if isinstance(item, str):
                    self.handle_text(item)
                else:
                    self.handle_utterance(item)
            except Exception as exc:  # noqa: BLE001
                log.exception("Error procesando un turno de voz")
                self._error("turn", f"{type(exc).__name__}: {exc}")
                self.emit("error", str(exc))

    # ---------- entrada ----------
    def submit_text(self, text: str) -> None:
        """Encola un mensaje escrito (lo llama la GUI desde su hilo)."""
        if text.strip():
            self.utterances.put(text.strip())

    def _error(self, stage: str, detail: str) -> None:
        self.store.error(stage, detail)

    def _on_utterance(self, utterance: Utterance) -> None:
        if self.speaking:
            # Mientras NEO habla: solo escuchamos por si lo interrumpen (barge-in).
            if config.BARGEIN_ENABLED:
                self.bargein_q.put(utterance)
            return
        self.utterances.put(utterance)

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
    def handle_utterance(self, utterance: Utterance) -> None:
        if utterance.cancelled:
            return
        audio = utterance.audio
        timer = TurnTimer(utterance.ended_at)
        timer.mark("silence")
        self._state("transcribing")
        self.transcriber.words = [w["means"] for w in self.skills.words()][:40]
        text = self.skills.fix(self.transcriber.transcribe(audio))
        timer.mark("stt")
        if not text:
            self._state(self._rest_state())
            return

        if self._enroll is not None:
            if utterance.wait():
                self._collect_enroll_sample(audio)
            return

        directed, command = self._resolve(text)
        if not directed:
            self._state(self._rest_state())
            return
        self._last_audio = audio
        self._timer = timer
        self._typed = False
        timer.note(source="voice", text=command or text)
        self._turn(command or text, command, utterance)

    def handle_text(self, text: str) -> None:
        """Un turno escrito: siempre va dirigido a NEO; la wake word es opcional."""
        if self._enroll is not None:
            self._reply("Ahora mismo estoy aprendiendo tu voz, Mr. C. Háblame en voz alta.")
            return
        directed, command = self._resolve(text)
        command = command if directed and command else text.strip()
        self._timer = TurnTimer()
        self._timer.note(source="typed", text=command)
        self._last_audio = None
        self._typed = True
        self._turn(command, command, Utterance(np.zeros(0, np.float32), finished=True))

    def _turn(self, heard: str, command: str, utterance: Utterance) -> None:
        """Decide mientras corre el silencio y actúa cuando es seguro.

        Una orden de ``EARLY`` se cumple ya. Lo demás se prepara (el LLM empieza a escribir)
        y espera a que el silencio se complete; si Mr. C siguió hablando, se tira sin rastro.
        """
        panic = config.PANIC_ENABLED and safety.is_panic(heard)
        decision = None
        if command and not panic and self.pending is None:
            self._state("thinking")
            self.brain.hold()
            decision = self._decide(command, lambda: utterance.cancelled)
            self._mark("decide")
        ready = utterance.claim() if decision is not None and decision.early else utterance.wait()
        if not ready:
            self.brain.discard()
            self._timer = None
            self._state(self._rest_state())
            return
        self.brain.commit()
        self._note(early=int(bool(decision and decision.early)))
        self.emit("user", heard)

        if panic:
            self._route("panic")
            self._note(outcome="cancelled")
            self.pending = None
            safety.audit("PANIC", "panic", safety.HIGH, outcome="abortado")
            self._reply("Cancelado, Mr. C. Aquí me detengo.")
            return

        if self.pending is not None:
            self._route("confirm")
            if self._answer_confirmation(heard):
                return
            self.pending = None  # no fue sí/no: es una petición nueva
            decision = self._decide(command) if command else None

        if decision is None:
            self._route("wake")
            self._reply("¿Dime, Mr. C?")
            return
        self._route(decision.route)
        reply = decision.run()
        if isinstance(reply, str):
            self._reply(reply)
        else:
            self._reply_stream(reply)

    def _reply(self, text: str) -> None:
        """Muestra y dice la respuesta, y abre la ventana de escucha que toque."""
        self._mark("answer")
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
                            self._mark("answer")
                            self._state("speaking")
                        spoken.append(sentence)
                        self._saying += _words(sentence)
                        self.emit("neo_chunk", sentence)
                        self.speaker.feed(sentence)
            except Exception as exc:  # noqa: BLE001
                log.exception("Error en el streaming de la respuesta")
                self._note(outcome="error", reason="llm", detail=str(exc))
            finally:
                close = getattr(sentences, "close", None)
                if close is not None:
                    close()
                done.set()

        interrupted = False
        with self._speak_lock:
            self.speaking = True
            self._saying = []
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
            self._note(outcome="error", reason="sin_respuesta")
            self._reply("¿Me lo repites, Mr. C?")
            return
        self._finish_turn()

    def _finish_turn(self) -> None:
        # Si algo espera "sí/no", NEO lo oye sin repetir "Neo" durante un rato corto.
        awaiting = self.pending is not None
        window = CONFIRM_SECONDS if awaiting or self._cut_in else config.FOLLOWUP_SECONDS
        self._cut_in = False
        self.active_until = time.monotonic() + window
        timer, self._timer = self._timer, None
        if timer is not None:
            if self.speaker is not None and self.speaker.first_audio_at is not None:
                timer.mark("first_audio", self.speaker.first_audio_at)
            spans = timer.finish()
            self.emit("latency", str(spans.get("first_audio", spans["total"])))
            self._save(timer, spans)
        self._state("awaiting" if awaiting else self._rest_state())

    def _save(self, timer: TurnTimer, spans: dict[str, int]) -> None:
        if not config.METRICS_ENABLED:
            return
        try:
            number = self.store.add_turn(timer.turn | {"route": timer.route}, spans)
            if self._last_audio is not None:
                recordings.save(number, self._last_audio)
        except Exception:  # noqa: BLE001
            log.exception("No pude guardar el turno")  # el registro nunca rompe la respuesta

    def _note(self, **fields) -> None:
        if self._timer is not None:
            self._timer.note(**fields)

    def _mark(self, name: str) -> None:
        if self._timer is not None:
            self._timer.mark(name)

    def _reset_first_audio(self) -> None:
        if self.speaker is not None:
            self.speaker.first_audio_at = None

    # ---------- decidir ----------
    def _decide(self, command: str, stop: Callable[[], bool] = lambda: False) -> Decision:
        """Elige quién responde. No ejecuta nada: puede descartarse sin consecuencias."""
        if (special := self._special_command(command)) is not None:
            return Decision("special", special)
        if (cmd := self.skills.parse(command)) is not None:
            return Decision("skills", lambda: self._dispatch_command(cmd), cmd.action in EARLY)
        if (cmd := agenda.parse(command, self.store)) is not None:
            return Decision("agenda", self.skills.watch(cmd))
        if (asked := library.question(command)) is not None:
            return Decision("documents", lambda: self._ask_documents(command, asked))

        cmd = None
        if not (config.AGENT_ENABLED and agent.looks_compound(command)):
            cmd, route = self._simple(command)
            if cmd is not None:
                early = cmd.action in EARLY or cmd.run in (intents._now_time, intents._now_date)
                return Decision(route, lambda: self._dispatch_command(cmd), early)
        if not config.AGENT_ENABLED:
            return Decision("chat", lambda: self._classic(command))
        if config.STREAM_TTS:
            result = agent.propose_stream(self.brain, command, stop)
        else:
            result = agent.propose(self.brain, command)
        return Decision("agent", lambda: self._agent(command, result))

    def _simple(self, command: str) -> tuple[Command | None, str]:
        rules = intents.parse(command)
        if self.router is None:
            return rules, "rules"
        try:
            chosen, said = self.router.decide(command, rules)
        except Exception:  # noqa: BLE001
            log.exception("Falló el router; sigo con reglas")
            return rules, "rules"
        self._note(router=said.intent if said.sure else "other", confidence=said.confidence)
        return (chosen, "router") if config.ROUTER_MODE == "on" else (rules, "rules")

    def _route(self, name: str) -> None:
        if self._timer is not None:
            self._timer.route = name

    def _dispatch_command(self, cmd: Command) -> Reply:
        """Aplica la política de seguridad a una orden que Mr. C dio con sus palabras."""
        self._note(action=cmd.action)
        t = self.skills.risk(cmd)
        if safety.needs_confirm(t):
            self.pending = Pending(t, run=cmd.run, action=cmd.action, args=cmd.args)
            self._note(outcome="pending")
            spec = agent.ACTIONS.get(cmd.action)
            what = f"correr la rutina {cmd.args['name']}" if cmd.action == "routine" else "esa acción"
            return safety.confirm_prompt(t, spec["phrase"](cmd.args) if spec else what)
        try:
            result, outcome = self.skills.watch(cmd)(), "ok"
        except Exception as exc:  # noqa: BLE001
            log.exception("Falló la orden %s", cmd.action)
            result, outcome = "No pude hacerlo, Mr. C. Quedó anotado el error.", f"error: {exc}"
            self._note(outcome="error", reason="herramienta", detail=str(exc))
        if cmd.action:
            safety.audit("EXEC", cmd.action, t, confirmed=False, outcome=outcome, args=cmd.args)
        return result

    def _classic(self, command: str) -> Reply:
        if config.STREAM_TTS and not config.BRAIN_USE_TOOLS:
            return self.brain.ask_stream(command)
        reply = self.brain.ask(command)
        if self.brain.pending is not None:
            run, name = self.brain.pending
            self.pending = Pending(safety.CONFIRM, run=run, action=name)
        return reply

    def _agent(self, command: str, result: agent.AgentResult) -> Reply:
        if self.brain.backend == "none":
            self._note(outcome="error", reason="llm", detail=self.brain.trouble)
        if result.stream is not None:
            return result.stream
        if result.plan is None:
            self._note(outcome="error", reason="llm")
            return result.speech or "¿Me lo repites, Mr. C?"
        plan = result.plan
        self._note(action=",".join(s.name for s in plan.steps))
        verdict, why = self.guard.check(command, [(s.name, s.args) for s in plan.steps],
                                        self.brain.turns, self.brain.documents)
        if verdict == DENY:
            self._note(outcome="denied", reason="permiso", detail=why)
            safety.audit("DENY", plan.steps[0].name, confirmed=False, outcome=why)
            return "Eso no lo tengo permitido, Mr. C."
        if verdict == ALLOW and plan.only_informs():
            reply = plan.execute()
            if plan.failed:
                self._note(outcome="error", reason="herramienta")
            return reply
        self.pending = Pending(plan.tier(), plan=plan, request=command)
        self._note(outcome="pending", detail=why)
        warning = "Ojo: esto usa lo que leí en tus archivos. " if verdict == ASK and "private" in why else ""
        return warning + plan.summary()

    def _ask_documents(self, command: str, asked: str) -> Reply:
        if self.library is None:
            try:
                self.library = library.Library()
            except Exception as exc:  # noqa: BLE001
                log.exception("No pude abrir los documentos")
                self._note(outcome="error", reason="herramienta", detail=str(exc))
                return "No pude abrir tus documentos, Mr. C."
        found = library.Found()

        def speak() -> Iterator[str]:
            yield from self.library.answer(asked, self.brain.stream_private, found)
            sources = "; ".join(f"{s['name']} p. {s['page']}" for s in found.sources)
            self._note(detail=f"{found.status}: {sources}")
            if found.sentences:
                self.brain.remember_document(command, " ".join(found.sentences))

        return speak()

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
                self._note(outcome="denied", reason="permiso")
                self._reply("Algo tan delicado lo confirmo solo por voz, Mr. C. Pídemelo hablando.")
                return True
            if p.tier == safety.HIGH and not voiceid.is_owner(self._last_audio):
                safety.audit("DENY", p.action or "accion", safety.HIGH, confirmed=False,
                             outcome="voz no reconocida")
                self._note(outcome="denied", reason="permiso")
                self._reply("No reconozco tu voz para algo tan delicado, Mr. C. Lo dejo así.")
                return True
            reply, failed = self._execute(p)
            self._note(action=p.action or ",".join(s.name for s in p.plan.steps))
            if failed:
                self._note(outcome="error", reason="herramienta", detail=reply)
            self._reply(reply)
            return True
        if safety.is_negate(text):
            self.pending = None
            if p.plan is not None:
                learning.record(p.request, _plan_steps(p.plan), "rejected")
            else:
                safety.audit("REJECT", p.action or "accion", p.tier,
                             confirmed=False, outcome="rechazado")
            self._note(outcome="cancelled")
            self._reply("Entendido, Mr. C. Lo dejo así.")
            return True
        return False

    @staticmethod
    def _execute(p: Pending) -> tuple[str, bool]:
        """Devuelve (respuesta, falló)."""
        if p.plan is not None:
            result = p.plan.execute()
            learning.record(p.request, _plan_steps(p.plan), "failed" if p.plan.failed else "ok")
            return result, p.plan.failed
        try:
            result, outcome = p.run(), "ok"
        except Exception as exc:  # noqa: BLE001
            result, outcome = f"No pude completar la acción: {exc}", f"error: {exc}"
        if p.action:
            safety.audit("EXEC", p.action, p.tier, confirmed=True, outcome=outcome, args=p.args)
        return result, outcome != "ok"

    # ---------- comandos que tocan estado de la app ----------
    def _special_command(self, command: str) -> Callable[[], str] | None:
        n = normalize(command)
        if "voz" in n and any(v in n for v in ("aprende", "registra", "reconoce", "graba")):
            return self._start_enroll
        if "vigila" in n and "pantalla" in n:
            return self._start_watch
        if ("pantalla" in n or "vigilar" in n) and any(
            p in n for p in ("deja de vigilar", "para de vigilar", "no vigiles", "deja de mirar")
        ):
            return self._stop_watch
        if "overlay" in n or ("orbe" in n and any(
            w in n for w in ("muestra", "activa", "oculta", "quita", "cierra")
        )):
            hide = any(w in n for w in ("oculta", "quita", "cierra", "apaga", "esconde"))
            return lambda: self._overlay(hide)
        return None

    def _overlay(self, hide: bool) -> str:
        self.emit("overlay", "hide" if hide else "show")
        return "Oculto el overlay, Mr. C." if hide else "Aquí tienes el overlay, Mr. C."

    def _start_enroll(self) -> str:
        self._enroll = []
        return (f"Voy a aprender tu voz, Mr. C. Háblame con naturalidad; "
                f"necesito {config.VOICEID_ENROLL_SAMPLES} frases. Empieza cuando quieras.")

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

    def _due_routines(self) -> list[str]:
        """Las que tienen hora. Solo llevan pasos que no piden permiso: eso se revisó al guardarlas."""
        return [self.skills.run_routine(r) for r in self.skills.due()]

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
            self._saying = _words(text)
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
        todavía produce frases. Si lo interrumpen corta la voz, encola el audio como turno
        nuevo (salvo un "para") y devuelve True.
        """
        deadline = time.monotonic() + MAX_SPEAK_SECONDS
        while self.speaker.is_playing() or (busy is not None and busy()):
            if time.monotonic() > deadline:
                log.warning("TTS excedió %ss; corto para no colgar a NEO", MAX_SPEAK_SECONDS)
                self.speaker.stop()
                return False
            try:
                utterance = self.bargein_q.get(timeout=0.1)
            except queue.Empty:
                continue
            if utterance.cancelled:
                continue  # siguió hablando: viene otro con el audio completo
            try:
                heard = self.transcriber.transcribe(utterance.audio)
            except Exception:  # noqa: BLE001
                # Un fragmento de barge-in fallido no debe abortar el habla.
                log.exception("Fallo transcribiendo barge-in (ignorado)")
                continue
            how = self._interruption(heard, utterance.audio)
            if how:
                self.speaker.stop()
                self._cut_in = how == "talk"
                if how != "hush":
                    self.utterances.put(utterance)
                return True
        return False

    def _interruption(self, heard: str, audio: np.ndarray) -> str:
        """"wake", "hush" o "talk"; vacío si fue ruido o el eco de su propia voz."""
        words = _words(heard)
        if words and self._has_wake(heard):
            return "wake"
        own = [w for w in words if w not in self._saying]
        if own and len(words) <= 3 and set(words) <= HUSH:
            return "hush"
        if not config.BARGEIN_WORDS or len(own) < config.BARGEIN_WORDS or len(own) * 2 <= len(words):
            return ""
        # Con la voz aprendida, nadie más (ni la tele) interrumpe sin decir "Neo".
        return "talk" if not voiceid.has_profile() or voiceid.is_owner(audio) else ""


def _words(text: str) -> list[str]:
    return re.findall(r"\w+", normalize(text))


def _plan_steps(plan: agent.Plan) -> list[dict]:
    return [{"name": s.name, "args": s.args} for s in plan.steps]
