"""scenery.py - Décor des cartes : sol, accessoires de bordure, remparts, donjon, portail.

Rôle
----
map.py compose la couche statique d'un niveau (une seule Surface, pré-rendue). Ce module
fournit les « pinceaux » : détails de sol propres à chaque biome, arbres / rochers /
colonnes sur le cadre, blocs de rempart, donjon (la base) et portail (les entrées).

Principes
---------
- Tout est dessiné avec des primitives plates (rect, ligne, polygone, cercle), sans alpha,
  sans halo : le rendu reste dans l'esprit pixel-art des sprites de tours et d'ennemis.
- Tout est déterministe (graine = niveau) : une carte a toujours le même aspect.
- Aucun coût en jeu : la couche statique est calculée une fois par partie.
- Aucune dépendance à map.py (les cases sont comparées par leur valeur entière).
"""
from __future__ import annotations

import math
import random
from typing import Sequence

import pygame

import config as cfg

Color = tuple[int, int, int]

# Valeurs de map.Tile (comparées en entier pour éviter un import circulaire).
_GROUND, _WALL, _BUILD, _PATH, _SPAWN, _BASE = 0, 1, 2, 3, 4, 5

_STONE: Color = (128, 120, 112)       # pierre neutre du donjon : identique sur toutes les cartes
_STONE_HI: Color = (176, 168, 156)
_STONE_LO: Color = (70, 64, 66)


def _mix(a: Color, b: Color, t: float) -> Color:
    return (int(a[0] + (b[0] - a[0]) * t), int(a[1] + (b[1] - a[1]) * t),
            int(a[2] + (b[2] - a[2]) * t))


def _dark(c: Color, t: float) -> Color:
    return _mix(c, (0, 0, 0), t)


def _light(c: Color, t: float) -> Color:
    return _mix(c, (255, 255, 255), t)


def _hash(x: int, y: int, seed: int) -> int:
    return ((x * 73856093) ^ (y * 19349663) ^ (seed * 83492791)) & 0x7FFFFFFF


# =============================================================================
# Sol
# =============================================================================


def paint_ground(surf: pygame.Surface, grid: Sequence[Sequence[int]], biome: cfg.BiomeDef,
                 seed: int, tile: int, tint: Color | None = None) -> None:
    """Remplit le sol : aplats alternés et petits détails propres au biome.

    `tint` : teinte légère appliquée au sol (zone constructible d'un labyrinthe).
    """
    rows, cols = len(grid), len(grid[0])
    base, alt, rub = biome.ground, biome.ground_alt, biome.rubble
    if tint is not None:
        base, alt, rub = _mix(base, tint, 0.10), _mix(alt, tint, 0.10), _mix(rub, tint, 0.10)
    surf.fill(base)
    for y in range(rows):
        for x in range(cols):
            h = _hash(x, y, seed)
            if h % 7 == 0:
                pygame.draw.rect(surf, alt, (x * tile, y * tile, tile, tile))
            elif h % 13 == 0:
                pygame.draw.rect(surf, rub, (x * tile, y * tile, tile, tile))
    for y in range(1, rows - 1):
        for x in range(1, cols - 1):
            if grid[y][x] in (_BUILD, _GROUND):
                _ground_details(surf, x * tile, y * tile, tile, biome,
                                random.Random(_hash(x, y, seed + 11)))


def _corner_point(rng: random.Random, tile: int) -> tuple[int, int]:
    """Point dans les marges de la case : le centre reste libre pour la tour."""
    px = rng.choice((rng.randint(4, 11), rng.randint(tile - 12, tile - 5)))
    py = rng.choice((rng.randint(4, 11), rng.randint(tile - 12, tile - 5)))
    return px, py


