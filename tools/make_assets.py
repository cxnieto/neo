"""Genera los assets de marca desde el mismo código que dibuja la app.

    python tools/make_assets.py

Salida: neo.ico (16–256 px), img/neo-logo.png, img/banner.png, img/neo-states.gif.
Todo sale de neo.ui.render, así el icono, el README y la app nunca se desincronizan.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from neo.ui import theme  # noqa: E402
from neo.ui.orb import appearance  # noqa: E402
from neo.ui.render import OrbRenderer, brand_mark  # noqa: E402

IMG = ROOT / "img"
ICO_SIZES = [16, 24, 32, 48, 64, 128, 256]
STATES = [("idle", "En reposo"), ("listening", "Escuchando"), ("thinking", "Pensando"),
          ("speaking", "Hablando"), ("awaiting", "Esperando sí/no")]


def font(size: int, bold: bool = False) -> ImageFont.ImageFont:
    names = (["seguisb.ttf", "Inter-SemiBold.otf", "DejaVuSans-Bold.ttf"] if bold
             else ["segoeui.ttf", "Inter-Regular.otf", "DejaVuSans.ttf"])
    for name in names:
        for folder in ("C:/Windows/Fonts", "/usr/share/fonts/opentype/inter",
                       "/usr/share/fonts/truetype/dejavu"):
            path = Path(folder) / name
            if path.exists():
                return ImageFont.truetype(str(path), size)
    return ImageFont.load_default(size)


def make_icon() -> None:
    big = brand_mark(256)
    big.save(ROOT / "neo.ico", sizes=[(s, s) for s in ICO_SIZES],
             append_images=[brand_mark(s) for s in ICO_SIZES[:-1]])
    brand_mark(1024).save(IMG / "neo-logo.png")


def make_banner() -> None:
    w, h = 1280, 640
    img = Image.new("RGB", (w, h), theme.BG)
    orb = OrbRenderer(520, bg=theme.BG)
    a = appearance("speaking", 0.45)
    img.paste(orb.frame("idle", 2.0, 0.62, 0.35, rings=a.rings[:2]), (60, 60))
    draw = ImageDraw.Draw(img)
    draw.text((640, 190), "NEO", font=font(150, bold=True), fill=theme.TEXT)
    draw.text((646, 370), "Asistente de voz local para Windows", font=font(30),
              fill=theme.MUTED)
    chips = ["Whisper", "Ollama", "Piper", "100% offline"]
    x = 646
    for chip in chips:
        tw = draw.textlength(chip, font=font(22))
        draw.rounded_rectangle((x, 440, x + tw + 36, 484), radius=22, fill=theme.RAISED,
                               outline=theme.BORDER, width=2)
        draw.text((x + 18, 449), chip, font=font(22), fill=theme.TEXT)
        x += tw + 50
    img.save(IMG / "banner.png", optimize=True)


def make_states_gif() -> None:
    size, frames_per_state = 180, 24
    orb = OrbRenderer(size, bg=theme.BG)
    frames = []
    for state, label in STATES:
        for i in range(frames_per_state):
            t = i / 20
            a = appearance(state, t)
            level = 0.45 + 0.35 * ((i * 7) % 10) / 10 if state in ("listening", "speaking") else 0
            frame = Image.new("RGB", (size, size + 44), theme.BG)
            frame.paste(orb.frame(state, t, a.core, level, arc=a.arc,
                                  arc_extent=a.arc_extent, rings=a.rings), (0, 0))
            d = ImageDraw.Draw(frame)
            f = font(18, bold=True)
            d.text(((size - d.textlength(label, font=f)) / 2, size + 8), label, font=f,
                   fill=theme.state_color(state))
            frames.append(frame.quantize(colors=64, method=Image.Quantize.MEDIANCUT))
    frames[0].save(IMG / "neo-states.gif", save_all=True, append_images=frames[1:],
                   duration=50, loop=0, optimize=True)


if __name__ == "__main__":
    IMG.mkdir(exist_ok=True)
    make_icon()
    make_banner()
    make_states_gif()
    print("Assets listos en", IMG)
