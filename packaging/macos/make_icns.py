"""Regenerate images/dwarfalplogo.icns from images/dwarfalplogo.png.

Only needed when the logo changes; the generated .icns is committed.

    uv run --with pillow python packaging/macos/make_icns.py
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "images" / "dwarfalplogo.png"
TARGET = ROOT / "images" / "dwarfalplogo.icns"

CANVAS = 1024
# Apple's icon grid keeps the artwork inside roughly 824 of 1024 pixels.
ARTWORK = 840


def main() -> None:
    logo = Image.open(SOURCE).convert("RGBA")
    scale = ARTWORK / max(logo.size)
    resized = logo.resize(
        (round(logo.width * scale), round(logo.height * scale)), Image.LANCZOS
    )
    canvas = Image.new("RGBA", (CANVAS, CANVAS), (0, 0, 0, 0))
    canvas.paste(
        resized,
        ((CANVAS - resized.width) // 2, (CANVAS - resized.height) // 2),
        resized,
    )
    canvas.save(
        TARGET,
        format="ICNS",
        sizes=[(16, 16), (32, 32), (64, 64), (128, 128), (256, 256), (512, 512), (1024, 1024)],
    )
    print(f"wrote {TARGET.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
