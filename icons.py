"""icons.py - Icônes pixel-art de l'interface (menus, HUD, verrous).

Chaque icône est une petite grille (16 x 16, ou 10 x 12 pour les très petites tailles)
construite en code, puis habillée automatiquement : liseré sombre, lumière en haut à gauche,
ombre en bas à droite. Elles partagent la facture mate des sprites de tours et d'ennemis.

Elles gardent le contrat historique `(surface, cx, cy, taille, couleur)` : la couleur passée
par l'appelant sert de teinte de base, et les tons clair / ombre / contour en sont dérivés.
Le rendu est mis en cache (une Surface par icône, teinte et échelle) : aucun coût par frame.
"""
from __future__ import annotations

from typing import Callable

import pygame

Color = tuple[int, int, int]

# Légende des cellules : . vide, a teinte de base, h clair, s ombre, k contour, p pâle.
_EMPTY = "."


class _Grid:
    def __init__(self, w: int, h: int) -> None:
        self.w, self.h = w, h
        self.c = [[_EMPTY] * w for _ in range(h)]

    def set(self, x: int, y: int, ch: str) -> None:
        if 0 <= x < self.w and 0 <= y < self.h:
            self.c[y][x] = ch

    def get(self, x: int, y: int) -> str:
        return self.c[y][x] if 0 <= x < self.w and 0 <= y < self.h else _EMPTY

    def rect(self, x0: int, y0: int, x1: int, y1: int, ch: str) -> None:
        for y in range(y0, y1 + 1):
            for x in range(x0, x1 + 1):
                self.set(x, y, ch)

    def line(self, x0: int, y0: int, x1: int, y1: int, ch: str) -> None:
        dx, dy = abs(x1 - x0), -abs(y1 - y0)
        sx, sy = (1 if x0 < x1 else -1), (1 if y0 < y1 else -1)
        err = dx + dy
        while True:
            self.set(x0, y0, ch)
            if x0 == x1 and y0 == y1:
                break
            e2 = 2 * err
            if e2 >= dy:
                err += dy
                x0 += sx
            if e2 <= dx:
                err += dx
                y0 += sy

    def disc(self, cx: float, cy: float, r: float, ch: str) -> None:
        for y in range(self.h):
            for x in range(self.w):
                if (x + 0.5 - cx) ** 2 + (y + 0.5 - cy) ** 2 <= r * r:
                    self.set(x, y, ch)

    def ring(self, cx: float, cy: float, r0: float, r1: float, ch: str) -> None:
        for y in range(self.h):
            for x in range(self.w):
                d2 = (x + 0.5 - cx) ** 2 + (y + 0.5 - cy) ** 2
                if r0 * r0 <= d2 <= r1 * r1:
                    self.set(x, y, ch)


def _finish(g: _Grid, outline: bool = True) -> _Grid:
    """Éclairage automatique (haut/gauche clair, bas/droite sombre) puis contour."""
    src = [row[:] for row in g.c]
    for y in range(g.h):
        for x in range(g.w):
            if src[y][x] != "a":
                continue
            up, left = g.get(x, y - 1), g.get(x - 1, y)
            down, right = g.get(x, y + 1), g.get(x + 1, y)
            if up == _EMPTY or left == _EMPTY:
                g.c[y][x] = "h"
            elif down == _EMPTY or right == _EMPTY:
                g.c[y][x] = "s"
    if outline:
        base = [row[:] for row in g.c]
        for y in range(g.h):
            for x in range(g.w):
                if base[y][x] != _EMPTY:
                    continue
                for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                    if 0 <= nx < g.w and 0 <= ny < g.h and base[ny][nx] not in (_EMPTY, "k"):
                        g.c[y][x] = "k"
                        break
    return g


# =============================================================================
# Construction des icônes
# =============================================================================


def _play() -> _Grid:
    g = _Grid(16, 16)
    for y in range(2, 14):
        half = 7.5 - abs(y - 7.5)
        g.rect(3, y, 3 + int(half * 1.55), y, "a")
    return _finish(g)


