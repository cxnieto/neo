# NEO — Rediseño visual (Dracula + orbe de estado) — Diseño

Fecha: 2026-06-16
Estado: aprobado por Mr. C

## Objetivo
Dar a la GUI de NEO un aspecto moderno (inspirado en Claude/ChatGPT/Perplexity) con la
paleta **Dracula**, y darle **feedback visual de estado**: un orbe que muestra qué está
haciendo NEO (escuchando, transcribiendo, pensando, hablando) mientras Mr. C espera la
respuesta o el resultado, para que la ventana nunca se sienta congelada.

## Decisiones
- **Toolkit:** `customtkinter` (pip, pura-Python, sin binarios). Es subclase de Tk, así que
  `root.after`, la cola de eventos, `withdraw/deiconify` y `pystray` siguen igual. Aprobado
  por Mr. C el 2026-06-16. Se agrega a `requirements.txt`.
- **Solo se reescribe la capa de vista** de `neo.py`. El backend (worker, audio, STT, Brain,
  agente, seguridad) NO se toca.
- **Paleta Dracula oficial** (fija, no inventada): `bg #282a36`, `panel #44475a`,
  `texto #f8f8f2`, `comment #6272a4`, `cyan #8be9fd`, `green #50fa7b`, `purple #bd93f9`,
  `pink #ff79c6`, `orange #ffb86c`, `red #ff5555`, `yellow #f1fa8c`.
- **Solo voz:** no se agrega caja de texto para escribir (NEO es por voz). Fuera de alcance.
- Aditivo / degradación: el rediseño no cambia ninguna función de NEO; solo cómo se ve y un
  canal de eventos `("state", …)` nuevo que es puramente informativo.

## Componentes

- **`theme.py` (nuevo):** única fuente de verdad de color.
  - Constantes de la paleta Dracula.
  - `STATE_COLORS: dict[str, str]` — estado → color del orbe.
  - Helpers de la GUI (fondos de burbuja usuario/NEO, color de texto, etc.).

- **`orb.py` (nuevo):** indicador de estado autoanimado, aislado (no sabe nada de NEO).
  - `appearance(state: str, t: float) -> Appearance` — **función pura** (sin Tk): dado un
    estado y un tiempo `t` en segundos, devuelve los parámetros de dibujo (color, radio del
    núcleo en [0,1], ángulo del arco, lista de radios de anillos). Testeable sin pantalla.
  - `class Orb`: posee un `Canvas` (~140×140); `set_state(name)` cambia el estado y reinicia
    la fase; un bucle `after(33ms, …)` (≈30 fps) llama a `appearance()` y redibuja. Corre
    100% en el hilo de Tk.
  - Comportamientos: respiración (núcleo que late vía `sin`), arco girando (procesando),
    anillos concéntricos que salen y se desvanecen (hablando).

- **`neo.py` (reescritura de la vista):**
  - `CTk` en vez de `tk.Tk`; `set_appearance_mode("dark")`.
  - **Header:** orbe + título "NEO" (morado) + label de estado (comment).
  - **Chat:** `CTkScrollableFrame` como contenedor; cada mensaje es un `CTkFrame`
    (`corner_radius` real) con un `CTkLabel` (wrap). Usuario → derecha, fondo morado;
    NEO → izquierda, fondo panel `#44475a`; `[Sistema]/[Error]` → centrado y tenue.
  - **Pie:** label de ayuda (`Escucha activa · di "Neo, …"`).
  - Emite `("state", nombre)` a `self.events` en cada transición (ver Flujo).
  - `_handle_event` enruta `"state"` → `orb.set_state()` + texto del label de estado.
  - Ícono de bandeja (`pystray`) repintado con acento morado Dracula.

- **`requirements.txt`:** agrega `customtkinter`.

- **`tests/test_orb.py` (nuevo):** valida el mapeo puro `appearance()`.

## Estados del orbe (colores Dracula)

| Estado | Cuándo | Animación | Color |
|---|---|---|---|
| `starting` | arranque hasta `ready` | latido tenue | comment `#6272a4` |
| `idle` | esperando wake word | respiración lenta tenue | comment `#6272a4` |
| `listening` | turno activo / oyéndote | respiración media | cyan `#8be9fd` |
| `transcribing` | dentro de `transcribe()` | arco girando | cyan `#8be9fd` |
| `thinking` | dentro de `_run_command` (LLM/agente) | arco girando | purple `#bd93f9` |
| `speaking` | dentro de `_speak()` | núcleo + anillos saliendo | green `#50fa7b` |
| `awaiting` | esperando sí/no de Mr. C | respiración lenta | yellow `#f1fa8c` |
| `paused` | escucha pausada (bandeja) | anillo quieto | comment `#6272a4` |
| `error` | error de turno / fatal | parpadeo breve → vuelve a idle | red `#ff5555` |

## Flujo de estados (sin tocar hilos)
El worker (hilo de audio) emite estados a la cola `self.events` existente; el hilo de Tk los
drena en `_drain_events` y actualiza el orbe. El orbe se anima solo con `after`. Ninguna
llamada a Tk ocurre fuera del hilo de Tk.

1. Arranque → `starting`. Evento `ready` → `idle`.
2. `_handle_utterance` recibe audio → `transcribing` (antes de `transcribe()`).
3. Turno dirigido a NEO → `thinking` (antes de `_run_command`). Si es un intent regex
   instantáneo, `thinking` dura un parpadeo; si es LLM/agente, se mantiene.
4. `_speak()` → `speaking` al empezar, vuelve al estado de reposo al terminar.
5. Si queda algo esperando sí/no → `awaiting`; si no → `idle` (o `listening` si hay ventana
   de follow-up activa).
6. Pausa de bandeja → `paused`; reanudar → `idle`. Error de turno/fatal → `error` → `idle`.

## Degradación / errores
- Si `customtkinter` no está instalado, NEO no arranca la GUI: el `requirements.txt` lo
  cubre; el `selftest` puede avisar si falta (opcional, no bloqueante).
- El orbe nunca crashea el turno: si recibe un estado desconocido, cae a `idle`.
- El canal `("state", …)` es informativo; si se pierde un evento, el orbe queda en el último
  estado válido (no afecta la lógica de voz).

## Pruebas (headless, sin pantalla)
- `appearance(state, t)` devuelve color válido (hex de la paleta) y parámetros en rango para
  cada estado conocido.
- Estado desconocido → cae a `idle` (mismo resultado que `appearance("idle", t)`).
- La respiración/arco varían con `t` (p. ej. el radio del núcleo en `listening` no es
  constante entre dos `t` distintos).
- El look real (redondeado, burbujas, fluidez) lo valida Mr. C ejecutando NEO.

## Fuera de alcance (YAGNI)
- Caja de texto para escribir (NEO es por voz).
- Orbe reactivo a la amplitud real del micrófono/TTS (se eligió animación por estado).
- Avatar, waveform real, temas alternativos o selector de tema.
- Tocar el backend (audio, STT, Brain, agente, seguridad).
