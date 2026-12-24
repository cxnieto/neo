"""Las entregas confirmadas como archivo .ics (Google Calendar, Outlook, Apple). El id de cada
evento no cambia: importar otra vez actualiza, no duplica."""
from __future__ import annotations

from datetime import UTC, date, datetime, timedelta


def _text(value: str) -> str:
    for a, b in (("\\", "\\\\"), (",", "\\,"), (";", "\\;"), ("\r", ""), ("\n", "\\n")):
        value = value.replace(a, b)
    return value


def _fold(line: str) -> str:
    """RFC 5545: ninguna línea pasa de 75 bytes; lo que sobra sigue en otra que empieza con espacio."""
    parts, now = [], b""
    for char in line:
        raw = char.encode()
        if len(now) + len(raw) > (75 if not parts else 74):
            parts.append(now)
            now = b""
        now += raw
    return "\r\n ".join(p.decode() for p in [*parts, now])


def ics(deadlines: list[dict], now: datetime | None = None) -> str:
    stamp = (now or datetime.now(UTC)).strftime("%Y%m%dT%H%M%SZ")
    rows = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//NEO//ES", "CALSCALE:GREGORIAN"]
    for d in deadlines:
        due = date.fromisoformat(d["due"])
        title = d["title"] if not d["course"] or d["course"].lower() in d["title"].lower() \
            else f"{d['course']}: {d['title']}"
        rows += ["BEGIN:VEVENT", f"UID:{d['key']}@neo", f"DTSTAMP:{stamp}", f"DTSTART;VALUE=DATE:{due:%Y%m%d}",
                 f"DTEND;VALUE=DATE:{due + timedelta(1):%Y%m%d}", f"SUMMARY:{_text(title)}",
                 f"DESCRIPTION:{_text(d['source'])}", "END:VEVENT"]
    return "\r\n".join(_fold(r) for r in [*rows, "END:VCALENDAR"]) + "\r\n"
