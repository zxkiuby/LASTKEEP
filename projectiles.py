"""projectiles.py - Système de projectiles avec pooling.

`Payload` regroupe TOUT ce qu'un tir transporte (dégâts, type, effets d'état,
spécialisation). Les tours construisent un `Payload` **une seule fois** (à la pose et à
chaque amélioration) et le réutilisent à chaque tir : aucune allocation par tir.

Dispatch par style d'attaque (`AttackStyle`) :
    BULLET / FROST / TOXIN -> projectile guidé (homing), peut perforer.
    MORTAR                 -> obus balistique, explosion de zone (+ napalm / cluster).
    FLAME                  -> projectile quasi instantané, brûlure (+ AoE « Fournaise »).
    RAIL                   -> hitscan : trait droit qui traverse les cibles alignées.
    CHAIN                  -> hitscan : foudre en chaîne avec affaiblissement.
    BUFF                   -> aucun projectile (le Nexus agit via les stats des tours).

Les visuels de traits / foudre sont délégués à `Effects` (pool de Bolt déjà fourni).
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Iterator

import pygame

import config as cfg
from config import AttackStyle, Color, DamageType
from particles import Effects, draw_glow
from enemies import Enemy, EnemyManager

Point = tuple[float, float]

# Nombre maximal de nappes de napalm simultanées (au-delà, la plus ancienne disparaît).
_MAX_ZONES = 40
_TRAIL_PERIOD = 0.016


# =============================================================================
# Payload
# =============================================================================


@dataclass(slots=True)
class Payload:
    """Description complète d'un tir. Créé une fois par tour, réutilisé ensuite."""
    damage: float
    dtype: DamageType
    style: AttackStyle
    speed: float = 500.0
    radius: float = 4.0
    color: Color = (255, 255, 255)
    hits_air: bool = True
    hits_ground: bool = True
    detects: bool = False
    range_px: float = 200.0
    lifetime: float = 2.0
    spread: float = 0.0
    armor_pen: float = 0.0
    pierce: int = 0
    splash: float = 0.0
    splash_falloff: bool = True
    slow: float = 0.0
    slow_dur: float = 0.0
    freeze_dur: float = 0.0
    stun_dur: float = 0.0
    burn_dps: float = 0.0
    burn_dur: float = 0.0
    burn_spread: float = 0.0
    flame_aoe: float = 0.0
    poison_dps: float = 0.0
    poison_dur: float = 0.0
    poison_stacks: int = 0
    armor_shred: float = 0.0
    shred_perm: bool = False
    spread_on_death: float = 0.0
    execute_below: float = 0.0
    execute_mult: float = 1.0
    chain: int = 1
    chain_range: float = 80.0
    chain_falloff: float = 0.8
    cluster_count: int = 0
    cluster_dmg: float = 0.0
    cluster_radius: float = 0.0
    cluster_spread: float = 0.0
    napalm_dps: float = 0.0
    napalm_radius: float = 0.0
    napalm_dur: float = 0.0
    # Nouveaux effets (tours Batterie / Balise / Vortex / Sismique)
    air_bonus: float = 0.0        # dégâts supplémentaires contre les volants (1.0 = x2)
    mark_mult: float = 0.0        # amplification des dégâts subis par la cible marquée
    mark_dur: float = 0.0
    percent_hp: float = 0.0       # part des PV max ajoutée aux dégâts de la cible
    zone_radius: float = 0.0      # zone persistante générique (contrôle)
    zone_dps: float = 0.0
    zone_dur: float = 0.0
    zone_slow: float = 0.0
    source: str = ""              # tour d'origine (valeur de TowerKind) : attribution des kills
    owner_pid: str = ""           # joueur propriétaire de la tour


# =============================================================================
# Projectile / nappe
# =============================================================================


@dataclass(slots=True)
class Projectile:
    x: float = 0.0
    y: float = 0.0
    vx: float = 0.0
    vy: float = 0.0
    speed: float = 0.0
    radius: float = 4.0
    color: Color = (255, 255, 255)
    style: AttackStyle = AttackStyle.BULLET
    payload: Payload | None = None
    target: Enemy | None = None
    target_x: float = 0.0
    target_y: float = 0.0
    homing: bool = True
    life: float = 2.0
    pierce: int = 0
    spin: float = 0.0
    trail_timer: float = 0.0
    is_cluster: bool = False
    alive: bool = True
    hit_ids: set[int] = field(default_factory=set)

    def reset(self) -> None:
        self.x = self.y = self.vx = self.vy = 0.0
        self.speed = 0.0
        self.radius = 4.0
        self.color = (255, 255, 255)
        self.style = AttackStyle.BULLET
        self.payload = None
        self.target = None
        self.target_x = self.target_y = 0.0
        self.homing = True
        self.life = 2.0
        self.pierce = 0
        self.spin = 0.0
        self.trail_timer = 0.0
        self.is_cluster = False
        self.alive = True
        self.hit_ids.clear()


