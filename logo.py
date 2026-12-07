"""Logo LASTKEEP : blason de forteresse et lettres en pierre/or, en pixel art.

Le blason à gauche rend la marque reconnaissable même en petit. Le mot garde ses lettres
taillées en pixels, avec une tranche sombre, des arêtes éclairées et deux matériaux : pierre
pour LAST, or pour KEEP.

`logo_surface()` met le résultat en cache ; `paint_logo()` dessine directement (tests).
"""
from __future__ import annotations

import random

import pygame

_FONT: dict[str, tuple[str, ...]] = {
    "L": ("XX.....", "XX.....", "XX.....", "XX.....", "XX.....", "XX.....", "XX.....",
          "XXXXXXX", "XXXXXXX"),
    "A": ("..XXX..", ".XXXXX.", "XX...XX", "XX...XX", "XXXXXXX", "XXXXXXX", "XX...XX",
          "XX...XX", "XX...XX"),
    "S": (".XXXXXX", "XXXXXXX", "XX.....", "XXXXXX.", ".XXXXXX", ".....XX", ".....XX",
          "XXXXXXX", "XXXXXX."),
    "T": ("XXXXXXX", "XXXXXXX", "..XXX..", "..XXX..", "..XXX..", "..XXX..", "..XXX..",
          "..XXX..", "..XXX.."),
    "K": ("XX...XX", "XX..XX.", "XX.XX..", "XXXX...", "XXX....", "XXXX...", "XX.XX..",
          "XX..XX.", "XX...XX"),
    "E": ("XXXXXXX", "XXXXXXX", "XX.....", "XXXXXX.", "XXXXXX.", "XX.....", "XX.....",
          "XXXXXXX", "XXXXXXX"),
    "P": ("XXXXXX.", "XXXXXXX", "XX...XX", "XX...XX", "XXXXXXX", "XXXXXX.", "XX.....",
          "XX.....", "XX....."),
}

# (face, lumière, ombre, tranche) pour chaque moitié du mot.
_STONE = ((232, 224, 204), (252, 248, 236), (190, 180, 158), (104, 96, 94))
_GOLD = ((222, 182, 96), (250, 226, 156), (176, 134, 58), (108, 74, 40))
_SHADOW = (12, 13, 20)
_CREST_COLS, _CREST_GAP = 9, 2

_GAP = 1                 # colonnes vides entre deux lettres
_COLS, _ROWS = 7, 9


