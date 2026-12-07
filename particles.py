"""particles.py - Juice : glow neon, particules, eclairs, degats flottants, screen shake.

Principes de performance :
- Les particules vivent dans un pool pre-alloue (aucun objet cree pendant la partie) ;
  l'ensemble actif est un prefixe du tableau, la suppression se fait par echange avec le dernier.
- Les sprites de glow sont dessines une fois puis mis en cache (cle quantifiee) ;
  les textes flottants utilisent un cache de surfaces ; rien n'alloue de Surface par frame.
- Des budgets (config.py) limitent glow, textes et particules quand la scene est chargee.

Primitives de dessin neon exportees pour ui.py / towers.py / enemies.py :
    draw_glow, neon_circle, neon_polygon, neon_line, regular_polygon_points
et helpers : clamp, lerp, scale_color, mix_color, ease_out_cubic, ease_out_back, ease_in_out.
"""
from __future__ import annotations

import math
import random
from typing import Sequence

import pygame

import config as cfg
from config import Color, DamageType

# =============================================================================
# Utilitaires mathematiques et couleurs
# =============================================================================


def clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else hi if v > hi else v


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def ease_out_cubic(t: float) -> float:
    t = clamp(t, 0.0, 1.0)
    return 1.0 - (1.0 - t) ** 3


def ease_out_back(t: float) -> float:
    """Depasse legerement 1 avant de se stabiliser : ideal pour l'apparition d'une tour."""
    t = clamp(t, 0.0, 1.0)
    c1, c3 = 1.70158, 2.70158
    return 1.0 + c3 * (t - 1.0) ** 3 + c1 * (t - 1.0) ** 2


