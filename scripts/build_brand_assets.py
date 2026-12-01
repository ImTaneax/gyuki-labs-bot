#!/usr/bin/env python3
"""Generate the Gyuki Labs brand SVGs from the official logo (assets/source/).

Palette taken from the logo: near-black surfaces, white mark, red accent #D52542.
Run `node scripts/render_assets.mjs` afterwards to produce the PNGs.
"""
from __future__ import annotations

import base64
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC, SVG, PNG = ROOT / "assets/source", ROOT / "assets/svg", ROOT / "assets/png"
RED, BLACK, SURFACE, LINE, WHITE, GREY = "#D52542", "#0A0A0C", "#141518", "#24252B", "#FDFEFE", "#9A9BA3"
FONT = "Inter, 'Segoe UI', 'DejaVu Sans', Arial, sans-serif"


def b64(name: str) -> str:
    return "data:image/png;base64," + base64.b64encode((SRC / name).read_bytes()).decode()


def banner(kicker: str, line: str) -> str:
    facets = "".join(
        f'<polygon points="{x},{y} {x+70},{y-40} {x+140},{y} {x+140},{y+80} {x+70},{y+120} {x},{y+80}" '
        f'fill="none" stroke="{LINE}" stroke-width="2"/>'
        for x, y in [(1480, 90), (1620, 170), (1760, 90), (1620, 330), (1760, 410), (1480, 410)])
    return f'''<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="1920" height="640" viewBox="0 0 1920 640">
  <defs>
    <radialGradient id="glow" cx=".22" cy=".45" r=".6"><stop offset="0" stop-color="#1B1C22"/><stop offset="1" stop-color="{BLACK}"/></radialGradient>
    <clipPath id="app"><rect x="116" y="136" width="368" height="368" rx="72"/></clipPath>
  </defs>
  <rect width="1920" height="640" fill="url(#glow)"/>
  {facets}
  <polygon points="1700,0 1920,0 1920,220" fill="{RED}"/>
  <image href="{b64('icon-crop.png')}" x="110" y="130" width="380" height="380" clip-path="url(#app)"/>
  <image href="{b64('wordmark.png')}" x="540" y="168" width="900" height="173"/>
  <rect x="548" y="388" width="56" height="6" fill="{RED}"/>
  <text x="624" y="398" font-family="{FONT}" font-weight="700" font-size="30" letter-spacing="8" fill="{WHITE}">{kicker}</text>
  <text x="548" y="458" font-family="{FONT}" font-size="28" fill="{GREY}">{line}</text>
  <text x="548" y="592" font-family="{FONT}" font-size="18" fill="#6C6D75">Independent community project · VIctory-RTX3050-4gb is open source (GPL-3.0) · not affiliated with Rockstar Games or Take-Two Interactive</text>
</svg>
'''


EMOJI = {  # glyph drawn in white, accent in red
    "gl_verified":    f'<path d="M34 66 L56 88 L96 42" fill="none" stroke="{WHITE}" stroke-width="12" stroke-linecap="square" stroke-linejoin="miter"/>',
    "gl_benchmark":   f'<rect x="30" y="72" width="16" height="26" fill="{WHITE}"/><rect x="56" y="54" width="16" height="44" fill="{WHITE}"/><rect x="82" y="34" width="16" height="64" fill="{RED}"/>',
    "gl_bug":         f'<polygon points="64,40 82,52 82,84 64,96 46,84 46,52" fill="{WHITE}"/><path d="M46 60 H30 M46 76 H28 M82 60 H98 M82 76 H100 M56 42 L48 30 M72 42 L80 30" stroke="{WHITE}" stroke-width="7"/><rect x="61" y="52" width="6" height="36" fill="{RED}"/>',
    "gl_tester":      f'<path d="M52 30 H76 M58 30 V58 L36 96 H92 L70 58 V30" fill="none" stroke="{WHITE}" stroke-width="8" stroke-linejoin="miter"/><polygon points="46,80 82,80 90,94 38,94" fill="{RED}"/>',
    "gl_fps30":       f'<text x="64" y="80" text-anchor="middle" font-family="{FONT}" font-weight="900" font-size="46" fill="{WHITE}">30</text><text x="64" y="104" text-anchor="middle" font-family="{FONT}" font-size="16" font-weight="800" fill="{RED}">FPS</text>',
    "gl_helper":      f'<path d="M64 98 C30 74 30 46 48 40 C58 37 64 46 64 50 C64 46 70 37 80 40 C98 46 98 74 64 98 Z" fill="{RED}"/>',
    "gl_star":        f'<polygon points="64,24 75,52 104,54 82,73 89,102 64,86 39,102 46,73 24,54 53,52" fill="{WHITE}"/>',
    "gl_release":     f'<path d="M64 26 C86 40 90 64 82 88 H46 C38 64 42 40 64 26 Z" fill="{WHITE}"/><polygon points="46,88 34,104 50,96" fill="{RED}"/><polygon points="82,88 94,104 78,96" fill="{RED}"/><circle cx="64" cy="58" r="8" fill="{SURFACE}"/>',
    "gl_contributor": f'<path d="M48 44 L28 64 L48 84 M80 44 L100 64 L80 84" fill="none" stroke="{WHITE}" stroke-width="10" stroke-linejoin="miter"/><path d="M71 36 L57 92" stroke="{RED}" stroke-width="10"/>',
    "gl_early":       f'<polygon points="64,30 88,42 98,66 88,90 64,100 40,90 30,66 40,42" fill="none" stroke="{WHITE}" stroke-width="8"/><path d="M64 46 V66 L78 76" fill="none" stroke="{RED}" stroke-width="8"/>',
}


def emoji(body: str) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="128" height="128" viewBox="0 0 128 128">'
            f'<rect x="4" y="4" width="120" height="120" rx="28" fill="{SURFACE}" stroke="{LINE}" stroke-width="4"/>'
            f'<polygon points="96,4 124,4 124,32" fill="{RED}" opacity=".9"/>{body}</svg>\n')


def main() -> None:
    SVG.mkdir(parents=True, exist_ok=True)
    (SVG / "emoji").mkdir(exist_ok=True)
    PNG.mkdir(parents=True, exist_ok=True)
    banners = {
        "banner":  ("VICTORY COMMUNITY", "Road to 30 FPS · releases · support · benchmarks · development"),
        "release": ("NEW VICTORY RELEASE", "Download only from the official GitHub release page"),
        "invite":  ("JOIN THE COMMUNITY", "Research. Develop. Optimize."),
        "event":   ("COMMUNITY EVENT", "Playtests · benchmark nights · screenshot contests"),
    }
    for name, (kicker, line) in banners.items():
        (SVG / f"{name}.svg").write_text(banner(kicker, line), encoding="utf-8")
    for name, body in EMOJI.items():
        (SVG / "emoji" / f"{name}.svg").write_text(emoji(body), encoding="utf-8")
    shutil.copyfile(SRC / "icon-crop.png", PNG / "icon.png")  # server/bot avatar straight from the logo
    print(f"wrote {len(banners)} banners, {len(EMOJI)} emoji, icon.png")


if __name__ == "__main__":
    main()
