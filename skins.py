"""skins.py - Skins de tours : raretés, caisses (loot boxes), système de pitié, économie.

Principe
--------
Chaque tour peut porter un *thème* (Frost, Ember, Prismatic...). Un skin = une tour + un
thème, par exemple « pulse:ember ». Les thèmes recolorent le sprite d'origine (aucun asset
supplémentaire) : voir `recolor()`, appelé par sprites.py et mis en cache.

Raretés : Common < Uncommon < Rare < Epic < Legendary < Mythic < Exotic.

Deux origines pour un skin :
- les *caisses* (thèmes classiques et animés, du Common à l'Exotic) ;
- le *prestige* : sept paliers par tour, débloqués par le nombre total de kills réalisés avec
  cette tour (10, 100, 500, 2 000, 5 000, 15 000, 50 000). Aucune caisse n'en contient.

Économie
--------
Chaque partie rapporte des *couronnes*, victoire ou non (`run_crowns`). Elles servent à
acheter des caisses ; trois caisses aux probabilités et aux prix croissants.

Pitié (obligatoire dans chaque caisse)
--------------------------------------
Chaque caisse a des paliers « rareté X ou mieux garantie toutes les N ouvertures ». Le
compteur d'un palier repart à zéro dès qu'une ouverture donne cette rareté ou mieux, et la
progression est visible dans l'interface. Les doublons sont remboursés en couronnes, et le
tirage favorise les skins que le joueur n'a pas encore.

Ce module est pur : aucune dépendance à pygame hors `recolor()`, donc testable seul.
"""
from __future__ import annotations

import colorsys
import math
import random
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any

import pygame

import config as cfg

Color = tuple[int, int, int]


class Rarity(IntEnum):
    COMMON = 0
    UNCOMMON = 1
    RARE = 2
    EPIC = 3
    LEGENDARY = 4
    MYTHIC = 5
    EXOTIC = 6


RARITY_NAME: dict[Rarity, str] = {
    Rarity.COMMON: "Common", Rarity.UNCOMMON: "Uncommon", Rarity.RARE: "Rare",
    Rarity.EPIC: "Epic", Rarity.LEGENDARY: "Legendary", Rarity.MYTHIC: "Mythic",
    Rarity.EXOTIC: "Exotic",
}
RARITY_COLOR: dict[Rarity, Color] = {
    Rarity.COMMON: (158, 164, 178), Rarity.UNCOMMON: (112, 190, 124),
    Rarity.RARE: (92, 154, 222), Rarity.EPIC: (172, 112, 226),
    Rarity.LEGENDARY: (236, 176, 64), Rarity.MYTHIC: (232, 84, 112),
    Rarity.EXOTIC: (96, 236, 226),
}

# Couronnes rendues pour un doublon.
DUPLICATE_REFUND: dict[Rarity, int] = {
    Rarity.COMMON: 8, Rarity.UNCOMMON: 20, Rarity.RARE: 55, Rarity.EPIC: 140,
    Rarity.LEGENDARY: 380, Rarity.MYTHIC: 900, Rarity.EXOTIC: 2200,
}


# =============================================================================
# Thèmes
# =============================================================================


@dataclass(frozen=True, slots=True)
class Theme:
    id: str
    name: str
    rarity: Rarity
    ramp: tuple[Color, ...] = ()     # palette sombre -> claire appliquée à la luminance
    strength: float = 0.85           # part de la palette dans le résultat (le reste = original)
    anim: str = ""                   # "" = fixe ; sinon type d'animation (voir recolor)
    prestige: int = 0                # > 0 : débloqué à ce nombre de kills avec la tour
    event: str = ""                  # id d'événement saisonnier (skins hors caisses)
    blurb: str = ""

    @property
    def animated(self) -> bool:
        return bool(self.anim)


CLASSIC = "classic"
ANIM_PHASES = 8
ANIM_MS = 130