def ease_in_out(t: float) -> float:
    t = clamp(t, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def scale_color(color: Color, k: float) -> Color:
    k = clamp(k, 0.0, 1.0)
    return (int(color[0] * k), int(color[1] * k), int(color[2] * k))


def mix_color(a: Color, b: Color, t: float) -> Color:
    t = clamp(t, 0.0, 1.0)
    return (int(a[0] + (b[0] - a[0]) * t),
            int(a[1] + (b[1] - a[1]) * t),
            int(a[2] + (b[2] - a[2]) * t))


# =============================================================================
# Glow : sprites pre-rendus, blit additif
# =============================================================================

_GLOW_CACHE: dict[tuple[int, int, int, int, int], pygame.Surface] = {}


def _build_glow(radius_q: int, color: Color, level: int) -> pygame.Surface:
    size = radius_q * 2
    surf = pygame.Surface((size, size))
    surf.fill((0, 0, 0))
    steps = max(4, min(radius_q, 28))
    k = level / 8.0
    for i in range(steps):
        t = i / (steps - 1)                    # 0 = bord exterieur, 1 = centre
        rad = max(1, int(radius_q * (1.0 - i / steps)))
        f = (t * t) * k
        col = (int(color[0] * f), int(color[1] * f), int(color[2] * f))
        pygame.draw.circle(surf, col, (radius_q, radius_q), rad)
    return surf


def glow_sprite(radius: float, color: Color, intensity: float = 1.0) -> pygame.Surface:
    """Sprite de halo (fond noir, a blitter en BLEND_RGB_ADD). Rayon et intensite sont quantifies."""
    radius_q = max(2, int(round(radius / 2.0)) * 2)
    level = max(1, min(8, int(round(clamp(intensity, 0.0, 1.0) * 8))))
    key = (radius_q, color[0] >> 3, color[1] >> 3, color[2] >> 3, level)
    sprite = _GLOW_CACHE.get(key)
    if sprite is None:
        if len(_GLOW_CACHE) >= cfg.GLOW_CACHE_MAX:
            _GLOW_CACHE.clear()                # purge simple : le coût de reconstruction est faible
        sprite = _build_glow(radius_q, color, level)
        _GLOW_CACHE[key] = sprite
    return sprite


def draw_glow(surface: pygame.Surface, pos: tuple[float, float], radius: float,
              color: Color, intensity: float = 1.0) -> None:
    return                                  # glow disabled: flat, matte rendering
    if intensity < 0.04 or radius < 2:
        return
    sprite = glow_sprite(radius, color, intensity)
    half = sprite.get_width() // 2
    surface.blit(sprite, (int(pos[0]) - half, int(pos[1]) - half),
                 special_flags=pygame.BLEND_RGB_ADD)


def clear_glow_cache() -> None:
    _GLOW_CACHE.clear()


# =============================================================================
# Primitives de dessin neon
# =============================================================================


def regular_polygon_points(cx: float, cy: float, radius: float, sides: int,
                           angle: float = 0.0) -> list[tuple[float, float]]:
    sides = max(3, sides)
    step = math.tau / sides
    return [(cx + math.cos(angle + i * step) * radius,
             cy + math.sin(angle + i * step) * radius) for i in range(sides)]


def neon_circle(surface: pygame.Surface, center: tuple[float, float], radius: float,
                color: Color, width: int = 2, glow: float = 0.5,
                fill: Color | None = None) -> None:
    c = (int(center[0]), int(center[1]))
    r = max(1, int(radius))
    if glow > 0.0:
        draw_glow(surface, c, radius * 2.2, color, glow)
    if fill is not None:
        pygame.draw.circle(surface, fill, c, r)
    pygame.draw.circle(surface, color, c, r, max(1, min(width, r)))


def neon_polygon(surface: pygame.Surface, center: tuple[float, float], radius: float,
                 sides: int, color: Color, angle: float = 0.0, width: int = 2,
                 glow: float = 0.5, fill: Color | None = None) -> None:
    """Polygone regulier neon ; sides == 0 dessine un cercle."""
    if sides < 3:
        neon_circle(surface, center, radius, color, width, glow, fill)
        return
    pts = regular_polygon_points(center[0], center[1], radius, sides, angle)
    if glow > 0.0:
        draw_glow(surface, center, radius * 2.2, color, glow)
    if fill is not None:
        pygame.draw.polygon(surface, fill, pts)
    pygame.draw.polygon(surface, color, pts, max(1, width))


def neon_line(surface: pygame.Surface, a: tuple[float, float], b: tuple[float, float],
              color: Color, width: int = 2, glow: float = 0.0) -> None:
    pygame.draw.line(surface, color, a, b, max(1, width))


# =============================================================================
# Particules (pool pre-alloue)
# =============================================================================

SHAPE_DOT = 0
SHAPE_SPARK = 1      # trait oriente selon la vitesse
SHAPE_RING = 2       # anneau qui grandit (onde de choc)


class Particle:
    __slots__ = ("x", "y", "vx", "vy", "life", "max_life", "size", "size_end",
                 "r", "g", "b", "drag", "gravity", "shape", "glow")

    def __init__(self) -> None:
        self.x = self.y = self.vx = self.vy = 0.0
        self.life = 0.0
        self.max_life = 1.0
        self.size = self.size_end = 1.0
        self.r = self.g = self.b = 255
        self.drag = self.gravity = 0.0
        self.shape = SHAPE_DOT
        self.glow = False


class ParticleSystem:
    def __init__(self, capacity: int = cfg.MAX_PARTICLES, rng: random.Random | None = None) -> None:
        self.capacity = capacity
        self._pool: list[Particle] = [Particle() for _ in range(capacity)]
        self._n = 0
        self._soft_cap = int(capacity * cfg.PARTICLE_SOFT_CAP)
        self._rng = rng if rng is not None else random.Random()
        self.density = 1.0           # 0..1 : reduit le nombre d'emissions (option « faible config »)
        # Couleur vers laquelle les particules s'estompent : celle du sol de la carte
        # (fondre vers le noir laisserait des taches sombres sur un sol clair).
        self.fade_to: Color = cfg.COL["bg_deep"]

    @property
    def count(self) -> int:
        return self._n

    def clear(self) -> None:
        self._n = 0

    # ---- emission ----------------------------------------------------------
    def spawn(self, x: float, y: float, vx: float, vy: float, life: float, size: float,
              size_end: float, color: Color, drag: float = 0.0, gravity: float = 0.0,
              shape: int = SHAPE_DOT, glow: bool = False, force: bool = False) -> None:
        n = self._n
        if n >= self.capacity:
            return
        if not force:
            if n > self._soft_cap:
                return
            if self.density < 1.0 and self._rng.random() > self.density:
                return
        p = self._pool[n]
        p.x, p.y, p.vx, p.vy = x, y, vx, vy
        p.life = p.max_life = max(0.01, life)
        p.size, p.size_end = size, size_end
        p.r, p.g, p.b = color
        p.drag, p.gravity = drag, gravity
        p.shape, p.glow = shape, glow
        self._n = n + 1

    def burst(self, x: float, y: float, color: Color, count: int,
              speed: tuple[float, float] = (40.0, 160.0), life: tuple[float, float] = (0.3, 0.7),
              size: tuple[float, float] = (2.0, 4.0), size_end: float = 0.5, drag: float = 2.0,
              gravity: float = 0.0, shape: int = SHAPE_DOT, glow: bool = False,
              angle: float = 0.0, spread: float = math.tau, force: bool = False) -> None:
        rng = self._rng
        for _ in range(count):
            a = angle + (rng.random() - 0.5) * spread
            s = rng.uniform(speed[0], speed[1])
            self.spawn(x, y, math.cos(a) * s, math.sin(a) * s,
                       rng.uniform(life[0], life[1]), rng.uniform(size[0], size[1]),
                       size_end, color, drag, gravity, shape, glow, force)

    def ring(self, x: float, y: float, color: Color, r0: float, r1: float,
             life: float = 0.35) -> None:
        self.spawn(x, y, 0.0, 0.0, life, max(4.0, r0), max(5.0, r1), color,
                   shape=SHAPE_RING, force=True)

    def trail(self, x: float, y: float, color: Color, size: float = 2.5, life: float = 0.22) -> None:
        self.spawn(x, y, 0.0, 0.0, life, size, 0.3, color, glow=False)

    # ---- simulation --------------------------------------------------------
    def update(self, dt: float) -> None:
        pool = self._pool
        n = self._n
        i = n - 1
        while i >= 0:                              # sens inverse : echange avec le dernier sans casse
            p = pool[i]
            p.life -= dt
            if p.life <= 0.0:
                n -= 1
                pool[i], pool[n] = pool[n], pool[i]
            else:
                if p.drag > 0.0:
                    k = 1.0 - p.drag * dt
                    if k < 0.0:
                        k = 0.0
                    p.vx *= k
                    p.vy *= k
                p.vy += p.gravity * dt
                p.x += p.vx * dt
                p.y += p.vy * dt
            i -= 1
        self._n = n

    # ---- rendu -------------------------------------------------------------
    def draw(self, surface: pygame.Surface) -> None:
        pool = self._pool
        glow_budget = cfg.PARTICLE_GLOW_BUDGET
        circle = pygame.draw.circle
        line = pygame.draw.line
        fr, fg, fb = self.fade_to
        for i in range(self._n):
            p = pool[i]
            t = p.life / p.max_life                 # 1 -> 0
            col = (int(fr + (p.r - fr) * t), int(fg + (p.g - fg) * t), int(fb + (p.b - fb) * t))
            size = p.size_end + (p.size - p.size_end) * t
            x, y = int(p.x), int(p.y)
            shape = p.shape
            if shape == SHAPE_DOT:
                circle(surface, col, (x, y), max(1, int(size + 0.5)))
                if p.glow and glow_budget > 0 and size >= 2.0:
                    draw_glow(surface, (x, y), size * 3.0, (p.r, p.g, p.b), t * 0.55)
                    glow_budget -= 1
            elif shape == SHAPE_SPARK:
                line(surface, col, (x, y), (int(p.x - p.vx * 0.045), int(p.y - p.vy * 0.045)),
                     max(1, int(size)))
            else:
                r = max(3, int(size))
                circle(surface, col, (x, y), r, 2)


# =============================================================================
# eclairs et traits (foudre, rail)
# =============================================================================


class Bolt:
    __slots__ = ("pts", "life", "max_life", "color", "width")

    def __init__(self) -> None:
        self.pts: list[tuple[float, float]] = []
        self.life = 0.0
        self.max_life = 1.0
        self.color: Color = (255, 255, 255)
        self.width = 3


class BoltSystem:
    def __init__(self, capacity: int = cfg.BOLT_POOL, rng: random.Random | None = None) -> None:
        self._bolts = [Bolt() for _ in range(capacity)]
        self._next = 0
        self._rng = rng if rng is not None else random.Random()
        self.fade_to: Color = cfg.COL["bg_deep"]      # voir ParticleSystem.fade_to

    def clear(self) -> None:
        for b in self._bolts:
            b.life = 0.0

    def spawn(self, x1: float, y1: float, x2: float, y2: float, color: Color,
              life: float = 0.18, width: int = 3, jitter: float = 9.0,
              segment_len: float = 14.0) -> None:
        dx, dy = x2 - x1, y2 - y1
        dist = math.hypot(dx, dy)
        if dist < 1.0:
            return                                  # evite la division par zero
        bolt = self._bolts[self._next]
        self._next = (self._next + 1) % len(self._bolts)   # tampon circulaire : ecrase le plus ancien
        pts = bolt.pts
        pts.clear()
        pts.append((x1, y1))
        segments = max(1, int(dist / segment_len)) if jitter > 0.0 else 1
        nx, ny = -dy / dist, dx / dist              # normale unitaire
        for s in range(1, segments):
            f = s / segments
            off = self._rng.uniform(-jitter, jitter)
            pts.append((x1 + dx * f + nx * off, y1 + dy * f + ny * off))
        pts.append((x2, y2))
        bolt.life = bolt.max_life = max(0.02, life)
        bolt.color = color
        bolt.width = width

    def chain(self, points: Sequence[tuple[float, float]], color: Color,
              life: float = 0.2, width: int = 3, jitter: float = 8.0) -> None:
        for a, b in zip(points, points[1:]):
            self.spawn(a[0], a[1], b[0], b[1], color, life, width, jitter)

    def update(self, dt: float) -> None:
        for b in self._bolts:
            if b.life > 0.0:
                b.life -= dt

    def draw(self, surface: pygame.Surface) -> None:
        for b in self._bolts:
            if b.life <= 0.0 or len(b.pts) < 2:
                continue
            t = b.life / b.max_life
            r, g, bl = b.color
            fr, fg, fb = self.fade_to
            width = max(1, int(b.width * (0.4 + 0.6 * t)))
            pygame.draw.lines(surface, (int(fr + (r - fr) * t), int(fg + (g - fg) * t),
                                        int(fb + (bl - fb) * t)), False, b.pts, width)
            if t > 0.4:
                pygame.draw.lines(surface, (int(fr + (255 - fr) * t), int(fg + (255 - fg) * t),
                                            int(fb + (255 - fb) * t)), False, b.pts, 1)
            draw_glow(surface, b.pts[-1], 16, b.color, t * 0.6)


# =============================================================================
# Degats flottants
# =============================================================================


class FloatText:
    __slots__ = ("x", "y", "life", "max_life", "text", "color", "big")

    def __init__(self) -> None:
        self.x = self.y = 0.0
        self.life = 0.0
        self.max_life = 1.0
        self.text = ""
        self.color: Color = (255, 255, 255)
        self.big = False


class FloatTextSystem:
    def __init__(self, font: pygame.font.Font, big_font: pygame.font.Font | None = None,
                 capacity: int = cfg.MAX_FLOAT_TEXTS, rng: random.Random | None = None) -> None:
        self._font = font
        self._big_font = big_font if big_font is not None else font
        self._items = [FloatText() for _ in range(capacity)]
        self._next = 0
        self._budget = cfg.FLOAT_TEXTS_PER_FRAME
        self._cache: dict[tuple[str, Color, bool], pygame.Surface] = {}
        self._rng = rng if rng is not None else random.Random()
        self.enabled = True

    def clear(self) -> None:
        for t in self._items:
            t.life = 0.0

    def add(self, text: str, x: float, y: float, color: Color, big: bool = False,
            force: bool = False) -> bool:
        if not self.enabled and not force:
            return False
        if self._budget <= 0 and not force:
            return False
        self._budget -= 1
        item = self._items[self._next]
        self._next = (self._next + 1) % len(self._items)
        item.text = text
        item.color = color
        item.big = big
        item.x = x + self._rng.uniform(-8.0, 8.0)
        item.y = y
        item.life = item.max_life = cfg.FLOAT_TEXT_LIFE * (1.4 if big else 1.0)
        return True

    def add_damage(self, x: float, y: float, amount: float, dtype: DamageType,
                   big: bool = False) -> bool:
        if amount < 1.0:
            return False
        text = f"{amount / 1000.0:.1f}k" if amount >= 1000.0 else str(int(round(amount)))
        return self.add(text, x, y, cfg.DAMAGE_COLORS[dtype], big)

    def add_gold(self, x: float, y: float, amount: int) -> bool:
        return self.add(f"+{amount}", x, y, cfg.COL["gold"], False)

    def update(self, dt: float) -> None:
        self._budget = cfg.FLOAT_TEXTS_PER_FRAME     # le budget se renouvelle a chaque tick
        for t in self._items:
            if t.life > 0.0:
                t.life -= dt
                t.y -= cfg.FLOAT_TEXT_RISE * dt

    def _surface(self, text: str, color: Color, big: bool) -> pygame.Surface:
        key = (text, color, big)
        surf = self._cache.get(key)
        if surf is None:
            if len(self._cache) > 500:
                self._cache.clear()
            font = self._big_font if big else self._font
            surf = font.render(text, True, color)
            self._cache[key] = surf
        return surf

    def draw(self, surface: pygame.Surface) -> None:
        for t in self._items:
            if t.life <= 0.0:
                continue
            surf = self._surface(t.text, t.color, t.big)
            frac = t.life / t.max_life
            surf.set_alpha(int(255 * min(1.0, frac * 1.8)))   # reste opaque puis s'efface
            surface.blit(surf, (int(t.x) - surf.get_width() // 2,
                                int(t.y) - surf.get_height() // 2))


# =============================================================================
# Screen shake
# =============================================================================


class ScreenShake:
    def __init__(self, rng: random.Random | None = None) -> None:
        self.amount = 0.0                       # amplitude en px
        self.enabled = True
        self.offset: tuple[int, int] = (0, 0)
        self._rng = rng if rng is not None else random.Random()

    def add(self, px: float) -> None:
        if self.enabled:
            self.amount = min(cfg.SHAKE_MAX, self.amount + px)

    def clear(self) -> None:
        self.amount = 0.0
        self.offset = (0, 0)

    def update(self, dt: float) -> None:
        self.amount = max(0.0, self.amount - cfg.SHAKE_DECAY * dt)
        if self.amount < 0.3 or not self.enabled:
            self.offset = (0, 0)
        else:
            a = self.amount
            self.offset = (int(self._rng.uniform(-a, a)), int(self._rng.uniform(-a, a)))


# =============================================================================
# Façade : tous les effets du jeu en un seul objet
# =============================================================================

_ELEMENT_RISE = -55.0     # gravite negative : les flammes montent


class Effects:
    """Point d'entree unique pour game.py, towers.py, enemies.py, projectiles.py."""

    def __init__(self, font: pygame.font.Font, big_font: pygame.font.Font | None = None,
                 seed: int | None = None) -> None:
        rng = random.Random(seed)
        self.particles = ParticleSystem(rng=rng)
        self.bolts = BoltSystem(rng=rng)
        self.texts = FloatTextSystem(font, big_font, rng=rng)
        self.shake = ScreenShake(rng=rng)
        self._rng = rng

    # ---- cycle de vie ------------------------------------------------------
    def apply_settings(self, screen_shake: bool, damage_numbers: bool, density: float = 1.0) -> None:
        self.shake.enabled = screen_shake
        self.texts.enabled = damage_numbers
        self.particles.density = clamp(density, 0.1, 1.0)
        if not screen_shake:
            self.shake.clear()

    def set_backdrop(self, color: Color) -> None:
        """Couleur du sol de la carte : les effets s'estompent vers elle."""
        self.particles.fade_to = color
        self.bolts.fade_to = color

    def clear(self) -> None:
        self.particles.clear()
        self.bolts.clear()
        self.texts.clear()
        self.shake.clear()

    def update(self, dt: float) -> None:
        self.particles.update(dt)
        self.bolts.update(dt)
        self.texts.update(dt)
        self.shake.update(dt)

    def draw(self, surface: pygame.Surface) -> None:
        self.bolts.draw(surface)
        self.particles.draw(surface)
        self.texts.draw(surface)

    # ---- effets elementaires ----------------------------------------------
    def elemental_puff(self, x: float, y: float, dtype: DamageType, count: int = 5) -> None:
        """Petite gerbe propre a l'element : impact, brûlure, poison, givre..."""
        color = cfg.DAMAGE_COLORS[dtype]
        pt = self.particles
        if dtype == DamageType.FIRE:
            pt.burst(x, y, color, count, (20, 70), (0.35, 0.7), (2.5, 4.0), 0.3, 1.5,
                     _ELEMENT_RISE, SHAPE_DOT, True)
        elif dtype == DamageType.ICE:
            pt.burst(x, y, color, count, (30, 110), (0.4, 0.8), (2.0, 3.5), 0.5, 3.0,
                     20.0, SHAPE_SPARK, True)
        elif dtype == DamageType.ELECTRIC:
            pt.burst(x, y, color, count, (90, 230), (0.12, 0.28), (1.5, 2.5), 0.5, 4.0,
                     0.0, SHAPE_SPARK, True)
        elif dtype == DamageType.POISON:
            pt.burst(x, y, color, count, (10, 45), (0.5, 1.0), (2.5, 4.5), 0.5, 1.0,
                     -30.0, SHAPE_DOT, True)
        else:
            pt.burst(x, y, color, count, (60, 180), (0.15, 0.4), (1.5, 2.5), 0.3, 3.0,
                     0.0, SHAPE_SPARK, False)

    def impact(self, x: float, y: float, dtype: DamageType) -> None:
        self.elemental_puff(x, y, dtype, cfg.PARTICLE_BURSTS["hit"])

    def ambient(self, x: float, y: float, dtype: DamageType) -> None:
        """Une particule d'etat (ennemi qui brûle / est empoisonne / gele), appelee ~10x/s."""
        self.elemental_puff(x, y, dtype, 1)

    def muzzle(self, x: float, y: float, angle: float, color: Color) -> None:
        self.particles.burst(x, y, color, 5, (80, 220), (0.08, 0.2), (1.5, 2.5), 0.3, 6.0,
                             0.0, SHAPE_SPARK, False, angle, 0.5)

    def death(self, x: float, y: float, color: Color, radius: float = 9.0,
              boss: bool = False) -> None:
        pt = self.particles
        if boss:
            n = cfg.PARTICLE_BURSTS["boss_death"]
            pt.burst(x, y, color, n, (60, 360), (0.5, 1.3), (3.0, 6.0), 0.5, 1.6,
                     0.0, SHAPE_DOT, True, force=True)
            pt.burst(x, y, (255, 255, 255), n // 3, (120, 420), (0.3, 0.8), (1.5, 3.0), 0.5, 2.0,
                     0.0, SHAPE_SPARK, False, force=True)
            pt.ring(x, y, color, radius, radius * 7.0, 0.7)
            pt.ring(x, y, (255, 255, 255), radius, radius * 4.5, 0.5)
            self.shake.add(6.0)
        else:
            n = max(5, int(cfg.PARTICLE_BURSTS["death"] * (radius / 9.0)))
            pt.burst(x, y, color, n, (40, 190), (0.25, 0.6), (2.0, 4.0), 0.4, 2.5,
                     0.0, SHAPE_DOT, True)
            pt.ring(x, y, color, radius * 0.6, radius * 2.4, 0.25)

    def explosion(self, x: float, y: float, radius: float,
                  color: Color = (255, 170, 60), shake: float = 1.5) -> None:
        pt = self.particles
        pt.burst(x, y, color, cfg.PARTICLE_BURSTS["explosion"], (50, 250), (0.3, 0.7),
                 (2.5, 5.0), 0.5, 2.5, 0.0, SHAPE_DOT, True)
        pt.burst(x, y, (255, 240, 200), 8, (80, 260), (0.15, 0.35), (1.5, 2.5), 0.5, 3.0,
                 0.0, SHAPE_SPARK, False)
        pt.ring(x, y, color, radius * 0.3, radius, 0.3)
        self.shake.add(shake)

    def build(self, x: float, y: float, color: Color) -> None:
        pt = self.particles
        pt.burst(x, y, color, cfg.PARTICLE_BURSTS["build"], (40, 150), (0.3, 0.6),
                 (2.0, 3.5), 0.5, 3.0, 0.0, SHAPE_DOT, True, force=True)
        pt.ring(x, y, color, 6.0, cfg.TILE * 0.9, cfg.BUILD_ANIM_TIME + 0.1)

    def upgrade(self, x: float, y: float, color: Color) -> None:
        pt = self.particles
        pt.burst(x, y, color, cfg.PARTICLE_BURSTS["upgrade"], (30, 120), (0.5, 1.0),
                 (2.0, 3.5), 0.5, 1.5, -90.0, SHAPE_DOT, True, force=True)   # montent vers le haut
        pt.ring(x, y, color, 8.0, cfg.TILE * 1.2, 0.45)
        pt.ring(x, y, (255, 255, 255), 4.0, cfg.TILE * 0.7, 0.3)

    def sell(self, x: float, y: float) -> None:
        self.particles.burst(x, y, cfg.COL["gold"], 14, (30, 110), (0.4, 0.8), (2.0, 3.0),
                             0.5, 1.0, -60.0, SHAPE_DOT, True, force=True)

    def leak(self, x: float, y: float) -> None:
        """Un ennemi atteint la base."""
        self.particles.burst(x, y, cfg.COL["life"], cfg.PARTICLE_BURSTS["leak"], (60, 200),
                             (0.3, 0.6), (2.5, 4.0), 0.5, 2.0, 0.0, SHAPE_DOT, True, force=True)
        self.particles.ring(x, y, cfg.COL["life"], 8.0, 46.0, 0.4)
        self.shake.add(3.0)

    def shockwave(self, x: float, y: float, radius: float, color: Color, life: float = 0.4) -> None:
        self.particles.ring(x, y, color, radius * 0.2, radius, life)

    def airstrike(self, x: float, y: float, radius: float) -> None:
        """Frappe aerienne : plusieurs explosions decalees dans la zone."""
        rng = self._rng
        for _ in range(6):
            ox, oy = rng.uniform(-radius * 0.6, radius * 0.6), rng.uniform(-radius * 0.6, radius * 0.6)
            self.explosion(x + ox, y + oy, radius * 0.5, (255, 140, 60), 0.0)
        self.shockwave(x, y, radius, (255, 200, 120), 0.5)
        self.shake.add(cfg.SHAKE_MAX)

    def frost_burst(self, x: float, y: float, radius: float) -> None:
        pt = self.particles
        pt.burst(x, y, cfg.DAMAGE_COLORS[DamageType.ICE], 18, (30, radius * 2.0), (0.4, 0.9),
                 (2.0, 3.5), 0.5, 3.0, 10.0, SHAPE_SPARK, True)
        pt.ring(x, y, cfg.DAMAGE_COLORS[DamageType.ICE], radius * 0.2, radius, 0.45)

    # ---- traits et foudre --------------------------------------------------
    def lightning(self, x1: float, y1: float, x2: float, y2: float,
                  color: Color | None = None) -> None:
        self.bolts.spawn(x1, y1, x2, y2, color or cfg.DAMAGE_COLORS[DamageType.ELECTRIC])

    def lightning_chain(self, points: Sequence[tuple[float, float]],
                        color: Color | None = None) -> None:
        self.bolts.chain(points, color or cfg.DAMAGE_COLORS[DamageType.ELECTRIC])

    def beam(self, x1: float, y1: float, x2: float, y2: float, color: Color,
             life: float = 0.14, width: int = 4) -> None:
        """Trait droit (tir de Rail) : aucun jitter."""
        self.bolts.spawn(x1, y1, x2, y2, color, life, width, jitter=0.0)

    # ---- texte -------------------------------------------------------------
    def damage_number(self, x: float, y: float, amount: float, dtype: DamageType,
                      big: bool = False) -> None:
        self.texts.add_damage(x, y, amount, dtype, big)

    def gold_number(self, x: float, y: float, amount: int) -> None:
        self.texts.add_gold(x, y, amount)

    def message(self, text: str, x: float, y: float, color: Color, big: bool = True) -> None:
        self.texts.add(text, x, y, color, big, force=True)