from __future__ import annotations

import logging

from neo import config

log = logging.getLogger("neo.web")

_GEOCODE = "https://geocoding-api.open-meteo.com/v1/search"
_FORECAST = "https://api.open-meteo.com/v1/forecast"
_DDG = "https://api.duckduckgo.com/"

# Código WMO -> descripción breve en español (solo los más comunes).
_WMO: dict[int, str] = {
    0: "despejado", 1: "casi despejado", 2: "parcialmente nublado", 3: "nublado",
    45: "con niebla", 48: "con niebla helada",
    51: "con llovizna ligera", 53: "con llovizna", 55: "con llovizna intensa",
    61: "con lluvia ligera", 63: "con lluvia", 65: "con lluvia fuerte",
    71: "con nevada ligera", 73: "con nevada", 75: "con nevada intensa",
    80: "con chubascos", 81: "con chubascos", 82: "con chubascos fuertes",
    95: "con tormenta", 96: "con tormenta y granizo", 99: "con tormenta y granizo",
}


def _get(url: str, params: dict) -> dict | None:
    import requests

    try:
        resp = requests.get(url, params=params, timeout=config.WEB_TIMEOUT)
        resp.raise_for_status()
        return resp.json()
    except Exception:  # noqa: BLE001
        log.exception("Fallo de red en %s", url)
        return None


def weather(city: str = "") -> str:
    """Clima actual de una ciudad vía Open-Meteo (sin API key)."""
    if not config.WEB_ENABLED:
        return "El acceso a internet está desactivado, Mr. C."
    city = (city or "").strip() or config.WEATHER_DEFAULT_CITY

    geo = _get(_GEOCODE, {"name": city, "count": 1, "language": "es"})
    results = (geo or {}).get("results") or []
    if not results:
        return f"No encontré la ciudad {city}, Mr. C."
    place = results[0]
    name = place.get("name", city)
    data = _get(_FORECAST, {
        "latitude": place["latitude"],
        "longitude": place["longitude"],
        "current": "temperature_2m,weather_code,relative_humidity_2m",
    })
    current = (data or {}).get("current") or {}
    if "temperature_2m" not in current:
        return f"No pude consultar el clima de {name}, Mr. C."
    temp = round(float(current["temperature_2m"]))
    desc = _WMO.get(int(current.get("weather_code", -1)), "")
    frase = f"En {name} hay {temp} grados"
    if desc:
        frase += f", {desc}"
    return frase + ", Mr. C."


def web_search(query: str) -> str:
    """Respuesta rápida vía DuckDuckGo Instant Answer (sin API key)."""
    if not config.WEB_ENABLED:
        return "El acceso a internet está desactivado, Mr. C."
    query = (query or "").strip()
    if not query:
        return "¿Qué quieres que busque, Mr. C?"

    data = _get(_DDG, {
        "q": query, "format": "json", "no_html": 1, "skip_disambig": 1, "kl": "es-es",
    })
    if not data:
        return "No pude buscar en internet ahora mismo, Mr. C."

    answer = (data.get("AbstractText") or data.get("Answer") or "").strip()
    if not answer:
        topics = data.get("RelatedTopics") or []
        for t in topics:
            if isinstance(t, dict) and t.get("Text"):
                answer = t["Text"].strip()
                break
    if not answer:
        return f"No encontré una respuesta clara sobre {query}, Mr. C."
    # Se lee en voz alta: recorta a una o dos frases.
    if len(answer) > 320:
        answer = answer[:317].rsplit(" ", 1)[0] + "..."
    return answer