THEMES: tuple[Theme, ...] = (
    # ---- caisses : fixes ----------------------------------------------------------
    Theme("ash", "Ash", Rarity.COMMON,
          ((28, 28, 32), (96, 98, 106), (176, 178, 186), (232, 232, 238)), 0.85,
          blurb="Cold ashes of a forgotten forge."),
    Theme("clay", "Clay", Rarity.COMMON,
          ((44, 28, 22), (120, 76, 50), (190, 128, 86), (236, 196, 150)), 0.80,
          blurb="Fired in the old kilns."),
    Theme("moss", "Moss", Rarity.COMMON,
          ((20, 36, 22), (60, 98, 52), (116, 156, 84), (196, 222, 150)), 0.80,
          blurb="Reclaimed by the forest."),
    Theme("azure", "Azure", Rarity.UNCOMMON,
          ((14, 26, 52), (42, 86, 150), (92, 154, 214), (190, 226, 250)), 0.80,
          blurb="Dyed in river-blue."),
    Theme("crimson", "Crimson", Rarity.UNCOMMON,
          ((44, 12, 18), (120, 28, 36), (196, 64, 64), (246, 160, 140)), 0.80,
          blurb="The banner colour of the keep."),
    Theme("dune", "Dune", Rarity.UNCOMMON,
          ((52, 38, 20), (140, 104, 52), (206, 164, 86), (244, 222, 160)), 0.80,
          blurb="Sun-baked and sand-scoured."),
    Theme("frost", "Frost", Rarity.RARE,
          ((16, 34, 52), (56, 120, 160), (130, 200, 226), (236, 248, 255)), 0.85,
          blurb="Rimed over in a single night."),
    Theme("verdigris", "Verdigris", Rarity.RARE,
          ((12, 38, 38), (30, 110, 100), (86, 184, 160), (190, 240, 214)), 0.85,
          blurb="Old bronze, green with age."),
    Theme("amethyst", "Amethyst", Rarity.EPIC,
          ((28, 14, 48), (88, 48, 140), (156, 104, 210), (224, 190, 250)), 0.90,
          blurb="Cut from a royal geode."),
    Theme("ember", "Ember", Rarity.EPIC,
          ((34, 10, 6), (150, 40, 16), (240, 110, 36), (255, 214, 120)), 0.90,
          blurb="Still glowing from the last siege."),
    Theme("gilded", "Gilded", Rarity.LEGENDARY,
          ((40, 28, 8), (142, 104, 24), (230, 182, 56), (255, 240, 170)), 0.92,
          blurb="Fit for the throne room."),
    Theme("obsidian", "Obsidian", Rarity.LEGENDARY,
          ((8, 8, 12), (32, 30, 40), (88, 76, 60), (236, 196, 92)), 0.92,
          blurb="Volcanic glass edged in gold."),
    Theme("void", "Void", Rarity.MYTHIC,
          ((6, 4, 18), (44, 22, 96), (18, 150, 176), (170, 250, 250)), 0.95,
          blurb="Something looks back from inside."),
    # ---- caisses : animés ---------------------------------------------------------
    Theme("tide", "Tide", Rarity.RARE,
          ((10, 30, 50), (28, 96, 138), (74, 170, 190), (200, 244, 244)), 0.88, "sweep",
          blurb="A pale swell rolls across the hull."),
    Theme("stormcall", "Stormcall", Rarity.EPIC,
          ((10, 14, 40), (40, 64, 150), (110, 170, 240), (240, 250, 255)), 0.92, "flicker",
          blurb="Lightning trapped under the plating."),
    Theme("magma", "Magma", Rarity.EPIC,
          ((20, 4, 4), (120, 24, 10), (232, 84, 22), (255, 226, 120)), 0.93, "pulse",
          blurb="The core breathes in slow, molten pulses."),
    Theme("aurora", "Aurora", Rarity.LEGENDARY, (), 0.95, "aurora",
          blurb="Northern lights, caught in the metal."),
    Theme("solar", "Solar", Rarity.LEGENDARY,
          ((50, 28, 4), (170, 110, 14), (255, 200, 60), (255, 250, 200)), 0.95, "pulse",
          blurb="A small sun that never sets."),
    Theme("nebula", "Nebula", Rarity.MYTHIC,
          ((8, 4, 24), (60, 26, 110), (150, 60, 170), (110, 190, 255)), 0.96, "nebula",
          blurb="Drifting dust and distant stars."),
    Theme("bloodmoon", "Bloodmoon", Rarity.MYTHIC,
          ((10, 2, 6), (80, 8, 24), (190, 30, 50), (255, 190, 170)), 0.96, "pulse",
          blurb="It rises only for the fallen."),
    Theme("prismatic", "Prismatic", Rarity.EXOTIC, (), 1.0, "hue",
          blurb="Light itself refuses to settle."),
    Theme("glitch", "Glitch", Rarity.EXOTIC,
          ((6, 6, 22), (150, 20, 120), (20, 200, 220), (250, 250, 255)), 0.96, "glitch",
          blurb="Reality skips a frame, again and again."),
    Theme("chroma", "Chroma Foil", Rarity.EXOTIC,
          ((30, 32, 44), (110, 118, 140), (196, 204, 224), (255, 255, 255)), 0.95, "chroma",
          blurb="Holographic foil. Tilt it and it burns."),
    # ---- prestige : kills cumulés avec la tour --------------------------------------
    Theme("p_rookie", "Rookie", Rarity.COMMON,
          ((38, 32, 22), (104, 88, 52), (160, 142, 92), (214, 200, 150)), 0.85,
          prestige=10, blurb="Patched together from scrap. A start."),
    Theme("p_silver", "Silver", Rarity.UNCOMMON,
          ((24, 28, 36), (100, 110, 126), (176, 186, 200), (240, 244, 250)), 0.90,
          prestige=100, blurb="A hundred enemies down."),
    Theme("p_gold", "Gold", Rarity.RARE,
          ((44, 30, 6), (150, 110, 20), (232, 186, 52), (255, 240, 150)), 0.92,
          prestige=500, blurb="Five hundred. The crowd notices."),
    Theme("p_platinum", "Platinum", Rarity.EPIC,
          ((18, 34, 40), (80, 140, 150), (170, 222, 226), (246, 255, 255)), 0.93,
          prestige=2000, blurb="Two thousand kills, polished to a mirror."),
    Theme("p_diamond", "Diamond", Rarity.LEGENDARY,
          ((10, 30, 60), (60, 140, 220), (150, 220, 255), (255, 255, 255)), 0.94, "sweep",
          prestige=5000, blurb="Five thousand. It throws its own light."),
    Theme("p_master", "Master", Rarity.MYTHIC,
          ((20, 6, 10), (120, 20, 40), (235, 70, 60), (255, 220, 170)), 0.95, "pulse",
          prestige=15000, blurb="Fifteen thousand. The forge never cooled."),
    Theme("p_legend", "Legend", Rarity.EXOTIC,
          ((40, 28, 6), (170, 124, 24), (250, 206, 70), (255, 252, 214)), 0.96, "chroma",
          prestige=50000, blurb="Fifty thousand kills. They sing about this one."),
)
THEME_BY_ID: dict[str, Theme] = {t.id: t for t in THEMES}
EVENT_THEMES: list[Theme] = []      # thèmes d'événement, enregistrés par events.py


