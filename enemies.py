"""enemies.py - Ennemis, états (poison / brûlure / gel / ralentissement / étourdissement),
spatial hash pour les recherches de cibles, capacités de boss et rendu (sprites pixel-art).

Interfaces utilisées par les autres modules
-------------------------------------------
towers.py / projectiles.py :
    manager.candidates(x, y, r, hits_air, hits_ground, detects) -> list[Enemy]
    manager.damage(enemy, amount, dtype, armor_pen=...) -> dégâts réellement infligés
    manager.apply_slow / apply_burn / apply_poison / apply_freeze / apply_stun
    manager.damage_area(x, y, r, amount, dtype, ...)   (obus, frappe aérienne)
    manager.freeze_all(duration)                        (pouvoir « gel global »)
game.py / waves.py :
    manager.set_map(game_map) ; manager.spawn(...) ; manager.update(dt) ; manager.draw(surf)
    manager.on_kill / manager.on_leak  (callbacks pour l'argent, les vies, le score)
    manager.boss_alive, manager.alive_count

Performance : un spatial hash est reconstruit une fois par tick (O(n)) ; les recherches
de cibles sont en O(voisins) au lieu de O(n). Le halo des ennemis est budgété par frame.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Callable

import pygame

import config as cfg
import sprites
from config import BossPhase, DamageType, EliteDef, EnemyDef, EnemyKind
from particles import Effects, mix_color, neon_polygon
from map import GameMap
from audio import SoundId

Point = tuple[float, float]

# Fréquence des particules d'état (brûlure / poison / givre) par ennemi.
_FX_PERIOD = 0.12

# Couleur des ergots de « marque » (Balise).
_MARK_COLOR = (246, 238, 200)


# =============================================================================
# Spatial hash
# =============================================================================


class SpatialHash:
    """Grille uniforme : insertion une fois par tick, interrogation des cellules voisines."""

    __slots__ = ("cell", "cols", "rows", "_buckets")

    def __init__(self, width: int, height: int, cell: int = cfg.SPATIAL_CELL) -> None:
        self.cell = max(8, cell)
        self.cols = max(1, math.ceil(width / self.cell))
        self.rows = max(1, math.ceil(height / self.cell))
        self._buckets: list[list["Enemy"]] = [[] for _ in range(self.cols * self.rows)]

    def clear(self) -> None:
        for bucket in self._buckets:
            if bucket:
                bucket.clear()

    def insert(self, e: "Enemy") -> None:
        cx = int(e.x // self.cell)
        cy = int(e.y // self.cell)
        if cx < 0:
            cx = 0
        elif cx >= self.cols:
            cx = self.cols - 1
        if cy < 0:
            cy = 0
        elif cy >= self.rows:
            cy = self.rows - 1
        self._buckets[cy * self.cols + cx].append(e)

    def query(self, x: float, y: float, r: float) -> list["Enemy"]:
        """Ennemis dont le centre est dans le cercle (x, y, r)."""
        if r <= 0.0:
            return []
        cell = self.cell
        x0 = max(0, int((x - r) // cell))
        x1 = min(self.cols - 1, int((x + r) // cell))
        y0 = max(0, int((y - r) // cell))
        y1 = min(self.rows - 1, int((y + r) // cell))
        r2 = r * r
        out: list[Enemy] = []
        for cy in range(y0, y1 + 1):
            base = cy * self.cols
            for cx in range(x0, x1 + 1):
                for e in self._buckets[base + cx]:
                    dx = e.x - x
                    dy = e.y - y
                    if dx * dx + dy * dy <= r2:
                        out.append(e)
        return out


# =============================================================================
# Ennemi
# =============================================================================


@dataclass(slots=True)
class Enemy:
    edef: EnemyDef
    x: float
    y: float
    hp: float
    max_hp: float
    base_speed: float
    speed: float
    armor: float
    reward: int
    life_penalty: float
    regen_rate: float = 0.0
    last_hit_by: str = ""             # dernière tour (TowerKind.value) ayant touché : crédit du kill
    # Navigation
    waypoints: tuple[Point, ...] | None = None
    wp_index: int = 0
    use_flow: bool = False
    origin_entry: int = 0
    route_index: int = -1
    # Multiplicateurs de la vague (réutilisés pour les invocations de boss)
    hp_mult: float = 1.0
    speed_mult: float = 1.0
    reward_mult: float = 1.0
    # États
    slow_amount: float = 0.0
    slow_timer: float = 0.0
    freeze_timer: float = 0.0
    stun_timer: float = 0.0
    burn_timer: float = 0.0
    burn_dps: float = 0.0
    burn_owners: dict[str, float] = field(default_factory=dict)
    burn_spread: float = 0.0
    poison: list[list[float]] = field(default_factory=list)   # [dps, temps restant, shred actif]
    poison_spread: float = 0.0
    # Marque (Balise) : la cible subit davantage de dégâts de toutes les sources
    mark_mult: float = 0.0
    mark_timer: float = 0.0
    # Auras de soutien reçues des alliés (recalculées à chaque tick, cf. _apply_support)
    aura_armor: float = 0.0
    aura_dr: float = 0.0
    aura_haste: float = 1.0
    heal_timer: float = 0.0
    blink_timer: float = 0.0
    phase_timer: float = 0.0          # > 0 : intangible (bond du Phaseur), non ciblable
    # Boss
    summon_timer: float = 0.0
    shield_timer: float = 0.0
    shield_active: float = 0.0
    summon_interval: float = 0.0      # intervalle effectif (modifié par les phases)
    shield_interval: float = 0.0
    phase_index: int = 0              # palier de PV déjà franchi (cf. EnemyDef.phases)
    enraged: bool = False
    # Élite (nommée) : variante renforcée sur les hautes difficultés
    elite: EliteDef | None = None
    # Visuel
    flash_timer: float = 0.0
    fx_timer: float = 0.0
    angle: float = 0.0
    vx: float = 0.0
    vy: float = 0.0
    dist_traveled: float = 0.0
    movement_debt: float = 0.0
    turn_pause_frame: bool = False
    alive: bool = True
    last_hit_owner: str = ""           # joueur du dernier dégât coopératif
    burn_owner_pid: str = ""
    poison_owners: list[str] = field(default_factory=list)

    # ---- accès pratique ----------------------------------------------------
    @property
    def kind(self) -> EnemyKind:
        return self.edef.kind

    @property
    def radius(self) -> float:
        return self.edef.radius

    @property
    def flying(self) -> bool:
        return self.edef.flying

    @property
    def invisible(self) -> bool:
        return self.edef.invisible

    @property
    def is_boss(self) -> bool:
        return self.edef.is_boss

    @property
    def hp_ratio(self) -> float:
        return self.hp / self.max_hp if self.max_hp > 0.0 else 0.0

    def effective_armor(self) -> float:
        shred = 0.0
        for st in self.poison:
            shred += st[2]
        remaining = self.armor + self.aura_armor - shred
        return remaining if remaining > 0.0 else 0.0

    def is_poisoned(self) -> bool:
        return bool(self.poison)

    def is_frozen(self) -> bool:
        return self.freeze_timer > 0.0

    def is_stunned(self) -> bool:
        return self.stun_timer > 0.0

    def is_burning(self) -> bool:
        return self.burn_timer > 0.0

    def is_slowed(self) -> bool:
        return self.slow_timer > 0.0 and self.slow_amount > 0.0

    def is_shielded(self) -> bool:
        return self.shield_active > 0.0

    def is_phased(self) -> bool:
        return self.phase_timer > 0.0

    def is_marked(self) -> bool:
        return self.mark_timer > 0.0 and self.mark_mult > 0.0

    @property
    def is_elite(self) -> bool:
        return self.elite is not None

    @property
    def elite_name(self) -> str:
        return self.elite.name if self.elite is not None else ""


# =============================================================================
# Gestionnaire
# =============================================================================

KillCallback = Callable[[Enemy], None]


class EnemyManager:
    def __init__(self, effects: Effects, audio: object | None = None,
                 rng: random.Random | None = None) -> None:
        self.effects = effects
        self.audio = audio
        self.rng = rng if rng is not None else random.Random()
        self.hash = SpatialHash(cfg.MAP_W, cfg.MAP_H, cfg.SPATIAL_CELL)
        self.enemies: list[Enemy] = []
        self.game_map: GameMap | None = None
        self.on_kill: KillCallback | None = None
        self.on_damage: Callable[[Enemy, float, str], None] | None = None
        self.on_tower_damage: Callable[[Enemy, float, str], None] | None = None
        self.on_leak: KillCallback | None = None
        self.on_boss_phase: Callable[[Enemy, BossPhase], None] | None = None
        self.elite_chance = 0.0            # fixé par game.py selon la difficulté
        self.kills_this_frame = 0
        self.leaks_this_frame = 0.0
        self._spread_queue: list[tuple[float, float, float, float, int, str]] = []

    # ---- configuration -----------------------------------------------------
    def set_map(self, game_map: GameMap) -> None:
        self.game_map = game_map

    def begin_frame(self) -> None:
        """Autorise le mouvement après avoir rendu un waypoint de virage."""
        for e in self.enemies:
            e.turn_pause_frame = False

    def clear(self) -> None:
        self.enemies.clear()
        self.hash.clear()

    @property
    def alive_count(self) -> int:
        return len(self.enemies)

    @property
    def boss_alive(self) -> bool:
        for e in self.enemies:
            if e.edef.is_boss:
                return True
        return False

    # ---- apparition --------------------------------------------------------
    def spawn(self, kind: EnemyKind, entry: int = 0, route_index: int = -1,
              hp_mult: float = 1.0, speed_mult: float = 1.0, reward_mult: float = 1.0,
              pos: Point | None = None, tail: tuple[Point, ...] | None = None) -> Enemy | None:
        """Crée un ennemi. `pos`/`tail` servent aux invocations de boss (départ en plein chemin)."""
        edef = cfg.ENEMIES[kind]
        if len(self.enemies) >= cfg.MAX_ENEMIES_ALIVE:
            return None
        gmap = self.game_map
        if gmap is None:
            raise RuntimeError("EnemyManager.set_map() must be called before spawn().")

        if pos is None:
            pos = gmap.spawn_pixels[entry] if entry < len(gmap.spawn_pixels) else gmap.base_pixel

        waypoints: tuple[Point, ...] | None
        use_flow = False
        if tail is not None:
            waypoints = tail
        elif edef.flying:
            waypoints = (gmap.base_pixel,)
        elif gmap.is_maze:
            waypoints = None
            use_flow = True
        else:
            routes = gmap.routes_for_entry(entry)
            if not routes:
                routes = tuple(range(len(gmap.data.routes)))
            ri = route_index if route_index in routes else self.rng.choice(routes)
            route_index = ri
            waypoints = gmap.route_pixels(ri)

        hp = edef.hp * hp_mult
        e = Enemy(
            edef=edef, x=pos[0], y=pos[1], hp=hp, max_hp=hp,
            base_speed=edef.speed * speed_mult, speed=edef.speed * speed_mult,
            armor=edef.armor, reward=int(edef.reward * reward_mult),
            life_penalty=edef.life_penalty, regen_rate=edef.regen,
            waypoints=waypoints, use_flow=use_flow, origin_entry=entry, route_index=route_index,
            hp_mult=hp_mult, speed_mult=speed_mult, reward_mult=reward_mult,
        )
        if edef.summon_interval > 0.0:
            e.summon_interval = edef.summon_interval
            e.summon_timer = edef.summon_interval
        if edef.shield_interval > 0.0:
            e.shield_interval = edef.shield_interval
            e.shield_timer = edef.shield_interval
        if edef.heal_interval > 0.0:
            e.heal_timer = edef.heal_interval
        if edef.blink_interval > 0.0:
            e.blink_timer = edef.blink_interval
        if (self.elite_chance > 0.0 and not edef.is_boss and not edef.elite_immune
                and self.rng.random() < self.elite_chance):
            self._promote_elite(e)
        self.enemies.append(e)
        return e

    def _promote_elite(self, e: Enemy) -> None:
        """Transforme un ennemi ordinaire en élite nommée (PV / vitesse / or renforcés)."""
        elite = self.rng.choice(cfg.ELITES)
        e.elite = elite
        e.hp *= elite.hp_mult
        e.max_hp *= elite.hp_mult
        e.base_speed *= elite.speed_mult
        e.speed *= elite.speed_mult
        e.reward = int(e.reward * elite.reward_mult)
        if elite.aura == "armor":
            e.armor += 5.0
        elif elite.aura == "shield":
            e.armor += 3.0
        elif elite.aura == "heal":
            e.regen_rate = max(e.regen_rate, e.max_hp * 0.008)
        # « haste » : déjà couvert par speed_mult de la définition d'élite.
        self.effects.shockwave(e.x, e.y, e.radius * 3.0, elite.color, 0.4)
        if self.audio is not None:
            self.audio.play(SoundId.ELITE, 0.8, e.x)

    # ---- requêtes ----------------------------------------------------------
    def candidates(self, x: float, y: float, r: float, hits_air: bool = True,
                   hits_ground: bool = True, detects: bool = False) -> list[Enemy]:
        """Ennemis vivants et ciblables dans le rayon (filtre sol/air et invisibilité)."""
        out: list[Enemy] = []
        for e in self.hash.query(x, y, r):
            if not e.alive or e.phase_timer > 0.0:      # intangible : non ciblable
                continue
            if e.flying:
                if not hits_air:
                    continue
            elif not hits_ground:
                continue
            if e.invisible and not detects:
                continue
            out.append(e)
        return out

    def nearest(self, x: float, y: float, r: float, hits_air: bool = True,
                hits_ground: bool = True, detects: bool = False) -> Enemy | None:
        best: Enemy | None = None
        best_d2 = r * r
        for e in self.candidates(x, y, r, hits_air, hits_ground, detects):
            dx = e.x - x
            dy = e.y - y
            d2 = dx * dx + dy * dy
            if d2 <= best_d2:
                best_d2 = d2
                best = e
        return best

    # ---- dégâts ------------------------------------------------------------
    def damage(self, e: Enemy, amount: float, dtype: DamageType, armor_pen: float = 0.0,
               show: bool = True, big: bool = False, source: str = "",
               owner_pid: str = "", record_owner_damage: bool = True) -> float:
        """Applique des dégâts (résistance + armure physique) et gère la mort.
        `source` (tour d'origine) sert à créditer le kill. Retourne les dégâts réellement infligés."""
        if not e.alive or amount <= 0.0:
            return 0.0
        if source:
            e.last_hit_by = source
        if owner_pid:
            e.last_hit_owner = owner_pid
        if e.shield_active > 0.0:                      # bouclier de boss : invulnérable
            if show:
                self.effects.impact(e.x, e.y, DamageType.ICE)
            return 0.0
        if e.phase_timer > 0.0:                        # bond du Phaseur : intangible
            if show:
                self.effects.impact(e.x, e.y, DamageType.ELECTRIC)
            return 0.0
        dealt = amount * e.edef.resist.get(dtype, 1.0)
        if e.mark_timer > 0.0 and e.mark_mult > 0.0:
            dealt *= 1.0 + e.mark_mult            # cible marquée : dégâts amplifiés
        if e.aura_dr > 0.0:
            dealt *= 1.0 - e.aura_dr              # aura de protection (Rempart)
        if dtype == DamageType.PHYSICAL and dealt > 0.0:
            arm = e.effective_armor() * (1.0 - min(armor_pen, cfg.ARMOR_PEN_CAP))
            if arm > 0.0:
                floor = dealt * cfg.ARMOR_MIN_DAMAGE_RATIO
                dealt -= arm
                if dealt < floor:
                    dealt = floor
        if dealt <= 0.0:
            return 0.0
        actual = min(e.hp, dealt)
        e.hp -= dealt
        if source and self.on_tower_damage is not None:
            self.on_tower_damage(e, actual, source)
        if owner_pid and record_owner_damage and self.on_damage is not None:
            self.on_damage(e, actual, owner_pid)
        e.flash_timer = cfg.HIT_FLASH_TIME
        if show:
            self.effects.damage_number(e.x, e.y - e.radius, dealt, dtype, big)
        if e.hp <= 0.0:
            self._kill(e)
        return dealt

    def damage_area(self, x: float, y: float, radius: float, amount: float, dtype: DamageType,
                    armor_pen: float = 0.0, hits_air: bool = True, hits_ground: bool = True,
                    falloff: bool = False, show: bool = True, source: str = "",
                    owner_pid: str = "") -> int:
        """Dégâts de zone centrés en (x, y). Retourne le nombre de cibles touchées."""
        targets = self.candidates(x, y, radius, hits_air, hits_ground, detects=True)
        for e in targets:
            dmg = amount
            if falloff and radius > 0.0:
                f = 1.0 - math.hypot(e.x - x, e.y - y) / radius
                dmg *= 0.45 + 0.55 * max(0.0, f)
            self.damage(e, dmg, dtype, armor_pen, show, source=source, owner_pid=owner_pid)
        return len(targets)

    # ---- états -------------------------------------------------------------
    def apply_slow(self, e: Enemy, amount: float, duration: float) -> None:
        if not e.alive:
            return
        resist = e.edef.cc_resist
        amt = amount * (1.0 - resist)
        dur = duration * (1.0 - resist)
        if amt <= 0.0 or dur <= 0.0:
            return
        if amt > e.slow_amount:
            e.slow_amount = amt
        if dur > e.slow_timer:
            e.slow_timer = dur

    def apply_freeze(self, e: Enemy, duration: float) -> None:
        if not e.alive:
            return
        dur = duration * (1.0 - e.edef.cc_resist)
        if dur > e.freeze_timer:
            e.freeze_timer = dur
            self.effects.frost_burst(e.x, e.y, e.radius * 2.2)

    def apply_stun(self, e: Enemy, duration: float) -> None:
        if not e.alive:
            return
        dur = duration * (1.0 - e.edef.cc_resist)
        if dur > e.stun_timer:
            e.stun_timer = dur

    def apply_mark(self, e: Enemy, mult: float, duration: float) -> None:
        """Marque la cible : elle subit `mult` de dégâts supplémentaires pendant `duration`."""
        if not e.alive or mult <= 0.0 or duration <= 0.0:
            return
        if mult > e.mark_mult:
            e.mark_mult = mult
        if duration > e.mark_timer:
            e.mark_timer = duration

    def apply_burn(self, e: Enemy, dps: float, duration: float, spread: float = 0.0,
                   owner_pid: str = "") -> None:
        if not e.alive:
            return
        e.burn_owner_pid = owner_pid
        if cfg.BURN_DOES_NOT_STACK:
            if dps > e.burn_dps:
                e.burn_dps = dps
                e.burn_owners = {owner_pid: dps}
            if duration > e.burn_timer:
                e.burn_timer = duration
        else:
            e.burn_dps += dps
            e.burn_owners[owner_pid] = e.burn_owners.get(owner_pid, 0.0) + dps
            e.burn_timer = max(e.burn_timer, duration)
        if spread > 0.0:
            e.burn_spread = spread
            for other in self.hash.query(e.x, e.y, spread):
                if other is not e and other.alive:
                    self.apply_burn(other, dps * 0.7, duration * 0.8, owner_pid=owner_pid)

    def apply_poison(self, e: Enemy, dps: float, duration: float, max_stacks: int,
                     armor_shred: float = 0.0, permanent: bool = False,
                     spread_on_death: float = 0.0, owner_pid: str = "") -> None:
        if not e.alive:
            return
        if armor_shred > 0.0 and permanent:
            e.armor -= min(e.armor, armor_shred)       # perte définitive
        active_shred = 0.0 if permanent else armor_shred
        stacks = e.poison
        if len(stacks) < max_stacks:
            stacks.append([dps, duration, active_shred])
            e.poison_owners.append(owner_pid)
        else:                                          # remplace le cumul le plus ancien
            idx = min(range(len(stacks)), key=lambda i: stacks[i][1])
            stacks[idx] = [dps, duration, active_shred]
            while len(e.poison_owners) < len(stacks):
                e.poison_owners.append("")
            e.poison_owners[idx] = owner_pid
        if spread_on_death > e.poison_spread:
            e.poison_spread = spread_on_death

    def freeze_all(self, duration: float) -> None:
        """Pouvoir « gel global » : gèle tout, les boss sont seulement ralentis de 50 %."""
        for e in self.enemies:
            if not e.alive:
                continue
            if e.edef.is_boss:
                self.apply_slow(e, 0.5, duration)
            else:
                self.apply_freeze(e, duration)
        self.effects.shockwave(cfg.MAP_W * 0.5, cfg.MAP_H * 0.5, cfg.MAP_W,
                               cfg.DAMAGE_COLORS[DamageType.ICE], 0.6)

    # ---- mise à jour -------------------------------------------------------
    def update(self, dt: float) -> None:
        """Rebâtit le spatial hash, applique états + déplacement.
        La liste `self.enemies` est reconstruite : les invocations faites pendant
        la mise à jour (boss) y sont ajoutées sans être supprimées par erreur."""
        self.kills_this_frame = 0
        self.leaks_this_frame = 0.0
        h = self.hash
        h.clear()
        gmap = self.game_map
        previous = self.enemies
        survivors: list[Enemy] = []
        self.enemies = survivors                 # spawn() append ici : voir _summon
        for e in previous:
            if not e.alive:
                continue
            self._update_enemy(e, dt, gmap)
            if e.alive:
                h.insert(e)
                survivors.append(e)
        # Propagation du poison à la mort : différée ici, une fois le hash complet.
        if self._spread_queue:
            self._flush_spread()
        # Auras de soutien (protection / hâte / soin) : appliquées une fois le hash complet,
        # pour que les tirs des tours de la frame en tiennent compte.
        self._apply_support(survivors, dt)

    def _apply_support(self, enemies: list[Enemy], dt: float) -> None:
        """Recalcule à chaque tick les auras reçues, puis déclenche les pulsations de soin.

        Les « donneurs » d'aura sont rares (Rempart, Réparateur, Léviathan) : le coût reste
        O(nb_donneurs * voisins) et non O(n^2)."""
        for e in enemies:                             # réinitialisation des auras reçues
            e.aura_armor = 0.0
            e.aura_dr = 0.0
            e.aura_haste = 1.0
        for g in enemies:
            edef = g.edef
            if edef.protect_radius > 0.0:
                for t in self.hash.query(g.x, g.y, edef.protect_radius):
                    if t is g or not t.alive:
                        continue
                    if edef.protect_armor > t.aura_armor:
                        t.aura_armor = edef.protect_armor
                    if edef.protect_dr > t.aura_dr:
                        t.aura_dr = edef.protect_dr
            if edef.haste_radius > 0.0 and edef.haste_mult > 1.0:
                for t in self.hash.query(g.x, g.y, edef.haste_radius):
                    if t is g or not t.alive:
                        continue
                    if edef.haste_mult > t.aura_haste:
                        t.aura_haste = edef.haste_mult
            if edef.heal_interval > 0.0:
                g.heal_timer -= dt
                if g.heal_timer <= 0.0:
                    g.heal_timer = edef.heal_interval
                    self._heal_pulse(g)

    def _heal_pulse(self, g: Enemy) -> None:
        """Pulsation de soin : rend `heal_amount` PV aux alliés proches (hors le donneur)."""
        edef = g.edef
        healed = 0
        for t in self.hash.query(g.x, g.y, edef.heal_radius):
            if t is g or not t.alive or t.hp >= t.max_hp:
                continue
            t.hp = min(t.max_hp, t.hp + edef.heal_amount)
            healed += 1
            if healed <= 4:                            # budget de particules par pulsation
                self.effects.ambient(t.x, t.y, DamageType.POISON)
        self.effects.shockwave(g.x, g.y, edef.heal_radius, cfg.DAMAGE_COLORS[DamageType.POISON], 0.4)
        if healed and self.audio is not None:
            self.audio.play(SoundId.HEAL, 0.8, g.x)

    def _flush_spread(self) -> None:
        queue = self._spread_queue
        for x, y, radius, dps, stacks, owner_pid in queue:
            for other in self.hash.query(x, y, radius):
                if other.alive:
                    self.apply_poison(other, dps * 0.6, 3.0, stacks, owner_pid=owner_pid)
                    self.effects.ambient(other.x, other.y, DamageType.POISON)
        queue.clear()

    def _update_enemy(self, e: Enemy, dt: float, gmap: GameMap | None) -> None:
        edef = e.edef
        if e.flash_timer > 0.0:
            e.flash_timer -= dt

        # --- minuteurs d'état ---
        if e.slow_timer > 0.0:
            e.slow_timer -= dt
            if e.slow_timer <= 0.0:
                e.slow_amount = 0.0
        if e.freeze_timer > 0.0:
            e.freeze_timer -= dt
        if e.stun_timer > 0.0:
            e.stun_timer -= dt
        if e.mark_timer > 0.0:
            e.mark_timer -= dt
            if e.mark_timer <= 0.0:
                e.mark_mult = 0.0
        if e.phase_timer > 0.0:
            e.phase_timer -= dt

        # --- brûlure ---
        if e.burn_timer > 0.0:
            e.burn_timer -= dt
            before = e.hp
            owners = e.burn_owners or {e.burn_owner_pid: e.burn_dps}
            owner = max(owners, key=owners.get) if owners else e.burn_owner_pid
            dealt = self.damage(e, e.burn_dps * dt, DamageType.FIRE, show=False,
                                source=e.last_hit_by, owner_pid=owner,
                                record_owner_damage=False)
            total = sum(owners.values()) or e.burn_dps
            actual = min(before, dealt)
            if self.on_damage is not None and total > 0.0 and actual > 0.0:
                for source_pid, source_dps in owners.items():
                    if source_pid:
                        self.on_damage(e, actual * source_dps / total, source_pid)
            if not e.alive:
                return
            if e.burn_timer <= 0.0:
                e.burn_dps = 0.0
                e.burn_owners.clear()
                e.burn_owner_pid = ""

        # --- poison (cumuls indépendants) ---
        poisoned = False
        stacks = e.poison
        if stacks:
            poisoned = True
            dot_by_owner: dict[str, float] = {}
            dot = 0.0
            k = 0
            while k < len(stacks):
                st = stacks[k]
                st[1] -= dt
                if st[1] <= 0.0:
                    stacks[k] = stacks[-1]
                    stacks.pop()
                    if k < len(e.poison_owners):
                        e.poison_owners[k] = e.poison_owners[-1]
                        e.poison_owners.pop()
                else:
                    owner = e.poison_owners[k] if k < len(e.poison_owners) else ""
                    dot += st[0]
                    dot_by_owner[owner] = dot_by_owner.get(owner, 0.0) + st[0]
                    k += 1
            if dot > 0.0:
                before = e.hp
                owner = max(dot_by_owner, key=dot_by_owner.get) if dot_by_owner else ""
                dealt = self.damage(e, dot * dt, DamageType.POISON, show=False, owner_pid=owner,
                                    source=e.last_hit_by, record_owner_damage=False)
                actual = min(before, dealt)
                if self.on_damage is not None and actual > 0.0:
                    for source_pid, source_dps in dot_by_owner.items():
                        if source_pid:
                            self.on_damage(e, actual * source_dps / dot, source_pid)
                if not e.alive:
                    return

        # --- régénération (bloquée par le poison) ---
        if e.regen_rate > 0.0 and e.hp < e.max_hp and not (poisoned and cfg.POISON_STOPS_REGEN):
            e.hp = min(e.max_hp, e.hp + e.regen_rate * dt)

        # --- capacités de boss ---
        if edef.is_boss:
            self._boss_abilities(e, dt)
            if not e.alive:
                return

        # --- bond téléporté : le Phaseur esquive en sautant vers l'avant ---
        if edef.blink_interval > 0.0:
            e.blink_timer -= dt
            if e.blink_timer <= 0.0:
                e.blink_timer = edef.blink_interval
                self._blink(e, gmap)
                if not e.alive:
                    return

        # --- particules d'état ---
        e.fx_timer -= dt
        if e.fx_timer <= 0.0:
            e.fx_timer = _FX_PERIOD
            if e.burn_timer > 0.0:
                self.effects.ambient(e.x, e.y, DamageType.FIRE)
            elif poisoned:
                self.effects.ambient(e.x, e.y, DamageType.POISON)
            elif e.freeze_timer > 0.0:
                self.effects.ambient(e.x, e.y, DamageType.ICE)

        # --- déplacement (gel / étourdissement immobilisent) ---
        e.vx = e.vy = 0.0
        if e.freeze_timer > 0.0 or e.stun_timer > 0.0:
            return
        factor = 1.0 - e.slow_amount
        if factor < cfg.MIN_SPEED_FACTOR:
            factor = cfg.MIN_SPEED_FACTOR
        speed = e.base_speed * factor * e.aura_haste      # la hâte (Léviathan) accélère les alliés
        e.speed = speed
        if e.turn_pause_frame:
            e.movement_debt += speed * dt
            return
        step = speed * dt + e.movement_debt
        e.movement_debt = 0.0

        if e.use_flow:
            if gmap is None:
                return
            direction = gmap.maze_direction(e.x, e.y)
            if direction is None:
                self._leak(e)
                return
            e.vx = direction[0] * speed
            e.vy = direction[1] * speed
            e.x += e.vx * dt
            e.y += e.vy * dt
            e.dist_traveled += step
            if e.vx != 0.0 or e.vy != 0.0:
                e.angle = math.atan2(e.vy, e.vx)
            return

        wps = e.waypoints
        if not wps or e.wp_index >= len(wps):
            self._leak(e)
            return
        remaining = step
        while remaining > 0.0 and e.wp_index < len(wps):
            target_index = e.wp_index
            tx, ty = wps[e.wp_index]
            dx, dy = tx - e.x, ty - e.y
            dist = math.hypot(dx, dy)
            if dist <= 1e-6:
                e.x, e.y = tx, ty
                e.wp_index += 1
                continue

            inv = 1.0 / dist
            e.vx = dx * inv * speed
            e.vy = dy * inv * speed
            travel = min(remaining, dist)
            e.x += dx * (travel * inv)
            e.y += dy * (travel * inv)
            e.dist_traveled += travel
            remaining -= travel
            if travel >= dist:
                e.x, e.y = tx, ty
                e.wp_index += 1
                if target_index > 0 and target_index + 1 < len(wps):
                    px, py = wps[target_index - 1]
                    nx, ny = wps[target_index + 1]
                    in_x, in_y = tx - px, ty - py
                    out_x, out_y = nx - tx, ny - ty
                    is_turn = abs(in_x * out_y - in_y * out_x) > 1e-6
                    if is_turn:
                        e.movement_debt = remaining
                        e.turn_pause_frame = True
                        break
            elif travel > 0.0:
                break

        if e.wp_index >= len(wps):
            self._leak(e)
            return
        if e.vx != 0.0 or e.vy != 0.0:
            e.angle = math.atan2(e.vy, e.vx)

    def _boss_abilities(self, e: Enemy, dt: float) -> None:
        edef = e.edef
        # --- paliers de PV : un boss change de comportement sous 50 % puis 25 % ---
        phases = edef.phases
        while e.phase_index < len(phases) and e.hp_ratio <= phases[e.phase_index].hp_below:
            self._enter_phase(e, phases[e.phase_index])
        if edef.summon_kind is not None and edef.summon_count > 0:
            e.summon_timer -= dt
            if e.summon_timer <= 0.0:
                e.summon_timer = e.summon_interval
                self._summon(e)
        if edef.shield_interval > 0.0:
            if e.shield_active > 0.0:
                e.shield_active -= dt
            else:
                e.shield_timer -= dt
                if e.shield_timer <= 0.0:
                    e.shield_active = edef.shield_duration
                    e.shield_timer = e.shield_interval
                    self.effects.shockwave(e.x, e.y, e.radius * 3.0,
                                           cfg.DAMAGE_COLORS[DamageType.ICE], 0.5)
                    if self.audio is not None:
                        self.audio.play(SoundId.SHIELD_UP, 0.9, e.x)
        if edef.enrage_below > 0.0 and not e.enraged and e.hp <= e.max_hp * edef.enrage_below:
            e.enraged = True
            e.base_speed *= edef.enrage_speed_mult
            self.effects.shockwave(e.x, e.y, e.radius * 4.0, edef.color, 0.6)
            if self.audio is not None:
                self.audio.play(SoundId.BOSS_WARNING, 1.0, e.x)

    def _enter_phase(self, e: Enemy, phase: BossPhase) -> None:
        """Applique un palier de boss : vitesse, cadence d'invocation, bouclier, renforts."""
        edef = e.edef
        e.phase_index += 1
        if phase.speed_mult != 1.0:
            e.base_speed *= phase.speed_mult
        if phase.summon_interval_scale != 1.0 and e.summon_interval > 0.0:
            e.summon_interval *= phase.summon_interval_scale
            e.summon_timer = min(e.summon_timer, e.summon_interval)
        if phase.shield_interval_scale != 1.0 and e.shield_interval > 0.0:
            e.shield_interval *= phase.shield_interval_scale
            e.shield_timer = min(e.shield_timer, e.shield_interval)
        if phase.spawn_kind is not None and phase.spawn_count > 0:
            self._spawn_escort(e, phase.spawn_kind, phase.spawn_count)
        self.effects.shockwave(e.x, e.y, e.radius * 6.0, edef.color, 0.7)
        if self.audio is not None:
            self.audio.play(SoundId.BOSS_WARNING, 1.0, e.x)
        if self.on_boss_phase is not None:
            self.on_boss_phase(e, phase)

    def _summon(self, e: Enemy) -> None:
        edef = e.edef
        assert edef.summon_kind is not None
        self._spawn_escort(e, edef.summon_kind, edef.summon_count)
        self.effects.shockwave(e.x, e.y, e.radius * 3.0, edef.color, 0.3)

    def _spawn_escort(self, e: Enemy, kind: EnemyKind, count: int) -> None:
        """Fait apparaître `count` ennemis autour de `e`, qui poursuivent le même chemin."""
        gmap = self.game_map
        if gmap is None or count <= 0:
            return
        rng = self.rng
        tail: tuple[Point, ...] | None = None
        if not gmap.is_maze and e.waypoints is not None and len(e.waypoints) > 0:
            tail = ((e.x, e.y),) + e.waypoints[min(e.wp_index, len(e.waypoints) - 1):]
        col = cfg.ENEMIES[kind].color
        for _ in range(count):
            ang = rng.uniform(0.0, math.tau)
            off = rng.uniform(0.0, cfg.BOSS_ESCORT_SPREAD)
            pos = (e.x + math.cos(ang) * off, e.y + math.sin(ang) * off)
            self.spawn(kind, entry=e.origin_entry, route_index=e.route_index,
                       hp_mult=e.hp_mult, speed_mult=e.speed_mult, reward_mult=e.reward_mult,
                       pos=pos, tail=tail)
            self.effects.shockwave(pos[0], pos[1], 16.0, col, 0.3)

    # ---- déplacement spécial (Phaseur) -------------------------------------
    def _blink(self, e: Enemy, gmap: GameMap | None) -> None:
        """Bond téléporté : avance l'ennemi le long du chemin et le rend intangible."""
        edef = e.edef
        if self.audio is not None:
            self.audio.play(SoundId.BLINK, 0.8, e.x)
        if edef.blink_invuln > 0.0:
            e.phase_timer = max(e.phase_timer, edef.blink_invuln)
        dist = edef.blink_distance
        if e.use_flow:
            if gmap is None:
                return
            direction = gmap.maze_direction(e.x, e.y)
            if direction is None:
                self._leak(e)
                return
            e.x += direction[0] * dist
            e.y += direction[1] * dist
            e.dist_traveled += dist
        elif e.waypoints:
            self._advance_path(e, dist)
        self.effects.shockwave(e.x, e.y, e.radius * 2.4, edef.color, 0.35)

    def _advance_path(self, e: Enemy, distance: float) -> None:
        """Avance de `distance` px le long des waypoints (sans la logique de virage)."""
        wps = e.waypoints
        if not wps:
            return
        remaining = distance
        dx = dy = 0.0
        while remaining > 0.0 and e.wp_index < len(wps):
            tx, ty = wps[e.wp_index]
            dx, dy = tx - e.x, ty - e.y
            d = math.hypot(dx, dy)
            if d <= 1e-6:
                e.x, e.y = tx, ty
                e.wp_index += 1
                continue
            dx /= d
            dy /= d
            step = min(remaining, d)
            e.x += dx * step
            e.y += dy * step
            e.dist_traveled += step
            remaining -= step
            if step >= d:
                e.x, e.y = tx, ty
                e.wp_index += 1
        if dx != 0.0 or dy != 0.0:
            e.angle = math.atan2(dy, dx)
        if e.wp_index >= len(wps):
            self._leak(e)

    # ---- mort / fuite ------------------------------------------------------
    def _kill(self, e: Enemy) -> None:
        if not e.alive:
            return
        e.alive = False
        self.kills_this_frame += 1
        boss = e.edef.is_boss
        self.effects.death(e.x, e.y, e.edef.color, e.radius, boss)
        self.effects.gold_number(e.x, e.y - e.radius - 8, e.reward)
        if self.audio is not None:
            self.audio.play(SoundId.BOSS_DEATH if boss else SoundId.DEATH, 1.0, e.x)
        if e.poison and e.poison_spread > 0.0:         # spéc. « Peste » (différé, cf. _flush_spread)
            dps = max(st[0] for st in e.poison)
            owner = e.poison_owners[-1] if e.poison_owners else e.last_hit_owner
            self._spread_queue.append((e.x, e.y, e.poison_spread, dps,
                                       len(e.poison) + 2, owner))
        if e.edef.split_kind is not None and e.edef.split_count > 0:
            self._split(e)                             # idée : ennemi « Diviseur »
        if self.on_kill is not None:
            self.on_kill(e)

    def _split(self, e: Enemy) -> None:
        """Un « Diviseur » libère à sa mort `split_count` ennemis de `split_kind`."""
        edef = e.edef
        assert edef.split_kind is not None
        gmap = self.game_map
        if gmap is None:
            return
        rng = self.rng
        tail: tuple[Point, ...] | None = None
        if not gmap.is_maze and e.waypoints is not None and len(e.waypoints) > 0:
            tail = ((e.x, e.y),) + e.waypoints[min(e.wp_index, len(e.waypoints) - 1):]
        col = cfg.ENEMIES[edef.split_kind].color
        count = max(1, edef.split_count)
        for i in range(count):
            ang = math.tau * (i / count) + rng.uniform(-0.5, 0.5)
            off = e.radius * 0.6 + rng.uniform(0.0, 8.0)
            pos = (e.x + math.cos(ang) * off, e.y + math.sin(ang) * off)
            self.spawn(edef.split_kind, entry=e.origin_entry, route_index=e.route_index,
                       hp_mult=e.hp_mult, speed_mult=e.speed_mult, reward_mult=e.reward_mult,
                       pos=pos, tail=tail)
            self.effects.shockwave(pos[0], pos[1], 14.0, col, 0.3)

    def _leak(self, e: Enemy) -> None:
        if not e.alive:
            return
        e.alive = False
        self.leaks_this_frame += e.life_penalty
        gmap = self.game_map
        pos = gmap.base_pixel if gmap is not None else (e.x, e.y)
        self.effects.leak(pos[0], pos[1])
        if self.audio is not None:
            self.audio.play(SoundId.LEAK, 1.0, pos[0])
        if self.on_leak is not None:
            self.on_leak(e)

    # ---- rendu -------------------------------------------------------------
    def draw(self, surface: pygame.Surface) -> None:
        bg = cfg.COL["bg"]
        ice = cfg.DAMAGE_COLORS[DamageType.ICE]
        fire = cfg.DAMAGE_COLORS[DamageType.FIRE]
        poison = cfg.DAMAGE_COLORS[DamageType.POISON]
        panel = cfg.COL["panel"]

        for e in self.enemies:
            edef = e.edef
            r = e.radius

            # Ombre portée sous les unités aériennes : la catégorie « volant » se lit
            # au premier coup d'œil, sans dépendre de la couleur.
            if edef.flying:
                sr = pygame.Rect(0, 0, max(4, int(r * 1.9)), max(3, int(r * 0.5)))
                sr.center = (int(e.x), int(e.y + r + 4))
                pygame.draw.ellipse(surface, cfg.COL["bg_deep"], sr)

            # Sprite pixel-art du type ; repli procedural si le fichier est absent.
            name = edef.kind.name.lower()
            sheet = cfg.ENEMY_SHEET.get(edef.kind, "mobs")       # événements : Sprites/events/...
            size = sprites.fit_size(sheet, name, r, 1.15)
            eased = 120 if (e.invisible or e.phase_timer > 0.0) else 255
            spr = sprites.sprite(sheet, name, size, e.angle, eased, 8)
            if spr is not None:
                sprites.blit_center(surface, spr, e.x, e.y)
            else:
                self._draw_fallback(surface, e, panel, bg)

            # Éclat bref à l'impact : liseré blanc.
            if e.flash_timer > 0.0:
                pygame.draw.circle(surface, (255, 255, 255), (int(e.x), int(e.y)),
                                   int(r + 2), 2)
            # État (gel/étourdi, brûlure, poison) ou élite : liseré coloré.
            ring = None
            if e.freeze_timer > 0.0 or e.stun_timer > 0.0:
                ring = ice
            elif e.burn_timer > 0.0:
                ring = fire
            elif e.poison:
                ring = poison
            if e.elite is not None:
                ring = e.elite.color
            if ring is not None:
                pygame.draw.circle(surface, ring, (int(e.x), int(e.y)), int(r + 4), 2)
            if e.shield_active > 0.0:
                pygame.draw.circle(surface, (220, 240, 255), (int(e.x), int(e.y)),
                                   int(r + 6), 2)
            # Donneur d'aura de soutien : anneau discret signalant la zone d'influence.
            if edef.protect_radius > 0.0 or edef.heal_radius > 0.0 or edef.haste_radius > 0.0:
                ar = max(edef.protect_radius, edef.heal_radius, edef.haste_radius)
                pygame.draw.circle(surface, cfg.COL["good"], (int(e.x), int(e.y)), int(ar), 1)
            # Bond du Phaseur : liseré violet pendant l'intangibilité.
            if e.phase_timer > 0.0:
                pygame.draw.circle(surface, (215, 130, 255), (int(e.x), int(e.y)),
                                   int(r + 3), 1)
            # Cible marquée par la Balise : quatre ergots, lisibles même en foule.
            if e.is_marked():
                mx = int(e.x)
                my = int(e.y - r - 7)
                for sx in (-6, 6):
                    pygame.draw.polygon(surface, _MARK_COLOR, (
                        (mx + sx, my - 5), (mx + sx, my + 2),
                        (mx + sx // 2, my + 2)))

            if e.hp < e.max_hp or edef.is_boss:
                self._draw_hp_bar(surface, e)

    @staticmethod
    def _draw_fallback(surface: pygame.Surface, e: "Enemy", panel: cfg.Color,
                       bg: cfg.Color) -> None:
        """Forme procedural plate, utilisee si le sprite de l'ennemi est introuvable."""
        edef = e.edef
        r = e.radius
        col = edef.color
        if e.invisible:
            col = mix_color(col, bg, 0.55)
        fill = panel if e.invisible else mix_color(panel, col, 0.30)
        width = 4 if edef.is_boss else 3
        if edef.sides >= 3:
            neon_polygon(surface, (e.x, e.y), r, edef.sides, col, e.angle,
                         width=width, glow=0.0, fill=fill)
        else:
            c = (int(e.x), int(e.y))
            pygame.draw.circle(surface, fill, c, int(r))
            pygame.draw.circle(surface, col, c, int(r), width)

    @staticmethod
    def _draw_hp_bar(surface: pygame.Surface, e: Enemy) -> None:
        r = e.radius
        w = max(18.0, r * 2.4)
        h = 4 if e.edef.is_boss else 3
        x = e.x - w * 0.5
        y = e.y - r - 8
        ratio = e.hp_ratio
        col = cfg.COL["good"] if ratio > 0.5 else (cfg.COL["gold"] if ratio > 0.25 else cfg.COL["bad"])
        pygame.draw.rect(surface, (10, 12, 26), (int(x), int(y), int(w), h))
        pygame.draw.rect(surface, col, (int(x), int(y), int(w * ratio), h))
