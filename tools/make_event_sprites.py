"""Génère les sprites 32x32 des ennemis d'événement (Sprites/events/<événement>/<kind>.png).

Pixel-art dessiné en code (aplats + contour + lumière en haut à gauche), tourné vers la
DROITE comme les sprites de Sprites/mobs. Usage : python tools/make_event_sprites.py
"""
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent.parent / "Sprites" / "events"
INK = (20, 16, 28, 255)


def canvas():
    img = Image.new("RGBA", (32, 32), (0, 0, 0, 0))
    return img, ImageDraw.Draw(img)


def finish(img: Image.Image) -> Image.Image:
    """Lumière (haut-gauche) / ombre (bas-droite) sur les bords intérieurs, puis contour."""
    src = img.copy()
    px, w, h = img.load(), 32, 32
    sp = src.load()

    def opaque(x, y):
        return 0 <= x < w and 0 <= y < h and sp[x, y][3] > 0
    for y in range(h):
        for x in range(w):
            r, g, b, a = sp[x, y]
            if a == 0:
                continue
            if not opaque(x, y - 1) or not opaque(x - 1, y):
                px[x, y] = (min(255, r + 38), min(255, g + 38), min(255, b + 38), a)
            elif not opaque(x, y + 1) or not opaque(x + 1, y):
                px[x, y] = (int(r * 0.72), int(g * 0.72), int(b * 0.72), a)
    for y in range(h):
        for x in range(w):
            if sp[x, y][3] == 0 and (opaque(x + 1, y) or opaque(x - 1, y) or opaque(x, y + 1)
                                     or opaque(x, y - 1)):
                px[x, y] = INK
    return img


def circ(d, cx, cy, r, fill):
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=fill)


def bat():
    img, d = canvas()
    wing, dk = (118, 70, 156, 255), (84, 46, 118, 255)
    d.polygon([(14, 15), (6, 3), (15, 7), (19, 14)], fill=wing)
    d.polygon([(14, 17), (6, 29), (15, 25), (19, 18)], fill=wing)
    d.line([(14, 15), (8, 6)], fill=dk)
    d.line([(14, 17), (8, 26)], fill=dk)
    circ(d, 17, 16, 6, (92, 56, 126, 255))
    d.polygon([(21, 11), (24, 6), (24, 12)], fill=dk)
    d.polygon([(21, 21), (24, 26), (24, 20)], fill=dk)
    d.rectangle([21, 14, 22, 15], fill=(255, 70, 70, 255))
    d.rectangle([21, 17, 22, 18], fill=(255, 70, 70, 255))
    return finish(img)


def pumpkin():
    img, d = canvas()
    circ(d, 16, 16, 13, (214, 112, 30, 255))
    for dx in (-8, -4, 4, 8):
        d.ellipse([16 + dx - 3, 5, 16 + dx + 3, 27], outline=(168, 78, 20, 255))
    circ(d, 16, 16, 4, (240, 150, 50, 255))
    d.rectangle([14, 13, 17, 18], fill=(70, 110, 50, 255))
    d.rectangle([22, 11, 25, 14], fill=(255, 226, 110, 255))
    d.rectangle([22, 18, 25, 21], fill=(255, 226, 110, 255))
    return finish(img)


def witch():
    img, d = canvas()
    circ(d, 15, 16, 12, (70, 40, 110, 255))
    d.ellipse([3, 4, 27, 28], outline=(48, 26, 78, 255))
    circ(d, 14, 16, 6, (92, 56, 140, 255))
    d.polygon([(8, 16), (3, 14), (3, 18)], fill=(60, 34, 96, 255))
    d.rectangle([11, 10, 12, 22], fill=(236, 200, 70, 255))
    circ(d, 24, 16, 4, (150, 222, 92, 255))
    d.rectangle([25, 15, 26, 16], fill=(30, 40, 30, 255))
    d.polygon([(27, 18), (30, 21), (27, 20)], fill=(150, 222, 92, 255))
    return finish(img)


