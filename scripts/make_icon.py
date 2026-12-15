"""Builds the app icon (a fox peeking out of a folder) from src/assets/icon.svg.

    python scripts/make_icon.py        (writes src/assets/icon.png and icon.ico)

Needs `pip install cairosvg Pillow`. The PNG/ICO are committed, so this is only needed after editing the SVG.
"""
import io
from pathlib import Path

import cairosvg
from PIL import Image

ASSETS = Path(__file__).resolve().parents[1] / "src" / "assets"

if __name__ == "__main__":
    png = cairosvg.svg2png(url=str(ASSETS / "icon.svg"), output_width=1024, output_height=1024)
    im = Image.open(io.BytesIO(png)).convert("RGBA")
    im.resize((512, 512), Image.LANCZOS).save(ASSETS / "icon.png")
    im.save(ASSETS / "icon.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print("wrote icon.png and icon.ico")