@dataclass(slots=True)
class GroundZone:
    x: float
    y: float
    radius: float
    dps: float
    life: float
    max_life: float
    color: Color
    dtype: DamageType = DamageType.FIRE
    slow: float = 0.0
    slow_dur: float = 0.0
    source: str = ""              # tour d'origine : attribution des kills
    owner_pid: str = ""


# =============================================================================
# Gestionnaire
# =============================================================================


class ProjectileManager:
    def __init__(self, effects: Effects, enemies: EnemyManager,
                 audio: object | None = None, rng: random.Random | None = None) -> None:
        self.effects = effects
        self.enemies = enemies
        self.audio = audio
        self.rng = rng if rng is not None else random.Random()
        self.active: list[Projectile] = []
        self.zones: list[GroundZone] = []
        self._pool: list[Projectile] = []

    # ---- cycle de vie ------------------------------------------------------
    def clear(self) -> None:
        for p in self.active:
            p.reset()
            self._pool.append(p)
        self.active.clear()
        self.zones.clear()

    @property
    def count(self) -> int:
        return len(self.active)

    # ---- API de tir --------------------------------------------------------
    def fire(self, payload: Payload, x: float, y: float, target: Enemy | None) -> None:
        style = payload.style
        if style == AttackStyle.RAIL:
            self._fire_rail(payload, x, y, target)
        elif style == AttackStyle.CHAIN:
            self._fire_chain(payload, x, y, target)
        elif style == AttackStyle.MORTAR:
            self._spawn_mortar(payload, x, y, target)
        elif style == AttackStyle.FLAME:
            self._spawn_bullet(payload, x, y, target, flame=True)
        elif style == AttackStyle.BEACON:
            self._fire_beacon(payload, x, y, target)
        elif style == AttackStyle.BUFF:
            return
        else:                                   # BULLET / FROST / TOXIN / MISSILE
            self._spawn_bullet(payload, x, y, target, flame=False)

    # ---- fabriques ---------------------------------------------------------
    def _acquire(self, style: AttackStyle) -> Projectile | None:
        if len(self.active) >= cfg.MAX_PROJECTILES:
            return None
        p = self._pool.pop() if self._pool else Projectile()
        p.reset()
        p.style = style
        return p

    def _spawn_bullet(self, pl: Payload, x: float, y: float, target: Enemy | None,
                      flame: bool) -> None:
        if target is None:
            return
        p = self._acquire(AttackStyle.FLAME if flame else pl.style)
        if p is None:
            return
        p.x, p.y = x, y
        p.payload = pl
        p.target = target
        p.speed = pl.speed
        p.radius = pl.radius
        p.color = pl.color
        p.homing = True
        p.pierce = pl.pierce
        p.life = pl.lifetime
        angle = math.atan2(target.y - y, target.x - x)
        if pl.spread > 0.0 and not flame:
            angle += self.rng.uniform(-pl.spread, pl.spread)
        p.vx = math.cos(angle) * p.speed
        p.vy = math.sin(angle) * p.speed
        p.spin = angle
        self.active.append(p)

    def _spawn_mortar(self, pl: Payload, x: float, y: float, target: Enemy | None) -> None:
        p = self._acquire(AttackStyle.MORTAR)
        if p is None:
            return
        if target is not None and target.alive:
            tx, ty = target.x, target.y
        else:
            tx, ty = x + math.cos(0.0) * pl.range_px, y
        p.x, p.y = x, y
        p.payload = pl
        p.target_x, p.target_y = tx, ty
        p.speed = pl.speed
        p.radius = pl.radius
        p.color = pl.color
        p.homing = False
        p.life = max(3.0, pl.range_px / max(1.0, pl.speed) + 1.5)
        angle = math.atan2(ty - y, tx - x)
        p.vx = math.cos(angle) * p.speed
        p.vy = math.sin(angle) * p.speed
        p.spin = 0.0
        self.active.append(p)

    # ---- hitscan -----------------------------------------------------------
    def _fire_rail(self, pl: Payload, x: float, y: float, target: Enemy | None) -> None:
        if target is None:
            return
        dist = math.hypot(target.x - x, target.y - y)
        if dist < 1e-4:
            return
        ux, uy = (target.x - x) / dist, (target.y - y) / dist
        reach = max(dist, pl.range_px)
        ex, ey = x + ux * reach, y + uy * reach
        # Cibles alignées dans le couloir du trait, triées par distance.
        mid_x, mid_y = x + ux * reach * 0.5, y + uy * reach * 0.5
        hits: list[tuple[float, Enemy]] = []
        for e in self.enemies.candidates(mid_x, mid_y, reach * 0.5 + 24.0,
                                        pl.hits_air, pl.hits_ground, pl.detects):
            rx, ry = e.x - x, e.y - y
            proj = rx * ux + ry * uy
            if proj < 0.0 or proj > reach:
                continue
            perp = abs(-rx * uy + ry * ux)
            if perp <= 18.0 + e.radius:
                hits.append((proj, e))
        hits.sort(key=lambda t: t[0])
        max_targets = 1 + max(0, pl.pierce)
        for _, e in hits[:max_targets]:
            self._apply_hit(pl, e, 1.0)
        self.effects.beam(x, y, ex, ey, pl.color, life=0.14, width=4)
        self.effects.muzzle(x, y, math.atan2(uy, ux), pl.color)
        # Onde d'impact (Sismique) : étourdit et secoue la zone autour de la cible.
        if pl.splash > 0.0 and hits:
            hx, hy = hits[0][1].x, hits[0][1].y
            self._apply_area(hx, hy, pl.splash, pl, pl.damage * 0.5, True, status=True)
            self.effects.shockwave(hx, hy, pl.splash * 1.4, pl.color, 0.4)

    def _fire_beacon(self, pl: Payload, x: float, y: float, target: Enemy | None) -> None:
        """Rayon de désignation : marque la cible, aucun dégât direct."""
        if target is None:
            return
        self._apply_status(pl, target)          # applique la marque
        self.effects.beam(x, y, target.x, target.y, pl.color, life=0.16, width=3)
        self.effects.muzzle(x, y, math.atan2(target.y - y, target.x - x), pl.color)
        self.effects.impact(target.x, target.y, DamageType.PHYSICAL)

    def _fire_chain(self, pl: Payload, x: float, y: float, target: Enemy | None) -> None:
        if target is None:
            return
        points: list[Point] = [(x, y)]
        hit: set[int] = set()
        current = target
        damage_scale = 1.0
        total = max(1, pl.chain)
        for index in range(total):
            self._apply_hit(pl, current, damage_scale)
            hit.add(id(current))
            points.append((current.x, current.y))
            damage_scale *= pl.chain_falloff
            if index == total - 1:
                break
            nxt = self._nearest_excluding(current.x, current.y, pl.chain_range, hit,
                                          pl.hits_air, pl.hits_ground, pl.detects)
            if nxt is None:
                break
            current = nxt
        self.effects.lightning_chain(points, pl.color)
        if len(points) >= 2:
            self.effects.impact(points[1][0], points[1][1], pl.dtype)

    def _nearest_excluding(self, x: float, y: float, r: float, exclude: set[int],
                           hits_air: bool, hits_ground: bool, detects: bool) -> Enemy | None:
        best: Enemy | None = None
        best_d2 = r * r
        for e in self.enemies.candidates(x, y, r, hits_air, hits_ground, detects):
            if id(e) in exclude:
                continue
            dx, dy = e.x - x, e.y - y
            d2 = dx * dx + dy * dy
            if d2 <= best_d2:
                best_d2 = d2
                best = e
        return best

    # ---- application des dégâts -------------------------------------------
    @staticmethod
    def _enemy_damage(pl: Payload, e: Enemy, base: float) -> float:
        """Dégâts effectifs sur une cible : PV proportionnels, exécution, bonus aérien."""
        dmg = base
        if pl.percent_hp > 0.0:
            dmg += pl.percent_hp * e.max_hp
        if pl.execute_below > 0.0 and e.hp <= e.max_hp * pl.execute_below:
            dmg *= pl.execute_mult
        if pl.air_bonus > 0.0 and e.flying:
            dmg *= 1.0 + pl.air_bonus
        return dmg

    def _apply_hit(self, pl: Payload, e: Enemy, scale: float = 1.0) -> None:
        if not e.alive:
            return
        dmg = self._enemy_damage(pl, e, pl.damage * scale)
        self.enemies.damage(e, dmg, pl.dtype, pl.armor_pen, source=pl.source,
                            owner_pid=pl.owner_pid)
        if not e.alive:
            return
        self._apply_status(pl, e)

    def _apply_status(self, pl: Payload, e: Enemy) -> None:
        if pl.source:
            e.last_hit_by = pl.source          # brûlure / poison : le kill revient à la tour
        if pl.slow > 0.0:
            self.enemies.apply_slow(e, pl.slow, pl.slow_dur)
        if pl.freeze_dur > 0.0:
            self.enemies.apply_freeze(e, pl.freeze_dur)
        if pl.stun_dur > 0.0:
            self.enemies.apply_stun(e, pl.stun_dur)
        if pl.mark_mult > 0.0:
            self.enemies.apply_mark(e, pl.mark_mult, pl.mark_dur)
        if pl.burn_dps > 0.0:
            self.enemies.apply_burn(e, pl.burn_dps, pl.burn_dur, pl.burn_spread, pl.owner_pid)
        if pl.poison_dps > 0.0:
            self.enemies.apply_poison(e, pl.poison_dps, pl.poison_dur, pl.poison_stacks,
                                      pl.armor_shred, pl.shred_perm, pl.spread_on_death,
                                      pl.owner_pid)

    def _apply_area(self, x: float, y: float, radius: float, pl: Payload,
                    damage: float, falloff: bool, status: bool = True) -> int:
        targets = self.enemies.candidates(x, y, radius, pl.hits_air, pl.hits_ground,
                                         detects=True)
        for e in targets:
            dmg = self._enemy_damage(pl, e, damage)
            if falloff and radius > 0.0:
                f = 1.0 - math.hypot(e.x - x, e.y - y) / radius
                dmg *= 0.45 + 0.55 * max(0.0, f)
            self.enemies.damage(e, dmg, pl.dtype, pl.armor_pen, source=pl.source,
                                owner_pid=pl.owner_pid)
            if status and e.alive:
                self._apply_status(pl, e)
        return len(targets)

    def add_zone(self, x: float, y: float, radius: float, dps: float, life: float,
                 color: Color, dtype: DamageType = DamageType.FIRE, slow: float = 0.0,
                 slow_dur: float = 0.0, source: str = "", owner_pid: str = "") -> None:
        if len(self.zones) >= _MAX_ZONES:
            self.zones.pop(0)
        self.zones.append(GroundZone(x, y, radius, dps, life, life, color, dtype, slow,
                                     slow_dur, source, owner_pid))

    # ---- mise à jour -------------------------------------------------------
    def update(self, dt: float) -> None:
        self._update_zones(dt)
        lst = self.active
        n = len(lst)
        i = 0
        while i < n:
            p = lst[i]
            if p.style == AttackStyle.MORTAR:
                self._update_mortar(p, dt)
            else:
                self._update_bullet(p, dt)
            if p.alive:
                i += 1
            else:
                n -= 1
                lst[i], lst[n] = lst[n], lst[i]
        if n < len(lst):
            for p in lst[n:]:
                p.reset()
                self._pool.append(p)
            del lst[n:]

    def _update_zones(self, dt: float) -> None:
        zones = self.zones
        k = len(zones)
        i = 0
        while i < k:
            z = zones[i]
            z.life -= dt
            if z.life <= 0.0:
                k -= 1
                zones[i], zones[k] = zones[k], zones[i]
                continue
            for e in self.enemies.candidates(z.x, z.y, z.radius, True, True, detects=True):
                if z.dtype == DamageType.FIRE:
                    self.enemies.apply_burn(e, z.dps, 0.4, owner_pid=z.owner_pid)   # napalm
                else:
                    self.enemies.damage(e, z.dps * dt, z.dtype, show=False, source=z.source,
                                        owner_pid=z.owner_pid)
                if z.slow > 0.0:
                    self.enemies.apply_slow(e, z.slow, 0.4)
            i += 1
        if k < len(zones):
            del zones[k:]

    def _update_bullet(self, p: Projectile, dt: float) -> None:
        pl = p.payload
        assert pl is not None
        p.life -= dt
        if p.life <= 0.0:
            p.alive = False
            return
        # Guidage
        if p.homing:
            tgt = p.target
            if tgt is not None and tgt.alive:
                p.target_x, p.target_y = tgt.x, tgt.y
            else:
                p.homing = False
                p.target = None
            if p.homing:
                dx, dy = p.target_x - p.x, p.target_y - p.y
                d = math.hypot(dx, dy)
                if d > 1e-5:
                    dvx = dx / d * p.speed
                    dvy = dy / d * p.speed
                    k = min(1.0, 14.0 * dt)
                    p.vx += (dvx - p.vx) * k
                    p.vy += (dvy - p.vy) * k
                    m = math.hypot(p.vx, p.vy)
                    if m > 1e-5:
                        p.vx = p.vx / m * p.speed
                        p.vy = p.vy / m * p.speed
        p.x += p.vx * dt
        p.y += p.vy * dt
        p.spin = math.atan2(p.vy, p.vx)
        # Traînée
        p.trail_timer -= dt
        if p.trail_timer <= 0.0:
            p.trail_timer = _TRAIL_PERIOD
            self.effects.particles.trail(p.x, p.y, p.color, max(1.5, p.radius * 0.6), 0.2)
        # Collision
        reach = p.radius + 34.0
        for e in self.enemies.candidates(p.x, p.y, reach, pl.hits_air, pl.hits_ground,
                                        pl.detects):
            if id(e) in p.hit_ids:
                continue
            dx, dy = e.x - p.x, e.y - p.y
            if dx * dx + dy * dy <= (e.radius + p.radius) ** 2:
                self._on_bullet_hit(p, pl, e)
                if not p.alive:
                    return

    def _on_bullet_hit(self, p: Projectile, pl: Payload, e: Enemy) -> None:
        # Missile / obus explosif : l'impact déclenche une explosion de zone.
        if pl.splash > 0.0:
            self._apply_area(e.x, e.y, pl.splash, pl, pl.damage, pl.splash_falloff)
            self.effects.explosion(e.x, e.y, pl.splash, pl.color, shake=1.0)
            self.audio_play(cfg_audio_explosion_small)
            p.alive = False
            return
        self._apply_hit(pl, e)
        p.hit_ids.add(id(e))
        self.effects.impact(e.x, e.y, pl.dtype)
        # « Fournaise » : les flammes touchent aussi les voisins de la cible.
        if pl.flame_aoe > 0.0:
            for other in self.enemies.candidates(e.x, e.y, pl.flame_aoe, pl.hits_air,
                                                pl.hits_ground, pl.detects):
                if other is e:
                    continue
                self.enemies.damage(other, pl.damage * 0.6, pl.dtype, pl.armor_pen,
                                    source=pl.source, owner_pid=pl.owner_pid)
                if other.alive:
                    self._apply_status(pl, other)
        if p.pierce > 0:
            p.pierce -= 1
            p.homing = False                       # continue tout droit après perforation
            p.target = None
            p.life = min(p.life, 0.6)
        else:
            p.alive = False

    def _update_mortar(self, p: Projectile, dt: float) -> None:
        p.life -= dt
        tx, ty = p.target_x, p.target_y
        dx, dy = tx - p.x, ty - p.y
        dist = math.hypot(dx, dy)
        step = p.speed * dt
        if dist <= step or p.life <= 0.0:
            self._mortar_explode(p, tx, ty)
            p.alive = False
            return
        p.x += p.vx * dt
        p.y += p.vy * dt
        p.spin += dt * 9.0
        p.trail_timer -= dt
        if p.trail_timer <= 0.0:
            p.trail_timer = _TRAIL_PERIOD * 2.0
            self.effects.particles.trail(p.x, p.y, p.color, p.radius * 0.8, 0.3)

    def _mortar_explode(self, p: Projectile, x: float, y: float) -> None:
        pl = p.payload
        assert pl is not None
        if p.is_cluster:
            self._apply_area(x, y, pl.cluster_radius, pl, pl.cluster_dmg,
                             pl.splash_falloff, status=False)
            self.effects.explosion(x, y, pl.cluster_radius, pl.color, shake=0.8)
            self.audio_play(cfg_audio_explosion_small)
            return
        self._apply_area(x, y, pl.splash, pl, pl.damage, pl.splash_falloff)
        self.effects.explosion(x, y, pl.splash, pl.color, shake=1.6)
        self.audio_play(cfg_audio_explosion)
        if pl.napalm_radius > 0.0:
            self.add_zone(x, y, pl.napalm_radius, pl.napalm_dps, pl.napalm_dur,
                          cfg.DAMAGE_COLORS[DamageType.FIRE], source=pl.source,
                          owner_pid=pl.owner_pid)
        if pl.zone_radius > 0.0:                # puits de contrôle (Vortex)
            self.add_zone(x, y, pl.zone_radius, pl.zone_dps, pl.zone_dur, pl.color,
                          pl.dtype, pl.zone_slow, 0.5, pl.source, pl.owner_pid)
            self.effects.shockwave(x, y, pl.zone_radius, pl.color, 0.5)
        if pl.cluster_count > 0:
            self._spawn_cluster(pl, x, y)

    def _spawn_cluster(self, pl: Payload, x: float, y: float) -> None:
        for _ in range(pl.cluster_count):
            bomblet = self._acquire(AttackStyle.MORTAR)
            if bomblet is None:
                return
            ang = self.rng.uniform(0.0, math.tau)
            off = self.rng.uniform(0.0, pl.cluster_spread)
            tx, ty = x + math.cos(ang) * off, y + math.sin(ang) * off
            bomblet.x, bomblet.y = x, y
            bomblet.payload = pl
            bomblet.target_x, bomblet.target_y = tx, ty
            bomblet.speed = pl.speed * 1.2
            bomblet.radius = pl.radius * 0.7
            bomblet.color = pl.color
            bomblet.homing = False
            bomblet.is_cluster = True
            bomblet.life = 1.2
            d = math.hypot(tx - x, ty - y)
            ang2 = math.atan2(ty - y, tx - x) if d > 1e-5 else 0.0
            bomblet.vx = math.cos(ang2) * bomblet.speed
            bomblet.vy = math.sin(ang2) * bomblet.speed
            self.active.append(bomblet)

    def audio_play(self, sid: object) -> None:
        if self.audio is not None:
            self.audio.play(sid)  # type: ignore[attr-defined]

    # ---- rendu -------------------------------------------------------------
    def draw(self, surface: pygame.Surface) -> None:
        for z in self.zones:
            self._draw_zone(surface, z)
        for p in self.active:
            self._draw_projectile(surface, p)

    def _draw_zone(self, surface: pygame.Surface, z: GroundZone) -> None:
        ratio = z.life / z.max_life if z.max_life > 0.0 else 0.0
        alpha = int(90 * ratio) + 20
        radius = int(z.radius * (0.85 + 0.15 * ratio))
        overlay = pygame.Surface((radius * 2, radius * 2), pygame.SRCALPHA)
        pygame.draw.circle(overlay, (*z.color, alpha), (radius, radius), radius)
        pygame.draw.circle(overlay, (*z.color, min(255, alpha + 90)), (radius, radius),
                           radius, 2)
        surface.blit(overlay, (int(z.x) - radius, int(z.y) - radius))

    def _draw_projectile(self, surface: pygame.Surface, p: Projectile) -> None:
        x, y = p.x, p.y
        r = p.radius
        draw_glow(surface, (x, y), r * 3.2, p.color, 0.55)
        if p.style == AttackStyle.MORTAR:
            polygon = [(x + math.cos(p.spin + i * math.tau / 6) * r,
                        y + math.sin(p.spin + i * math.tau / 6) * r) for i in range(6)]
            pygame.draw.polygon(surface, cfg.COL["panel"], polygon)
            pygame.draw.polygon(surface, p.color, polygon, 2)
        elif p.style == AttackStyle.FLAME:
            ang = p.spin
            for k in (0.0, 0.5, 1.0):
                bx = x - math.cos(ang) * r * 1.6 * k
                by = y - math.sin(ang) * r * 1.6 * k
                pygame.draw.circle(surface, p.color, (int(bx), int(by)),
                                   max(1, int(r * (1.0 - 0.35 * k))))
        else:
            pygame.draw.circle(surface, p.color, (int(x), int(y)), max(1, int(r)))
            pygame.draw.circle(surface, (255, 255, 255), (int(x), int(y)), max(1, int(r * 0.45)))


# Compat audio : import paresseux pour éviter un import circulaire au module.
def _init_audio_ids() -> tuple[object, object]:
    try:
        from audio import SoundId
        return SoundId.EXPLOSION, SoundId.HIT
    except Exception:
        class _Null:
            pass
        n = _Null()
        return n, n


cfg_audio_explosion, cfg_audio_explosion_small = _init_audio_ids()