def _ground_details(surf: pygame.Surface, x0: int, y0: int, tile: int,
                    biome: cfg.BiomeDef, rng: random.Random) -> None:
    n = rng.choice((0, 0, 1, 1, 2))
    speck = biome.speck
    low = _dark(biome.ground, 0.30)
    kind = biome.id
    for _ in range(n):
        ox, oy = _corner_point(rng, tile)
        x, y = x0 + ox, y0 + oy
        if kind in _EVENT_GROUND_BIOMES:
            _event_ground_detail(surf, x, y, biome, rng)
        elif kind in ("prairie", "forest", "swamp"):
            pygame.draw.line(surf, speck, (x, y), (x - 2, y - 4), 1)
            pygame.draw.line(surf, speck, (x, y), (x, y - 5), 1)
            pygame.draw.line(surf, speck, (x, y), (x + 2, y - 4), 1)
            if kind == "swamp" and rng.random() < 0.25:
                pygame.draw.ellipse(surf, _mix(biome.ground, (40, 76, 80), 0.55),
                                    (x - 6, y - 2, 12, 5))
        elif kind == "desert":
            if rng.random() < 0.6:
                pygame.draw.line(surf, speck, (x - 5, y), (x - 1, y - 2), 1)
                pygame.draw.line(surf, speck, (x - 1, y - 2), (x + 4, y), 1)
            else:
                pygame.draw.rect(surf, _light(biome.ground, 0.18), (x, y, 2, 2))
        elif kind == "snow":
            pygame.draw.rect(surf, _light(biome.ground, 0.45), (x, y, 2, 2))
            if rng.random() < 0.4:
                pygame.draw.line(surf, speck, (x - 4, y + 3), (x + 4, y + 3), 1)
        elif kind == "ruins":
            if rng.random() < 0.5:
                pygame.draw.lines(surf, low, False, [(x - 4, y), (x, y + 2), (x + 3, y - 1),
                                                     (x + 6, y + 2)], 1)
            else:
                pygame.draw.rect(surf, speck, (x, y, 3, 2))
        elif kind == "crypt":
            pygame.draw.rect(surf, speck, (x, y, 2, 2))
            if rng.random() < 0.3:
                pygame.draw.line(surf, low, (x - 5, y + 4), (x + 5, y + 4), 1)
        elif kind == "ash":
            pygame.draw.lines(surf, _dark(biome.ground, 0.45), False,
                              [(x - 4, y), (x, y + 3), (x + 4, y + 1)], 1)
            if rng.random() < 0.18:
                pygame.draw.rect(surf, biome.road_edge, (x, y + 2, 2, 2))


# =============================================================================
# Remparts intérieurs
# =============================================================================