def register_theme(theme: Theme) -> None:
    """Ajoute un thème d'événement (jamais dans les caisses). Idempotent."""
    if theme.id not in THEME_BY_ID:
        EVENT_THEMES.append(theme)
        THEME_BY_ID[theme.id] = theme


CRATE_THEMES: tuple[Theme, ...] = tuple(t for t in THEMES if not t.prestige)
PRESTIGE_THEMES: tuple[Theme, ...] = tuple(sorted((t for t in THEMES if t.prestige),
                                                  key=lambda t: t.prestige))


def skin_id(tower: str, theme: str) -> str:
    return f"{tower}:{theme}"


def all_skin_ids() -> list[str]:
    """Skins obtenables en caisse (le prestige se débloque autrement)."""
    return [skin_id(k.value, t.id) for k in cfg.TowerKind for t in CRATE_THEMES]


def pool(rarity: Rarity, themes: tuple[str, ...] = ()) -> list[str]:
    """Skins de caisse d'une rareté (restreints à `themes` pour les caisses thématiques)."""
    return [skin_id(k.value, t.id) for k in cfg.TowerKind for t in CRATE_THEMES
            if t.rarity == rarity and (not themes or t.id in themes)]


def split_id(sid: str) -> tuple[str, str]:
    tower, _, theme = sid.partition(":")
    return tower, theme