def logo_size(scale: int = 6, word: str = "LASTKEEP") -> tuple[int, int]:
    depth = max(2, scale * 3 // 5)
    word_cols = len(word) * _COLS + (len(word) - 1) * _GAP
    w = (_CREST_COLS + _CREST_GAP + word_cols) * scale
    return w + 4, _ROWS * scale + depth + 6


def _draw_crest(surface: pygame.Surface, x: int, y: int, scale: int, depth: int) -> None:
    """Draw a compact keep inside a gold shield; all details align to the pixel grid."""
    ex, ey = x + 2, y + 2

    def shield(dy: int = 0):
        return [(ex + 4 * scale, ey + dy), (ex + 8 * scale, ey + 2 * scale + dy),
                (ex + 8 * scale, ey + 6 * scale + dy), (ex + 4 * scale, ey + 9 * scale + dy),
                (ex, ey + 6 * scale + dy), (ex, ey + 2 * scale + dy)]

    pygame.draw.polygon(surface, _SHADOW, shield(depth + 3))
    for d in range(depth, 0, -1):
        pygame.draw.polygon(surface, _GOLD[3], shield(d))
    pygame.draw.polygon(surface, _GOLD[0], shield())
    inner = [(ex + 4 * scale, ey + scale), (ex + 7 * scale, ey + 2 * scale),
             (ex + 7 * scale, ey + 5 * scale), (ex + 4 * scale, ey + 8 * scale),
             (ex + scale, ey + 5 * scale), (ex + scale, ey + 2 * scale)]
    pygame.draw.polygon(surface, (28, 33, 48), inner)
    pygame.draw.polygon(surface, _GOLD[2], inner, max(1, scale // 3))

    stone = _STONE[0]
    light = _STONE[1]
    dark = _STONE[2]
    # Keep wall and two side towers.
    pygame.draw.rect(surface, dark, (ex + scale, ey + 7 * scale, 7 * scale, scale))
    pygame.draw.rect(surface, stone, (ex + scale, ey + 4 * scale, 2 * scale, 3 * scale))
    pygame.draw.rect(surface, stone, (ex + 3 * scale, ey + 3 * scale, 3 * scale, 4 * scale))
    pygame.draw.rect(surface, stone, (ex + 6 * scale, ey + 4 * scale, 2 * scale, 3 * scale))
    # Battlements and warm rooflines.
    for rx in (ex + scale, ex + 2 * scale, ex + 3 * scale, ex + 5 * scale,
               ex + 6 * scale, ex + 7 * scale):
        pygame.draw.rect(surface, light, (rx, ey + 3 * scale, scale, scale))
    pygame.draw.polygon(surface, _GOLD[0], [(ex + scale, ey + 4 * scale),
                                             (ex + 2 * scale, ey + 2 * scale),
                                             (ex + 3 * scale, ey + 4 * scale)])
    pygame.draw.polygon(surface, _GOLD[0], [(ex + 6 * scale, ey + 4 * scale),
                                             (ex + 7 * scale, ey + 2 * scale),
                                             (ex + 8 * scale, ey + 4 * scale)])
    pygame.draw.polygon(surface, _GOLD[1], [(ex + 3 * scale, ey + 3 * scale),
                                             (ex + 4 * scale, ey + scale),
                                             (ex + 6 * scale, ey + 3 * scale)])
    pygame.draw.rect(surface, _GOLD[1], (ex + 4 * scale, ey + scale, max(1, scale // 3), scale))
    pygame.draw.rect(surface, _GOLD[0], (ex + 4 * scale, ey + 5 * scale, scale, 2 * scale))


def paint_logo(surface: pygame.Surface, x: int, y: int, scale: int = 6,
               word: str = "LASTKEEP") -> None:
    """Dessine le logo, coin haut-gauche en (x, y)."""
    depth = max(2, scale * 3 // 5)
    _draw_crest(surface, x, y, scale, depth)
    rng = random.Random(1307)
    cells: list[tuple[int, int, int]] = []          # (colonne, ligne, indice de lettre)
    cursor = _CREST_COLS + _CREST_GAP
    for li, ch in enumerate(word):
        for ry, row in enumerate(_FONT[ch]):
            for rx, v in enumerate(row):
                if v == "X":
                    cells.append((cursor + rx, ry, li))
        cursor += _COLS + _GAP
    filled = {(c, r) for c, r, _ in cells}
    half = len(word) // 2

    def box(c: int, r: int, dy: int = 0) -> tuple[int, int, int, int]:
        return (x + 2 + c * scale, y + 2 + r * scale + dy, scale, scale)

    # 1. Ombre portée, puis tranche (de la plus basse à la plus haute).
    for c, r, _ in cells:
        pygame.draw.rect(surface, _SHADOW, box(c, r, depth + 3))
    for d in range(depth, 0, -1):
        for c, r, li in cells:
            pygame.draw.rect(surface, (_STONE if li < half else _GOLD)[3], box(c, r, d))

    # 2. Face + relief par cellule.
    bevel = max(2, scale // 4)
    for c, r, li in cells:
        face, light, shade, _ = _STONE if li < half else _GOLD
        bx, by, bw, bh = box(c, r)
        pygame.draw.rect(surface, face, (bx, by, bw, bh))
        if (c, r - 1) not in filled:
            pygame.draw.rect(surface, light, (bx, by, bw, bevel))
        if (c - 1, r) not in filled:
            pygame.draw.rect(surface, light, (bx, by, bevel, bh))
        if (c, r + 1) not in filled:
            pygame.draw.rect(surface, shade, (bx, by + bh - bevel, bw, bevel))
        if (c + 1, r) not in filled:
            pygame.draw.rect(surface, shade, (bx + bw - bevel, by, bevel, bh))
        # Un éclat 2x2 ne tient que dans les cellules assez grandes (scale >= 6).
        # Le launcher utilise aussi le logo compact, où randint aurait une plage vide.
        if bw >= 2 * bevel + 2 and bh >= 2 * bevel + 2 and rng.random() < 0.16:
            ex, ey = bx + rng.randint(bevel, bw - bevel - 2), by + rng.randint(bevel, bh - bevel - 2)
            pygame.draw.rect(surface, shade, (ex, ey, 2, 2))


_CACHE: dict[tuple[int, str], pygame.Surface] = {}


def logo_surface(scale: int = 6, word: str = "LASTKEEP") -> pygame.Surface:
    key = (scale, word)
    surf = _CACHE.get(key)
    if surf is None:
        w, h = logo_size(scale, word)
        surf = pygame.Surface((w, h), pygame.SRCALPHA)
        paint_logo(surf, 0, 0, scale, word)
        _CACHE[key] = surf
    return surf
