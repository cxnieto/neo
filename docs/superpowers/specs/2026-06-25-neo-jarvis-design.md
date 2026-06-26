# Diseño: Neo más cerca de J.A.R.V.I.S.

Fecha: 2026-06-25
Estado: aprobado por Mr. C

## Objetivo

Cerrar las 8 brechas realistas entre Neo y J.A.R.V.I.S. que son implementables
en la PC, sin perseguir ficción (hologramas, Iron Legion, conciencia).

## Cambio transversal (habilitador)

`NeoApp._speak_lock` (`threading.Lock`): serializa toda locución. Hoy solo el
worker habla; con proactividad (1) y barge-in (8) hay varios orígenes de voz y
sin lock se pisarían el audio. `_speak()` y `_announce()` lo toman.

## 1. Proactividad — `proactive.py`

Hilo daemon con "monitores" (callable -> mensaje|None), cada uno con cooldown.
Monitores iniciales (locales):
- Batería baja: `psutil.sensors_battery()`, no-cargando + umbral.
- Recordatorios con hora: tabla `reminders` (módulo `reminders.py`).
- Saludo por hora: opcional, default off.
- Temperatura: cableado pero default off (psutil no da temps fiables en Windows).

Salida: `NeoApp._announce(msg)` toma `_speak_lock`, encola `("neo", msg)` y habla
sin exigir wake word.

## 2. Memoria conversacional persistente — `conversation.py`

SQLite propio (`conversation.db`), tabla `turns(role, content, ts)`.
`Brain.__init__` carga últimos ~20 turnos a `self.history`; cada user/assistant
se persiste. Recorte por antigüedad.

## 3. Internet — `web.py` (requests)

- `weather(ciudad)`: Open-Meteo (geocoding + forecast, sin API key).
- `web_search(q)`: DuckDuckGo Instant Answer (sin key).
Timeouts cortos. Tools `get_weather`/`web_search` + intents. Tier LOW (solo lee).

## 4. Más acciones — `pc_control.py`

Set acotado (YAGNI, sin SMTP): `open_url(url)` [LOW], `search_files(q)` [LOW],
`show_desktop()` [LOW]. Cada una en tools.TOOLS, agent.ACTIONS, intents.parse,
safety._TIERS.

## 5. Speaker ID — `voiceid.py` (resemblyzer)

Enrolamiento por voz ("Neo, aprende mi voz"): ~5 muestras -> `voiceprint.npy`.
Cada turno calcula similitud; antes de HIGH, safety exige hablante == Mr. C
(score >= umbral) o niega y audita. Fail-open si no hay perfil (configurable).

## 6. Visión continua — `vision.py`

On-demand acotada: "vigila la pantalla" -> captura base, tras intervalo compara
vía VLM y reporta cambios. Default off (GPU/batería).

## 7. Overlay HUD — `overlay.py`

`Toplevel` sin bordes, `-topmost`, `-transparentcolor`, reutiliza `Orb`. Toggle
desde bandeja y por voz.

## 8. Full-duplex / barge-in — listener + neo + tts

Barge-in por wake word: mientras Neo habla, listener activo en modo "solo wake
word"; al detectarlo, `sd.stop()` corta y atiende. Óptimo con audífonos; con
altavoces puede haber eco. Documentado como único caveat.

## Pruebas

Mantener 81 tests verdes. Añadir unittest para: conversation, web (mock requests),
voiceid (umbral), nuevas acciones pc_control, monitores de proactive. Overlay y
visión continua: validación manual.

## Dependencias

`psutil` (ya), `requests` (instalado), `resemblyzer` (+torch/librosa).