def _talent() -> _Grid:
    """Arbre de talents : une racine allumée qui se divise en deux branches."""
    g = _Grid(16, 16)
    for a, b in (((8, 4), (3, 12)), ((8, 4), (13, 12))):
        g.line(a[0], a[1], b[0], b[1], "a")
        g.line(a[0] + 1, a[1], b[0] + 1, b[1], "a")
    g.line(8, 4, 8, 9, "a")
    g.line(9, 4, 9, 9, "a")
    g.disc(8.5, 3.0, 2.6, "h")
    g.disc(3.0, 12.6, 2.4, "a")
    g.disc(13.0, 12.6, 2.4, "a")
    g.disc(8.5, 9.0, 1.6, "a")
    g.set(7, 2, "p")
    return _finish_nodes(g)


def _finish_nodes(g: _Grid) -> _Grid:
    """Contour fin seulement autour des nœuds (les liaisons restent légères)."""
    base = [row[:] for row in g.c]
    for y in range(g.h):
        for x in range(g.w):
            if base[y][x] != _EMPTY:
                continue
            for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if 0 <= nx < g.w and 0 <= ny < g.h and base[ny][nx] in ("h", "a"):
                    g.c[y][x] = "k"
                    break
    return g


def _beast() -> _Grid:
    """Tête cornue : bestiaire."""
    g = _Grid(16, 16)
    g.rect(3, 5, 12, 12, "a")
    for x, y in ((3, 5), (12, 5), (3, 12), (12, 12)):
        g.set(x, y, _EMPTY)
    g.line(2, 1, 4, 5, "p")
    g.line(3, 1, 5, 5, "p")
    g.line(13, 1, 11, 5, "p")
    g.line(12, 1, 10, 5, "p")
    g.rect(5, 7, 6, 9, "k")
    g.rect(9, 7, 10, 9, "k")
    g.set(5, 7, "p")
    g.set(10, 7, "p")
    g.rect(7, 10, 8, 10, "s")
    g.rect(5, 12, 5, 13, "p")
    g.rect(10, 12, 10, 13, "p")
    return _finish(g)


def _tower() -> _Grid:
    """Tour crénelée : codex des tours."""
    g = _Grid(16, 16)
    g.rect(4, 4, 11, 5, "a")
    for x0, x1 in ((4, 5), (7, 8), (10, 11)):
        g.rect(x0, 2, x1, 3, "a")
    g.rect(5, 6, 10, 14, "a")
    g.rect(7, 8, 8, 10, "k")
    g.rect(7, 12, 8, 14, "k")
    g.set(7, 12, "k")
    g.set(8, 12, "k")
    return _finish(g)


def _trophy() -> _Grid:
    g = _Grid(16, 16)
    g.rect(4, 2, 11, 4, "a")
    g.rect(5, 5, 10, 6, "a")
    g.rect(6, 7, 9, 7, "a")
    g.rect(2, 3, 3, 3, "a")
    g.rect(2, 4, 2, 5, "a")
    g.rect(3, 6, 4, 6, "a")
    g.rect(12, 3, 13, 3, "a")
    g.rect(13, 4, 13, 5, "a")
    g.rect(11, 6, 12, 6, "a")
    g.rect(7, 8, 8, 10, "a")
    g.rect(5, 11, 10, 12, "a")
    g.rect(4, 13, 11, 13, "a")
    g.rect(5, 3, 5, 5, "p")
    return _finish(g)


def _coin() -> _Grid:
    g = _Grid(16, 16)
    g.disc(8.0, 8.0, 6.6, "a")
    g.ring(8.0, 8.0, 4.0, 4.9, "s")
    g.rect(7, 5, 8, 10, "h")
    return _finish(g)


def _coin_small() -> _Grid:
    g = _Grid(10, 10)
    g.disc(5.0, 5.0, 4.0, "a")
    g.rect(4, 3, 5, 6, "h")
    return _finish(g)


def _heart() -> _Grid:
    g = _Grid(16, 16)
    g.disc(5.0, 5.4, 3.9, "a")
    g.disc(11.0, 5.4, 3.9, "a")
    for y in range(6, 15):
        inset = int((y - 6) * 0.78)
        g.rect(1 + inset, y, 14 - inset, y, "a")
    _finish(g)
    g.set(4, 3, "p")
    g.set(3, 4, "p")
    return g


def _chevrons() -> _Grid:
    """Trois chevrons de plus en plus clairs : progression des vagues."""
    g = _Grid(16, 16)
    for i, ch in enumerate(("s", "a", "h")):
        x = 1 + i * 4
        for dx in (0, 1):
            g.line(x + dx, 2, x + 4 + dx - 1, 7, ch)
            g.line(x + 4 + dx - 1, 8, x + dx, 13, ch)
    return g