def horseman():
    img, d = canvas()
    d.polygon([(2, 16), (10, 4), (22, 6), (24, 26), (10, 28)], fill=(52, 30, 82, 255))
    d.polygon([(2, 16), (10, 8), (12, 24)], fill=(120, 36, 60, 255))
    circ(d, 14, 16, 8, (36, 24, 56, 255))
    circ(d, 22, 16, 7, (240, 124, 36, 255))
    d.rectangle([21, 8, 23, 10], fill=(70, 110, 50, 255))
    d.polygon([(23, 13), (26, 13), (25, 16)], fill=(255, 236, 120, 255))
    d.polygon([(23, 18), (26, 18), (25, 21)], fill=(255, 236, 120, 255))
    d.line([(26, 6), (30, 2)], fill=(210, 214, 226, 255), width=2)
    return finish(img)


def elf():
    img, d = canvas()
    d.polygon([(2, 16), (14, 8), (14, 24)], fill=(60, 170, 90, 255))
    circ(d, 3, 16, 2, (250, 250, 250, 255))
    circ(d, 15, 16, 8, (210, 60, 60, 255))
    circ(d, 22, 16, 5, (250, 206, 176, 255))
    d.rectangle([23, 14, 24, 15], fill=(40, 40, 60, 255))
    d.polygon([(19, 11), (17, 7), (21, 10)], fill=(250, 206, 176, 255))
    d.polygon([(19, 21), (17, 25), (21, 22)], fill=(250, 206, 176, 255))
    return finish(img)


def snowman():
    img, d = canvas()
    circ(d, 13, 16, 12, (232, 240, 252, 255))
    circ(d, 22, 16, 7, (246, 250, 255, 255))
    d.arc([14, 6, 30, 26], 300, 60, fill=(210, 50, 56, 255), width=3)
    d.polygon([(27, 14), (31, 16), (27, 18)], fill=(240, 140, 40, 255))
    d.rectangle([24, 12, 25, 13], fill=(30, 30, 40, 255))
    d.rectangle([24, 19, 25, 20], fill=(30, 30, 40, 255))
    for y in (10, 16, 22):
        d.rectangle([9, y, 10, y + 1], fill=(30, 30, 40, 255))
    return finish(img)


def reindeer():
    img, d = canvas()
    d.ellipse([3, 9, 22, 23], fill=(160, 106, 64, 255))
    d.ellipse([5, 11, 15, 19], fill=(190, 136, 90, 255))
    circ(d, 24, 16, 5, (176, 120, 76, 255))
    circ(d, 28, 16, 2, (230, 50, 50, 255))
    d.line([(23, 12), (21, 5), (25, 2)], fill=(226, 206, 170, 255), width=1)
    d.line([(21, 5), (18, 3)], fill=(226, 206, 170, 255))
    d.line([(23, 20), (21, 27), (25, 30)], fill=(226, 206, 170, 255), width=1)
    d.line([(21, 27), (18, 29)], fill=(226, 206, 170, 255))
    d.rectangle([25, 14, 26, 15], fill=(30, 20, 20, 255))
    return finish(img)


def krampus():
    img, d = canvas()
    pts = []
    import math
    for i in range(16):
        a = math.tau * i / 16
        r = 14 if i % 2 == 0 else 10
        pts.append((16 + math.cos(a) * r, 16 + math.sin(a) * r))
    d.polygon(pts, fill=(104, 44, 56, 255))
    circ(d, 16, 16, 9, (142, 60, 76, 255))
    d.line([(21, 8), (26, 3), (30, 6)], fill=(226, 214, 190, 255), width=2)
    d.line([(21, 24), (26, 29), (30, 26)], fill=(226, 214, 190, 255), width=2)
    d.rectangle([22, 12, 25, 14], fill=(255, 226, 90, 255))
    d.rectangle([22, 18, 25, 20], fill=(255, 226, 90, 255))
    d.line([(23, 23), (28, 22)], fill=(250, 250, 250, 255))
    return finish(img)


