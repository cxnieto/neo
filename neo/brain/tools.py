from __future__ import annotations

from collections.abc import Callable
from typing import Any

from neo.system import nodo, web
from neo.system import pc_control as pc

# Esquema de herramientas (formato OpenAI/Ollama) que se ofrece al modelo.
TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "open_app",
            "description": "Abre una aplicación o programa en la PC.",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Nombre de la app, p. ej. 'chrome', 'spotify', 'vs code'."}
                },
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "install_game",
            "description": "Pide instalar un juego de Mr. C con Nodo. Él lo acepta en la ventana de Nodo.",
            "parameters": {
                "type": "object",
                "properties": {"name": {"type": "string", "description": "Nombre del juego, p. ej. 'Wickwarden'."}},
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_games",
            "description": "Actualiza los juegos y apps instalados con Nodo.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "close_app",
            "description": "Cierra una aplicación que esté abierta.",
            "parameters": {
                "type": "object",
                "properties": {"name": {"type": "string", "description": "Nombre de la app a cerrar."}},
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "set_volume",
            "description": "Sube, baja o silencia el volumen del sistema (en pasos fijos). Para un nivel exacto usa set_volume_percent.",
            "parameters": {
                "type": "object",
                "properties": {
                    "direction": {"type": "string", "enum": ["subir", "bajar", "silenciar"]},
                },
                "required": ["direction"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "set_volume_percent",
            "description": "Fija el volumen del sistema a un porcentaje exacto (0 a 100).",
            "parameters": {
                "type": "object",
                "properties": {
                    "percent": {"type": "integer", "description": "Nivel de 0 a 100."}
                },
                "required": ["percent"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "media_control",
            "description": "Controla la reproducción multimedia (música/video).",
            "parameters": {
                "type": "object",
                "properties": {"action": {"type": "string", "enum": ["play", "pausa", "siguiente", "anterior"]}},
                "required": ["action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "type_text",
            "description": "Escribe texto donde esté el cursor, como si lo tecleara el usuario.",
            "parameters": {
                "type": "object",
                "properties": {"text": {"type": "string", "description": "El texto a escribir."}},
                "required": ["text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "take_screenshot",
            "description": "Toma una captura de pantalla y la guarda.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "open_url",
            "description": "Abre una página web en el navegador.",
            "parameters": {
                "type": "object",
                "properties": {"url": {"type": "string", "description": "Dirección o dominio, p. ej. 'github.com'."}},
                "required": ["url"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "show_desktop",
            "description": "Minimiza todas las ventanas y muestra el escritorio.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_files",
            "description": "Busca archivos por nombre en las carpetas del usuario.",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string", "description": "Parte del nombre del archivo."}},
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_weather",
            "description": "Consulta el clima actual de una ciudad por internet.",
            "parameters": {
                "type": "object",
                "properties": {"city": {"type": "string", "description": "Ciudad. Vacío = ciudad por defecto."}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "web_search",
            "description": "Busca una respuesta rápida en internet.",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string", "description": "Lo que se quiere buscar."}},
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "lock_pc",
            "description": "Bloquea la sesión de Windows. Requiere confirmación del usuario.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "sleep_pc",
            "description": "Suspende la PC. Requiere confirmación del usuario.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "shutdown_pc",
            "description": "Apaga la PC. Requiere confirmación del usuario.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "restart_pc",
            "description": "Reinicia la PC. Requiere confirmación del usuario.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
]

_HANDLERS: dict[str, Callable[..., str]] = {
    "open_app": pc.open_app,
    "close_app": pc.close_app,
    "set_volume": pc.set_volume,
    "set_volume_percent": pc.set_volume_percent,
    "media_control": pc.media_control,
    "type_text": pc.type_text,
    "take_screenshot": pc.take_screenshot,
    "open_url": pc.open_url,
    "show_desktop": pc.show_desktop,
    "install_game": nodo.install_game,
    "update_games": nodo.update_games,
    "search_files": pc.search_files,
    "get_weather": web.weather,
    "web_search": web.web_search,
}


def dispatch(name: str, args: dict[str, Any]) -> tuple[str, Callable[[], str] | None]:
    """Ejecuta una herramienta.

    Devuelve (texto_para_el_modelo, accion_pendiente). Si la acción es
    sensible, no se ejecuta: se devuelve el callable para que la app lo
    confirme verbalmente antes de correrlo.
    """
    if name in pc.SENSITIVE:
        action, desc = pc.SENSITIVE[name]
        return (f"Acción pendiente: {desc}. Pide confirmación al usuario; aún no se ha ejecutado.", action)

    handler = _HANDLERS.get(name)
    if handler is None:
        return (f"Herramienta desconocida: {name}.", None)
    try:
        return (handler(**(args or {})), None)
    except TypeError as exc:
        return (f"Argumentos inválidos para {name}: {exc}", None)
    except Exception as exc:  # noqa: BLE001
        return (f"Error al ejecutar {name}: {exc}", None)