def _lock() -> _Grid:
    g = _Grid(16, 16)
    g.rect(3, 7, 12, 14, "a")
    g.rect(5, 3, 6, 7, "s")
    g.rect(9, 3, 10, 7, "s")
    g.rect(6, 1, 9, 2, "s")
    g.set(5, 2, "s")
    g.set(10, 2, "s")
    g.rect(7, 9, 8, 12, "k")
    _finish(g)
    return g


def _lock_small() -> _Grid:
    g = _Grid(10, 12)
    g.rect(1, 6, 8, 10, "a")
    g.rect(2, 2, 2, 6, "s")
    g.rect(7, 2, 7, 6, "s")
    g.rect(3, 1, 6, 1, "s")
    g.rect(4, 7, 5, 9, "k")
    return _finish(g)


def _crown() -> _Grid:
    """Couronne : monnaie des caisses de skins."""
    g = _Grid(16, 16)
    g.rect(2, 9, 13, 13, "a")
    g.rect(2, 4, 3, 8, "a")
    g.rect(7, 2, 8, 8, "a")
    g.rect(12, 4, 13, 8, "a")
    g.rect(4, 7, 6, 8, "a")
    g.rect(9, 7, 11, 8, "a")
    _finish(g)
    g.set(7, 3, "p")
    for x in (4, 7, 11):
        g.set(x, 11, "p")
    return g


def _chest() -> _Grid:
    """Coffre : armurerie / caisses."""
    g = _Grid(16, 16)
    g.rect(3, 3, 12, 3, "a")
    g.rect(2, 4, 13, 7, "a")
    g.rect(2, 9, 13, 14, "a")
    g.rect(2, 8, 13, 8, "k")
    g.rect(5, 4, 6, 14, "s")
    g.rect(9, 4, 10, 14, "s")
    g.rect(7, 7, 8, 10, "p")
    g.rect(7, 8, 8, 9, "k")
    return _finish(g)


def _star() -> _Grid:
    g = _Grid(16, 16)
    for y, (x0, x1) in enumerate(((7, 8), (7, 8), (6, 9), (6, 9), (1, 14), (2, 13), (3, 12),
                                  (4, 11), (4, 11), (3, 12), (3, 12), (2, 13), (2, 5), (10, 13))):
        g.rect(x0, y + 1, x1, y + 1, "a")
    g.rect(6, 12, 9, 12, "a")
    return _finish(g)


def _skull() -> _Grid:
    g = _Grid(16, 16)
    g.rect(3, 2, 12, 9, "a")
    g.rect(2, 4, 13, 8, "a")
    g.rect(5, 10, 10, 13, "a")
    g.rect(4, 5, 6, 7, "k")
    g.rect(9, 5, 11, 7, "k")
    g.rect(7, 9, 8, 9, "k")
    for x in (6, 8):
        g.rect(x, 11, x, 13, "s")
    return _finish(g)


def _flame() -> _Grid:
    g = _Grid(16, 16)
    g.disc(8.0, 10.0, 5.2, "a")
    g.rect(7, 2, 8, 6, "a")
    g.rect(6, 5, 9, 8, "a")
    g.rect(10, 4, 11, 7, "a")
    _finish(g)
    g.disc(8.0, 11.5, 2.4, "p")
    return g


def _shield() -> _Grid:
    g = _Grid(16, 16)
    g.rect(3, 2, 12, 8, "a")
    for y in range(9, 14):
        g.rect(3 + (y - 8), y, 12 - (y - 8), y, "a")
    _finish(g)
    g.rect(7, 4, 8, 10, "p")
    g.rect(5, 6, 10, 7, "p")
    return g


def _bolt() -> _Grid:
    g = _Grid(16, 16)
    for y, (x0, x1) in enumerate(((8, 11), (7, 10), (6, 9), (5, 8), (4, 11), (7, 12), (6, 11),
                                  (7, 10), (6, 9), (5, 8), (4, 7), (4, 6))):
        g.rect(x0, y + 2, x1, y + 2, "a")
    return _finish(g)


