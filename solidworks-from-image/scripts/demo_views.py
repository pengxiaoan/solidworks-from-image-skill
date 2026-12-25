"""Synthetic silhouettes of a 120 × 72 × 20 mm plate with a Ø12 through hole."""
import argparse
import math
from pathlib import Path

from plan import fresh, write_json
import numpy as np
from PIL import Image


def generate(out: Path) -> Path:
    out = fresh(out)
    width, height, depth = 120, 72, 20

    def render(name, w, h, px_per_mm, hole_x=None):
        cols, rows = round(w * px_per_mm), round(h * px_per_mm)
        pixels = np.zeros((rows, cols), dtype=np.uint8)
        if hole_x is not None:
            # Pixel centres, with the plate origin at the centre and +Y upwards.
            y, x = np.ogrid[:rows, :cols]
            x = (x + 0.5 - cols / 2) / px_per_mm
            y = (rows / 2 - y - 0.5) / px_per_mm
            pixels[(x - hole_x)**2 + (y - 10)**2 < 6**2] = 255
        image = Image.fromarray(np.pad(pixels, 48, constant_values=255))
        image.save(out / f"{name}.png")

    render("front", width, height, 6, -30)
    render("back", width, height, 5, 30)
    render("right", depth, height, 9)
    render("top", width, depth, 8)
    # At 45° the ray shifts 20 mm through the plate, exceeding the 12 mm bore.
    render("oblique", (width + depth) / math.sqrt(2), height, 7)
    write_json(out / "hull.json", {
        "version": 1, "name": "Plate", "height_mm": height, "resolution": 96,
        "views": [
            {"image": "front.png", "azimuth": 0},
            {"image": "oblique.png", "azimuth": 45},
            {"image": "right.png", "azimuth": 90},
        ],
    })
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="新建或空的示例目录")
    print(generate(parser.parse_args().out))