def is_valid(sid: str) -> bool:
    """Un skin de caisse valide (les skins de prestige ne sont jamais « possédés » en stock)."""
    tower, theme = split_id(sid)
    t = THEME_BY_ID.get(theme)
    return t is not None and not t.prestige and tower in {k.value for k in cfg.TowerKind}


def theme_animated(theme_id: str | None) -> bool:
    t = THEME_BY_ID.get(theme_id or "")
    return bool(t and t.animated)


# Tours qui ne tuent pas elles-mêmes : leur prestige compte des ASSISTANCES (voir game._on_kill).
ASSIST_TOWERS: frozenset[str] = frozenset({"beacon", "nexus"})


def prestige_unit(tower: str) -> str:
    return "assists" if tower in ASSIST_TOWERS else "kills"


def prestige_tier(theme_id: str) -> int:
    """Kills requis pour un thème de prestige (0 sinon)."""
    t = THEME_BY_ID.get(theme_id)
    return t.prestige if t is not None else 0


def anim_phase() -> int:
    """Image courante d'un thème animé (horloge murale : tous les skins restent synchrones)."""
    return (pygame.time.get_ticks() // ANIM_MS) % ANIM_PHASES


# =============================================================================
# Recoloration des sprites
# =============================================================================


def _ramp_color(ramp: tuple[Color, ...], t: float) -> Color:
    t = 0.0 if t < 0.0 else 1.0 if t > 1.0 else t
    pos = t * (len(ramp) - 1)
    i = min(int(pos), len(ramp) - 2)
    f = pos - i
    a, b = ramp[i], ramp[i + 1]
    return (int(a[0] + (b[0] - a[0]) * f), int(a[1] + (b[1] - a[1]) * f),
            int(a[2] + (b[2] - a[2]) * f))


_FLICKER = (0.0, 0.10, -0.04, 0.20, 0.0, -0.10, 0.14, 0.0)         # éclairs de Stormcall
_GLITCH_OFFSET = (0, 0, 1, 0, 2, 0, 0, 1)                           # décalage des canaux


def _hsv(h: float, s: float, v: float) -> tuple[int, int, int]:
    r, g, b = colorsys.hsv_to_rgb(h % 1.0, max(0.0, min(1.0, s)), max(0.0, min(1.0, v)))
    return int(r * 255), int(g * 255), int(b * 255)


def recolor(src: pygame.Surface, theme_id: str, phase: int = 0) -> pygame.Surface:
    """Copie recolorée de `src` selon le thème (la transparence est conservée).

    Palette : la luminance de chaque pixel choisit une couleur dans la rampe du thème, mélangée
    à l'original (`strength`) pour garder les détails. Animations (une image par `phase`) :
    hue (arc-en-ciel selon la luminance), aurora (verts/bleus/violets qui ondulent), pulse
    (respiration lente), flicker (éclairs), sweep (reflet qui traverse), chroma (reflet
    holographique irisé), nebula (poussière + étoiles qui scintillent), glitch (canaux décalés,
    lignes qui sautent). Calculé une fois par (sprite, thème, phase), puis mis en cache.
    """
    theme = THEME_BY_ID.get(theme_id)
    out = src.copy()
    if theme is None:
        return out
    w, h = out.get_size()
    n = ANIM_PHASES
    ph = phase % n
    ang = 2.0 * math.pi * ph / n
    anim = theme.anim
    ramp = theme.ramp

    def lum_at(px: int, py: int) -> float:
        px = 0 if px < 0 else w - 1 if px >= w else px
        r_, g_, b_, a_ = src.get_at((px, py))
        return (0.299 * r_ + 0.587 * g_ + 0.114 * b_) / 255.0 if a_ else 0.0

    for y in range(h):
        for x in range(w):
            r, g, b, a = src.get_at((x, y))
            if a == 0:
                continue
            lum = (0.299 * r + 0.587 * g + 0.114 * b) / 255.0
            if anim == "hue":
                tr, tg, tb = _hsv(lum * 0.85 + ph / n, 0.72, 0.30 + 0.70 * lum ** 0.8)
            elif anim == "aurora":
                wave = 0.5 + 0.5 * math.sin(ang + lum * 4.0 + x * 0.12)
                tr, tg, tb = _hsv(0.30 + 0.32 * wave, 0.62, 0.28 + 0.72 * lum ** 0.85)
            elif anim == "glitch":
                off = _GLITCH_OFFSET[ph]
                row = 2 if (ph % 4 == 3 and 10 <= y < 14) else 0           # rangée qui saute
                lr, lb = lum_at(x - off + row, y), lum_at(x + off + row, y)
                base = _ramp_color(ramp, lum)
                tr = int(base[0] * 0.5 + 255 * min(1.0, lr * 1.2) * 0.5)
                tg = base[1]
                tb = int(base[2] * 0.5 + 255 * min(1.0, lb * 1.2) * 0.5)
                if (y + ph) % 6 == 0:                                        # ligne de balayage
                    tr, tg, tb = int(tr * 0.7), int(tg * 0.7), int(tb * 0.7)
            else:
                t = lum
                if anim == "pulse":
                    t += 0.15 * math.sin(ang)
                elif anim == "flicker":
                    t += _FLICKER[ph]
                tr, tg, tb = _ramp_color(ramp, t)
                if anim in ("sweep", "chroma"):                              # reflet diagonal
                    pos = (x + y) / float(w + h - 2)
                    d = abs(pos - (ph / n * 1.5 - 0.25))
                    if d < 0.14:
                        k = (1.0 - d / 0.14) * 0.7
                        if anim == "chroma":
                            br, bg, bb = _hsv(pos * 2.0 + ph / n, 0.8, 1.0)
                        else:
                            br = bg = bb = 255
                        tr, tg, tb = (int(tr + (br - tr) * k), int(tg + (bg - tg) * k),
                                      int(tb + (bb - tb) * k))
                elif anim == "nebula":
                    if lum > 0.25 and (x * 7 + y * 13 + ph * 5) % 53 == 0:   # étoile qui scintille
                        tr, tg, tb = 255, 255, 255
                    else:
                        wave = 0.5 + 0.5 * math.sin(ang + x * 0.35 - y * 0.25)
                        tr, tg, tb = (int(tr + (90 - tr) * 0.25 * wave), tg,
                                      int(tb + (255 - tb) * 0.3 * wave))
            k = theme.strength
            out.set_at((x, y), (int(r + (tr - r) * k), int(g + (tg - g) * k),
                                int(b + (tb - b) * k), a))
    return out


# =============================================================================
# Caisses et pitié
# =============================================================================


@dataclass(frozen=True, slots=True)
class CrateDef:
    id: str
    name: str
    price: int
    weights: tuple[int, ...]                 # pour 1000, un par rareté (COMMON..EXOTIC)
    pity: tuple[tuple[Rarity, int], ...]     # (rareté ou mieux, garantie toutes les N ouvertures)
    blurb: str
    color: Color
    themes: tuple[str, ...] = ()             # vide = tous les thèmes de caisse
    special: bool = False                    # caisse thématique (onglet « Special »)

    def odds(self, rarity: Rarity) -> float:
        return self.weights[int(rarity)] / sum(self.weights)

    def theme_names(self) -> str:
        if not self.themes:
            return "All finishes"
        return ", ".join(THEME_BY_ID[t].name for t in self.themes)


CRATES: dict[str, CrateDef] = {c.id: c for c in (
    CrateDef("oak", "Oak Crate", 120, (600, 280, 90, 25, 5, 0, 0),
             ((Rarity.RARE, 12), (Rarity.EPIC, 50), (Rarity.LEGENDARY, 150)),
             "Plain timber. Mostly everyday finishes.", (176, 130, 80)),
    CrateDef("iron", "Iron Crate", 320, (300, 330, 240, 100, 25, 5, 0),
             ((Rarity.RARE, 6), (Rarity.EPIC, 20), (Rarity.LEGENDARY, 60), (Rarity.MYTHIC, 200)),
             "Riveted and heavy. Rare finds are common.", (150, 158, 176)),
    CrateDef("royal", "Royal Crate", 800, (0, 120, 370, 300, 160, 45, 5),
             ((Rarity.EPIC, 5), (Rarity.LEGENDARY, 18), (Rarity.MYTHIC, 45), (Rarity.EXOTIC, 120)),
             "Gilded vault. Holds every finish, Exotics included.", (232, 184, 72)),
    CrateDef("elemental", "Elemental Crate", 450, (0, 0, 520, 380, 100, 0, 0),
             ((Rarity.EPIC, 4), (Rarity.LEGENDARY, 30)),
             "Frost, fire, storm and sun. Always Rare or better.", (230, 120, 60),
             ("frost", "tide", "ember", "stormcall", "magma", "solar"), True),
    CrateDef("arcane", "Arcane Crate", 600, (0, 0, 250, 300, 280, 170, 0),
             ((Rarity.LEGENDARY, 8), (Rarity.MYTHIC, 35)),
             "Mystic finishes. Mythics are within reach.", (160, 110, 230),
             ("verdigris", "amethyst", "aurora", "obsidian", "void", "nebula"), True),
    CrateDef("prism", "Prism Vault", 1500, (0, 0, 0, 0, 520, 400, 80),
             ((Rarity.MYTHIC, 4), (Rarity.EXOTIC, 25)),
             "Only the finest. Legendary at worst.", (96, 236, 226),
             ("gilded", "aurora", "solar", "void", "nebula", "bloodmoon", "prismatic", "glitch",
              "chroma"), True),
)}
TEN_PULL_DISCOUNT = 0.10          # x10 : 10 % de remise


def pull_price(crate: CrateDef, count: int) -> int:
    total = crate.price * count
    return int(total * (1.0 - TEN_PULL_DISCOUNT)) if count >= 10 else total


@dataclass(slots=True)
class Pull:
    """Résultat d'une ouverture."""
    skin: str
    rarity: Rarity
    new: bool
    refund: int = 0
    pity_hit: bool = False          # la pitié a relevé la rareté


@dataclass(slots=True)
class Wardrobe:
    """Collection du joueur (sauvegardée)."""
    crowns: int = 0
    owned: set[str] = field(default_factory=set)
    equipped: dict[str, str] = field(default_factory=dict)      # tour -> thème
    pity: dict[str, dict[str, int]] = field(default_factory=dict)
    opened: int = 0
    earned: int = 0
    history: list[str] = field(default_factory=list)
    tower_kills: dict[str, int] = field(default_factory=dict)   # kills cumulés par tour
    tickets: dict[str, int] = field(default_factory=dict)       # tickets de caisse offerts
    best_pull: int = 0                                          # plus haute rareté tirée

    # ---- collection ----------------------------------------------------------
    def owns(self, tower: str, theme: str) -> bool:
        if theme == CLASSIC:
            return True
        need = prestige_tier(theme)
        if need:                                   # prestige : débloqué par les kills de la tour
            return self.tower_kills.get(tower, 0) >= need
        return skin_id(tower, theme) in self.owned

    def kills(self, tower: str) -> int:
        return self.tower_kills.get(tower, 0)

    def add_kills(self, gained: dict[str, int]) -> list[tuple[str, str]]:
        """Ajoute les kills d'une partie ; renvoie les paliers de prestige franchis."""
        unlocked: list[tuple[str, str]] = []
        valid = {k.value for k in cfg.TowerKind}
        for tower, n in gained.items():
            if tower not in valid or n <= 0:
                continue
            before = self.tower_kills.get(tower, 0)
            after = min(before + int(n), 10**9)
            self.tower_kills[tower] = after
            for t in PRESTIGE_THEMES:
                if before < t.prestige <= after:
                    unlocked.append((tower, t.id))
        return unlocked

    def equip(self, tower: str, theme: str) -> bool:
        if tower not in {k.value for k in cfg.TowerKind} or not self.owns(tower, theme):
            return False
        if theme == CLASSIC:
            self.equipped.pop(tower, None)
        elif theme in THEME_BY_ID:
            self.equipped[tower] = theme
        else:
            return False
        return True

    def owned_count(self, tower: str | None = None) -> int:
        if tower is None:
            return len(self.owned)
        return sum(1 for s in self.owned if split_id(s)[0] == tower)

    def pity_count(self, crate_id: str, rarity: Rarity) -> int:
        return self.pity.get(crate_id, {}).get(str(int(rarity)), 0)

    # ---- économie --------------------------------------------------------------
    def can_afford(self, crate: CrateDef, count: int) -> bool:
        return self.crowns >= pull_price(crate, count)

    def open_crate(self, crate_id: str, count: int, rng: random.Random,
                   ticket: bool = False) -> list[Pull]:
        """Ouvre `count` caisses : payées en couronnes, ou avec des tickets (ticket=True).
        Liste vide si le solde / le stock de tickets est insuffisant."""
        crate = CRATES.get(crate_id)
        if crate is None or count < 1:
            return []
        if ticket:
            if self.tickets.get(crate_id, 0) < count:
                return []
            self.tickets[crate_id] -= count
        else:
            if not self.can_afford(crate, count):
                return []
            self.crowns -= pull_price(crate, count)
        pulls = [self._open_one(crate, rng) for _ in range(count)]
        self.best_pull = max([self.best_pull] + [int(p.rarity) for p in pulls])
        return pulls

    def _open_one(self, crate: CrateDef, rng: random.Random) -> Pull:
        rarity = _roll_rarity(crate, rng)
        counters = self.pity.setdefault(crate.id, {})
        forced: Rarity | None = None
        for rar, every in crate.pity:                        # le palier le plus haut gagne
            if counters.get(str(int(rar)), 0) + 1 >= every and (forced is None or rar > forced):
                forced = rar
        pity_hit = forced is not None and rarity < forced
        if pity_hit:
            rarity = forced                                   # type: ignore[assignment]
        for rar, _ in crate.pity:                             # mise à jour des compteurs
            key = str(int(rar))
            counters[key] = 0 if rarity >= rar else counters.get(key, 0) + 1

        sid = _pick_skin(rarity, self.owned, rng, crate.themes)
        new = sid not in self.owned
        refund = 0
        if new:
            self.owned.add(sid)
        else:
            refund = DUPLICATE_REFUND[rarity]
            self.crowns += refund
        self.opened += 1
        self.history.append(sid)
        del self.history[:-40]
        return Pull(sid, rarity, new, refund, pity_hit)

    # ---- (dé)sérialisation tolérante ---------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return {"crowns": self.crowns, "owned": sorted(self.owned),
                "equipped": dict(self.equipped), "pity": self.pity, "opened": self.opened,
                "earned": self.earned, "history": list(self.history),
                "tower_kills": dict(self.tower_kills), "tickets": dict(self.tickets),
                "best_pull": self.best_pull}

    @classmethod
    def from_dict(cls, raw: Any) -> "Wardrobe":
        w = cls()
        if not isinstance(raw, dict):
            return w

        def as_int(v: Any, lo: int = 0, hi: int = 10**9) -> int:
            try:
                return max(lo, min(hi, int(v)))
            except (TypeError, ValueError):
                return lo

        w.crowns = as_int(raw.get("crowns"))
        w.opened = as_int(raw.get("opened"))
        w.earned = as_int(raw.get("earned"))
        owned = raw.get("owned", [])
        if isinstance(owned, list):
            w.owned = {s for s in owned if isinstance(s, str) and is_valid(s)}
        tk = raw.get("tower_kills", {})
        if isinstance(tk, dict):
            valid = {k.value for k in cfg.TowerKind}
            w.tower_kills = {k: as_int(v) for k, v in tk.items() if k in valid}
        tk2 = raw.get("tickets", {})
        if isinstance(tk2, dict):
            w.tickets = {k: as_int(v, 0, 10_000) for k, v in tk2.items() if k in CRATES}
        w.best_pull = as_int(raw.get("best_pull"), 0, int(Rarity.EXOTIC))
        eq = raw.get("equipped", {})
        if isinstance(eq, dict):
            for tower, theme in eq.items():
                if isinstance(tower, str) and isinstance(theme, str):
                    w.equip(tower, theme)
        pity = raw.get("pity", {})
        if isinstance(pity, dict):
            for cid, counters in pity.items():
                if cid in CRATES and isinstance(counters, dict):
                    w.pity[cid] = {str(k): as_int(v, 0, 10_000) for k, v in counters.items()
                                   if str(k).isdigit() and 0 <= int(k) <= int(Rarity.EXOTIC)}
        hist = raw.get("history", [])
        if isinstance(hist, list):
            w.history = [s for s in hist if isinstance(s, str) and is_valid(s)][-40:]
        return w


