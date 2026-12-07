"""events.py - Événements saisonniers : calendrier, contenu, progression, récompenses.

Architecture (ajouter un événement = ajouter un `EventDef` à EVENTS)
--------------------------------------------------------------------
Un `EventDef` regroupe tout ce qu'un événement apporte et réutilise les systèmes existants :

    dates        start / end (mois, jour) : fenêtre annuelle, bornes incluses
    carte        `map_id` + `build_map()` : un LevelDef ordinaire (map.py), enregistré à la demande
    biome        BiomeDef (sol, remparts, route, accessoires) lu par map.py / scenery.py
    ennemis      EnemyKind exclusifs (leurs EnemyDef sont dans config.py) + boss
    vagues       `wave_table()` : WaveDef ordinaires, jouées par WaveManager
    skins        3 thèmes exclusifs (skins.Theme) déblocables via la piste de récompenses
    récompenses  `EventReward` par palier de points (couronnes, XP, tickets de caisse, skin)
    ambiance     `ambient` (ambient.py) + `music` (audio.MusicTrack synthétisée)

Dates : tout passe par gameclock (date locale du PC + garde-fou contre les retours en arrière).
Hors période, rien n'est accessible, mais tout le contenu reste dans le projet. Les sprites
d'événement ne sont chargés (par sprites.py) qu'à la première apparition d'un ennemi.

Progression : points gagnés en jouant la carte de l'événement, un compteur par (événement,
année) : les récompenses sont à usage unique, relancer le jeu ou changer l'horloge ne les rejoue
pas. Les skins obtenus restent au joueur après la fin de l'événement.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any, Callable

import config as cfg
import gameclock
import skins
from config import (BiomeDef, EnemyKind, SpawnGroup, WaveDef, WaveTag)

Color = tuple[int, int, int]


# =============================================================================
# Définitions
# =============================================================================


@dataclass(frozen=True, slots=True)
class EventReward:
    points: int
    crowns: int = 0
    xp: int = 0
    ticket: str = ""          # id de caisse offerte
    skin: str = ""            # id d'un thème d'événement, offert pour TOUTES les tours
    label: str = ""


@dataclass(frozen=True, slots=True)
class EventDef:
    id: str
    name: str
    tagline: str
    start: tuple[int, int]            # (mois, jour) inclus
    end: tuple[int, int]              # (mois, jour) inclus
    map_id: int                       # id de carte (hors campagne : >= 100)
    map_name: str
    map_desc: str
    base_level: int                   # niveau de campagne dont on reprend les modificateurs
    biome: BiomeDef
    ambient: str                      # "fireflies" | "snow" | "sun"
    music: str                        # valeur d'audio.MusicTrack
    accent: Color
    enemies: tuple[EnemyKind, ...]    # ennemis exclusifs (hors boss)
    boss: EnemyKind
    fillers: tuple[EnemyKind, ...]    # ennemis de campagne mêlés aux vagues
    themes: tuple[skins.Theme, ...]   # skins exclusifs (paliers 3, 6 et 10)
    rewards: tuple[EventReward, ...]
    build_map: Callable[[], Any]      # -> map.LevelDef (import paresseux de map.py)
    total_waves: int = 20
    hp_mult: float = 1.0

    def window(self, year: int) -> tuple[datetime, datetime]:
        """[début, fin[ de la fenêtre de l'année `year` (fin = lendemain du dernier jour, 00:00)."""
        s = datetime(year, self.start[0], self.start[1])
        e = datetime(year, self.end[0], self.end[1]) + timedelta(days=1)
        return s, e


def _tiers(skin_ids: tuple[str, str, str], crate_a: str = "oak", crate_b: str = "iron",
           crate_c: str = "royal") -> tuple[EventReward, ...]:
    """Piste de 10 paliers commune (les trois skins tombent aux paliers 3, 6 et 10)."""
    a, b, c = skin_ids
    return (
        EventReward(40, crowns=50, label="50 crowns"),
        EventReward(100, crowns=40, ticket=crate_a, label="Oak ticket"),
        EventReward(180, skin=a, label="Exclusive skin"),
        EventReward(280, crowns=100, xp=100, label="100 crowns"),
        EventReward(420, ticket=crate_b, label="Iron ticket"),
        EventReward(600, skin=b, label="Exclusive skin"),
        EventReward(820, crowns=200, label="200 crowns"),
        EventReward(1080, ticket=crate_c, label="Royal ticket"),
        EventReward(1400, crowns=300, xp=300, label="300 crowns"),
        EventReward(1800, crowns=500, skin=c, label="Legendary skin + crowns"),
    )


# ---- skins exclusifs ----------------------------------------------------------------------
def _theme(id_: str, name: str, rarity: skins.Rarity, ramp: tuple[Color, ...], anim: str,
           event: str, blurb: str, strength: float = 0.93) -> skins.Theme:
    return skins.Theme(id_, name, rarity, ramp, strength, anim, 0, event, blurb)


_R = skins.Rarity
_HW_THEMES = (
    _theme("hw_pumpkin", "Jack-o'-Lantern", _R.RARE,
           ((24, 8, 2), (120, 44, 6), (236, 120, 24), (255, 214, 120)), "pulse", "halloween",
           "Carved, lit, and quietly grinning."),
    _theme("hw_spectral", "Spectral", _R.EPIC,
           ((6, 16, 18), (24, 90, 84), (110, 220, 180), (230, 255, 240)), "flicker", "halloween",
           "Cold ghost-light that never holds still."),
    _theme("hw_reaper", "Reaper's Mark", _R.LEGENDARY,
           ((8, 2, 16), (60, 16, 90), (150, 60, 200), (255, 160, 60)), "nebula", "halloween",
           "Stars from a sky that is not ours."),
)
_XM_THEMES = (
    _theme("xm_candy", "Candy Cane", _R.RARE,
           ((120, 10, 24), (200, 30, 50), (250, 240, 240), (255, 255, 255)), "sweep", "christmas",
           "Peppermint stripes, hard as iron."),
    _theme("xm_evergreen", "Evergreen", _R.EPIC,
           ((6, 30, 16), (20, 100, 50), (210, 170, 50), (255, 240, 170)), "pulse", "christmas",
           "Fairy lights twinkling on dark boughs."),
    _theme("xm_snowglobe", "Snowglobe", _R.LEGENDARY,
           ((20, 40, 90), (80, 140, 220), (200, 230, 255), (255, 255, 255)), "nebula",
           "christmas", "Shake it and the whole keep snows."),
)
_SU_THEMES = (
    _theme("su_tropic", "Tropical", _R.RARE,
           ((10, 50, 60), (20, 150, 150), (250, 200, 70), (255, 250, 200)), "sweep", "summer",
           "Lagoon water and mango light."),
    _theme("su_sunset", "Sunset", _R.EPIC,
           ((60, 10, 60), (200, 50, 90), (255, 140, 60), (255, 230, 150)), "pulse", "summer",
           "The last hour of the longest day."),
    _theme("su_lagoon", "Deep Lagoon", _R.LEGENDARY, (), "aurora", "summer",
           "Bioluminescence under a warm night."),
)
for _t in _HW_THEMES + _XM_THEMES + _SU_THEMES:
    skins.register_theme(_t)


# ---- biomes (sol, remparts, route, accessoires : voir scenery.py) -------------------------
_BIOME_HW = BiomeDef("halloween", "Haunted Graveyard", (30, 26, 38), (35, 30, 44), (44, 36, 50),
                     (96, 92, 104), (150, 146, 160), (20, 18, 26),
                     (92, 70, 56), (60, 44, 36), (132, 100, 70),
                     (74, 62, 90), (60, 48, 70), (236, 132, 40),
                     ("deadtree", "grave", "pumpkin", "grave", "deadtree", "pumpkin"))
_BIOME_XM = BiomeDef("christmas", "Frozen Village", (122, 140, 164), (130, 148, 172),
                     (140, 156, 180), (176, 52, 60), (240, 214, 96), (80, 24, 30),
                     (178, 170, 162), (132, 126, 122), (232, 228, 224),
                     (214, 226, 242), (30, 92, 60), (230, 60, 60),
                     ("xtree", "xtree", "snowman", "gifts", "lamp", "xtree"))
_BIOME_SU = BiomeDef("summer", "Sunset Cove", (196, 168, 112), (204, 176, 120), (182, 154, 102),
                     (112, 94, 78), (172, 150, 122), (70, 56, 44),
                     (150, 112, 76), (110, 82, 54), (196, 154, 106),
                     (226, 204, 154), (50, 130, 70), (240, 90, 80),
                     ("palm", "parasol", "palm", "shell", "rock", "palm"))


# ---- cartes (LevelDef ordinaires, créés à la demande pour ne pas importer map.py ici) ------
def _map_halloween():
    import map as M
    return M.LevelDef(
        101, "Haunted Graveyard", "A spiral into the crypt. Tombstones block the way.", False,
        spawns=((0, 2),), base=(12, 8),
        routes=(M._rt(0, (0, 2), (21, 2), (21, 15), (3, 15), (3, 5), (18, 5), (18, 12),
                      (6, 12), (6, 8), (12, 8)),),
        walls=((8, 3), (9, 3), (14, 3), (15, 3), (12, 10), (13, 10), (9, 13), (10, 13),
               (15, 13), (16, 13), (22, 8), (22, 9), (1, 9), (1, 10), (11, 6), (12, 6)))


def _map_christmas():
    import map as M
    return M.LevelDef(
        102, "Frozen Village", "Two roads merge before the gates. Hold the junction.", False,
        spawns=((0, 3), (0, 15)), base=(24, 9),
        routes=(M._rt(0, (0, 3), (12, 3), (12, 9), (24, 9)),
                M._rt(1, (0, 15), (12, 15), (12, 9), (24, 9))),
        walls=((5, 8), (5, 9), (5, 10), (18, 5), (19, 5), (18, 13), (19, 13), (8, 6), (8, 12),
               (16, 7), (16, 11), (22, 3), (22, 15), (3, 6), (3, 12)))


def _map_summer():
    import map as M
    return M.LevelDef(
        103, "Sunset Cove", "A lazy S-bend along the shore. Shells and rocks cut sight lines.",
        False, spawns=((0, 8),), base=(24, 8),
        routes=(M._rt(0, (0, 8), (6, 8), (6, 3), (14, 3), (14, 13), (20, 13), (20, 8),
                      (24, 8)),),
        walls=((9, 6), (10, 6), (9, 7), (10, 7), (17, 6), (18, 6), (17, 10), (18, 10), (3, 12),
               (4, 12), (3, 13), (10, 14), (11, 14), (22, 4), (22, 5), (8, 11), (12, 9), (12, 10)))


# ---- vagues ----------------------------------------------------------------------------------
def _wave_table(ev: "EventDef") -> dict[int, WaveDef]:
    """20 vagues : ennemis de campagne en toile de fond, ennemis exclusifs de plus en plus
    présents, boss aux vagues 10 et 20 (le second escorté)."""
    out: dict[int, WaveDef] = {}
    ex, fill = ev.enemies, ev.fillers
    for n in range(1, ev.total_waves + 1):
        if n % 10 == 0:
            groups = (SpawnGroup(ev.boss, 1, 1.0),
                      SpawnGroup(ex[0], 4 + n // 2, 1.0, 5.0),
                      SpawnGroup(ex[1], 3 + n // 3, 1.2, 9.0),
                      SpawnGroup(fill[n % len(fill)], 8 + n, 0.7, 12.0))
            tag = WaveTag.BOSS
        else:
            c = 6 + int(n * 1.6)
            groups = [SpawnGroup(fill[n % len(fill)], c, max(0.35, 1.2 - 0.03 * n))]
            if n >= 3:
                groups.append(SpawnGroup(ex[(n // 2) % len(ex)], max(2, n // 2),
                                         max(0.5, 1.6 - 0.04 * n), 3.0))
            if n >= 6:
                groups.append(SpawnGroup(ex[(n + 1) % len(ex)], 3 + n // 3, 1.2, 6.0))
            groups = tuple(groups)
            tag = (WaveTag.AIR if all(cfg.ENEMIES[g.kind].flying for g in groups)
                   else WaveTag.NORMAL)
        out[n] = WaveDef(n, f"{ev.name} {n}", tag, groups)
    return out


_WAVE_CACHE: dict[str, dict[int, WaveDef]] = {}


def wave_table(ev: EventDef) -> dict[int, WaveDef]:
    if ev.id not in _WAVE_CACHE:
        _WAVE_CACHE[ev.id] = _wave_table(ev)
    return _WAVE_CACHE[ev.id]


EK = EnemyKind
EVENTS: tuple[EventDef, ...] = (
    EventDef("halloween", "Halloween", "The dead walk. The keep must not fall.", (10, 1), (10, 31),
             101, "Haunted Graveyard", "A spiral into the crypt.", 3, _BIOME_HW, "fireflies",
             "event_halloween", (236, 132, 40),
             (EK.HW_BAT, EK.HW_PUMPKIN, EK.HW_WITCH), EK.HW_HORSEMAN,
             (EK.DRONE, EK.ARMORED, EK.GHOST, EK.SPRINTER, EK.REGEN),
             _HW_THEMES, _tiers(tuple(t.id for t in _HW_THEMES)), _map_halloween, 20, 1.15),
    EventDef("christmas", "Christmas", "Snow on the ramparts. Something stirs in the forest.",
             (12, 1), (12, 31), 102, "Frozen Village", "Two roads, one gate.", 6, _BIOME_XM,
             "snow", "event_christmas", (96, 214, 130),
             (EK.XM_ELF, EK.XM_SNOWMAN, EK.XM_REINDEER), EK.XM_KRAMPUS,
             (EK.DRONE, EK.SPRINTER, EK.ARMORED, EK.HUNTER, EK.SENTINEL),
             _XM_THEMES, _tiers(tuple(t.id for t in _XM_THEMES)), _map_christmas, 20, 1.15),
    EventDef("summer", "Summer", "Sun, sand, and something rising from the surf.",
             (7, 1), (8, 31), 103, "Sunset Cove", "A lazy S-bend along the shore.", 2, _BIOME_SU,
             "sun", "event_summer", (255, 190, 70),
             (EK.SU_CRAB, EK.SU_JELLY, EK.SU_GULL), EK.SU_KRAKEN,
             (EK.DRONE, EK.COLOSSUS, EK.WISP, EK.SWARM, EK.ARMORED),
             _SU_THEMES, _tiers(tuple(t.id for t in _SU_THEMES)), _map_summer, 20, 1.1),
)
EVENT_BY_ID: dict[str, EventDef] = {e.id: e for e in EVENTS}
EVENT_BY_MAP: dict[int, EventDef] = {e.map_id: e for e in EVENTS}


def register_maps() -> None:
    """Enregistre cartes et biomes d'événement dans map.py / config (idempotent)."""
    import map as M
    for ev in EVENTS:
        if ev.map_id not in M.LEVEL_BY_ID:
            M.LEVEL_BY_ID[ev.map_id] = ev.build_map()
        cfg.BIOMES.setdefault(ev.biome.id, ev.biome)
        cfg.EXTRA_LEVEL_BIOME[ev.map_id] = ev.biome.id


# =============================================================================
# Calendrier
# =============================================================================


def active_event(now: datetime | None = None) -> EventDef | None:
    """Événement en cours (fenêtre annuelle), None sinon."""
    now = now or gameclock.now()
    for ev in EVENTS:
        s, e = ev.window(now.year)
        if s <= now < e:
            return ev
    return None


def is_available(ev: EventDef | None = None) -> bool:
    """Jouable maintenant : fenêtre ouverte ET horloge cohérente (voir gameclock)."""
    cur = active_event()
    return cur is not None and (ev is None or ev.id == cur.id) and gameclock.CLOCK.is_trusted()


def seconds_left(ev: EventDef, now: datetime | None = None) -> int:
    now = now or gameclock.now()
    _, e = ev.window(now.year)
    return max(0, int((e - now).total_seconds()))


def next_event(now: datetime | None = None) -> tuple[EventDef, datetime]:
    """Prochain événement à venir (ou en cours) et sa date de début."""
    now = now or gameclock.now()
    best: tuple[EventDef, datetime] | None = None
    for ev in EVENTS:
        for year in (now.year, now.year + 1):
            s, e = ev.window(year)
            if e > now and (best is None or s < best[1]):
                best = (ev, s)
                break
    assert best is not None
    return best


def fmt_span(seconds: int) -> str:
    d, r = divmod(max(0, seconds), 86400)
    h, r = divmod(r, 3600)
    m = r // 60
    return f"{d}d {h:02d}h" if d else f"{h:02d}h {m:02d}m"


# =============================================================================
# Progression (sauvegardée)
# =============================================================================


@dataclass(slots=True)
class EventProgress:
    points: int = 0
    claimed: list[int] = field(default_factory=list)      # indices de paliers déjà versés
    runs: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {"points": self.points, "claimed": list(self.claimed), "runs": self.runs}

    @classmethod
    def from_dict(cls, raw: Any, max_tiers: int = 64) -> "EventProgress":
        if not isinstance(raw, dict):
            return cls()

        def as_int(v: Any) -> int:
            try:
                return max(0, min(10**7, int(v)))
            except (TypeError, ValueError):
                return 0

        cl = raw.get("claimed", [])
        claimed = sorted({int(i) for i in cl if isinstance(i, int) and 0 <= i < max_tiers}) \
            if isinstance(cl, list) else []
        return cls(as_int(raw.get("points")), claimed, as_int(raw.get("runs")))


def progress_key(ev: EventDef, year: int) -> str:
    return f"{ev.id}:{year}"


def run_points(waves_cleared: int, kills: int, victory: bool) -> int:
    """Points d'événement d'une partie : toute partie compte, la victoire rapporte plus."""
    return max(0, waves_cleared) * 3 + max(0, kills) // 15 + (40 if victory else 0)


def apply_run(save: Any, ev: EventDef, waves_cleared: int, kills: int, victory: bool,
              now: datetime | None = None) -> tuple[int, list[EventReward]]:
    """Ajoute les points d'une partie d'événement et verse les paliers franchis.

    `save` : SaveData (duck-typing : .events, .wardrobe, .xp, .stats.counters).
    Renvoie (points gagnés, récompenses versées). 0 point hors fenêtre / horloge incohérente.
    """
    now = now or gameclock.now()
    if not is_available(ev):
        return 0, []
    gained = run_points(waves_cleared, kills, victory)
    prog = save.events.setdefault(progress_key(ev, now.year), EventProgress())
    prog.points += gained
    prog.runs += 1
    c = save.stats.counters
    c[f"event_{ev.id}_points"] = c.get(f"event_{ev.id}_points", 0) + gained
    granted: list[EventReward] = []
    for i, rw in enumerate(ev.rewards):
        if prog.points >= rw.points and i not in prog.claimed:
            prog.claimed.append(i)
            save.wardrobe.crowns += rw.crowns
            save.wardrobe.earned += rw.crowns
            save.xp += rw.xp
            if rw.ticket:
                save.wardrobe.tickets[rw.ticket] = save.wardrobe.tickets.get(rw.ticket, 0) + 1
            if rw.skin:
                for k in cfg.TowerKind:
                    save.wardrobe.owned.add(skins.skin_id(k.value, rw.skin))
            granted.append(rw)
    return gained, granted