def crab():
    img, d = canvas()
    for y in (7, 11, 21, 25):
        d.line([(10, 16), (5, y)], fill=(200, 80, 64, 255), width=2)
    d.ellipse([7, 8, 24, 24], fill=(238, 110, 88, 255))
    d.ellipse([10, 11, 18, 18], fill=(250, 150, 120, 255))
    for cy in (6, 26):
        circ(d, 26, cy, 4, (226, 84, 70, 255))
        d.polygon([(28, cy - 1), (31, cy), (28, cy + 1)], fill=(40, 20, 24, 255))
    d.line([(22, 12), (27, 8)], fill=(226, 84, 70, 255), width=2)
    d.line([(22, 20), (27, 24)], fill=(226, 84, 70, 255), width=2)
    d.rectangle([21, 13, 22, 14], fill=(250, 250, 250, 255))
    d.rectangle([21, 18, 22, 19], fill=(250, 250, 250, 255))
    return finish(img)


def jelly():
    img, d = canvas()
    for i, y in enumerate((9, 13, 17, 21, 24)):
        d.line([(10, y), (7, y + (2 if i % 2 else -2)), (3, y)], fill=(236, 128, 200, 255), width=2)
    circ(d, 18, 16, 11, (255, 156, 224, 255))
    circ(d, 20, 16, 7, (255, 196, 238, 255))
    d.rectangle([21, 14, 22, 15], fill=(120, 40, 100, 255))
    d.rectangle([21, 18, 22, 19], fill=(120, 40, 100, 255))
    circ(d, 24, 12, 2, (255, 255, 255, 255))
    return finish(img)


def gull():
    img, d = canvas()
    wing, tip = (240, 240, 246, 255), (130, 136, 150, 255)
    d.polygon([(13, 15), (4, 2), (16, 6), (20, 14)], fill=wing)
    d.polygon([(13, 17), (4, 30), (16, 26), (20, 18)], fill=wing)
    d.polygon([(4, 2), (8, 2), (7, 7)], fill=tip)
    d.polygon([(4, 30), (8, 30), (7, 25)], fill=tip)
    d.ellipse([9, 11, 24, 21], fill=(250, 250, 252, 255))
    circ(d, 24, 16, 3, (250, 250, 252, 255))
    d.polygon([(26, 15), (31, 16), (26, 18)], fill=(250, 190, 50, 255))
    d.rectangle([24, 14, 25, 15], fill=(30, 30, 40, 255))
    return finish(img)


def kraken():
    img, d = canvas()
    import math
    for i in range(7):
        a = math.pi * (0.55 + 0.9 * i / 6)
        pts = [(15 + math.cos(a) * r, 16 + math.sin(a) * r * 1.1 + 3 * math.sin(r * 0.6 + i)) for r in range(6, 16)]
        d.line(pts, fill=(130, 84, 196, 255), width=3)
    circ(d, 19, 16, 11, (110, 66, 176, 255))
    circ(d, 21, 16, 7, (140, 92, 206, 255))
    for x, y in ((14, 9), (16, 22), (12, 15)):
        circ(d, x, y, 1, (190, 150, 240, 255))
    d.ellipse([22, 9, 28, 14], fill=(255, 230, 90, 255))
    d.ellipse([22, 18, 28, 23], fill=(255, 230, 90, 255))
    d.rectangle([25, 11, 26, 12], fill=(30, 20, 40, 255))
    d.rectangle([25, 20, 26, 21], fill=(30, 20, 40, 255))
    return finish(img)


SPRITES = {
    "halloween": {"hw_bat": bat, "hw_pumpkin": pumpkin, "hw_witch": witch, "hw_horseman": horseman},
    "christmas": {"xm_elf": elf, "xm_snowman": snowman, "xm_reindeer": reindeer,
                  "xm_krampus": krampus},
    "summer": {"su_crab": crab, "su_jelly": jelly, "su_gull": gull, "su_kraken": kraken},
}

if __name__ == "__main__":
    for event, sprites in SPRITES.items():
        folder = OUT / event
        folder.mkdir(parents=True, exist_ok=True)
        for name, fn in sprites.items():
            fn().save(folder / f"{name}.png")
    print("sprites écrits dans", OUT)