def _moon() -> _Grid:
    g = _Grid(16, 16)
    g.disc(8.0, 8.0, 6.2, "a")
    for y in range(16):
        for x in range(16):
            if (x + 0.5 - 11.0) ** 2 + (y + 0.5 - 6.5) ** 2 <= 5.6 ** 2:
                g.set(x, y, ".")
    return _finish(g)


def _gift() -> _Grid:
    g = _Grid(16, 16)
    g.rect(2, 6, 13, 8, "a")
    g.rect(3, 9, 12, 14, "a")
    g.rect(7, 6, 8, 14, "p")
    g.rect(5, 3, 7, 5, "a")
    g.rect(8, 3, 10, 5, "a")
    g.rect(7, 5, 8, 5, "p")
    return _finish(g)


def _calendar() -> _Grid:
    g = _Grid(16, 16)
    g.rect(2, 3, 13, 14, "a")
    g.rect(2, 3, 13, 5, "s")
    g.rect(4, 1, 5, 4, "k")
    g.rect(10, 1, 11, 4, "k")
    for gy in (7, 10):
        for gx in (4, 7, 10):
            g.rect(gx, gy, gx + 1, gy + 1, "p")
    return _finish(g)


def _people() -> _Grid:
    """Deux joueurs : multijoueur."""
    g = _Grid(16, 16)
    g.disc(5.5, 5.0, 2.8, "a")
    g.disc(11.0, 6.0, 2.4, "h")
    g.rect(1, 10, 10, 14, "a")
    g.rect(2, 9, 9, 9, "a")
    g.rect(9, 11, 14, 14, "h")
    g.rect(10, 10, 13, 10, "h")
    return _finish(g)


_BUILDERS: dict[str, Callable[[], _Grid]] = {
    "play": _play, "talent": _talent, "beast": _beast, "tower": _tower, "trophy": _trophy,
    "coin": _coin, "coin_s": _coin_small, "heart": _heart, "chevrons": _chevrons,
    "lock": _lock, "lock_s": _lock_small, "crown": _crown, "chest": _chest,
    "star": _star, "skull": _skull, "flame": _flame, "shield": _shield, "bolt": _bolt,
    "moon": _moon, "gift": _gift, "calendar": _calendar, "people": _people,
}
_GRIDS: dict[str, _Grid] = {}


def grid(name: str) -> _Grid:
    g = _GRIDS.get(name)
    if g is None:
        g = _GRIDS[name] = _BUILDERS[name]()
    return g


# =============================================================================
# Rendu
# =============================================================================


def _mix(a: Color, b: Color, t: float) -> Color:
    return (int(a[0] + (b[0] - a[0]) * t), int(a[1] + (b[1] - a[1]) * t),
            int(a[2] + (b[2] - a[2]) * t))


def palette(color: Color) -> dict[str, Color]:
    return {
        "a": color,
        "h": _mix(color, (255, 255, 255), 0.42),
        "s": _mix(color, (0, 0, 0), 0.38),
        "k": _mix(color, (10, 12, 20), 0.84),
        "p": _mix(color, (255, 255, 255), 0.78),
    }


def paint(surface: pygame.Surface, name: str, x: int, y: int, scale: int, color: Color) -> None:
    """Dessine l'icône `name` (coin haut-gauche en x, y) à l'échelle entière `scale`."""
    g = grid(name)
    pal = palette(color)
    for gy in range(g.h):
        for gx in range(g.w):
            ch = g.c[gy][gx]
            if ch != _EMPTY:
                pygame.draw.rect(surface, pal[ch], (x + gx * scale, y + gy * scale, scale, scale))


_CACHE: dict[tuple, pygame.Surface] = {}


def draw(surface: pygame.Surface, name: str, cx: float, cy: float, s: float, color) -> None:
    """Icône centrée sur (cx, cy) ; `s` ≈ demi-côté en pixels (comme les anciennes icônes)."""
    target = 2.0 * s
    variant = name + "_s" if target < 13.0 and (name + "_s") in _BUILDERS else name
    g = grid(variant)
    scale = max(1, int(target / 16.0 + 0.5))
    key = (variant, tuple(color), scale)
    surf = _CACHE.get(key)
    if surf is None:
        surf = pygame.Surface((g.w * scale, g.h * scale), pygame.SRCALPHA)
        paint(surf, variant, 0, 0, scale, tuple(color))
        _CACHE[key] = surf
    surface.blit(surf, (int(cx) - surf.get_width() // 2, int(cy) - surf.get_height() // 2))
