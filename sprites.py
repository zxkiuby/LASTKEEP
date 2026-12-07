"""sprites.py - Chargeur de sprites pixel-art (PNG) avec cache, mise a l'echelle et orientation.

Point d'entree unique pour enemies.py / towers.py (et l'IHM). Le rendu reste procedural
en secours : si un fichier est absent, `sprite()` renvoie None et l'appelant dessine son
glyphe habituel.

Aucun effet neon : les PNG sont blittes tels quels, agrandis au plus proche voisin pour
conserver le cote pixel-art. Les rotations sont faites une fois puis mises en cache (le
nombre de directions est fixe), donc aucune allocation par frame.
"""
from __future__ import annotations

import math
import os

import pygame

import diagnostics
import skins

_DIR = diagnostics.resource_path("Sprites")   # sources ou build PyInstaller

_MAX_CACHE = 4096
_CACHE: dict[tuple, pygame.Surface] = {}
_SOURCES: dict[str, pygame.Surface | None] = {}
_RADIUS: dict[str, float] = {}
_VARIANTS: dict[tuple, pygame.Surface] = {}      # sprites recolorés (skins), un par thème/phase


def _source(sheet: str, name: str) -> pygame.Surface | None:
    """Image PNG d'origine (cachee, y compris l'echec -> None)."""
    key = f"{sheet}/{name}"
    if key in _SOURCES:
        return _SOURCES[key]
    surf: pygame.Surface | None = None
    path = os.path.join(_DIR, sheet, name + ".png")
    if os.path.isfile(path):
        try:
            surf = pygame.image.load(path).convert_alpha()
        except (pygame.error, OSError) as exc:
            diagnostics.log.error("sprite illisible %s : %s (dessin de secours utilisé)", path, exc)
            surf = None
    else:
        # Une seule fois par sprite (le résultat est mis en cache) : jamais silencieux.
        diagnostics.log.warning("sprite introuvable : %s (dessin de secours utilisé)", path)
    _SOURCES[key] = surf
    return surf


def _variant_source(sheet: str, name: str, variant: str, phase: int) -> pygame.Surface | None:
    """Image d'origine recolorée par un thème de skin (calculée une fois, puis cachée)."""
    key = (sheet, name, variant, phase)
    surf = _VARIANTS.get(key)
    if surf is None:
        raw = _source(sheet, name)
        if raw is None:
            return None
        surf = _VARIANTS[key] = skins.recolor(raw, variant, phase)
    return surf


def _build(sheet: str, name: str, size: int, steps: int, direction: int,
           variant: str | None = None, phase: int = 0) -> pygame.Surface | None:
    raw = _variant_source(sheet, name, variant, phase) if variant else _source(sheet, name)
    if raw is None:
        return None
    surf = pygame.transform.scale(raw, (size, size))
    if steps > 1 and direction:
        # Convention du jeu : angle mesure en ecran (y vers le bas). pygame tourne dans
        # le sens anti-horaire, d'ou le signe negatif pour coller a la visee.
        deg = -360.0 * direction / steps
        # rotate() = plus proche voisin : les pixels restent nets (rotozoom les lisserait).
        surf = pygame.transform.rotate(surf, deg)
    return surf


def content_radius(sheet: str, name: str) -> float:
    """Rayon (px) du contenu opaque du PNG sur son canvas d'origine.

    Sert a mettre le sprite a l'echelle pour que son contenu fasse exactement la taille
    voulue en jeu, quel que soit le remplissage du canvas. 0.0 si l'image est absente/vide.
    """
    key = f"{sheet}/{name}"
    r = _RADIUS.get(key)
    if r is not None:
        return r
    raw = _source(sheet, name)
    r = 0.0
    if raw is not None:
        try:
            pts = pygame.mask.from_surface(raw).outline()
            cx = raw.get_width() * 0.5
            cy = raw.get_height() * 0.5
            for (x, y) in pts:
                d = math.hypot(x + 0.5 - cx, y + 0.5 - cy)
                if d > r:
                    r = d
        except (pygame.error, ValueError):
            r = 0.0
    _RADIUS[key] = r
    return r


def fit_size(sheet: str, name: str, radius: float, fill: float = 1.0) -> int:
    """Cote de canvas pour que le contenu du sprite fasse `radius * fill` en jeu."""
    cr = content_radius(sheet, name)
    if cr <= 1.0:
        return max(4, int(radius * 2.0 * fill))
    return max(4, int(2.0 * 16.0 * radius * fill / cr))


def sprite(sheet: str, name: str, size: float, angle: float | None = None,
           alpha: int = 255, steps: int = 16, variant: str | None = None) -> pygame.Surface | None:
    """Sprite pret a blitter (centre), ou None si le fichier n'existe pas.

    `size`   : cote en pixels (mise a l'echelle au plus proche voisin).
    `angle`  : radians ; None = pas d'orientation (sprite debout).
    `alpha`  : 0-255 (copie mise en cache, l'original n'est jamais modifie).
    `steps`  : nombre de directions discretisees (0/1 = aucune rotation).
    `variant`: thème de skin (voir skins.py) ; None ou "classic" = sprite d'origine.
    """
    if variant == skins.CLASSIC or variant not in skins.THEME_BY_ID:
        variant = None
    phase = skins.anim_phase() if variant and skins.theme_animated(variant) else 0
    size = max(4, int(size))
    direction = 0
    if angle is not None and steps > 1:
        direction = int(round(angle / (math.tau / steps))) % steps
    aq = 0 if alpha < 0 else 255 if alpha > 255 else int(alpha)
    key = (sheet, name, size, steps, direction, aq, variant, phase)
    surf = _CACHE.get(key)
    if surf is None:
        surf = _build(sheet, name, size, steps, direction, variant, phase)
        if surf is None:
            return None
        if aq < 255:
            surf = surf.copy()
            surf.set_alpha(aq)
        if len(_CACHE) >= _MAX_CACHE:
            _CACHE.clear()
        _CACHE[key] = surf
    return surf


def blit_center(target: pygame.Surface, surf: pygame.Surface, x: float, y: float) -> None:
    """Blit un sprite centre sur (x, y)."""
    target.blit(surf, (int(x) - surf.get_width() // 2, int(y) - surf.get_height() // 2))
