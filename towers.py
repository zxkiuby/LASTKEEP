"""towers.py - Tours : statistiques effectives, ciblage, tir, vente et rendu.

Chaîne de responsabilités
-------------------------
config.TOWERS décrit les statistiques *brutes* (niveaux 1-3 + 2 spécialisations).
`Tower.refresh()` les transforme en statistiques *effectives* en appliquant, dans
l'ordre :
    1. les bonus de talents du joueur (`TowerMods`, fournis par game.py),
    2. les bonus des Nexus voisins (dégâts / cadence / portée / détection),
puis construit **une fois** le `Payload` réutilisé à chaque tir (aucune allocation
par salve). Toute modification de tour ou de voisinage appelle `refresh()`.

Le manager (`TowerManager`) gère la grille d'occupation, le coût progressif, la
vente, et la boucle de tir. Il ne touche PAS à l'argent : game.py lit le coût
retourné, débite, puis appelle `build()`/`apply_*`. Ça garde l'économie centralisée.

Ordre d'appel attendu dans la boucle (game.py) :
    enemies.update(dt)      # déplace et reconstruit le spatial hash
    towers.update(dt, ...)  # cible et tire (le hash est frais)
    projectiles.update(dt)
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable

import pygame

import config as cfg
import sprites
from config import AttackStyle, DamageType, SpecDef, TargetMode, TowerKind, TowerLevel, Color
from particles import (Effects, ease_out_back, mix_color, neon_line, neon_polygon,
                       scale_color)
from enemies import Enemy, EnemyManager
from projectiles import Payload, ProjectileManager

Cell = tuple[int, int]
Point = tuple[float, float]

# Rayon visuel de base d'une tour (px) et nombre de côtés de son socle.
_TILE_R = cfg.TILE * 0.34
_SIDES: dict[TowerKind, int] = {
    TowerKind.PULSE: 0, TowerKind.RAIL: 3, TowerKind.MORTAR: 6, TowerKind.CRYO: 6,
    TowerKind.ARC: 3, TowerKind.INFERNO: 4, TowerKind.NEXUS: 4, TowerKind.TOXIN: 6,
    TowerKind.MISSILE: 4, TowerKind.BEACON: 3, TowerKind.VORTEX: 8, TowerKind.SEISMIC: 6,
}
# Longueur du canon selon le type (px) : visuel + position du « muzzle ».
_BARREL: dict[TowerKind, float] = {
    TowerKind.PULSE: 10.0, TowerKind.RAIL: 18.0, TowerKind.MORTAR: 11.0, TowerKind.CRYO: 9.0,
    TowerKind.ARC: 12.0, TowerKind.INFERNO: 12.0, TowerKind.NEXUS: 0.0, TowerKind.TOXIN: 9.0,
    TowerKind.MISSILE: 12.0, TowerKind.BEACON: 9.0, TowerKind.VORTEX: 8.0, TowerKind.SEISMIC: 5.0,
}
_PROJ_RADIUS: dict[AttackStyle, float] = {
    AttackStyle.BULLET: 4.0, AttackStyle.FROST: 5.0, AttackStyle.TOXIN: 5.5,
    AttackStyle.FLAME: 6.0, AttackStyle.MORTAR: 6.5, AttackStyle.MISSILE: 5.0,
}
_DEFAULT_SPEED: dict[AttackStyle, float] = {
    AttackStyle.BULLET: 520.0, AttackStyle.FROST: 430.0, AttackStyle.TOXIN: 390.0,
    AttackStyle.FLAME: 900.0, AttackStyle.MORTAR: 250.0, AttackStyle.MISSILE: 620.0,
}
# Cercle de portée : surfaces pré-rendues et réutilisées (pas d'allocation par frame).
_RANGE_CACHE: dict[tuple[int, Color, bool], pygame.Surface] = {}


# =============================================================================
# Bonus de talents
# =============================================================================


@dataclass(slots=True)
class TowerMods:
    """Bonus globaux du joueur (talents). Tous sont des fractions additives."""
    damage: float = 0.0        # "+3 % de dégâts"
    rate: float = 0.0          # "+3 % de cadence"
    range: float = 0.0         # "+2 % de portée"
    armor_pen: float = 0.0     # "+4 % de pénétration"
    elemental: float = 0.0     # "+5 % sur feu/glace/électricité/poison"
    build_cost: float = 0.0    # négatif = remise
    sell_refund: float = 0.0   # "+3 % de remboursement"

    @classmethod
    def from_talents(cls, ranks: dict[str, int]) -> "TowerMods":
        b = cfg.talent_bonus
        return cls(
            damage=b(ranks, "damage"), rate=b(ranks, "rate"), range=b(ranks, "range"),
            armor_pen=b(ranks, "armor_pen"), elemental=b(ranks, "elemental"),
            build_cost=b(ranks, "build_cost"), sell_refund=b(ranks, "sell_refund"),
        )


# =============================================================================
# Tour
# =============================================================================


@dataclass(slots=True)
class Tower:
    cx: int
    cy: int
    x: float
    y: float
    kind: TowerKind
    invested: int = 0
    owner_pid: str = ""
    level: int = 1                 # 1..3 (niveaux linéaires)
    spec_index: int = -1           # -1 = aucune, 0/1 = spécialisation choisie
    target_mode: TargetMode = cfg.DEFAULT_TARGET_MODE
    angle: float = -math.pi / 2.0  # orientation du canon (rad)
    cooldown: float = 0.0          # temps restant avant la prochaine salve
    shots: int = 0                 # salves tirées (compteur de « freeze_every »)
    build_t: float = cfg.BUILD_ANIM_TIME  # animation de construction restante
    flash: float = 0.0             # éclat de tir (1 -> 0)
    aura_timer: float = 0.0
    # Bonus reçus d'un Nexus (max par stat, cf. configuration)
    buff_damage: float = 0.0
    buff_rate: float = 0.0
    buff_range: float = 0.0
    buff_detect: bool = False
    # Bonus reçus d'une synergie (paire de tours proches, cf. config.SYNERGIES)
    syn_damage: float = 0.0
    syn_rate: float = 0.0
    syn_range: float = 0.0
    synergy: str = ""              # noms des synergies actives (affichage HUD)
    # Statistiques effectives, recalculées par refresh()
    damage: float = 0.0
    range_px: float = 0.0
    cooldown_time: float = 1.0
    payload: Payload | None = None
    freeze_payload: Payload | None = None
    is_aura: bool = False
    aura_tick: float = 0.0
    freeze_every: int = 0

    # ---- description -------------------------------------------------------
    @property
    def tdef(self):
        return cfg.TOWERS[self.kind]

    @property
    def stats(self) -> TowerLevel:
        t = self.tdef
        if self.spec_index >= 0:
            return t.specs[self.spec_index].stats
        return t.levels[min(self.level, len(t.levels)) - 1]

    @property
    def has_spec(self) -> bool:
        return self.spec_index >= 0

    @property
    def is_combat(self) -> bool:
        return self.tdef.attack != AttackStyle.BUFF

    @property
    def level_label(self) -> str:
        if self.has_spec:
            return self.tdef.specs[self.spec_index].name
        return f"Lv.{self.level}"

    def name(self) -> str:
        if self.has_spec:
            return f"{self.tdef.name} - {self.tdef.specs[self.spec_index].name}"
        return self.tdef.name

    # ---- statistiques effectives ------------------------------------------
    def refresh(self, mods: TowerMods) -> None:
        lv = self.stats
        t = self.tdef
        mult_dmg = (1.0 + mods.damage + self.buff_damage + self.syn_damage)
        if t.damage_type is not None and t.damage_type != DamageType.PHYSICAL:
            mult_dmg *= (1.0 + mods.elemental)
        self.damage = lv.damage * mult_dmg
        self.range_px = lv.range_px * (1.0 + mods.range + self.buff_range + self.syn_range)
        rate = 1.0 + mods.rate + self.buff_rate + self.syn_rate
        self.cooldown_time = (lv.cooldown / rate) if lv.cooldown > 0.0 else 0.0
        self.is_aura = lv.get("aura") > 0.0
        self.aura_tick = lv.get("aura_tick", 0.5)
        self.freeze_every = int(lv.get("freeze_every"))
        if self.is_combat:
            self.payload = self._make_payload(lv, mods, freeze=False)
            self.freeze_payload = (self._make_payload(lv, mods, freeze=True)
                                   if self.freeze_every > 0 else None)
        else:
            self.payload = None
            self.freeze_payload = None

    def _make_payload(self, lv: TowerLevel, mods: TowerMods, freeze: bool) -> Payload:
        t = self.tdef
        style = t.attack
        speed = lv.get("proj_speed", _DEFAULT_SPEED.get(style, 500.0))
        dtype = t.damage_type if t.damage_type is not None else DamageType.PHYSICAL
        pen = min(lv.get("armor_pen") + mods.armor_pen, cfg.ARMOR_PEN_CAP)
        if style in (AttackStyle.RAIL, AttackStyle.CHAIN, AttackStyle.MORTAR):
            lifetime = 3.0
        else:
            lifetime = max(0.45, self.range_px / max(1.0, speed) * 1.6 + 0.35)
        pl = Payload(
            source=t.kind.value,
            owner_pid=self.owner_pid,
            damage=self.damage,
            dtype=dtype,
            style=style,
            speed=speed,
            radius=_PROJ_RADIUS.get(style, 4.0),
            color=t.color,
            hits_air=t.hits_air,
            hits_ground=t.hits_ground,
            detects=t.detects or self.buff_detect,
            range_px=self.range_px,
            lifetime=lifetime,
            spread=lv.get("spread"),
            armor_pen=pen,
            pierce=int(lv.get("pierce")),
            splash=lv.get("splash"),
            slow=lv.get("slow"),
            slow_dur=lv.get("slow_dur"),
            stun_dur=lv.get("stun_dur"),
            burn_dps=lv.get("burn_dps"),
            burn_dur=lv.get("burn_dur"),
            burn_spread=lv.get("burn_spread"),
            flame_aoe=lv.get("flame_aoe"),
            poison_dps=lv.get("poison_dps"),
            poison_dur=lv.get("poison_dur"),
            poison_stacks=int(lv.get("poison_max_stacks")),
            armor_shred=lv.get("armor_shred"),
            shred_perm=lv.get("shred_permanent") > 0.0,
            spread_on_death=lv.get("spread_on_death"),
            execute_below=lv.get("execute_below"),
            execute_mult=lv.get("execute_mult") if lv.get("execute_mult") > 0.0 else 1.0,
            chain=int(lv.get("chain", 1)) or 1,
            chain_range=lv.get("chain_range", 80.0),
            chain_falloff=lv.get("chain_falloff", 0.8),
            cluster_count=int(lv.get("cluster_count")),
            cluster_dmg=lv.get("cluster_dmg"),
            cluster_radius=lv.get("cluster_radius"),
            cluster_spread=lv.get("cluster_spread"),
            napalm_dps=lv.get("napalm_dps"),
            napalm_radius=lv.get("napalm_radius"),
            napalm_dur=lv.get("napalm_dur"),
            air_bonus=lv.get("air_bonus"),
            mark_mult=lv.get("mark_mult"),
            mark_dur=lv.get("mark_dur"),
            percent_hp=lv.get("percent_hp"),
            zone_radius=lv.get("zone_radius"),
            zone_dps=lv.get("zone_dps"),
            zone_dur=lv.get("zone_dur"),
            zone_slow=lv.get("zone_slow"),
        )
        if freeze:
            pl.freeze_dur = lv.get("freeze_dur")
        return pl

    # ---- animation ---------------------------------------------------------
    def update_anim(self, dt: float) -> None:
        if self.build_t > 0.0:
            self.build_t = max(0.0, self.build_t - dt)
        if self.flash > 0.0:
            self.flash = max(0.0, self.flash - dt * 8.0)

    def muzzle_point(self) -> Point:
        d = _BARREL.get(self.kind, 10.0)
        return (self.x + math.cos(self.angle) * d, self.y + math.sin(self.angle) * d)


# =============================================================================
# Manager
# =============================================================================


class TowerManager:
    def __init__(self, game_map, effects: Effects, enemies: EnemyManager,
                 projectiles: ProjectileManager, audio: object | None = None,
                 mods: TowerMods | None = None) -> None:
        self.game_map = game_map
        self.effects = effects
        self.enemies = enemies
        self.projectiles = projectiles
        self.audio = audio
        self.mods = mods if mods is not None else TowerMods()
        self.towers: list[Tower] = []
        self.skins: dict[str, str] = {}              # tour -> thème de skin équipé
        self._grid: dict[Cell, Tower] = {}
        self._counts: dict[TowerKind, int] = {k: 0 for k in TowerKind}

    # ---- requêtes ----------------------------------------------------------
    def at(self, cx: int, cy: int) -> Tower | None:
        return self._grid.get((cx, cy))

    def at_pixel(self, x: float, y: float) -> Tower | None:
        return self._grid.get((int(x // cfg.TILE), int(y // cfg.TILE)))

    def count_of(self, kind: TowerKind) -> int:
        return self._counts[kind]

    def set_mods(self, mods: TowerMods) -> None:
        self.mods = mods
        self.refresh_all()

    def clear(self) -> None:
        self.towers.clear()
        self._grid.clear()
        for k in self._counts:
            self._counts[k] = 0

    # ---- coût --------------------------------------------------------------
    def build_cost(self, kind: TowerKind) -> int:
        return cfg.tower_cost(kind, self._counts[kind], self.mods.build_cost)

    def sell_value(self, tower: Tower) -> int:
        return cfg.sell_value(tower.invested, self.mods.sell_refund)

    def next_upgrade(self, tower: Tower) -> tuple[str, int] | None:
        """Prochaine amélioration linéaire : (libellé, coût) ou None si niveau 3 atteint."""
        t = tower.tdef
        if tower.has_spec or tower.level >= len(t.levels):
            return None
        return (f"Level {tower.level + 1}", t.levels[tower.level].upgrade_cost)

    def available_specs(self, tower: Tower) -> tuple[SpecDef, ...]:
        """Spécialisations proposées une fois le niveau 3 atteint (sinon vide)."""
        if tower.has_spec or tower.level < len(tower.tdef.levels):
            return ()
        return tower.tdef.specs

    def spec_cost(self, tower: Tower, index: int) -> int:
        return tower.tdef.specs[index].stats.upgrade_cost

    # ---- placement ---------------------------------------------------------
    def can_build(self, cx: int, cy: int, kind: TowerKind, money: int,
                  unlocked: bool = True) -> tuple[bool, str, int]:
        """(autorisé, message d'erreur, coût). Ne modifie rien."""
        if not unlocked:
            return False, "Tower not unlocked", 0
        ok, msg = self.game_map.can_place(cx, cy)
        if not ok:
            return False, msg, 0
        cost = self.build_cost(kind)
        if money < cost:
            return False, "Not enough money", cost
        return True, "", cost

    def build(self, cx: int, cy: int, kind: TowerKind) -> Tower | None:
        """Pose une tour (le coût a déjà été validé/débité par game.py)."""
        if self.at(cx, cy) is not None:
            return None
        if not self.game_map.place(cx, cy):
            return None
        tdef = cfg.TOWERS[kind]
        tower = Tower(cx, cy, cx * cfg.TILE + cfg.TILE * 0.5,
                      cy * cfg.TILE + cfg.TILE * 0.5, kind, invested=self.build_cost(kind))
        self.towers.append(tower)
        self._grid[(cx, cy)] = tower
        self._counts[kind] += 1
        self.refresh_all()
        self.effects.build(tower.x, tower.y, tdef.color)
        self.audio_play(_SOUND_BUILD, tower.x)
        return tower

    def apply_upgrade(self, tower: Tower) -> bool:
        """Monte d'un niveau linéaire (le coût a déjà été validé/débité)."""
        if tower.has_spec or tower.level >= len(tower.tdef.levels):
            return False
        tower.level += 1
        tower.invested += tower.tdef.levels[tower.level - 1].upgrade_cost
        self.refresh_all()
        self.effects.upgrade(tower.x, tower.y, tower.tdef.color)
        self.audio_play(_SOUND_UPGRADE, tower.x)
        return True

    def apply_spec(self, tower: Tower, index: int) -> bool:
        """Applique une spécialisation (niveau 4 exclusif)."""
        if tower.has_spec or tower.level < len(tower.tdef.levels):
            return False
        if not 0 <= index < len(tower.tdef.specs):
            return False
        tower.spec_index = index
        tower.invested += tower.tdef.specs[index].stats.upgrade_cost
        self.refresh_all()
        self.effects.upgrade(tower.x, tower.y, tower.tdef.color)
        self.effects.shockwave(tower.x, tower.y, cfg.TILE * 1.1, tower.tdef.color, 0.5)
        self.audio_play(_SOUND_UPGRADE, tower.x)
        return True

    def sell(self, tower: Tower) -> int:
        """Retire la tour et retourne le remboursement."""
        refund = self.sell_value(tower)
        self._grid.pop((tower.cx, tower.cy), None)
        self.game_map.remove(tower.cx, tower.cy)
        self._counts[tower.kind] = max(0, self._counts[tower.kind] - 1)
        try:
            self.towers.remove(tower)
        except ValueError:
            pass
        self.refresh_all()
        self.effects.sell(tower.x, tower.y)
        self.audio_play(_SOUND_SELL, tower.x)
        return refund

    def cycle_target(self, tower: Tower) -> TargetMode:
        order = cfg.TARGET_MODE_ORDER
        i = order.index(tower.target_mode) if tower.target_mode in order else 0
        tower.target_mode = order[(i + 1) % len(order)]
        return tower.target_mode

    # ---- buffs (Nexus) -----------------------------------------------------
    def refresh_all(self) -> None:
        """Recalcule les buffs Nexus, les synergies, puis les statistiques."""
        for t in self.towers:
            t.buff_damage = 0.0
            t.buff_rate = 0.0
            t.buff_range = 0.0
            t.buff_detect = False
        for n in self.towers:
            if n.kind != TowerKind.NEXUS:
                continue
            lv = n.stats
            r = lv.range_px * (1.0 + self.mods.range)
            r2 = r * r
            bd, br, bg = lv.get("buff_damage"), lv.get("buff_rate"), lv.get("buff_range")
            detect = lv.get("grants_detection") > 0.0
            for t in self.towers:
                if t is n or t.kind == TowerKind.NEXUS:
                    continue
                dx, dy = t.x - n.x, t.y - n.y
                if dx * dx + dy * dy > r2:
                    continue
                if bd > t.buff_damage:
                    t.buff_damage = bd
                if br > t.buff_rate:
                    t.buff_rate = br
                if bg > t.buff_range:
                    t.buff_range = bg
                if detect:
                    t.buff_detect = True
        self._apply_synergies()
        for t in self.towers:
            t.refresh(self.mods)

    def _apply_synergies(self) -> None:
        """Bonus mutuels : chaque synergie lie deux types de tours posés à portée.
        Cumulatif (contrairement aux Nexus) : empiler les bonnes paires paie."""
        for t in self.towers:
            t.syn_damage = 0.0
            t.syn_rate = 0.0
            t.syn_range = 0.0
            t.synergy = ""
        synergies = cfg.SYNERGIES
        if not synergies:
            return
        r2 = cfg.SYNERGY_RADIUS * cfg.SYNERGY_RADIUS
        towers = self.towers
        for i in range(len(towers)):
            a = towers[i]
            for j in range(i + 1, len(towers)):
                b = towers[j]
                dx, dy = a.x - b.x, a.y - b.y
                if dx * dx + dy * dy > r2:
                    continue
                for s in synergies:
                    if not ((a.kind == s.a and b.kind == s.b)
                            or (a.kind == s.b and b.kind == s.a)):
                        continue
                    for t in (a, b):
                        t.syn_damage += s.damage
                        t.syn_rate += s.rate
                        t.syn_range += s.range
                        t.synergy = f"{t.synergy}, {s.name}" if t.synergy else s.name

    # ---- ciblage -----------------------------------------------------------
    def _pick_target(self, tower: Tower, pl: Payload, r: float) -> Enemy | None:
        cand = self.enemies.candidates(tower.x, tower.y, r, pl.hits_air, pl.hits_ground,
                                       pl.detects)
        if not cand:
            return None
        r2 = r * r
        best: Enemy | None = None
        mode = tower.target_mode
        if mode == TargetMode.CLOSEST:
            best_d = r2
            for e in cand:
                dx, dy = e.x - tower.x, e.y - tower.y
                d2 = dx * dx + dy * dy
                if d2 <= best_d:
                    best_d, best = d2, e
            return best
        # Les autres modes filtrent d'abord la portée réelle.
        near = [e for e in cand
                if (e.x - tower.x) ** 2 + (e.y - tower.y) ** 2 <= r2]
        if not near:
            return None
        if mode == TargetMode.FIRST:
            return max(near, key=lambda e: e.dist_traveled)
        if mode == TargetMode.LAST:
            return min(near, key=lambda e: e.dist_traveled)
        if mode == TargetMode.STRONGEST:
            return max(near, key=lambda e: e.hp)
        if mode == TargetMode.WEAKEST:
            return min(near, key=lambda e: e.hp)
        return near[0]

    # ---- boucle ------------------------------------------------------------
    def update(self, dt: float) -> None:
        if not self.towers:
            return
        for tower in self.towers:
            tower.update_anim(dt)
            if not tower.is_combat:
                continue
            pl = tower.payload
            if pl is None:
                continue
            if tower.is_aura:
                self._update_aura(tower, pl, dt)
                continue
            if tower.cooldown > 0.0:
                tower.cooldown -= dt
                continue
            target = self._pick_target(tower, pl, tower.range_px)
            if target is None:
                continue
            self._fire(tower, pl, target)

    def _fire(self, tower: Tower, pl: Payload, target: Enemy) -> None:
        tower.angle = math.atan2(target.y - tower.y, target.x - tower.x)
        payload = pl
        if tower.freeze_payload is not None and (tower.shots + 1) % tower.freeze_every == 0:
            payload = tower.freeze_payload
        self.projectiles.fire(payload, tower.x, tower.y, target)
        tower.shots += 1
        tower.cooldown = tower.cooldown_time
        tower.flash = 1.0
        mx, my = tower.muzzle_point()
        self.effects.muzzle(mx, my, tower.angle, pl.color)
        self.audio_play_shot(tower)

    def _update_aura(self, tower: Tower, pl: Payload, dt: float) -> None:
        tower.aura_timer -= dt
        if tower.aura_timer > 0.0:
            return
        tower.aura_timer = max(0.1, tower.aura_tick)
        r = tower.range_px
        targets = self.enemies.candidates(tower.x, tower.y, r, pl.hits_air, pl.hits_ground,
                                          pl.detects)
        r2 = r * r
        touched = 0
        for e in targets:
            if (e.x - tower.x) ** 2 + (e.y - tower.y) ** 2 > r2:
                continue
            if tower.damage > 0.0:
                self.enemies.damage(e, tower.damage, pl.dtype, pl.armor_pen,
                                    source=tower.kind.value, owner_pid=tower.owner_pid)
            if e.alive:
                self.enemies.apply_slow(e, pl.slow, pl.slow_dur)
                if pl.mark_mult > 0.0:                  # Balise « Phare » : marque en continu
                    self.enemies.apply_mark(e, pl.mark_mult, pl.mark_dur)
                self.effects.ambient(e.x, e.y, pl.dtype)
            touched += 1
        if touched:
            self.audio_play_shot(tower)

    # ---- rendu -------------------------------------------------------------
    def draw(self, surface: pygame.Surface) -> None:
        for t in self.towers:
            self._draw_tower(surface, t)

    def draw_ranges(self, surface: pygame.Surface, towers: Iterable[Tower],
                    valid: bool = True) -> None:
        """Dessine les cercles de portée (survol / mode construction)."""
        for t in towers:
            self.draw_range(surface, t, valid)

    def draw_range(self, surface: pygame.Surface, tower: Tower, valid: bool = True) -> None:
        r = int(tower.range_px)
        if r < 3:
            return
        color = tower.tdef.color if valid else cfg.COL["bad"]
        key = (r, color, valid)
        overlay = _RANGE_CACHE.get(key)
        if overlay is None:
            overlay = pygame.Surface((r * 2 + 4, r * 2 + 4), pygame.SRCALPHA)
            c = (r + 2, r + 2)
            pygame.draw.circle(overlay, (*color, 26), c, r)
            pygame.draw.circle(overlay, (*color, 110), c, r, 2)
            if len(_RANGE_CACHE) >= 64:
                _RANGE_CACHE.clear()
            _RANGE_CACHE[key] = overlay
        surface.blit(overlay, (int(tower.x) - r - 2, int(tower.y) - r - 2))

    def _draw_tower(self, surface: pygame.Surface, t: Tower) -> None:
        tdef = t.tdef
        color = tdef.color
        # Animation de construction (pop élastique) puis échelle stabilisée à 1.
        p = 1.0 - t.build_t / cfg.BUILD_ANIM_TIME if cfg.BUILD_ANIM_TIME > 0 else 1.0
        scale = ease_out_back(p) if t.build_t > 0.0 else 1.0
        r = _TILE_R * scale
        if r <= 0.5:
            return

        # Sprite pixel-art oriente vers la cible ; repli procedural si absent.
        name = t.kind.name.lower()
        size = sprites.fit_size("towers", name, r * 1.45)
        spr = sprites.sprite("towers", name, size, t.angle, 255, 16, self.skins.get(name))
        if spr is not None:
            sprites.blit_center(surface, spr, t.x, t.y)
        else:
            self._draw_fallback(surface, t, r, color, scale)

        # Aura de soutien (Cryo « Blizzard ») : anneau pulsant discret, sans halo.
        if t.is_aura:
            pulse = 0.5 + 0.5 * math.sin(pygame.time.get_ticks() * 0.004)
            pygame.draw.circle(surface, mix_color(cfg.COL["bg_deep"], color, 0.6),
                               (int(t.x), int(t.y)), int(r * (1.7 + 0.3 * pulse)), 2)
        # Liseré de spécialisation (uniquement sur le sprite : le repli le gère déjà).
        if spr is not None and t.has_spec:
            pygame.draw.circle(surface, cfg.COL["gold"], (int(t.x), int(t.y)),
                               max(2, int(r * 1.4)), 1)
        # Éclat de tir à la bouche.
        if t.flash > 0.0:
            mx, my = t.muzzle_point()
            pygame.draw.circle(surface, mix_color(color, (255, 255, 255), 0.7),
                               (int(mx), int(my)), max(2, int(r * 0.35 * t.flash) + 1))
        # Niveau linéaire : un point par palier au-delà du premier.
        if not t.has_spec and t.level > 1:
            self._draw_level_pips(surface, t, r)

    def _draw_fallback(self, surface: pygame.Surface, t: Tower, r: float, color: Color,
                       scale: float) -> None:
        """Rendu procedural plat, utilise si le sprite de la tour est introuvable."""
        sides = _SIDES.get(t.kind, 6)
        fill = mix_color(cfg.COL["panel"], color, 0.20)
        hot = mix_color(color, (255, 255, 255), 0.45 * t.flash)
        if t.has_spec:
            neon_polygon(surface, (t.x, t.y), r * 1.32, sides, cfg.COL["gold"],
                         0.0, 1, 0.0)
        neon_polygon(surface, (t.x, t.y), r, sides, color, 0.0, 2, 0.0, fill)
        if t.kind == TowerKind.NEXUS:
            self._draw_nexus(surface, t, r, color, hot)
        else:
            self._draw_head(surface, t, r, color, hot, scale)
        pygame.draw.circle(surface, hot, (int(t.x), int(t.y)), max(1, int(r * 0.36)))

    def _draw_head(self, surface: pygame.Surface, t: Tower, r: float, color: Color,
                   hot: Color, scale: float) -> None:
        """Embout propre à chaque tour : socle + canon + tête forment une silhouette
        unique. Aucun effet superflu : deux à quatre primitives suffisent à identifier
        le type d'un coup d'œil."""
        kind = t.kind
        ca, sa = math.cos(t.angle), math.sin(t.angle)
        px, py = -sa, ca                                   # vecteur latéral
        barrel = _BARREL.get(kind, 10.0) * scale
        mx = t.x + ca * barrel
        my = t.y + sa * barrel
        cap = max(1.0, r * 0.28)

        if kind == TowerKind.PULSE:
            # Polyvalente : émetteur rond, sobre.
            neon_line(surface, (t.x, t.y), (mx, my), hot, 3)
            pygame.draw.circle(surface, cfg.COL["white"], (int(mx), int(my)), max(1, int(cap)))
        elif kind == TowerKind.RAIL:
            # Sniper : canon long doublé, pointe qui déborde franchement.
            off = max(1.0, r * 0.16)
            rail = scale_color(hot, 0.65)
            neon_line(surface, (t.x + px * off, t.y + py * off),
                      (mx + px * off, my + py * off), rail, 1)
            neon_line(surface, (t.x - px * off, t.y - py * off),
                      (mx - px * off, my - py * off), rail, 1)
            neon_line(surface, (mx, my), (mx + ca * r * 0.62, my + sa * r * 0.62), hot, 2)
            pygame.draw.circle(surface, cfg.COL["white"], (int(mx), int(my)),
                               max(1, int(cap * 0.7)))
        elif kind == TowerKind.MORTAR:
            # Zone : fût large et bouche creuse, très lisible.
            neon_line(surface, (t.x, t.y), (mx, my), hot, 6)
            bore = max(2, int(r * 0.32))
            pygame.draw.circle(surface, cfg.COL["bg_deep"], (int(mx), int(my)), bore)
            pygame.draw.circle(surface, hot, (int(mx), int(my)), bore, 2)
        elif kind == TowerKind.CRYO:
            # Contrôle : cristal à quatre branches.
            neon_line(surface, (t.x, t.y), (mx, my), hot, 3)
            f = r * 0.42
            neon_line(surface, (mx - f, my), (mx + f, my), hot, 1)
            neon_line(surface, (mx, my - f), (mx, my + f), hot, 1)
            pygame.draw.circle(surface, cfg.COL["white"], (int(mx), int(my)),
                               max(1, int(cap * 0.6)))
        elif kind == TowerKind.ARC:
            # Chaîne : fourche conductrice à deux dents.
            neon_line(surface, (t.x, t.y), (mx, my), hot, 3)
            off = r * 0.38
            neon_line(surface, (mx, my),
                      (mx + ca * r * 0.28 + px * off, my + sa * r * 0.28 + py * off), hot, 2)
            neon_line(surface, (mx, my),
                      (mx + ca * r * 0.28 - px * off, my + sa * r * 0.28 - py * off), hot, 2)
            pygame.draw.circle(surface, cfg.COL["white"], (int(mx), int(my)),
                               max(1, int(cap * 0.6)))
        elif kind == TowerKind.INFERNO:
            # Feu : buse courte et flamme triangulaire.
            neon_line(surface, (t.x, t.y), (mx, my), hot, 4)
            w = r * 0.24
            pygame.draw.polygon(surface, hot, (
                (mx + ca * r * 0.62, my + sa * r * 0.62),
                (mx + px * w, my + py * w),
                (mx - px * w, my - py * w)))
        elif kind == TowerKind.MISSILE:
            # Batterie : deux tubes parallèles pointés vers la cible.
            off = r * 0.26
            tube = scale_color(hot, 0.85)
            for k in (1, -1):
                bx, by = t.x + px * off * k, t.y + py * off * k
                ex2, ey2 = mx + px * off * k, my + py * off * k
                neon_line(surface, (bx, by), (ex2, ey2), tube, 3)
                pygame.draw.circle(surface, cfg.COL["bg_deep"], (int(ex2), int(ey2)),
                                   max(1, int(cap * 0.7)))
                pygame.draw.circle(surface, hot, (int(ex2), int(ey2)),
                                   max(1, int(cap * 0.7)), 1)
        elif kind == TowerKind.BEACON:
            # Balise : mât fin surmonté d'un diamant qui pulse.
            neon_line(surface, (t.x, t.y), (mx, my), hot, 2)
            pulse = 0.85 + 0.15 * math.sin(pygame.time.get_ticks() * 0.006)
            d = max(2.0, r * 0.48 * pulse)
            diamond = [(mx, my - d), (mx + d * 0.62, my), (mx, my + d), (mx - d * 0.62, my)]
            pygame.draw.polygon(surface, mix_color(cfg.COL["bg_deep"], color, 0.25), diamond)
            pygame.draw.polygon(surface, hot, diamond, 2)
        elif kind == TowerKind.VORTEX:
            # Vortex : anneau d'arcs en rotation autour d'un cœur creux.
            ring = max(3, int(r * 0.62))
            ang0 = pygame.time.get_ticks() * 0.003
            for i in range(3):
                a = ang0 + i * math.tau / 3.0
                pygame.draw.arc(surface, hot,
                                (int(t.x - ring), int(t.y - ring), ring * 2, ring * 2),
                                a, a + 1.5, 2)
            pygame.draw.circle(surface, hot, (int(t.x), int(t.y)), max(2, int(r * 0.24)))
            pygame.draw.circle(surface, cfg.COL["bg_deep"], (int(t.x), int(t.y)),
                               max(1, int(r * 0.14)))
        elif kind == TowerKind.SEISMIC:
            # Sismique : plateau large et piston d'impact.
            neon_line(surface, (t.x, t.y), (mx, my), scale_color(hot, 0.7), 5)
            w = r * 0.5
            pygame.draw.polygon(surface, scale_color(hot, 0.85), (
                (mx + ca * r * 0.34 + px * w, my + sa * r * 0.34 + py * w),
                (mx + ca * r * 0.34 - px * w, my + sa * r * 0.34 - py * w),
                (mx - px * w * 0.68, my - py * w * 0.68),
                (mx + px * w * 0.68, my + py * w * 0.68)))
            pygame.draw.circle(surface, cfg.COL["white"], (int(mx), int(my)),
                               max(1, int(cap * 0.5)))
        else:                                              # TowerKind.TOXIN
            # Poison : goutteur central et deux bulles latérales.
            neon_line(surface, (t.x, t.y), (mx, my), hot, 3)
            pygame.draw.circle(surface, hot, (int(mx), int(my)), max(1, int(r * 0.3)))
            for k in (1, -1):
                bx = mx - ca * r * 0.34 + px * r * 0.3 * k
                by = my - sa * r * 0.34 + py * r * 0.3 * k
                pygame.draw.circle(surface, scale_color(hot, 0.8), (int(bx), int(by)),
                                   max(1, int(r * 0.12)))

    def _draw_level_pips(self, surface: pygame.Surface, t: Tower, r: float) -> None:
        """Indicateur discret du niveau linéaire, sous la tour."""
        n = min(t.level - 1, 2)
        y = int(t.y + r * 1.0)
        x0 = int(t.x - (n - 1) * 3)
        for i in range(n):
            pygame.draw.circle(surface, cfg.COL["gold"], (x0 + i * 6, y), 2)

    def _draw_nexus(self, surface: pygame.Surface, t: Tower, r: float, color: Color,
                    hot: Color) -> None:
        # Trois satellites en orbite : identifie le soutien d'un coup d'œil.
        ang0 = pygame.time.get_ticks() * 0.0016
        for i in range(3):
            a = ang0 + i * math.tau / 3.0
            sx = t.x + math.cos(a) * r * 0.62
            sy = t.y + math.sin(a) * r * 0.62
            pygame.draw.circle(surface, scale_color(color, 0.7), (int(sx), int(sy)),
                               max(2, int(r * 0.28)))
            pygame.draw.circle(surface, hot, (int(sx), int(sy)), max(1, int(r * 0.16)))

    # ---- audio -------------------------------------------------------------
    def audio_play(self, sid: object, x: float | None = None) -> None:
        if self.audio is not None and sid is not None:
            self.audio.play(sid, 1.0, x)  # type: ignore[attr-defined]

    def audio_play_shot(self, tower: Tower) -> None:
        if self.audio is not None:
            self.audio.play_tower_shot(tower.kind, tower.x)  # type: ignore[attr-defined]


# =============================================================================
# Identifiants audio (import paresseux : évite un cycle d'import au démarrage)
# =============================================================================


def _init_audio_ids() -> tuple[object, object, object]:
    try:
        from audio import SoundId
        return SoundId.BUILD, SoundId.UPGRADE, SoundId.SELL
    except Exception:                       # pragma: no cover - audio indisponible
        return None, None, None


_SOUND_BUILD, _SOUND_UPGRADE, _SOUND_SELL = _init_audio_ids()
