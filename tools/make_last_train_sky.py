"""Create three simple equirectangular skies for THE LAST TRAIN.

Run with the system Python (Pillow is available there):

    python3 tools/make_last_train_sky.py
"""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "assets" / "textures" / "the_last_train"
WIDTH, HEIGHT = 2048, 1024

SKIES = {
    "sky_sunset.png": {
        "top": (36, 24, 60),
        "middle": (122, 62, 58),
        "horizon": (255, 176, 91),
        "glow": (255, 224, 160),
        "ground": (39, 27, 22),
        "stars": 0,
    },
    "sky_dusk.png": {
        "top": (10, 18, 38),
        "middle": (51, 40, 50),
        "horizon": (207, 113, 57),
        "glow": (244, 173, 96),
        "ground": (20, 15, 12),
        "stars": 120,
    },
    "sky_night.png": {
        "top": (4, 7, 18),
        "middle": (15, 24, 41),
        "horizon": (75, 42, 28),
        "glow": (131, 77, 44),
        "ground": (8, 7, 6),
        "stars": 500,
    },
}


def _lerp(a, b, t):
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


def make(name, palette):
    image = Image.new("RGB", (WIDTH, HEIGHT))
    pixels = image.load()
    for y in range(HEIGHT):
        v = y / (HEIGHT - 1)
        if v < 0.44:
            t = v / 0.44
            base = _lerp(palette["top"], palette["middle"], t ** 0.85)
        elif v < 0.5:
            t = (v - 0.44) / 0.06
            base = _lerp(palette["middle"], palette["horizon"], t)
        elif v < 0.55:
            t = (v - 0.5) / 0.05
            base = _lerp(palette["horizon"], palette["ground"], t)
        else:
            base = palette["ground"]
        for x in range(WIDTH):
            u = x / (WIDTH - 1)
            r, g, b = base
            # Broad horizontal glow at the horizon. It wraps around the sky.
            horizon_weight = math.exp(-((v - 0.5) / 0.075) ** 2)
            azimuth = 0.72 + 0.28 * math.cos(2.0 * math.pi * (u - 0.18))
            glow_amount = min(1.0, horizon_weight * azimuth * 0.65)
            r = int(r + (palette["glow"][0] - r) * glow_amount)
            g = int(g + (palette["glow"][1] - g) * glow_amount)
            b = int(b + (palette["glow"][2] - b) * glow_amount)
            # A few soft cloud bands just above the horizon.
            if 0.35 < v < 0.49:
                band = math.sin(2.0 * math.pi * u * 2.0 + v * 31.0) * math.sin(2.0 * math.pi * v * 18.0)
                shade = max(0.0, band) * 0.10 * (1.0 - abs(v - 0.47) / 0.12)
                r = int(max(0, min(255, r * (1.0 - shade) + 210 * shade)))
                g = int(max(0, min(255, g * (1.0 - shade) + 170 * shade)))
                b = int(max(0, min(255, b * (1.0 - shade) + 165 * shade)))
            pixels[x, y] = (r, g, b)
    if palette["stars"]:
        draw = ImageDraw.Draw(image)
        seed = 17
        for _ in range(palette["stars"]):
            seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
            x = seed % WIDTH
            seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
            y = (seed % int(HEIGHT * 0.34))
            brightness = 120 + (seed % 110)
            radius = 1 if seed % 7 else 2
            draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=(brightness, brightness, brightness))
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / name
    image.save(path)
    print("wrote", path)


def main():
    for name, palette in SKIES.items():
        make(name, palette)


if __name__ == "__main__":
    main()