def paint_wall_block(surf: pygame.Surface, x0: int, y0: int, tile: int,
                     biome: cfg.BiomeDef) -> None:
    """Bloc de pierre : ombre, corps, arête claire et joints d'appareil."""
    if _event_wall_block(surf, x0, y0, tile, biome):
        return
    pygame.draw.rect(surf, biome.wall_shadow, (x0, y0, tile, tile))
    body = (x0 + 3, y0 + 3, tile - 6, tile - 6)
    pygame.draw.rect(surf, biome.wall, body)
    mortar = _mix(biome.wall, biome.wall_shadow, 0.55)
    mid = y0 + tile // 2
    pygame.draw.line(surf, mortar, (x0 + 3, mid), (x0 + tile - 4, mid), 1)
    pygame.draw.line(surf, mortar, (x0 + tile // 2, y0 + 3), (x0 + tile // 2, mid), 1)
    pygame.draw.line(surf, mortar, (x0 + tile // 4, mid), (x0 + tile // 4, y0 + tile - 4), 1)
    pygame.draw.line(surf, mortar, (x0 + 3 * tile // 4, mid), (x0 + 3 * tile // 4, y0 + tile - 4), 1)
    pygame.draw.rect(surf, biome.wall_top, body, 2)


# =============================================================================
# Accessoires du cadre
# =============================================================================


def paint_border(surf: pygame.Surface, grid: Sequence[Sequence[int]], biome: cfg.BiomeDef,
                 seed: int, tile: int) -> None:
    """Pose un accessoire par case de bordure murée (arbres, rochers, colonnes...)."""
    rows, cols = len(grid), len(grid[0])
    for y in range(rows):
        for x in range(cols):
            on_edge = x in (0, cols - 1) or y in (0, rows - 1)
            if not on_edge or grid[y][x] != _WALL:
                continue
            rng = random.Random(_hash(x, y, seed + 29))
            if biome.id == "summer" and y in (0, rows - 1):             # mer au nord et au sud
                _water_tile(surf, x * tile, y * tile, tile, rng)
                if rng.random() < 0.16:
                    _sail(surf, x * tile + tile // 2, y * tile + tile - 8, biome, rng)
                continue
            kind = rng.choice(biome.props)
            cx = x * tile + tile // 2 + rng.randint(-4, 4)
            by = y * tile + tile - 7 + rng.randint(-2, 2)
            _PROPS[kind](surf, cx, by, biome, rng)


def _shadow(surf: pygame.Surface, cx: int, by: int, w: int, biome: cfg.BiomeDef) -> None:
    pygame.draw.ellipse(surf, _dark(biome.ground, 0.38), (cx - w // 2, by - 3, w, 7))


def _pine(surf, cx, by, biome, rng) -> None:
    _shadow(surf, cx, by, 20, biome)
    h = rng.randint(24, 29)
    pygame.draw.rect(surf, (74, 56, 42), (cx - 1, by - 5, 3, 6))
    snow = biome.id in ("snow", "christmas")
    cap = (240, 246, 255) if biome.id == "christmas" else biome.prop_b
    lit, shade = biome.prop_a, _dark(biome.prop_a, 0.22)
    for i, (w, th) in enumerate(((20, 11), (16, 10), (11, 9))):
        ty = by - 4 - sum(t - 4 for _, t in ((20, 11), (16, 10), (11, 9))[:i]) - th
        pygame.draw.polygon(surf, shade, [(cx - w // 2, ty + th), (cx + w // 2, ty + th), (cx, ty)])
        pygame.draw.polygon(surf, lit, [(cx - w // 2, ty + th), (cx, ty + th), (cx, ty)])
        if snow:
            pygame.draw.polygon(surf, cap, [(cx - w // 4, ty + th // 2), (cx, ty),
                                                     (cx + w // 4, ty + th // 2)])
        else:
            pygame.draw.line(surf, biome.prop_b, (cx - w // 2 + 2, ty + th - 1), (cx - 1, ty + 2), 1)
    _ = h


def _bush(surf, cx, by, biome, rng) -> None:
    _shadow(surf, cx, by, 20, biome)
    base = biome.prop_a
    pygame.draw.circle(surf, _dark(base, 0.25), (cx + 5, by - 6), 6)
    pygame.draw.circle(surf, _dark(base, 0.12), (cx - 5, by - 6), 6)
    pygame.draw.circle(surf, base, (cx, by - 10), 8)
    pygame.draw.rect(surf, biome.prop_b, (cx - 4, by - 14, 3, 2))
    if rng.random() < 0.5:
        pygame.draw.rect(surf, (200, 120, 110), (cx + 3, by - 9, 2, 2))


def _rock(surf, cx, by, biome, rng) -> None:
    _shadow(surf, cx, by, 22, biome)
    body = _mix(biome.wall, biome.ground, 0.25)
    hi = biome.wall_top
    h = rng.randint(10, 15)
    pts = [(cx - 11, by), (cx - 9, by - h // 2), (cx - 3, by - h), (cx + 5, by - h + 2),
           (cx + 11, by - h // 2), (cx + 10, by)]
    pygame.draw.polygon(surf, _dark(body, 0.2), pts)
    pygame.draw.polygon(surf, body, [(cx - 11, by), (cx - 9, by - h // 2), (cx - 3, by - h),
                                     (cx + 1, by - h // 2), (cx - 1, by)])
    pygame.draw.line(surf, hi, (cx - 9, by - h // 2), (cx - 3, by - h), 1)


def _spire(surf, cx, by, biome, rng) -> None:
    _shadow(surf, cx, by, 20, biome)
    h = rng.randint(24, 32)
    body = _mix(biome.wall, biome.ground, 0.35)
    pygame.draw.polygon(surf, _dark(body, 0.3), [(cx - 9, by), (cx - 4, by - h // 2),
                                                  (cx + 1, by - h), (cx + 7, by - h // 2 + 3),
                                                  (cx + 10, by)])
    pygame.draw.polygon(surf, body, [(cx - 9, by), (cx - 4, by - h // 2), (cx + 1, by - h),
                                     (cx + 1, by)])
    pygame.draw.line(surf, biome.road_edge, (cx + 3, by - 4), (cx + 4, by - 11), 1)


def _dune(surf, cx, by, biome, rng) -> None:
    light = _mix(biome.ground, biome.wall_top, 0.22)
    pygame.draw.ellipse(surf, _dark(biome.ground, 0.22), (cx - 17, by - 8, 34, 12))
    pygame.draw.ellipse(surf, light, (cx - 17, by - 12, 32, 12))
    pygame.draw.line(surf, _light(light, 0.2), (cx - 12, by - 9), (cx + 2, by - 11), 1)


def _cactus(surf, cx, by, biome, rng) -> None:
    _shadow(surf, cx, by, 16, biome)
    g, d = biome.prop_a, _dark(biome.prop_a, 0.28)
    pygame.draw.rect(surf, g, (cx - 2, by - 18, 5, 18))
    pygame.draw.rect(surf, d, (cx + 1, by - 18, 2, 18))
    pygame.draw.rect(surf, g, (cx - 7, by - 12, 3, 7))
    pygame.draw.rect(surf, g, (cx - 7, by - 12, 7, 3))
    pygame.draw.rect(surf, g, (cx + 5, by - 15, 3, 8))
    pygame.draw.rect(surf, g, (cx + 3, by - 9, 5, 3))
    pygame.draw.rect(surf, biome.prop_b, (cx - 1, by - 18, 2, 2))


def _column(surf, cx, by, biome, rng) -> None:
    _shadow(surf, cx, by, 20, biome)
    stone, hi = _mix(biome.wall, biome.ground, 0.15), biome.wall_top
    h = rng.randint(14, 26)
    pygame.draw.rect(surf, _dark(stone, 0.25), (cx - 8, by - 4, 16, 5))
    pygame.draw.rect(surf, stone, (cx - 8, by - 4, 11, 5))
    pygame.draw.rect(surf, _dark(stone, 0.15), (cx - 5, by - h, 10, h - 4))
    pygame.draw.rect(surf, stone, (cx - 5, by - h, 6, h - 4))
    pygame.draw.line(surf, hi, (cx - 5, by - h), (cx - 5, by - 5), 1)
    for i in range(0, h - 6, 5):                                  # cannelures
        pygame.draw.line(surf, _dark(stone, 0.35), (cx + 1, by - 6 - i), (cx + 1, by - 8 - i), 1)
    pygame.draw.polygon(surf, biome.ground, [(cx - 5, by - h), (cx - 1, by - h + 3),
                                              (cx + 2, by - h), (cx + 5, by - h + 2),
                                              (cx + 5, by - h - 2), (cx - 5, by - h - 2)])
    pygame.draw.rect(surf, stone, (cx + 8, by - 3, 4, 3))


def _crystal(surf, cx, by, biome, rng) -> None:
    _shadow(surf, cx, by, 20, biome)
    for dx, h in ((-6, rng.randint(10, 14)), (3, rng.randint(16, 22)), (9, rng.randint(8, 11))):
        x = cx + dx
        pygame.draw.polygon(surf, _dark(biome.prop_a, 0.25),
                            [(x - 4, by), (x - 3, by - h + 4), (x, by - h), (x + 4, by - h + 5),
                             (x + 4, by)])
        pygame.draw.polygon(surf, biome.prop_a,
                            [(x - 4, by), (x - 3, by - h + 4), (x, by - h), (x, by)])
        pygame.draw.line(surf, biome.prop_b, (x - 2, by - h + 6), (x - 2, by - 3), 1)


def _reeds(surf, cx, by, biome, rng) -> None:
    pygame.draw.ellipse(surf, _mix(biome.ground, (40, 76, 80), 0.6), (cx - 13, by - 4, 26, 9))
    for i in range(6):
        x = cx - 8 + i * 3 + rng.randint(-1, 1)
        h = rng.randint(14, 24)
        lean = rng.randint(-3, 3)
        pygame.draw.line(surf, biome.prop_a, (x, by), (x + lean, by - h), 1)
        if i % 2 == 0:
            pygame.draw.rect(surf, biome.prop_b, (x + lean - 1, by - h - 3, 3, 4))


_PROPS = {
    "pine": _pine, "bush": _bush, "rock": _rock, "spire": _spire, "dune": _dune,
    "cactus": _cactus, "column": _column, "crystal": _crystal, "reeds": _reeds,
}


# =============================================================================
# Donjon (base) et portail (entrées)
# =============================================================================


def paint_keep(surf: pygame.Surface, px: int, py: int) -> None:
    """Le donjon à défendre : même silhouette sur toutes les cartes."""
    gold = cfg.COL["gold"]
    pygame.draw.ellipse(surf, (22, 22, 28), (px - 17, py + 8, 34, 10))
    for tx in (px - 16, px + 10):                                   # tourelles
        pygame.draw.rect(surf, _STONE_LO, (tx, py - 4, 7, 20))
        pygame.draw.rect(surf, _STONE, (tx, py - 4, 4, 20))
        pygame.draw.rect(surf, _STONE_LO, (tx - 1, py - 7, 9, 3))
        pygame.draw.rect(surf, _STONE_HI, (tx - 1, py - 7, 9, 1))
    pygame.draw.rect(surf, _STONE_LO, (px - 10, py - 8, 20, 24))     # corps
    pygame.draw.rect(surf, _STONE, (px - 10, py - 8, 13, 24))
    for mx in (px - 10, px - 3, px + 4):                            # créneaux
        pygame.draw.rect(surf, _STONE_HI, (mx, py - 12, 5, 5))
        pygame.draw.rect(surf, _STONE, (mx, py - 11, 5, 4))
    pygame.draw.rect(surf, (36, 30, 34), (px - 3, py + 6, 6, 10))      # porte
    pygame.draw.circle(surf, (36, 30, 34), (px, py + 6), 3)
    pygame.draw.rect(surf, gold, (px - 1, py - 10, 2, 2))
    pygame.draw.line(surf, _STONE_LO, (px, py - 12), (px, py - 22), 1)   # hampe
    pygame.draw.polygon(surf, gold, [(px + 1, py - 22), (px + 9, py - 19), (px + 1, py - 16)])


def paint_portal(surf: pygame.Surface, px: int, py: int, dx: int, dy: int) -> None:
    """Portail d'entrée : disque sombre, anneau rouge à crans, chevrons vers l'intérieur."""
    bad = cfg.COL["bad"]
    dim = _mix(bad, (20, 16, 24), 0.45)
    pygame.draw.circle(surf, (24, 18, 26), (px, py), 16)
    pygame.draw.circle(surf, bad, (px, py), 16, 3)
    for i in range(8):                                              # crans runiques
        a = math.tau * i / 8 + 0.2
        pygame.draw.line(surf, dim, (px + math.cos(a) * 10, py + math.sin(a) * 10),
                         (px + math.cos(a) * 13, py + math.sin(a) * 13), 2)
    if dx == 0 and dy == 0:
        dx = 1
    nx, ny = -dy, dx
    for k in (-3, 4):                                               # deux chevrons
        tip = (px + dx * (k + 5), py + dy * (k + 5))
        a = (px + dx * (k - 1) + nx * 6, py + dy * (k - 1) + ny * 6)
        b = (px + dx * (k - 1) - nx * 6, py + dy * (k - 1) - ny * 6)
        pygame.draw.lines(surf, bad, False, [a, tip, b], 3)


# =============================================================================
# Événements saisonniers : accessoires, détails de sol, remparts, mer
# =============================================================================
# Formes propres à chaque événement (pas de simple recoloration) ; la sélection se fait par les
# `props` du BiomeDef d'événement (voir events.py) et par l'id du biome pour le sol / les blocs.


def _deadtree(surf, cx, by, biome, rng) -> None:
    _shadow(surf, cx, by, 18, biome)
    wood, dk = _mix(biome.prop_a, (20, 14, 24), 0.2), _dark(biome.prop_a, 0.5)
    pygame.draw.polygon(surf, dk, [(cx - 3, by), (cx - 1, by - 13), (cx + 2, by - 13), (cx + 4, by)])
    pygame.draw.polygon(surf, wood, [(cx - 3, by), (cx - 1, by - 13), (cx, by - 13), (cx + 1, by)])
    for dx, dy, ex, ey in ((-1, -12, -9, -20), (1, -10, 8, -18), (0, -14, -3, -25),
                           (-7, -17, -12, -17), (6, -16, 11, -22)):
        pygame.draw.line(surf, dk, (cx + dx, by + dy), (cx + ex, by + ey), 2)
    pygame.draw.rect(surf, biome.prop_b if rng.random() < 0.3 else dk, (cx - 10, by - 21, 2, 2))


def _grave(surf, cx, by, biome, rng) -> None:
    _shadow(surf, cx, by, 20, biome)
    stone, hi = _mix(biome.wall, biome.ground, 0.15), biome.wall_top
    h = rng.randint(15, 20)
    lean = rng.choice((-1, 0, 0, 1))
    pygame.draw.rect(surf, _dark(stone, 0.3), (cx - 7 + lean, by - h, 14, h))
    pygame.draw.rect(surf, stone, (cx - 7 + lean, by - h, 10, h))
    pygame.draw.rect(surf, biome.ground, (cx - 7 + lean, by - h, 2, 2))
    pygame.draw.rect(surf, biome.ground, (cx + 5 + lean, by - h, 2, 2))
    pygame.draw.rect(surf, hi, (cx - 6 + lean, by - h + 1, 8, 1))
    k = _dark(stone, 0.5)
    pygame.draw.rect(surf, k, (cx - 1 + lean, by - h + 4, 2, 8))
    pygame.draw.rect(surf, k, (cx - 4 + lean, by - h + 6, 8, 2))
    pygame.draw.rect(surf, (74, 98, 64), (cx - 8, by - 2, 6, 2))           # mousse au pied
    pygame.draw.rect(surf, _dark(stone, 0.2), (cx - 9, by - 1, 18, 2))


def _pumpkin(surf, cx, by, biome, rng) -> None:
    _shadow(surf, cx, by, 20, biome)
    o = biome.prop_b
    pygame.draw.ellipse(surf, _dark(o, 0.3), (cx - 10, by - 14, 20, 14))
    pygame.draw.ellipse(surf, _dark(o, 0.12), (cx - 11, by - 14, 12, 14))
    pygame.draw.ellipse(surf, o, (cx - 6, by - 15, 12, 14))
    pygame.draw.ellipse(surf, _dark(o, 0.12), (cx + 1, by - 14, 10, 14))
    pygame.draw.rect(surf, (70, 100, 50), (cx - 1, by - 18, 3, 5))
    glow = (255, 226, 110)
    pygame.draw.polygon(surf, glow, [(cx - 5, by - 10), (cx - 2, by - 10), (cx - 3, by - 13)])
    pygame.draw.polygon(surf, glow, [(cx + 2, by - 10), (cx + 5, by - 10), (cx + 3, by - 13)])
    pygame.draw.lines(surf, glow, False, [(cx - 5, by - 6), (cx - 2, by - 4), (cx, by - 6),
                                           (cx + 2, by - 4), (cx + 5, by - 6)], 1)


def _xtree(surf, cx, by, biome, rng) -> None:
    _pine(surf, cx, by, biome, rng)
    for _ in range(5):                                      # boules et guirlande
        ox, oy = rng.randint(-6, 6), rng.randint(-24, -8)
        col = rng.choice((biome.prop_b, (240, 210, 90), (110, 170, 240)))
        pygame.draw.rect(surf, col, (cx + ox, by + oy, 2, 2))
    pygame.draw.rect(surf, (250, 220, 90), (cx - 2, by - 33, 4, 4))     # étoile
    pygame.draw.rect(surf, (255, 246, 190), (cx - 1, by - 32, 2, 2))


def _snowman(surf, cx, by, biome, rng) -> None:
    _shadow(surf, cx, by, 18, biome)
    white, shade = (240, 246, 255), (190, 206, 228)
    pygame.draw.circle(surf, shade, (cx, by - 6), 8)
    pygame.draw.circle(surf, white, (cx - 1, by - 7), 7)
    pygame.draw.circle(surf, shade, (cx, by - 16), 6)
    pygame.draw.circle(surf, white, (cx - 1, by - 17), 5)
    pygame.draw.rect(surf, (30, 30, 40), (cx - 3, by - 19, 2, 2))
    pygame.draw.rect(surf, (30, 30, 40), (cx + 1, by - 19, 2, 2))
    pygame.draw.polygon(surf, (240, 140, 40), [(cx, by - 16), (cx + 6, by - 15), (cx, by - 14)])
    pygame.draw.rect(surf, biome.prop_b, (cx - 5, by - 12, 10, 2))               # écharpe
    pygame.draw.rect(surf, (36, 34, 46), (cx - 4, by - 25, 8, 4))                 # chapeau
    pygame.draw.rect(surf, (36, 34, 46), (cx - 6, by - 22, 12, 2))


def _gifts(surf, cx, by, biome, rng) -> None:
    _shadow(surf, cx, by, 22, biome)
    for dx, dy, w, h, col in ((-6, 0, 12, 9, (200, 56, 64)), (5, 0, 9, 7, (70, 130, 210)),
                              (-1, -9, 9, 7, (240, 200, 80))):
        x, y = cx + dx - w // 2, by + dy - h
        pygame.draw.rect(surf, _dark(col, 0.25), (x, y, w, h))
        pygame.draw.rect(surf, col, (x, y, w - 2, h - 1))
        rib = (250, 240, 200) if col != (240, 200, 80) else (200, 56, 64)
        pygame.draw.rect(surf, rib, (x + w // 2 - 1, y, 2, h))
        pygame.draw.rect(surf, rib, (x, y + h // 2, w, 2))


def _lamp(surf, cx, by, biome, rng) -> None:
    _shadow(surf, cx, by, 14, biome)
    for i in range(14):                                     # poteau en sucre d'orge
        col = (240, 240, 240) if (i // 2) % 2 == 0 else (200, 40, 56)
        pygame.draw.rect(surf, col, (cx - 1, by - 2 - i * 2, 3, 2))
    pygame.draw.lines(surf, (240, 240, 240), False, [(cx + 1, by - 30), (cx + 5, by - 33),
                                                      (cx + 8, by - 30)], 3)
    pygame.draw.rect(surf, (255, 226, 130), (cx + 6, by - 30, 4, 5))
    pygame.draw.rect(surf, (255, 250, 200), (cx + 7, by - 29, 2, 2))


def _palm(surf, cx, by, biome, rng) -> None:
    _shadow(surf, cx, by, 20, biome)
    trunk, dk = (150, 108, 70), (104, 72, 46)
    bend = rng.choice((-3, 3))
    for i in range(7):
        x = cx + int(bend * (i / 6.0) ** 2)
        pygame.draw.rect(surf, dk if i % 2 else trunk, (x - 2, by - 4 - i * 4, 4, 5))
    tx, ty = cx + bend, by - 32
    g, gd = biome.prop_a, _dark(biome.prop_a, 0.3)
    for ex, ey in ((-14, -4), (14, -5), (-9, -11), (10, -12), (0, -14), (-16, 5), (16, 4)):
        pygame.draw.polygon(surf, gd, [(tx, ty), (tx + ex // 2, ty + ey // 2 - 3), (tx + ex, ty + ey + 3)])
        pygame.draw.polygon(surf, g, [(tx, ty), (tx + ex // 2, ty + ey // 2 - 4), (tx + ex, ty + ey)])
    pygame.draw.circle(surf, (96, 66, 44), (tx - 2, ty + 3), 2)
    pygame.draw.circle(surf, (96, 66, 44), (tx + 2, ty + 3), 2)


def _parasol(surf, cx, by, biome, rng) -> None:
    _shadow(surf, cx, by, 24, biome)
    pygame.draw.rect(surf, (230, 230, 230), (cx, by - 24, 2, 24))
    top = by - 24
    for i, col in enumerate((biome.prop_b, (250, 250, 250), biome.prop_b, (250, 250, 250),
                             biome.prop_b)):
        x0 = cx - 12 + i * 5
        pygame.draw.polygon(surf, col, [(cx + 1, top - 6), (x0, top + 1), (x0 + 5, top + 1)])
    pygame.draw.lines(surf, _dark(biome.prop_b, 0.4), False, [(cx - 12, top + 1), (cx - 6, top + 3),
                                                              (cx, top + 1), (cx + 6, top + 3),
                                                              (cx + 12, top + 1)], 1)
    pygame.draw.rect(surf, (240, 220, 160), (cx - 9, by - 3, 8, 3))      # serviette
    pygame.draw.rect(surf, biome.prop_b, (cx - 9, by - 3, 8, 1))


def _shell(surf, cx, by, biome, rng) -> None:
    sand = _mix(biome.ground, (255, 240, 200), 0.3)
    pygame.draw.ellipse(surf, _dark(biome.ground, 0.2), (cx - 12, by - 3, 24, 7))
    for dx, col in ((-6, (250, 190, 190)), (4, (255, 230, 200))):
        pygame.draw.polygon(surf, col, [(cx + dx, by - 9), (cx + dx - 5, by - 2), (cx + dx + 5, by - 2)])
        pygame.draw.lines(surf, _dark(col, 0.25), False, [(cx + dx, by - 8), (cx + dx, by - 3)], 1)
    pygame.draw.rect(surf, (240, 130, 60), (cx + 8, by - 6, 2, 2))
    pygame.draw.rect(surf, sand, (cx - 2, by - 2, 3, 2))


def _sail(surf, cx, by, biome, rng) -> None:
    """Petit voilier sur la mer (cases d'eau uniquement)."""
    pygame.draw.polygon(surf, (110, 70, 44), [(cx - 9, by - 4), (cx + 9, by - 4), (cx + 6, by)])
    pygame.draw.line(surf, (90, 60, 40), (cx, by - 5), (cx, by - 22), 1)
    pygame.draw.polygon(surf, (250, 250, 250), [(cx + 1, by - 22), (cx + 1, by - 6), (cx + 10, by - 6)])
    pygame.draw.polygon(surf, biome.prop_b, [(cx - 1, by - 18), (cx - 1, by - 6), (cx - 8, by - 6)])


_PROPS.update({"deadtree": _deadtree, "grave": _grave, "pumpkin": _pumpkin, "xtree": _xtree,
               "snowman": _snowman, "gifts": _gifts, "lamp": _lamp, "palm": _palm,
               "parasol": _parasol, "shell": _shell})

_WATER = (46, 118, 162)


def _water_tile(surf: pygame.Surface, x0: int, y0: int, tile: int, rng: random.Random) -> None:
    pygame.draw.rect(surf, _WATER, (x0, y0, tile, tile))
    pygame.draw.rect(surf, _mix(_WATER, (255, 255, 255), 0.12), (x0, y0 + tile // 2, tile, tile // 2))
    for _ in range(3):
        wx, wy = x0 + rng.randint(3, tile - 12), y0 + rng.randint(4, tile - 6)
        pygame.draw.lines(surf, (190, 226, 240), False, [(wx, wy), (wx + 3, wy - 2), (wx + 6, wy),
                                                          (wx + 9, wy - 2)], 1)


_EVENT_GROUND_BIOMES = ("halloween", "christmas", "summer")


def _event_ground_detail(surf: pygame.Surface, x: int, y: int, biome: cfg.BiomeDef,
                         rng: random.Random) -> None:
    kind = biome.id
    if kind == "halloween":
        r = rng.random()
        if r < 0.35:                                                       # petit os
            pygame.draw.line(surf, (200, 196, 180), (x - 3, y), (x + 3, y), 1)
            pygame.draw.rect(surf, (200, 196, 180), (x - 4, y - 1, 2, 3))
            pygame.draw.rect(surf, (200, 196, 180), (x + 3, y - 1, 2, 3))
        elif r < 0.7:                                                      # feuille morte
            pygame.draw.rect(surf, rng.choice(((150, 84, 36), (110, 60, 30), (170, 110, 40))),
                             (x, y, 3, 2))
        else:                                                              # lueur de marais
            pygame.draw.rect(surf, (74, 120, 96), (x, y, 2, 2))
    elif kind == "christmas":
        if rng.random() < 0.55:                                            # éclat de neige
            c = (236, 244, 255)
            pygame.draw.rect(surf, c, (x, y - 1, 1, 3))
            pygame.draw.rect(surf, c, (x - 1, y, 3, 1))
        else:                                                              # empreintes
            pygame.draw.rect(surf, _dark(biome.ground, 0.16), (x, y, 2, 3))
            pygame.draw.rect(surf, _dark(biome.ground, 0.16), (x + 4, y + 3, 2, 3))
    elif kind == "summer":
        r = rng.random()
        if r < 0.45:                                                       # rides de sable
            pygame.draw.lines(surf, _dark(biome.ground, 0.10), False,
                              [(x - 5, y), (x - 1, y - 2), (x + 4, y)], 1)
        elif r < 0.75:
            pygame.draw.rect(surf, rng.choice(((250, 200, 190), (255, 236, 210))), (x, y, 2, 2))
        else:
            pygame.draw.rect(surf, (240, 140, 70), (x, y, 2, 2))           # étoile de mer
            pygame.draw.rect(surf, (240, 140, 70), (x - 1, y + 1, 4, 0 + 1))


def _event_wall_block(surf: pygame.Surface, x0: int, y0: int, tile: int,
                      biome: cfg.BiomeDef) -> bool:
    """Remparts d'événement : pierres tombales, cadeaux, rochers. Faux si le biome est classique."""
    if biome.id == "halloween":
        pygame.draw.rect(surf, biome.wall_shadow, (x0, y0, tile, tile))
        pygame.draw.rect(surf, biome.wall, (x0 + 8, y0 + 10, tile - 16, tile - 12))
        pygame.draw.ellipse(surf, biome.wall, (x0 + 8, y0 + 4, tile - 16, 14))
        pygame.draw.rect(surf, biome.wall_top, (x0 + 9, y0 + 8, 2, tile - 20))
        k = _dark(biome.wall, 0.5)
        pygame.draw.rect(surf, k, (x0 + tile // 2 - 1, y0 + 11, 2, 12))
        pygame.draw.rect(surf, k, (x0 + tile // 2 - 5, y0 + 15, 10, 2))
        return True
    if biome.id == "christmas":
        pygame.draw.rect(surf, biome.wall_shadow, (x0, y0, tile, tile))
        pygame.draw.rect(surf, biome.wall, (x0 + 4, y0 + 7, tile - 8, tile - 10))
        pygame.draw.rect(surf, biome.wall_top, (x0 + tile // 2 - 3, y0 + 7, 6, tile - 10))
        pygame.draw.rect(surf, biome.wall_top, (x0 + 4, y0 + tile // 2 + 1, tile - 8, 6))
        pygame.draw.polygon(surf, biome.wall_top, [(x0 + tile // 2, y0 + 8), (x0 + tile // 2 - 8, y0 + 1),
                                                    (x0 + tile // 2 - 2, y0 + 8)])
        pygame.draw.polygon(surf, biome.wall_top, [(x0 + tile // 2, y0 + 8), (x0 + tile // 2 + 8, y0 + 1),
                                                    (x0 + tile // 2 + 2, y0 + 8)])
        pygame.draw.rect(surf, (250, 252, 255), (x0 + 4, y0 + 5, tile - 8, 4))                # neige
        return True
    if biome.id == "summer":
        pygame.draw.rect(surf, biome.wall_shadow, (x0 + 2, y0 + 24, tile - 4, 12))
        pts = [(x0 + 5, y0 + 33), (x0 + 3, y0 + 22), (x0 + 10, y0 + 10), (x0 + 22, y0 + 6),
               (x0 + 33, y0 + 15), (x0 + 36, y0 + 33)]
        pygame.draw.polygon(surf, _dark(biome.wall, 0.2), pts)
        pygame.draw.polygon(surf, biome.wall, [(x0 + 5, y0 + 33), (x0 + 3, y0 + 22), (x0 + 10, y0 + 10),
                                                (x0 + 22, y0 + 6), (x0 + 20, y0 + 33)])
        pygame.draw.line(surf, biome.wall_top, (x0 + 10, y0 + 10), (x0 + 22, y0 + 6), 2)
        pygame.draw.rect(surf, (80, 130, 70), (x0 + 6, y0 + 30, 8, 3))                          # algues
        return True
    return False