def _roll_rarity(crate: CrateDef, rng: random.Random) -> Rarity:
    total = sum(crate.weights)
    x = rng.random() * total
    acc = 0.0
    for rar, wgt in zip(Rarity, crate.weights):
        acc += wgt
        if x < acc and wgt > 0:
            return rar
    return max(r for r, wgt in zip(Rarity, crate.weights) if wgt > 0)


_UNOWNED_WEIGHT = 4          # un skin que l'on n'a pas encore est 4 fois plus probable


def _pick_skin(rarity: Rarity, owned: set[str], rng: random.Random,
               themes: tuple[str, ...] = ()) -> str:
    candidates = pool(rarity, themes)
    weights = [1 if s in owned else _UNOWNED_WEIGHT for s in candidates]
    return rng.choices(candidates, weights=weights, k=1)[0]


# =============================================================================
# Gains de fin de partie
# =============================================================================


def run_crowns(waves_cleared: int, victory: bool, stars: int, kills: int,
               reward_mult: float, infinite: bool = False) -> int:
    """Couronnes gagnées : toute partie rapporte, même une défaite précoce (minimum 8)."""
    waves = max(0, waves_cleared)
    if waves > 40:                                     # au-delà de 40 vagues : gains dégressifs
        waves = 40 + (waves - 40) // 2
    base = 8 + 4 * waves + max(0, kills) // 60
    if victory and not infinite:
        base += 50 + 15 * max(0, stars)
    return max(8, int(base * max(0.25, reward_mult)))
