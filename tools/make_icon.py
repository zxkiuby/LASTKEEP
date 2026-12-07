"""Génère l'icône LASTKEEP : blason d'or, forteresse de pierre et ciel nocturne.

Le dessin correspond à `main._build_icon()` : icône de l'exécutable, du launcher, des raccourcis
et de l'installateur assortis.
Usage : python tools/make_icon.py
"""
from pathlib import Path

from PIL import Image, ImageDraw

GOLD, GOLD_LIGHT = (224, 184, 96), (250, 220, 150)
STONE, STONE_LIGHT = (204, 198, 185), (242, 235, 213)
DARK = (28, 33, 48)


def draw_base() -> Image.Image:
    size = 64
    img = Image.new("RGBA", (size, size))
    d = ImageDraw.Draw(img)
    top, low = (10, 13, 23), (38, 31, 51)
    for i in range(size):
        t = i / (size - 1)
        d.line([(0, i), (size, i)], fill=tuple(int(top[k] + (low[k] - top[k]) * t) for k in range(3)) + (255,))
    for x, y, color in ((8, 11, (132, 147, 176, 255)), (55, 9, GOLD_LIGHT + (255,)),
                        (53, 29, (132, 147, 176, 255)), (12, 49, GOLD + (255,))):
        d.rectangle([x, y, x + 1, y + 1], fill=color)

    outer = [(32, 4), (55, 13), (53, 41), (32, 60), (11, 41), (9, 13)]
    d.polygon([(x, y + 3) for x, y in outer], fill=(3, 5, 11, 255))
    d.polygon([(x, y + 1) for x, y in outer], fill=(108, 74, 40, 255))
    d.polygon(outer, fill=GOLD + (255,))
    inner = [(32, 10), (49, 17), (47, 38), (32, 52), (17, 38), (15, 17)]
    d.polygon(inner, fill=DARK + (255,))

    # Trois tours et une porte, dessinées sur une grille de pixels de 8 px.
    d.rectangle([18, 43, 46, 49], fill=(108, 74, 40, 255))
    d.rectangle([19, 30, 25, 43], fill=STONE + (255,))
    d.rectangle([28, 25, 36, 43], fill=STONE + (255,))
    d.rectangle([39, 30, 45, 43], fill=STONE + (255,))
    d.rectangle([18, 28, 25, 31], fill=STONE_LIGHT + (255,))
    d.rectangle([27, 22, 37, 26], fill=STONE_LIGHT + (255,))
    d.rectangle([39, 28, 46, 31], fill=STONE_LIGHT + (255,))
    d.polygon([(18, 30), (22, 22), (26, 30)], fill=GOLD + (255,))
    d.polygon([(38, 30), (42, 22), (46, 30)], fill=GOLD + (255,))
    d.polygon([(27, 25), (32, 16), (38, 25)], fill=GOLD_LIGHT + (255,))
    d.rectangle([31, 16, 33, 23], fill=GOLD_LIGHT + (255,))
    d.rectangle([30, 35, 34, 43], fill=DARK + (255,))
    d.rectangle([21, 34, 23, 37], fill=DARK + (255,))
    d.rectangle([41, 34, 43, 37], fill=DARK + (255,))
    d.line([(19, 30), (19, 42)], fill=STONE_LIGHT + (255,), width=1)
    d.line([(28, 25), (28, 42)], fill=STONE_LIGHT + (255,), width=1)
    d.line([(39, 30), (39, 42)], fill=STONE_LIGHT + (255,), width=1)
    return img


if __name__ == "__main__":
    out = Path(__file__).resolve().parent.parent / "assets"
    out.mkdir(exist_ok=True)
    base = draw_base().resize((256, 256), Image.NEAREST)      # pixel-art net
    base.save(out / "lastkeep.ico", sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])
    base.save(out / "lastkeep.png")
    print("écrit :", out / "lastkeep.ico")
