# NEO — Visión (Fase 3) — Diseño

Fecha: 2026-06-07
Estado: aprobado por Mr. C

## Objetivo
Que NEO "vea" la pantalla: describirla y responder preguntas sobre ella por voz.

## Decisiones
- **Modelo:** `moondream` (~1.7 GB). Único que cabe en VRAM JUNTO a qwen2.5:7b (6.4/8 GB,
  sin swap). Lo descarga Mr. C (`ollama pull moondream`); NEO no instala nada.
- **Dos etapas:** moondream *ve* (responde en inglés) → qwen *responde en español* con la
  persona. Aprovecha que ambos modelos caben residentes.
- **Disparo:** intent determinista (no herramienta del agente en v1).
- Aditivo: sin el modelo, NEO funciona igual que hoy (degrada con un aviso).

## Componentes
- **`vision.py` (nuevo):** autónomo, habla con Ollama directo (no usa Brain).
  - `capture() -> bytes` — screenshot en memoria (PIL ImageGrab → PNG), redimensionado a
    máx 1280px; NO guarda archivo.
  - `look(question="") -> str` — flujo completo, devuelve la frase hablada en español.
- **`intents.py`:** intent de visión ("¿qué hay en la pantalla?", "qué ves", "lee/describe/
  mira la pantalla", "qué estoy viendo") → `vision.look(request)`.
- **`config.py` / `.env.example`:** `VISION_ENABLED=1`, `VISION_MODEL=moondream`.
- **`selftest.py`:** chequeo de visión (real si el modelo está; WARN "pull moondream" si no).

## Flujo de `look(question)`
1. `img = capture()`
2. Etapa 1 (ver): moondream vía Ollama con la imagen → descripción/answer en inglés.
3. Etapa 2 (hablar): qwen reformula en español con la persona.
4. Devuelve la respuesta en español.

## Degradación / errores
- `VISION_ENABLED=0` → "Mi visión está desactivada".
- Modelo no descargado → Ollama da "model not found" → "Aún no tengo visión instalada,
  Mr. C; descarga moondream para activarla."
- Fallo de captura/VLM/qwen → frase de disculpa + log. Nunca crashea.

## Pruebas (headless, sin el modelo)
- `capture()` devuelve bytes > 0.
- `look()` degrada cuando el VLM no está (cliente Ollama monkeypatcheado → "model not
  found" → frase de instalación).
- Flujo de dos etapas con un cliente falso (VLM inglés → qwen español).
- `intents.parse` reconoce las frases de visión sin romper lo demás.
- La calidad real del VLM la valida Mr. C (o el selftest) **tras** `ollama pull moondream`.

## Fuera de alcance (YAGNI)
- Leer archivos de imagen arbitrarios (solo la pantalla actual).
- Visión como herramienta del agente (queda para Fase 8).
- OCR dedicado (moondream da OCR básico; suficiente para v1).
