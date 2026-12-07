"""config.py - LASTKEEP : toutes les constantes et statistiques d'équilibrage.

Règle d'or : AUCUN chiffre d'équilibrage ailleurs que dans ce fichier.
Ce module n'importe pas pygame (les touches sont des noms de chaînes que
game.py convertit avec pygame.key.key_code), il peut donc être lancé seul :

    python config.py        -> valide la configuration et affiche un rapport d'équilibrage

CONTRAT DES CLÉS `extra` DES TOURS (lues par towers.py / projectiles.py)
------------------------------------------------------------------------
proj_speed        vitesse du projectile en px/s (absent = tir instantané)
armor_pen         part d'armure ignorée, 0..1 (dégâts physiques uniquement)
pierce            nombre de cibles supplémentaires traversées
execute_below     ratio de PV (0..1) sous lequel le bonus d'exécution s'applique
execute_mult      multiplicateur de dégâts d'exécution
spread            dispersion angulaire aléatoire en radians
splash            rayon de dégâts de zone en px
cluster_count     nombre de sous-munitions à l'impact
cluster_dmg       dégâts d'une sous-munition
cluster_radius    rayon d'explosion d'une sous-munition
cluster_spread    rayon de dispersion des sous-munitions
napalm_dps        dégâts de feu par seconde de la zone persistante
napalm_radius     rayon de la zone persistante
napalm_dur        durée de la zone persistante (s)
slow              fraction de vitesse retirée (0.4 = -40 %)
slow_dur          durée du ralentissement (s)
aura              1 = effet continu sur toutes les cibles de la portée
aura_tick         période de l'aura (s)
freeze_every      toutes les N salves, la cible est gelée
freeze_dur        durée du gel (s)
chain             nombre de rebonds de la foudre après la première cible
chain_range       distance maximale d'un rebond (px)
chain_falloff     multiplicateur de dégâts appliqué à chaque rebond
stun_dur          durée d'étourdissement (s)
burn_dps          dégâts de feu par seconde de la brûlure
burn_dur          durée de la brûlure (s)
burn_spread       rayon de propagation de la brûlure (px)
flame_aoe         rayon autour de la cible principale touché par les flammes
poison_dps        dégâts de poison par seconde ET par cumul
poison_dur        durée de chaque application (s)
poison_max_stacks cumuls maximum
armor_shred       armure retirée par cumul de poison
shred_permanent   1 = l'armure perdue ne revient pas à la fin du poison
spread_on_death   rayon de propagation du poison à la mort de la cible (px)
buff_damage       bonus de dégâts accordé aux voisines (0.15 = +15 %)
buff_rate         bonus de cadence accordé aux voisines
buff_range        bonus de portée accordé aux voisines
grants_detection  1 = les voisines détectent les ennemis invisibles
air_bonus         multiplicateur de dégâts supplémentaire contre les volants (1.0 = x2)
mark_mult         amplification des dégâts subis par la cible marquée (0.25 = +25 %)
mark_dur          durée de la marque (s)
percent_hp        part des PV MAX de la cible ajoutée aux dégâts (0.05 = +5 % des PV max)
zone_radius       rayon de la zone persistante créée à l'impact (px)
zone_dps          dégâts par seconde de la zone persistante
zone_dur          durée de la zone persistante (s)
zone_slow         ralentissement appliqué par la zone persistante (0..1)
"""
from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field
from datetime import date
from enum import Enum, StrEnum
from typing import Final, Mapping

Color = tuple[int, int, int]

# =============================================================================
# 1. ÉNUMÉRATIONS
# =============================================================================


class GameState(Enum):
    MENU = 0
    LEVEL_SELECT = 1
    PLAYING = 2
    PAUSED = 3
    VICTORY = 4
    DEFEAT = 5
    TALENTS = 6  # écran de l'arbre de talents (ajouté aux états demandés)
    BESTIARY = 7  # écran « Bestiaire » : ennemis et résistances
    ACHIEVEMENTS = 8  # écran « Succès »
    TUTORIAL = 9  # écran du tutoriel (diapositives d'introduction)
    CODEX = 10  # écran « Codex des tours » : rôles, spécialisations et synergies
    ARMORY = 11  # écran « Armurerie » : caisses, skins de tours, collection
    DAILY = 12  # écran « Récompense quotidienne » : connexion et série
    EVENT = 13  # écran « Événement saisonnier » : carte, piste de récompenses, calendrier
    MULTIPLAYER = 14  # écrans multijoueur : hub, lobby, historique, profil, invitations
    BATTLE_PASS = 15  # piste permanente de récompenses gratuites
    TRAINING = 16     # réglages du bac à sable d'entraînement
    RUN_STATS = 17    # statistiques détaillées de la dernière partie


class DamageType(StrEnum):
    PHYSICAL = "physical"
    FIRE = "fire"
    ICE = "ice"
    ELECTRIC = "electric"
    POISON = "poison"


class TowerKind(StrEnum):
    PULSE = "pulse"
    RAIL = "rail"
    MORTAR = "mortar"
    CRYO = "cryo"
    ARC = "arc"
    INFERNO = "inferno"
    NEXUS = "nexus"
    TOXIN = "toxin"
    MISSILE = "missile"      # batterie anti-aérienne (missiles guidés)
    BEACON = "beacon"        # marqueur : amplifie les dégâts subis par les cibles
    VORTEX = "vortex"        # contrôle de zone : puits ralentissant + DoT
    SEISMIC = "seismic"      # anti-tank : dégâts proportionnels aux PV + onde d'étourdissement


class EnemyKind(StrEnum):
    DRONE = "drone"
    SPRINTER = "sprinter"
    COLOSSUS = "colossus"
    WISP = "wisp"
    ARMORED = "armored"
    NULLIFIER = "nullifier"
    REGEN = "regen"
    SWARM = "swarm"
    GHOST = "ghost"
    SENTINEL = "sentinel"
    HUNTER = "hunter"
    SIPHON = "siphon"
    DIVIDER = "divider"
    BULWARK = "bulwark"          # soutien : aura de protection pour les alliés
    MENDER = "mender"            # soutien : pulsations de soin pour les alliés
    BLINKER = "blinker"          # bond téléporté + brève intangibilité
    CRUSHER = "crusher"          # tank : forte armure + régénération (faible au poison)
    STORMWING = "stormwing"      # volant rapide et insensible au gel
    BOSS_HIVE = "boss_hive"
    BOSS_AEGIS = "boss_aegis"
    BOSS_OMEGA = "boss_omega"
    BOSS_WRAITH = "boss_wraith"
    BOSS_TITAN = "boss_titan"
    BOSS_LEVIATHAN = "boss_leviathan"   # boss volant : aura de commandement
    # --- Événements saisonniers (définis ici : validate_config exige un EnemyDef par kind ;
    #     leurs sprites sont dans Sprites/events/<événement>/, chargés à la demande) ---
    HW_BAT = "hw_bat"
    HW_PUMPKIN = "hw_pumpkin"
    HW_WITCH = "hw_witch"
    HW_HORSEMAN = "hw_horseman"
    XM_ELF = "xm_elf"
    XM_SNOWMAN = "xm_snowman"
    XM_REINDEER = "xm_reindeer"
    XM_KRAMPUS = "xm_krampus"
    SU_CRAB = "su_crab"
    SU_JELLY = "su_jelly"
    SU_GULL = "su_gull"
    SU_KRAKEN = "su_kraken"


class TargetMode(StrEnum):
    FIRST = "first"
    LAST = "last"
    STRONGEST = "strongest"
    WEAKEST = "weakest"
    CLOSEST = "closest"


class AttackStyle(StrEnum):
    BULLET = "bullet"
    RAIL = "rail"
    MORTAR = "mortar"
    FROST = "frost"
    CHAIN = "chain"
    FLAME = "flame"
    BUFF = "buff"
    TOXIN = "toxin"
    MISSILE = "missile"      # projectile guidé + petite explosion à l'impact
    BEACON = "beacon"        # rayon instantané de marquage (aucun dégât direct)


class PowerKind(StrEnum):
    AIRSTRIKE = "airstrike"
    FREEZE = "freeze"
    CASH_BOOST = "cash_boost"
    TIME_WARP = "time_warp"


class Difficulty(StrEnum):
    EASY = "easy"
    NORMAL = "normal"
    HARD = "hard"
    NIGHTMARE = "nightmare"
    NIGHTMARE_PLUS = "nightmare_plus"


class WaveTag(StrEnum):
    NORMAL = "normal"
    RUSH = "rush"
    AIR = "air"
    BOSS = "boss"


class TalentBranch(StrEnum):
    ECONOMY = "economy"
    OFFENSE = "offense"
    UTILITY = "utility"


# Ordre des tours = raccourcis clavier (1..9 puis 0 / - / = pour les 12 tours).
TOWER_ORDER: Final[tuple[TowerKind, ...]] = (
    TowerKind.PULSE, TowerKind.RAIL, TowerKind.MORTAR, TowerKind.CRYO,
    TowerKind.ARC, TowerKind.INFERNO, TowerKind.NEXUS, TowerKind.TOXIN,
    TowerKind.MISSILE, TowerKind.BEACON, TowerKind.VORTEX, TowerKind.SEISMIC,
)

# Libellé du raccourci clavier de chaque tour (affiché dans la palette).
TOWER_HOTKEY: Final[dict[TowerKind, str]] = {
    k: label for k, label in zip(TOWER_ORDER, "1234567890-=")
}
TARGET_MODE_ORDER: Final[tuple[TargetMode, ...]] = (
    TargetMode.FIRST, TargetMode.LAST, TargetMode.STRONGEST,
    TargetMode.WEAKEST, TargetMode.CLOSEST,
)

# =============================================================================
# 2. AFFICHAGE, BOUCLE DE JEU, PERFORMANCE
# =============================================================================

LOGICAL_W: Final = 1280
LOGICAL_H: Final = 720
FPS: Final = 60
FIXED_DT: Final = 1.0 / 60.0          # pas de simulation fixe
MAX_FRAME_TIME: Final = 0.25          # anti « spirale de la mort »
MAX_TICKS_PER_FRAME: Final = 12
GAME_SPEEDS: Final[tuple[int, ...]] = (1, 2, 3)
GAME_NAME: Final = "LASTKEEP"
GAME_VERSION: Final = "1.0.0"
# Fenêtre : modes d'affichage et tailles 16:9 proposées (filtrées selon le bureau au lancement).
DISPLAY_MODES: Final = ("windowed", "fullscreen", "borderless")
# Serveur de présence / relais préconfiguré pour tous les joueurs (zéro réglage : « host:7777 »).
# Vide tant qu'aucun serveur n'est hébergé : voir docs/MULTIPLAYER.txt (relayserver.py, Dockerfile).
DEFAULT_SERVER: Final = ""
WINDOW_SIZES: Final = ((960, 540), (1280, 720), (1600, 900), (1920, 1080), (2560, 1440))
WINDOW_TITLE: Final = GAME_NAME

TILE: Final = 40
GRID_COLS: Final = 25
GRID_ROWS: Final = 18
MAP_W: Final = GRID_COLS * TILE       # 1000
MAP_H: Final = GRID_ROWS * TILE       # 720
SIDEBAR_W: Final = LOGICAL_W - MAP_W  # 280

SPATIAL_CELL: Final = 64              # taille des cellules du spatial hash
MAX_PARTICLES: Final = 3500
MAX_PROJECTILES: Final = 500
MAX_FLOAT_TEXTS: Final = 140
MAX_ENEMIES_ALIVE: Final = 600        # garde-fou pour le mode infini

# Touches (noms pour pygame.key.key_code)
KEYS: Final[dict[str, str]] = {
    "tower_1": "1", "tower_2": "2", "tower_3": "3", "tower_4": "4",
    "tower_5": "5", "tower_6": "6", "tower_7": "7", "tower_8": "8",
    "tower_9": "9", "tower_10": "0", "tower_11": "-", "tower_12": "=",
    "pause": "space", "upgrade": "u", "sell": "s", "speed": "f",
    "next_wave": "n", "cycle_target": "t", "cancel": "escape",
    "power_1": "q", "power_2": "w", "power_3": "e", "power_4": "r",
}

# =============================================================================
# 3. COULEURS - DIRECTION ARTISTIQUE
# =============================================================================
#
# Palette sobre : noir, blanc et gris. Les seules teintes chromatiques sont
# réservées aux états fonctionnels (bon = vert, mauvais = rouge, vie = rouge).
# L'accent principal est un argent clair pour l'interaction ; l'accent secondaire
# un gris bleuté pour la méta-progression. Aucun néon, aucun dégradé gratuit.

COL: Final[dict[str, Color]] = {
    # --- Backgrounds and terrain ---
    "bg": (20, 23, 34),
    "bg_deep": (11, 13, 21),
    "grid": (42, 47, 64),
    "path": (122, 98, 76),
    "path_edge": (176, 148, 112),
    "slot": (112, 122, 150),
    # --- UI surfaces ---
    "panel": (32, 37, 54),
    "panel_high": (48, 55, 78),
    "panel_edge": (88, 98, 130),
    # --- Typography ---
    "text": (238, 238, 242),
    "text_dim": (178, 184, 200),
    "text_mute": (124, 132, 152),
    # --- Accents and states (muted, matte) ---
    "accent": (214, 170, 96),        # warm amber: main interaction colour
    "accent_alt": (106, 164, 178),   # dusty teal: secondary / meta
    "good": (116, 172, 112),
    "bad": (198, 86, 82),
    "gold": (222, 182, 96),
    "life": (206, 100, 108),
    "white": (255, 255, 255),
}

# Fond étoilé simple : noir profond avec des points blancs de différentes tailles.
SKY_STOPS: Final[tuple[tuple[float, Color], ...]] = (
    (0.00, (9, 11, 19)),
    (1.00, (14, 17, 27)),
)

DAMAGE_COLORS: Final[dict[DamageType, Color]] = {
    DamageType.PHYSICAL: (230, 224, 212),
    DamageType.FIRE: (224, 126, 78),
    DamageType.ICE: (118, 184, 222),
    DamageType.ELECTRIC: (172, 142, 222),
    DamageType.POISON: (130, 188, 110),
}

# Terrain du champ de bataille (map.py) : herbe, pierre, remparts, route de terre.
TERRAIN: Final[dict[str, Color]] = {
    "grass": (22, 28, 40),
    "grass_alt": (26, 33, 47),
    "rubble": (31, 34, 46),
    "wall": (112, 100, 96),
    "wall_top": (166, 152, 140),
    "wall_shadow": (50, 44, 48),
    "road": (128, 102, 80),
    "road_dark": (94, 74, 58),
    "road_edge": (178, 150, 114),
}

# Biomes : un décor par niveau (couleurs du sol, des remparts, de la route et des
# accessoires). Tout est mat et désaturé, dans la même gamme que l'interface. map.py
# lit cette table ; scenery.py dessine les détails de sol et les accessoires de bordure.
@dataclass(frozen=True, slots=True)
class BiomeDef:
    id: str
    name: str
    ground: Color
    ground_alt: Color
    rubble: Color
    wall: Color
    wall_top: Color
    wall_shadow: Color
    road: Color
    road_dark: Color
    road_edge: Color
    speck: Color              # petits détails de sol (touffes, cailloux, flocons...)
    prop_a: Color             # couleur principale des accessoires de bordure
    prop_b: Color             # reflet / seconde couleur
    props: tuple[str, ...]    # accessoires tirés au sort pour la bordure


BIOMES: Final[dict[str, BiomeDef]] = {b.id: b for b in (
    BiomeDef("prairie", "Prairie", (40, 52, 40), (45, 58, 44), (54, 60, 48),
             (108, 102, 92), (154, 146, 132), (38, 38, 34),
             (138, 114, 84), (102, 82, 60), (182, 156, 114),
             (74, 98, 68), (62, 92, 58), (96, 128, 80), ("bush", "bush", "pine", "rock")),
    BiomeDef("forest", "Dark Forest", (28, 42, 36), (32, 48, 40), (40, 50, 42),
             (74, 86, 70), (112, 126, 98), (24, 32, 26),
             (116, 94, 72), (84, 68, 52), (152, 130, 98),
             (52, 78, 60), (40, 70, 52), (70, 104, 70), ("pine", "pine", "pine", "rock")),
    BiomeDef("desert", "Dunes", (92, 74, 54), (98, 80, 58), (108, 88, 64),
             (150, 118, 86), (198, 166, 122), (66, 52, 40),
             (158, 132, 98), (120, 98, 72), (198, 172, 132),
             (124, 100, 72), (96, 126, 78), (128, 156, 96), ("dune", "dune", "cactus", "rock")),
    BiomeDef("ruins", "Ruins", (46, 48, 54), (51, 53, 60), (60, 61, 68),
             (118, 112, 108), (166, 158, 150), (42, 40, 44),
             (122, 114, 104), (90, 84, 76), (164, 156, 144),
             (78, 80, 88), (130, 124, 118), (172, 164, 154), ("column", "rock", "column", "rock")),
    BiomeDef("crypt", "Crypt", (34, 32, 46), (39, 37, 52), (48, 44, 62),
             (88, 84, 110), (134, 128, 160), (26, 24, 36),
             (94, 88, 112), (68, 64, 86), (134, 128, 162),
             (64, 60, 86), (92, 78, 136), (140, 124, 184), ("crystal", "column", "crystal", "rock")),
    BiomeDef("snow", "Frozen Pass", (88, 102, 122), (94, 109, 130), (104, 116, 134),
             (72, 80, 98), (124, 136, 158), (40, 46, 62),
             (128, 118, 110), (98, 90, 86), (172, 162, 152),
             (146, 160, 180), (52, 80, 82), (226, 232, 238), ("pine", "pine", "rock", "pine")),
    BiomeDef("swamp", "Marsh", (34, 46, 42), (38, 52, 46), (44, 56, 50),
             (80, 78, 66), (122, 118, 98), (28, 32, 28),
             (108, 90, 66), (78, 64, 46), (146, 124, 90),
             (58, 84, 70), (70, 94, 60), (112, 132, 78), ("reeds", "reeds", "pine", "rock")),
    BiomeDef("ash", "Ashlands", (40, 34, 36), (46, 39, 40), (58, 46, 42),
             (92, 72, 66), (136, 108, 94), (30, 24, 26),
             (100, 70, 54), (68, 46, 38), (176, 108, 72),
             (86, 58, 46), (66, 54, 56), (112, 90, 84), ("spire", "rock", "spire", "rock")),
)}

# Biome de chaque niveau (index = id de niveau - 1).
LEVEL_BIOME: Final[tuple[str, ...]] = (
    "prairie",   # 1 Genesis
    "forest",    # 2 Fork
    "desert",    # 3 Triad
    "ruins",     # 4 Scarcity
    "crypt",     # 5 Labyrinth
    "snow",      # 6 Crossroads
    "swamp",     # 7 Coil
    "ash",       # 8 Citadel
    "desert",    # 9 Meridian
    "crypt",     # 10 Vault
)


# Cartes hors campagne (événements) : id de carte -> id de biome. Rempli par events.py.
EXTRA_LEVEL_BIOME: dict[int, str] = {}


def biome_for_level(level_id: int) -> BiomeDef:
    extra = EXTRA_LEVEL_BIOME.get(level_id)
    if extra is not None:
        return BIOMES[extra]
    return BIOMES[LEVEL_BIOME[(level_id - 1) % len(LEVEL_BIOME)]]


# Rayon d'arrondi des panneaux / boutons (px). Une seule valeur = cohérence.
UI_RADIUS: Final = 8

# Paramètres de rendu / juice
GLOW_LAYERS: Final = 4
GLOW_ALPHA: Final = 70
SHAKE_MAX: Final = 9.0                # px
SHAKE_DECAY: Final = 28.0             # px/s
HIT_FLASH_TIME: Final = 0.08
FLOAT_TEXT_LIFE: Final = 0.85
FLOAT_TEXT_RISE: Final = 38.0         # px/s
BUILD_ANIM_TIME: Final = 0.35
GLOW_CACHE_MAX: Final = 700           # sprites de glow mis en cache avant purge
PARTICLE_GLOW_BUDGET: Final = 250     # blits de glow max par frame pour les particules
PARTICLE_SOFT_CAP: Final = 0.85       # au-delà, seules les particules prioritaires sont émises
FLOAT_TEXTS_PER_FRAME: Final = 12     # anti-spam de dégâts flottants
BOLT_POOL: Final = 96                 # éclairs / traits simultanés
SCREEN_TRANSITION_TIME: Final = 0.35
PARTICLE_BURSTS: Final[dict[str, int]] = {
    "hit": 4, "death": 14, "build": 20, "upgrade": 28, "explosion": 32,
    "boss_death": 90, "leak": 12,
}

# Audio (volumes 0..1)
AUDIO: Final[dict[str, float]] = {
    "sample_rate": 44100, "master": 0.7, "sfx": 0.8, "music": 0.35,
}

# =============================================================================
# 4. TYPES DE DÉGÂTS ET ARMURE
# =============================================================================

# Armure : réduit chaque coup physique de `armor` points (plat), sans jamais
# descendre sous ce ratio. Ça rend les armures redoutables contre les tirs
# faibles et rapides (Pulse) mais presque inoffensives contre les gros coups.
ARMOR_MIN_DAMAGE_RATIO: Final = 0.20
ARMOR_PEN_CAP: Final = 0.95           # plafond de pénétration (talents inclus)
ARMOR_SHRED_MAX_FRAC: Final = 1.0     # le poison peut retirer jusqu'à 100 % de l'armure
POISON_STOPS_REGEN: Final = True      # un ennemi empoisonné ne se régénère pas
BURN_DOES_NOT_STACK: Final = True     # la brûlure se rafraîchit, ne se cumule pas
DETECT_REVEAL_TIME: Final = 0.0       # 0 = seules les tours détectrices peuvent cibler un invisible

# =============================================================================
# 5. TOURS
# =============================================================================


@dataclass(frozen=True, slots=True)
class TowerLevel:
    """Statistiques d'un niveau. `upgrade_cost` = prix pour ATTEINDRE ce niveau."""
    damage: float
    range_px: float
    cooldown: float
    upgrade_cost: int = 0
    extra: Mapping[str, float] = field(default_factory=dict)

    def get(self, key: str, default: float = 0.0) -> float:
        return self.extra.get(key, default)


@dataclass(frozen=True, slots=True)
class SpecDef:
    """Spécialisation exclusive (niveau 4). `stats` remplace entièrement le niveau 3."""
    name: str
    desc: str
    stats: TowerLevel


@dataclass(frozen=True, slots=True)
class TowerDef:
    kind: TowerKind
    name: str
    color: Color
    cost: int
    attack: AttackStyle
    damage_type: DamageType | None
    hits_air: bool
    hits_ground: bool
    detects: bool                      # détecte les ennemis invisibles
    role: str
    weakness: str
    levels: tuple[TowerLevel, ...]     # niveaux 1, 2, 3
    specs: tuple[SpecDef, SpecDef]     # niveau 4 : A ou B

    @property
    def max_linear_level(self) -> int:
        return len(self.levels)


def _lv(damage: float, range_px: float, cooldown: float, cost: int = 0, **extra: float) -> TowerLevel:
    return TowerLevel(damage, range_px, cooldown, cost, dict(extra))


TOWERS: Final[dict[TowerKind, TowerDef]] = {
    # --- 1. PULSE : la généraliste. Bon marché, rapide, faible contre l'armure. ---
    TowerKind.PULSE: TowerDef(
        TowerKind.PULSE, "Pulse", (70, 130, 255), 60, AttackStyle.BULLET,
        DamageType.PHYSICAL, True, True, True,
        "Fast all-round shots, ground and air.",
        "Small hits are negated by armor.",
        (
            _lv(8, 120, 0.30, 0, proj_speed=520),
            _lv(12, 130, 0.27, 50, proj_speed=540),
            _lv(18, 140, 0.24, 90, proj_speed=560),
        ),
        (
            SpecDef("Machine Gun", "Fire rate x2, slightly higher damage.",
                    _lv(16, 140, 0.11, 170, proj_speed=600, spread=0.06)),
            SpecDef("Piercing", "Large projectiles that ignore 50% armor and pass through 1 target.",
                    _lv(42, 150, 0.34, 170, proj_speed=700, armor_pen=0.5, pierce=1)),
        ),
    ),
    # --- 2. RAIL : sniper. Perce l'armure, tue boss et tanks, nul contre les essaims. ---
    TowerKind.RAIL: TowerDef(
        TowerKind.RAIL, "Rail", (255, 60, 160), 150, AttackStyle.RAIL,
        DamageType.PHYSICAL, True, True, False,
        "Long range, heavy damage, pierces armor.",
        "Very slow fire rate: wasted on swarms.",
        (
            _lv(60, 260, 2.0, 0, armor_pen=0.6),
            _lv(100, 280, 1.9, 110, armor_pen=0.6),
            _lv(160, 300, 1.8, 200, armor_pen=0.7),
        ),
        (
            SpecDef("Executioner", "x2.5 damage on targets below 25% HP.",
                    _lv(230, 320, 1.7, 380, armor_pen=0.8, execute_below=0.25, execute_mult=2.5)),
            SpecDef("Multi-Shot", "The bolt pierces up to 3 aligned enemies.",
                    _lv(190, 300, 1.6, 380, armor_pen=0.7, pierce=3)),
        ),
    ),
    # --- 3. MORTAR : zone. Parfait contre les groupes, ne touche pas les volants. ---
    TowerKind.MORTAR: TowerDef(
        TowerKind.MORTAR, "Mortar", (255, 190, 60), 140, AttackStyle.MORTAR,
        DamageType.PHYSICAL, False, True, False,
        "Area-damage shells, ground only.",
        "Slow projectile: misses fast targets. No effect on flyers.",
        (
            _lv(30, 170, 1.8, 0, proj_speed=240, splash=55),
            _lv(48, 180, 1.7, 100, proj_speed=250, splash=62),
            _lv(72, 190, 1.6, 180, proj_speed=260, splash=70),
        ),
        (
            SpecDef("Cluster", "The shell bursts into 4 submunitions.",
                    _lv(70, 200, 1.6, 340, proj_speed=260, splash=60,
                        cluster_count=4, cluster_dmg=28, cluster_radius=36, cluster_spread=60)),
            SpecDef("Napalm", "Leaves a pool of fire that burns for 4.5 s.",
                    _lv(60, 190, 1.9, 340, proj_speed=260, splash=65,
                        napalm_dps=26, napalm_radius=62, napalm_dur=4.5)),
        ),
    ),
    # --- 4. CRYO : contrôle. Presque aucun dégât, mais multiplie ceux des autres. ---
    TowerKind.CRYO: TowerDef(
        TowerKind.CRYO, "Cryo", (130, 220, 255), 100, AttackStyle.FROST,
        DamageType.ICE, True, True, True,
        "Slows enemies, detects invisible ones.",
        "Negligible damage; bosses and colossi resist freezing.",
        (
            _lv(3, 120, 0.80, 0, proj_speed=420, slow=0.35, slow_dur=1.5),
            _lv(5, 130, 0.75, 70, proj_speed=430, slow=0.45, slow_dur=2.0),
            _lv(8, 140, 0.70, 130, proj_speed=440, slow=0.55, slow_dur=2.5),
        ),
        (
            SpecDef("Blizzard", "Area aura: slows every enemy in range.",
                    _lv(6, 150, 0.50, 260, aura=1, aura_tick=0.5, slow=0.50, slow_dur=0.6)),
            SpecDef("Deep Freeze", "Every 4 shots, the target is frozen for 1 s.",
                    _lv(14, 150, 0.65, 260, proj_speed=450, slow=0.60, slow_dur=2.5,
                        freeze_every=4, freeze_dur=1.0)),
        ),
    ),
    # --- 5. ARC : chaîne d'éclairs. Multi-cibles, détecte les invisibles. ---
    TowerKind.ARC: TowerDef(
        TowerKind.ARC, "Arc", (190, 120, 255), 130, AttackStyle.CHAIN,
        DamageType.ELECTRIC, True, True, True,
        "Chain lightning across several targets, detects invisible ones.",
        "Poor against magic-resistant enemies; damage fades with each bounce.",
        (
            _lv(14, 130, 0.90, 0, chain=3, chain_range=80, chain_falloff=0.80),
            _lv(20, 135, 0.85, 90, chain=4, chain_range=85, chain_falloff=0.80),
            _lv(28, 140, 0.80, 160, chain=5, chain_range=90, chain_falloff=0.82),
        ),
        (
            SpecDef("Tesla", "8 bounces and higher fire rate: clears crowds.",
                    _lv(30, 150, 0.60, 320, chain=8, chain_range=90, chain_falloff=0.85)),
            SpecDef("Overload", "Big bolt that stuns every target hit.",
                    _lv(48, 140, 0.80, 320, chain=3, chain_range=80, chain_falloff=0.90, stun_dur=0.5)),
        ),
    ),
    # --- 6. INFERNO : lance-flammes. DPS énorme mais portée minuscule, sol seul. ---
    TowerKind.INFERNO: TowerDef(
        TowerKind.INFERNO, "Inferno", (255, 90, 40), 120, AttackStyle.FLAME,
        DamageType.FIRE, False, True, True,
        "Continuous flames + burning, ignores armor.",
        "Very short range, ground only; useless against fire-resistant enemies.",
        (
            _lv(4.0, 75, 0.10, 0, burn_dps=10, burn_dur=2.0),
            _lv(6.0, 80, 0.10, 90, burn_dps=14, burn_dur=2.0),
            _lv(8.5, 85, 0.10, 170, burn_dps=20, burn_dur=2.5),
        ),
        (
            SpecDef("Furnace", "Flames also hit enemies near the target.",
                    _lv(8.0, 90, 0.10, 340, burn_dps=22, burn_dur=2.5, flame_aoe=45)),
            SpecDef("Thermite", "Burning spreads to neighboring enemies.",
                    _lv(11.0, 85, 0.10, 340, burn_dps=30, burn_dur=3.0, burn_spread=60)),
        ),
    ),
    # --- 7. NEXUS : soutien. N'attaque pas ; multiplie les tours voisines. ---
    TowerKind.NEXUS: TowerDef(
        TowerKind.NEXUS, "Nexus", (60, 255, 190), 160, AttackStyle.BUFF,
        None, False, False, False,
        "Boosts damage, fire rate and range of nearby towers.",
        "Kills nothing on its own; bonuses do not stack between Nexus towers (max per stat).",
        (
            _lv(0, 110, 0.0, 0, buff_damage=0.15, buff_rate=0.10),
            _lv(0, 120, 0.0, 120, buff_damage=0.22, buff_rate=0.15),
            _lv(0, 130, 0.0, 220, buff_damage=0.30, buff_rate=0.20, buff_range=0.05),
        ),
        (
            SpecDef("Overclock", "+45% fire rate for neighbors.",
                    _lv(0, 125, 0.0, 400, buff_damage=0.12, buff_rate=0.45)),
            SpecDef("Radar", "+20% range and invisible detection for neighbors.",
                    _lv(0, 140, 0.0, 400, buff_damage=0.12, buff_rate=0.15,
                        buff_range=0.20, grants_detection=1)),
        ),
    ),
    # --- 8. TOXIN : poison cumulable. Lent à monter, excellent contre les tanks. ---
    TowerKind.TOXIN: TowerDef(
        TowerKind.TOXIN, "Toxin", (110, 255, 100), 110, AttackStyle.TOXIN,
        DamageType.POISON, True, True, True,
        "Stacking poison that eats armor and blocks regeneration.",
        "Slow ramp-up: weak against fast units.",
        (
            _lv(4, 140, 1.00, 0, proj_speed=380, poison_dps=6, poison_dur=4.0,
                poison_max_stacks=5, armor_shred=0.6),
            _lv(6, 145, 0.90, 80, proj_speed=390, poison_dps=9, poison_dur=4.0,
                poison_max_stacks=6, armor_shred=0.8),
            _lv(8, 150, 0.80, 150, proj_speed=400, poison_dps=13, poison_dur=4.5,
                poison_max_stacks=7, armor_shred=1.0),
        ),
        (
            SpecDef("Plague", "When a target dies, the poison spreads around it.",
                    _lv(8, 155, 0.75, 300, proj_speed=400, poison_dps=15, poison_dur=5.0,
                        poison_max_stacks=7, armor_shred=1.0, spread_on_death=70)),
            SpecDef("Corrosion", "Each stack permanently destroys 2.5 armor.",
                    _lv(8, 150, 0.80, 300, proj_speed=400, poison_dps=12, poison_dur=5.0,
                        poison_max_stacks=8, armor_shred=2.5, shred_permanent=1)),
        ),
    ),
    # --- 9. MISSILE : batterie anti-aérienne. La réponse aux vagues volantes. ---
    TowerKind.MISSILE: TowerDef(
        TowerKind.MISSILE, "Battery", (198, 214, 236), 120, AttackStyle.MISSILE,
        DamageType.PHYSICAL, True, True, False,
        "Guided explosive missiles: double damage against flyers.",
        "Poor value against slow, armored targets that stay on the ground.",
        (
            _lv(30, 195, 1.00, 0, proj_speed=620, splash=32, air_bonus=1.0),
            _lv(46, 205, 0.95, 95, proj_speed=640, splash=36, air_bonus=1.1),
            _lv(68, 215, 0.90, 165, proj_speed=660, splash=40, air_bonus=1.2),
        ),
        (
            SpecDef("Flak", "Heavy explosive shell: wide area, increased damage.",
                    _lv(95, 210, 1.15, 340, proj_speed=600, splash=76, air_bonus=1.35)),
            SpecDef("Interceptor", "Ultra-fast missiles and high fire rate,"
                                    " but reduced blast.",
                    _lv(42, 230, 0.45, 340, proj_speed=920, splash=20, air_bonus=1.6)),
        ),
    ),
    # --- 10. BEACON : soutien offensif. Marque les cibles, elles subissent plus. ---
    TowerKind.BEACON: TowerDef(
        TowerKind.BEACON, "Beacon", (246, 238, 200), 90, AttackStyle.BEACON,
        DamageType.PHYSICAL, True, True, True,
        "Marks enemies: they take more damage from ALL towers.",
        "Deals no damage: useless without other towers to exploit it.",
        (
            _lv(0, 225, 1.20, 0, mark_mult=0.20, mark_dur=3.0),
            _lv(0, 245, 1.10, 70, mark_mult=0.28, mark_dur=4.0),
            _lv(0, 265, 1.00, 130, mark_mult=0.35, mark_dur=5.0),
        ),
        (
            SpecDef("Designator", "A much stronger and longer-lasting mark on one target.",
                    _lv(0, 300, 0.90, 300, mark_mult=0.60, mark_dur=8.0)),
            SpecDef("Lighthouse", "Continuously marks every enemy in range.",
                    _lv(0, 205, 0.0, 300, aura=1, aura_tick=0.6, mark_mult=0.30,
                        mark_dur=1.0)),
        ),
    ),
    # --- 11. VORTEX : contrôle de zone. Un puits qui ralentit et ronge. ---
    TowerKind.VORTEX: TowerDef(
        TowerKind.VORTEX, "Vortex", (152, 126, 255), 150, AttackStyle.MORTAR,
        DamageType.ICE, True, True, True,
        "Creates a gravity well: strong slow and continuous area damage.",
        "Low direct damage; bosses resist crowd control.",
        (
            _lv(10, 175, 1.80, 0, proj_speed=260, splash=40,
                zone_radius=70, zone_dps=8, zone_dur=3.0, zone_slow=0.45),
            _lv(15, 185, 1.70, 110, proj_speed=270, splash=44,
                zone_radius=78, zone_dps=12, zone_dur=3.5, zone_slow=0.50),
            _lv(22, 195, 1.60, 190, proj_speed=280, splash=48,
                zone_radius=86, zone_dps=17, zone_dur=4.0, zone_slow=0.55),
        ),
        (
            SpecDef("Collapse", "Wider area, increased damage and slow.",
                    _lv(32, 200, 1.80, 380, proj_speed=280, splash=54,
                        zone_radius=112, zone_dps=28, zone_dur=4.5, zone_slow=0.62)),
            SpecDef("Lingering Field", "Very long-lasting area, control stretched over time.",
                    _lv(12, 195, 1.50, 380, proj_speed=280, splash=46,
                        zone_radius=96, zone_dps=11, zone_dur=9.0, zone_slow=0.50)),
        ),
    ),
    # --- 12. SEISMIC : anti-tank. Mange les PV bruts, étourdit la zone. ---
    TowerKind.SEISMIC: TowerDef(
        TowerKind.SEISMIC, "Seismic", (255, 162, 88), 170, AttackStyle.RAIL,
        DamageType.PHYSICAL, False, True, True,
        "Seismic strike: damage proportional to the target's HP + stunning shockwave.",
        "Ground only and slow fire rate: wasted on swarms.",
        (
            _lv(40, 190, 1.60, 0, armor_pen=0.3, percent_hp=0.05, stun_dur=0.6, splash=44),
            _lv(60, 200, 1.55, 120, armor_pen=0.3, percent_hp=0.06, stun_dur=0.7,
                splash=50),
            _lv(85, 210, 1.50, 200, armor_pen=0.4, percent_hp=0.07, stun_dur=0.8,
                splash=56),
        ),
        (
            SpecDef("Fault", "Concentrated strike: huge share of HP and a long stun.",
                    _lv(70, 215, 1.70, 380, armor_pen=0.5, percent_hp=0.12,
                        stun_dur=1.4, splash=22)),
            SpecDef("Aftershock", "Very wide shockwave that stuns the entire area.",
                    _lv(95, 205, 1.45, 380, armor_pen=0.35, percent_hp=0.05,
                        stun_dur=0.9, splash=90)),
        ),
    ),
}

# Niveau de joueur requis pour débloquer chaque tour (méta-progression).
TOWER_UNLOCK_LEVEL: Final[dict[TowerKind, int]] = {
    TowerKind.PULSE: 1, TowerKind.CRYO: 1, TowerKind.MORTAR: 1, TowerKind.ARC: 1,
    TowerKind.RAIL: 2, TowerKind.MISSILE: 2, TowerKind.TOXIN: 3, TowerKind.BEACON: 3,
    TowerKind.INFERNO: 4, TowerKind.NEXUS: 5, TowerKind.VORTEX: 6, TowerKind.SEISMIC: 7,
}

# Économie des tours
SELL_REFUND: Final = 0.70             # part de l'investissement total rendue à la vente
SELL_REFUND_MAX: Final = 0.90         # plafond avec les talents
TOWER_COST_SCALING: Final = 0.08      # +8 % par tour du même type déjà posée (anti-spam)
TOWER_COST_SCALING_CAP: Final = 0.80  # plafond : x1.8
DEFAULT_TARGET_MODE: Final = TargetMode.FIRST
BUILD_REFUND_ON_CANCEL: Final = 1.0


# --- Synergies : bonus mutuels entre deux tours proches ----------------------
@dataclass(frozen=True, slots=True)
class SynergyDef:
    """Bonus offert aux deux tours quand les types `a` et `b` sont posés à portée
    l'une de l'autre (voir SYNERGY_RADIUS). Les bonus se cumulent entre synergies
    différentes et s'ajoutent à ceux d'un Nexus (cf. towers.refresh_all)."""
    id: str
    a: TowerKind
    b: TowerKind
    name: str
    desc: str
    damage: float = 0.0
    rate: float = 0.0
    range: float = 0.0


SYNERGY_RADIUS: Final = 150.0     # px : distance maximale entre les deux tours

SYNERGIES: Final[tuple[SynergyDef, ...]] = (
    SynergyDef("thermal", TowerKind.CRYO, TowerKind.INFERNO, "Thermal Shock",
               "Freezing weakens what the flames consume.", damage=0.18),
    SynergyDef("combustion", TowerKind.TOXIN, TowerKind.INFERNO, "Combustion",
               "Poison ignites on contact with flames.", damage=0.20),
    SynergyDef("guided", TowerKind.BEACON, TowerKind.RAIL, "Guided Shot",
               "The beacon designates the target, the rail finishes it.", damage=0.15),
    SynergyDef("charge", TowerKind.PULSE, TowerKind.ARC, "Shared Charge",
               "The arc recharges the pulse's fire rate.", rate=0.15),
    SynergyDef("barrage", TowerKind.MORTAR, TowerKind.MISSILE, "Coordinated Barrage",
               "Ground artillery and air defense: coordinated fire.",
               damage=0.12, range=0.08),
    SynergyDef("resonance", TowerKind.SEISMIC, TowerKind.VORTEX, "Resonance",
               "The well concentrates seismic waves.", damage=0.15),
)
SYNERGY_BY_ID: Final[dict[str, SynergyDef]] = {s.id: s for s in SYNERGIES}

# =============================================================================
# 6. ENNEMIS
# =============================================================================


def _res(physical: float = 1.0, fire: float = 1.0, ice: float = 1.0,
         electric: float = 1.0, poison: float = 1.0) -> dict[DamageType, float]:
    return {
        DamageType.PHYSICAL: physical, DamageType.FIRE: fire, DamageType.ICE: ice,
        DamageType.ELECTRIC: electric, DamageType.POISON: poison,
    }


@dataclass(frozen=True, slots=True)
class BossPhase:
    """Palier d'un boss : sous `hp_below` de PV, ses capacités changent.

    Les paliers sont franchis dans l'ordre (hp_below décroissant). Chacun peut
    accélérer le boss, resserrer ses invocations / son bouclier, et déclencher une
    invocation immédiate supplémentaire."""
    hp_below: float
    speed_mult: float = 1.0
    summon_interval_scale: float = 1.0   # <1 = invocations plus fréquentes
    shield_interval_scale: float = 1.0   # <1 = bouclier plus fréquent
    spawn_kind: "EnemyKind | None" = None
    spawn_count: int = 0
    label: str = ""


@dataclass(frozen=True, slots=True)
class EnemyDef:
    kind: EnemyKind
    name: str
    hp: float
    speed: float                       # px/s
    armor: float
    reward: int
    life_penalty: float                # vies perdues si l'ennemi atteint la base (float : essaim = 0.5)
    radius: float
    color: Color
    sides: int                         # 0 = cercle, sinon polygone régulier
    resist: Mapping[DamageType, float]  # multiplicateur de dégâts (<1 résiste, >1 faible)
    flying: bool = False
    invisible: bool = False
    regen: float = 0.0                 # PV/s
    cc_resist: float = 0.0             # réduit ralentissement/gel/étourdissement (0..1)
    is_boss: bool = False
    # Capacités de boss
    summon_kind: EnemyKind | None = None
    summon_count: int = 0
    summon_interval: float = 0.0
    shield_interval: float = 0.0       # le bouclier (invulnérabilité) revient toutes les N s
    shield_duration: float = 0.0
    enrage_below: float = 0.0          # ratio de PV sous lequel le boss s'enrage
    enrage_speed_mult: float = 1.0
    phases: tuple[BossPhase, ...] = ()  # paliers de boss (sous 50 %, 25 %...)
    # Ennemi « Diviseur » : enfants invoqués à sa mort
    split_kind: EnemyKind | None = None
    split_count: int = 0
    elite_immune: bool = False         # jamais promu en élite (boss, essaims...)
    # --- Soutien : aura appliquée aux alliés proches à chaque tick ---
    protect_radius: float = 0.0        # rayon de l'aura de protection (0 = aucune)
    protect_armor: float = 0.0         # armure ajoutée aux alliés dans l'aura
    protect_dr: float = 0.0            # réduction de dégâts (0..1) des alliés dans l'aura
    heal_radius: float = 0.0           # rayon de la pulsation de soin
    heal_amount: float = 0.0           # PV restaurés par pulsation
    heal_interval: float = 0.0         # période de la pulsation (s)
    haste_radius: float = 0.0          # rayon de l'aura de hâte
    haste_mult: float = 1.0            # multiplicateur de vitesse des alliés dans l'aura
    # --- Déplacement spécial : bond téléporté (Phaseur) ---
    blink_interval: float = 0.0        # période entre deux bonds (s)
    blink_distance: float = 0.0        # longueur du bond le long du chemin (px)
    blink_invuln: float = 0.0          # durée d'intangibilité après un bond (s)
    desc: str = ""


ENEMIES: Final[dict[EnemyKind, EnemyDef]] = {
    EnemyKind.DRONE: EnemyDef(
        EnemyKind.DRONE, "Drone", 40, 60, 0, 4, 1, 9, (200, 220, 255), 0, _res(),
        desc="Baseline unit."),
    EnemyKind.SPRINTER: EnemyDef(
        EnemyKind.SPRINTER, "Sprinter", 24, 115, 0, 4, 1, 7, (255, 240, 120), 3,
        _res(electric=1.2), desc="Very fast, very fragile."),
    EnemyKind.COLOSSUS: EnemyDef(
        EnemyKind.COLOSSUS, "Colossus", 520, 34, 3, 28, 3, 15, (255, 150, 90), 6,
        _res(physical=0.9, ice=0.5, poison=1.3), cc_resist=0.25,
        desc="Huge HP pool, slow, resists freezing."),
    EnemyKind.WISP: EnemyDef(
        EnemyKind.WISP, "Wisp", 42, 72, 0, 7, 1, 8, (150, 255, 230), 4,
        _res(ice=0.8, electric=1.3), flying=True,
        desc="Flying: ignores the path and the maze."),
    EnemyKind.ARMORED: EnemyDef(
        EnemyKind.ARMORED, "Armored", 130, 50, 7, 11, 2, 11, (170, 180, 210), 4,
        _res(fire=1.1), desc="Armor 7: negates weak shots."),
    EnemyKind.NULLIFIER: EnemyDef(
        EnemyKind.NULLIFIER, "Nullifier", 115, 56, 1, 10, 2, 11, (230, 100, 255), 8,
        _res(physical=1.25, fire=0.4, ice=0.4, electric=0.4),
        desc="Resists 60% of magic damage (fire, ice, electricity)."),
    EnemyKind.REGEN: EnemyDef(
        EnemyKind.REGEN, "Regenerator", 105, 55, 1, 11, 2, 10, (100, 255, 140), 0,
        _res(fire=1.15, poison=1.2), regen=9.0,
        desc="Heals continuously; poison blocks its regeneration."),
    EnemyKind.SWARM: EnemyDef(
        EnemyKind.SWARM, "Swarm", 11, 82, 0, 1, 0.5, 5, (255, 120, 120), 3,
        _res(fire=1.3, poison=0.7), elite_immune=True,
        desc="Tiny, arrives in dozens."),
    EnemyKind.GHOST: EnemyDef(
        EnemyKind.GHOST, "Ghost", 72, 66, 0, 10, 2, 9, (180, 190, 255), 5,
        _res(physical=0.85, electric=1.25), invisible=True,
        desc="Invisible: only detecting towers (Pulse, Cryo, Arc, Inferno, Toxin, Seismic, Vortex, Beacon) can target it."),
    EnemyKind.SENTINEL: EnemyDef(
        EnemyKind.SENTINEL, "Sentinel", 170, 46, 6, 16, 2, 12, (190, 225, 255), 4,
        _res(fire=1.1, ice=0.7, electric=1.25), flying=True,
        desc="Armored flyer: its armor must be pierced from the ground."),
    EnemyKind.HUNTER: EnemyDef(
        EnemyKind.HUNTER, "Hunter", 66, 145, 1, 10, 2, 8, (255, 150, 200), 3,
        _res(physical=1.1, ice=0.9, electric=1.2), cc_resist=0.6,
        desc="Lightning-fast and tough: strongly resists freezing and slows."),
    EnemyKind.SIPHON: EnemyDef(
        EnemyKind.SIPHON, "Siphon", 160, 52, 2, 13, 2, 11, (180, 255, 120), 5,
        _res(physical=0.9, fire=1.4, electric=0.9, poison=0.6), regen=20.0,
        desc="Massive regeneration: only poison stops it, fire burns it down fast."),
    EnemyKind.DIVIDER: EnemyDef(
        EnemyKind.DIVIDER, "Divider", 230, 46, 2, 16, 2, 14, (255, 205, 120), 0,
        _res(physical=0.9, electric=1.2, poison=0.8),
        split_kind=EnemyKind.SWARM, split_count=2,
        desc="On death it splits into two swarms: clear the area, not just the target."),
    EnemyKind.BULWARK: EnemyDef(
        EnemyKind.BULWARK, "Bulwark", 340, 36, 9, 22, 2, 15, (120, 180, 255), 6,
        _res(physical=0.85, fire=1.15, ice=0.9, electric=1.0, poison=0.9), cc_resist=0.35,
        protect_radius=95.0, protect_armor=5.0, protect_dr=0.15,
        desc="Protection aura: +5 armor and -15% damage for nearby allies. "
             "A slow, armored support: kill it before the pack it covers."),
    EnemyKind.MENDER: EnemyDef(
        EnemyKind.MENDER, "Mender", 150, 58, 2, 14, 2, 11, (120, 255, 200), 0,
        _res(physical=1.0, fire=1.25, ice=0.9, electric=0.9, poison=0.7),
        heal_radius=95.0, heal_amount=26.0, heal_interval=2.4,
        desc="Healing pulse: restores 26 HP to nearby allies every 2.4 s. "
             "Fragile but a priority target, otherwise the wave never dies."),
    EnemyKind.BLINKER: EnemyDef(
        EnemyKind.BLINKER, "Blinker", 80, 96, 0, 12, 2, 9, (215, 130, 255), 3,
        _res(physical=1.1, fire=1.0, ice=0.8, electric=1.2, poison=1.0), cc_resist=0.35,
        blink_interval=2.6, blink_distance=95.0, blink_invuln=0.5,
        desc="Teleports 95 px every 2.6 s and becomes briefly intangible: "
             "it dodges shots aimed at it."),
    EnemyKind.CRUSHER: EnemyDef(
        EnemyKind.CRUSHER, "Crusher", 900, 26, 13, 42, 4, 16, (172, 150, 122), 6,
        _res(physical=0.7, fire=1.2, ice=0.9, electric=0.9, poison=1.4), cc_resist=0.7,
        regen=12.0,
        desc="Armor 13 and regeneration: needs armor piercing or poison "
             "(poison also blocks its healing)."),
    EnemyKind.STORMWING: EnemyDef(
        EnemyKind.STORMWING, "Stormwing", 55, 132, 0, 9, 2, 8, (120, 205, 255), 3,
        _res(physical=1.0, fire=0.9, ice=1.2, electric=0.7, poison=1.0), cc_resist=0.5,
        flying=True,
        desc="Very fast flyer, half-immune to freezing: it tests "
             "your air defense and punishes slow-only setups."),
    EnemyKind.BOSS_HIVE: EnemyDef(
        EnemyKind.BOSS_HIVE, "Hive", 3200, 30, 5, 150, 6, 24, (255, 90, 90), 6,
        _res(ice=0.5, poison=0.8), cc_resist=0.5, is_boss=True, elite_immune=True,
        summon_kind=EnemyKind.SWARM, summon_count=6, summon_interval=8.0,
        phases=(
            BossPhase(0.50, summon_interval_scale=0.65, label="The Hive teems"),
            BossPhase(0.25, summon_interval_scale=0.5, spawn_kind=EnemyKind.SWARM,
                      spawn_count=8, label="The Hive empties its swarm"),
        ),
        desc="Boss: summons swarms, faster below 50% then 25% HP."),
    EnemyKind.BOSS_AEGIS: EnemyDef(
        EnemyKind.BOSS_AEGIS, "Aegis", 6000, 28, 8, 300, 9, 26, (90, 200, 255), 8,
        _res(ice=0.4, electric=0.8), cc_resist=0.6, is_boss=True, elite_immune=True,
        shield_interval=11.0, shield_duration=3.5,
        phases=(
            BossPhase(0.50, shield_interval_scale=0.65, label="Aegis reinforces its shield"),
            BossPhase(0.25, speed_mult=1.35, shield_interval_scale=0.5,
                      label="Aegis runs wild"),
        ),
        desc="Boss: cyclic shield whose frequency speeds up at HP thresholds."),
    EnemyKind.BOSS_OMEGA: EnemyDef(
        EnemyKind.BOSS_OMEGA, "Omega", 10000, 26, 10, 600, 12, 30, (255, 60, 255), 10,
        _res(fire=0.7, ice=0.3, electric=0.7, poison=0.8), cc_resist=0.7, is_boss=True,
        elite_immune=True,
        summon_kind=EnemyKind.NULLIFIER, summon_count=2, summon_interval=10.0,
        shield_interval=14.0, shield_duration=3.0,
        enrage_below=0.30, enrage_speed_mult=1.5,
        phases=(
            BossPhase(0.50, summon_interval_scale=0.75,
                      label="Omega speeds up its summons"),
            BossPhase(0.25, speed_mult=1.15, shield_interval_scale=0.7,
                      spawn_kind=EnemyKind.NULLIFIER, spawn_count=3,
                      label="Omega goes berserk"),
        ),
        desc="Major boss: summons, shields itself, changes behavior below 50%, 30% then 25%."),
    EnemyKind.BOSS_WRAITH: EnemyDef(
        EnemyKind.BOSS_WRAITH, "Wraith", 7000, 42, 6, 350, 9, 28, (150, 160, 255), 5,
        _res(physical=0.8, fire=1.1, ice=0.6, electric=0.9), invisible=True,
        cc_resist=0.8, is_boss=True, elite_immune=True,
        summon_kind=EnemyKind.GHOST, summon_count=2, summon_interval=8.0,
        shield_interval=9.0, shield_duration=2.5,
        phases=(
            BossPhase(0.50, speed_mult=1.25, summon_interval_scale=0.7,
                      label="The Wraith intensifies"),
            BossPhase(0.25, speed_mult=1.15, shield_interval_scale=0.6,
                      spawn_kind=EnemyKind.GHOST, spawn_count=3,
                      label="The Wraith runs rampant"),
        ),
        desc="Stealth phased boss: invisible, summons ghosts, speeds up below 50% then 25%."),
    EnemyKind.BOSS_TITAN: EnemyDef(
        EnemyKind.BOSS_TITAN, "Titan", 12000, 22, 14, 750, 14, 32, (255, 190, 80), 6,
        _res(physical=0.85, fire=0.8, ice=0.7, electric=0.8, poison=0.9), cc_resist=0.85,
        is_boss=True, elite_immune=True,
        summon_kind=EnemyKind.ARMORED, summon_count=2, summon_interval=9.0,
        enrage_below=0.35, enrage_speed_mult=1.7,
        phases=(
            BossPhase(0.50, speed_mult=1.2, summon_interval_scale=0.7,
                      spawn_kind=EnemyKind.ARMORED, spawn_count=2,
                      label="The Titan redoubles its efforts"),
            BossPhase(0.25, speed_mult=1.25, summon_interval_scale=0.55,
                      label="The Titan enrages"),
        ),
        desc="Colossal phased boss: armor 14, summons armored units, speeds up below 50% then 25%."),
    EnemyKind.BOSS_LEVIATHAN: EnemyDef(
        EnemyKind.BOSS_LEVIATHAN, "Leviathan", 9500, 25, 9, 560, 12, 30, (90, 255, 230), 8,
        _res(physical=0.9, fire=0.85, ice=0.8, electric=0.7, poison=0.9), cc_resist=0.75,
        flying=True, is_boss=True, elite_immune=True,
        haste_radius=150.0, haste_mult=1.25,
        summon_kind=EnemyKind.STORMWING, summon_count=5, summon_interval=9.0,
        shield_interval=12.0, shield_duration=3.0,
        enrage_below=0.30, enrage_speed_mult=1.40,
        phases=(
            BossPhase(0.55, summon_interval_scale=0.75, spawn_kind=EnemyKind.STORMWING,
                      spawn_count=3, label="The Leviathan unleashes the storm"),
            BossPhase(0.28, speed_mult=1.20, shield_interval_scale=0.6,
                      spawn_kind=EnemyKind.STORMWING, spawn_count=5,
                      label="The Leviathan goes on a rampage"),
        ),
        desc="Flying boss with a command aura: speeds up its whole escort (+25% speed), "
             "summons Stormwings and shields itself at HP thresholds."),
}

ENEMIES.update({
    # ---- Halloween ---------------------------------------------------------------------
    EnemyKind.HW_BAT: EnemyDef(
        EnemyKind.HW_BAT, "Bat", 38, 135, 0, 6, 0.5, 7, (150, 96, 180), 3,
        _res(physical=1.0, fire=1.1, ice=1.0, electric=0.9, poison=1.0), flying=True,
        cc_resist=0.3, desc="Halloween. Fast, fragile flyer: it flies over the path in swarms."),
    EnemyKind.HW_PUMPKIN: EnemyDef(
        EnemyKind.HW_PUMPKIN, "Pumpkin Brute", 520, 34, 6, 26, 3, 14, (232, 132, 40), 8,
        _res(physical=0.9, fire=0.7, ice=1.0, electric=1.0, poison=1.25), cc_resist=0.4,
        split_kind=EnemyKind.HW_BAT, split_count=3,
        desc="Halloween. Tough and slow: bursts into three bats when it dies."),
    EnemyKind.HW_WITCH: EnemyDef(
        EnemyKind.HW_WITCH, "Hex Witch", 210, 52, 2, 24, 2, 11, (150, 222, 92), 5,
        _res(physical=1.0, fire=1.2, ice=0.9, electric=0.9, poison=0.6),
        heal_radius=100.0, heal_amount=30.0, heal_interval=2.2,
        protect_radius=80.0, protect_dr=0.2,
        desc="Halloween. Heals nearby allies and shields them from 20% of damage."),
    EnemyKind.HW_HORSEMAN: EnemyDef(
        EnemyKind.HW_HORSEMAN, "Headless Horseman", 4200, 42, 7, 220, 7, 22, (255, 120, 40), 6,
        _res(ice=0.6, poison=0.8), cc_resist=0.6, is_boss=True, elite_immune=True,
        summon_kind=EnemyKind.HW_BAT, summon_count=6, summon_interval=7.0,
        blink_interval=5.0, blink_distance=110.0, blink_invuln=0.4,
        phases=(BossPhase(0.50, speed_mult=1.15, summon_interval_scale=0.6,
                          label="The Horseman rides faster"),
                BossPhase(0.25, spawn_kind=EnemyKind.HW_PUMPKIN, spawn_count=2,
                          label="Pumpkins rise from the ground")),
        desc="Halloween boss. Teleports, summons bats, then raises pumpkins below 25% HP."),
    # ---- Noël ----------------------------------------------------------------------------
    EnemyKind.XM_ELF: EnemyDef(
        EnemyKind.XM_ELF, "Elf Scout", 70, 118, 0, 8, 1, 8, (90, 204, 112), 3,
        _res(physical=1.0, fire=1.0, ice=0.9, electric=1.0, poison=1.0),
        haste_radius=70.0, haste_mult=1.25,
        desc="Christmas. Quick, and hastens nearby allies by 25%."),
    EnemyKind.XM_SNOWMAN: EnemyDef(
        EnemyKind.XM_SNOWMAN, "Snow Golem", 640, 30, 9, 30, 3, 15, (232, 242, 255), 0,
        _res(physical=0.9, fire=1.6, ice=0.3, electric=1.0, poison=1.1), cc_resist=0.8,
        regen=6.0, desc="Christmas. Almost immune to freezing; fire melts it fast."),
    EnemyKind.XM_REINDEER: EnemyDef(
        EnemyKind.XM_REINDEER, "Reindeer", 140, 150, 1, 14, 2, 10, (192, 134, 84), 4,
        _res(physical=1.0, fire=1.0, ice=1.0, electric=0.8, poison=1.0), cc_resist=0.4,
        desc="Christmas. Very fast and hard to slow down."),
    EnemyKind.XM_KRAMPUS: EnemyDef(
        EnemyKind.XM_KRAMPUS, "Krampus", 5200, 32, 9, 260, 8, 24, (160, 44, 64), 7,
        _res(ice=0.5, fire=1.2), cc_resist=0.6, is_boss=True, elite_immune=True,
        shield_interval=10.0, shield_duration=3.0,
        summon_kind=EnemyKind.XM_ELF, summon_count=7, summon_interval=8.0,
        phases=(BossPhase(0.50, shield_interval_scale=0.7, spawn_kind=EnemyKind.XM_REINDEER,
                          spawn_count=4, label="Krampus calls the reindeer"),
                BossPhase(0.25, summon_interval_scale=0.5, label="Krampus howls")),
        desc="Christmas boss. Periodic shield, summons elves and a reindeer charge."),
    # ---- Été -------------------------------------------------------------------------------
    EnemyKind.SU_CRAB: EnemyDef(
        EnemyKind.SU_CRAB, "Shore Crab", 360, 38, 11, 22, 2, 12, (242, 112, 92), 6,
        _res(physical=0.7, fire=1.0, ice=1.0, electric=1.3, poison=1.0), cc_resist=0.3,
        desc="Summer. Thick shell: use armor piercing or electricity."),
    EnemyKind.SU_JELLY: EnemyDef(
        EnemyKind.SU_JELLY, "Jellyfish", 160, 62, 0, 18, 2, 10, (255, 152, 222), 0,
        _res(physical=1.1, fire=1.0, ice=1.0, electric=0.5, poison=1.0), flying=True,
        regen=8.0, desc="Summer. Drifts over the path, regenerates, shrugs off electricity."),
    EnemyKind.SU_GULL: EnemyDef(
        EnemyKind.SU_GULL, "Seagull", 60, 140, 0, 8, 1, 8, (236, 236, 242), 3,
        _res(physical=1.0, fire=1.0, ice=1.0, electric=1.0, poison=1.0), flying=True,
        cc_resist=0.4, desc="Summer. Fast flyer in loose flocks."),
    EnemyKind.SU_KRAKEN: EnemyDef(
        EnemyKind.SU_KRAKEN, "Kraken", 5600, 30, 6, 280, 9, 25, (102, 62, 172), 8,
        _res(fire=0.8, electric=1.2), cc_resist=0.6, is_boss=True, elite_immune=True,
        summon_kind=EnemyKind.SU_CRAB, summon_count=3, summon_interval=9.0,
        shield_interval=12.0, shield_duration=3.0, enrage_below=0.3, enrage_speed_mult=1.5,
        phases=(BossPhase(0.50, spawn_kind=EnemyKind.SU_JELLY, spawn_count=5,
                          label="Tentacles breach the surface"),),
        desc="Summer boss. Summons crabs, raises a shield, enrages below 30% HP."),
})

# Dossier de sprites (sous Sprites/) des ennemis d'événement ; absent = « mobs ».
ENEMY_SHEET: Final[dict[EnemyKind, str]] = {
    **{k: "events/halloween" for k in (EnemyKind.HW_BAT, EnemyKind.HW_PUMPKIN,
                                        EnemyKind.HW_WITCH, EnemyKind.HW_HORSEMAN)},
    **{k: "events/christmas" for k in (EnemyKind.XM_ELF, EnemyKind.XM_SNOWMAN,
                                        EnemyKind.XM_REINDEER, EnemyKind.XM_KRAMPUS)},
    **{k: "events/summer" for k in (EnemyKind.SU_CRAB, EnemyKind.SU_JELLY, EnemyKind.SU_GULL,
                                     EnemyKind.SU_KRAKEN)},
}

# Ralentissements : plancher de vitesse (jamais totalement immobile via slow).
MIN_SPEED_FACTOR: Final = 0.15
BOSS_ESCORT_SPREAD: Final = 18.0      # px : dispersion des invocations autour du boss

# =============================================================================
# 7. VAGUES
# =============================================================================

TOTAL_WAVES: Final = 40
HP_GROWTH: Final = 1.046              # PV x1.046 par vague (x5.7 à la vague 40)
INFINITE_HP_GROWTH: Final = 1.065     # croissance au-delà de la vague 40
BOSS_HP_EXPONENT: Final = 0.58        # les boss suivent la courbe élevée à 0.58
REWARD_GROWTH_PER_WAVE: Final = 0.075  # récompense de kill +7,5 % / vague
INFINITE_COUNT_GROWTH: Final = 0.25   # +25 % d'ennemis à chaque cycle de 10 vagues
INFINITE_BOSS_CYCLE: Final[tuple[EnemyKind, ...]] = (
    EnemyKind.BOSS_HIVE, EnemyKind.BOSS_AEGIS, EnemyKind.BOSS_OMEGA,
    EnemyKind.BOSS_WRAITH, EnemyKind.BOSS_TITAN, EnemyKind.BOSS_LEVIATHAN)


@dataclass(frozen=True, slots=True)
class SpawnGroup:
    kind: EnemyKind
    count: int
    interval: float                    # secondes entre deux ennemis
    delay: float = 0.0                 # délai avant le début du groupe
    entry: int = -1                    # -1 = réparti sur tous les points d'entrée


@dataclass(frozen=True, slots=True)
class WaveDef:
    number: int
    name: str
    tag: WaveTag
    groups: tuple[SpawnGroup, ...]


E = EnemyKind
_g = SpawnGroup


def _w(number: int, name: str, tag: WaveTag, *groups: SpawnGroup) -> WaveDef:
    return WaveDef(number, name, tag, groups)


N, R, A, B = WaveTag.NORMAL, WaveTag.RUSH, WaveTag.AIR, WaveTag.BOSS

WAVES: Final[tuple[WaveDef, ...]] = (
    _w(1, "Awakening", N, _g(E.DRONE, 8, 1.2)),
    _w(2, "Flow", N, _g(E.DRONE, 10, 1.0)),
    _w(3, "Scouts", N, _g(E.DRONE, 8, 0.9), _g(E.SPRINTER, 4, 0.8, 6.0)),
    _w(4, "Column", N, _g(E.DRONE, 12, 0.8)),
    _w(5, "Race", N, _g(E.SPRINTER, 10, 0.6), _g(E.DRONE, 8, 0.8, 7.0)),
    _w(6, "First Giant", N, _g(E.COLOSSUS, 1, 1.0), _g(E.DRONE, 10, 0.8, 3.0)),
    _w(7, "Open Skies", A, _g(E.DRONE, 10, 0.8), _g(E.WISP, 4, 1.0, 5.0)),
    _w(8, "Pressure", N, _g(E.COLOSSUS, 2, 4.0), _g(E.SPRINTER, 8, 0.5, 4.0)),
    _w(9, "Flying Swarm", A, _g(E.WISP, 8, 0.9), _g(E.DRONE, 12, 0.7, 4.0)),
    _w(10, "BOSS: The Hive", B, _g(E.BOSS_HIVE, 1, 1.0), _g(E.DRONE, 10, 1.0, 6.0)),
    _w(11, "Plates", N, _g(E.ARMORED, 6, 1.5), _g(E.SWARM, 15, 0.2, 5.0),
       _g(E.BLINKER, 4, 1.6, 4.0)),
    _w(12, "Fortress", N, _g(E.DRONE, 15, 0.6), _g(E.ARMORED, 8, 1.2, 4.0),
       _g(E.MENDER, 3, 2.0, 3.0)),
    _w(13, "Tide", N, _g(E.SWARM, 30, 0.15), _g(E.COLOSSUS, 2, 4.0, 3.0),
       _g(E.DIVIDER, 4, 2.0, 2.0)),
    _w(14, "Ironclads", N, _g(E.ARMORED, 10, 1.0), _g(E.SPRINTER, 10, 0.4, 5.0),
       _g(E.BULWARK, 2, 4.0, 4.0)),
    _w(15, "RUSH: Lightning", R, _g(E.SPRINTER, 40, 0.25)),
    _w(16, "Anti-Magic", N, _g(E.NULLIFIER, 8, 1.2), _g(E.DRONE, 10, 0.6, 4.0)),
    _w(17, "Menders", N, _g(E.REGEN, 6, 1.5), _g(E.ARMORED, 6, 1.2, 5.0),
       _g(E.MENDER, 3, 2.0, 3.0)),
    _w(18, "Black Veil", A, _g(E.NULLIFIER, 10, 1.0), _g(E.WISP, 8, 0.7, 5.0)),
    _w(19, "Titans", N, _g(E.COLOSSUS, 4, 3.0), _g(E.REGEN, 8, 1.0, 4.0)),
    _w(20, "BOSS: Aegis", B, _g(E.BOSS_AEGIS, 1, 1.0), _g(E.NULLIFIER, 6, 1.5, 8.0)),
    _w(21, "Wraiths", N, _g(E.GHOST, 8, 1.2), _g(E.DRONE, 15, 0.5, 3.0)),
    _w(22, "Haunting", N, _g(E.GHOST, 10, 1.0), _g(E.SPRINTER, 15, 0.35, 5.0)),
    _w(23, "AIR: Storm", A, _g(E.WISP, 18, 0.5), _g(E.STORMWING, 10, 0.6, 3.0)),
    _w(24, "Onslaught", N, _g(E.SWARM, 50, 0.12), _g(E.GHOST, 6, 1.2, 4.0)),
    _w(25, "RUSH: Mixed Assault", R, _g(E.SPRINTER, 30, 0.2), _g(E.ARMORED, 12, 0.5, 2.0),
       _g(E.NULLIFIER, 10, 0.6, 4.0)),
    _w(26, "Repaired Colossi", N, _g(E.COLOSSUS, 3, 2.5), _g(E.REGEN, 10, 0.9, 3.0),
       _g(E.CRUSHER, 2, 3.0, 4.0)),
    _w(27, "Magic Ghosts", N, _g(E.GHOST, 12, 0.9), _g(E.NULLIFIER, 12, 0.8, 3.0)),
    _w(28, "All-Terrain", A, _g(E.WISP, 16, 0.5), _g(E.ARMORED, 14, 0.8, 3.0),
       _g(E.STORMWING, 10, 0.5, 2.0), _g(E.REGEN, 6, 1.2, 6.0)),
    _w(29, "Vanguard", N, _g(E.COLOSSUS, 5, 2.0), _g(E.SWARM, 45, 0.1, 3.0),
       _g(E.GHOST, 10, 1.0, 5.0)),
    _w(30, "BOSS: OMEGA", B, _g(E.BOSS_OMEGA, 1, 1.0), _g(E.ARMORED, 10, 1.0, 6.0),
       _g(E.GHOST, 8, 1.2, 10.0), _g(E.WISP, 10, 0.8, 14.0)),
    # ---- Acte III : le front s'étend, de nouvelles menaces apparaissent. ----
    _w(31, "Sentinels", A, _g(E.SENTINEL, 10, 1.0), _g(E.DRONE, 14, 0.6, 3.0),
       _g(E.STORMWING, 8, 0.7, 4.0)),
    _w(32, "Pack", R, _g(E.HUNTER, 18, 0.35), _g(E.SPRINTER, 24, 0.25, 2.0),
       _g(E.BLINKER, 8, 0.9, 3.0)),
    _w(33, "Siphons", N, _g(E.SIPHON, 7, 1.2), _g(E.ARMORED, 8, 1.0, 3.0),
       _g(E.MENDER, 4, 1.8, 3.0), _g(E.BULWARK, 3, 3.0, 5.0)),
    _w(34, "SWARM: Fortress", A, _g(E.SENTINEL, 14, 0.7), _g(E.WISP, 14, 0.5, 4.0),
       _g(E.STORMWING, 12, 0.5, 3.0), _g(E.BULWARK, 3, 3.0, 6.0)),
    _w(35, "BOSS: The Wraith", B, _g(E.BOSS_WRAITH, 1, 1.0), _g(E.HUNTER, 12, 0.5, 6.0),
       _g(E.GHOST, 8, 1.2, 8.0)),
    _w(36, "Winged Armor", A, _g(E.SENTINEL, 12, 0.8), _g(E.ARMORED, 12, 0.9, 3.0),
       _g(E.STORMWING, 12, 0.5, 2.0), _g(E.REGEN, 6, 1.2, 6.0)),
    _w(37, "Elite Siphons", N, _g(E.SIPHON, 8, 0.9), _g(E.COLOSSUS, 2, 3.0, 3.0),
       _g(E.CRUSHER, 2, 2.5, 4.0), _g(E.BULWARK, 3, 3.0, 6.0), _g(E.GHOST, 10, 1.0, 5.0)),
    _w(38, "Spectral Hunters", N, _g(E.HUNTER, 20, 0.4), _g(E.GHOST, 12, 0.9, 3.0),
       _g(E.BLINKER, 10, 0.8, 4.0), _g(E.NULLIFIER, 10, 0.8, 5.0)),
    # Derniere vague normale avant le boss final : on evite le pic x2 de PV qui en
    # faisait de facto une seconde vague de boss (PV ramenes de ~44 200 a ~36 500).
    _w(39, "Final Vanguard", N, _g(E.SENTINEL, 6, 0.8), _g(E.SIPHON, 6, 1.0, 3.0),
       _g(E.HUNTER, 10, 0.45, 5.0), _g(E.CRUSHER, 2, 2.5, 5.0), _g(E.BULWARK, 2, 3.0, 7.0),
       _g(E.MENDER, 3, 2.0, 4.0), _g(E.COLOSSUS, 2, 2.5, 8.0)),
    _w(40, "BOSS: TITAN", B, _g(E.BOSS_TITAN, 1, 1.0), _g(E.ARMORED, 12, 1.0, 6.0),
       _g(E.SENTINEL, 10, 0.8, 10.0)),
)
WAVE_BY_NUMBER: Final[dict[int, WaveDef]] = {w.number: w for w in WAVES}

FIRST_WAVE_COUNTDOWN: Final = 30.0
WAVE_COUNTDOWN: Final = 18.0          # temps de préparation entre deux vagues
SPAWN_STAGGER: Final = 0.0            # jitter de spawn (0 = désactivé)


def wave_hp_mult(wave: int, boss: bool = False) -> float:
    """Multiplicateur de PV d'une vague (avant difficulté et niveau)."""
    if wave <= TOTAL_WAVES:
        mult = HP_GROWTH ** (wave - 1)
    else:
        mult = HP_GROWTH ** (TOTAL_WAVES - 1) * INFINITE_HP_GROWTH ** (wave - TOTAL_WAVES)
    return mult ** BOSS_HP_EXPONENT if boss else mult


def wave_reward_mult(wave: int) -> float:
    return 1.0 + REWARD_GROWTH_PER_WAVE * (wave - 1)


# =============================================================================
# 8. ÉCONOMIE
# =============================================================================

WAVE_BONUS_BASE: Final = 50
WAVE_BONUS_PER_WAVE: Final = 4
INTEREST_RATE: Final = 0.04           # 4 % de l'argent épargné par fin de vague
INTEREST_CAP: Final = 120             # intérêt maximal par vague (anti-hoarding)
EARLY_CALL_BONUS_PER_SEC: Final = 1.0  # bonus par seconde économisée
EARLY_CALL_BONUS_CAP: Final = 25
MONEY_CAP: Final = 99999


def wave_end_bonus(wave: int, money: int, interest_bonus: float = 0.0,
                   bonus_mult: float = 0.0) -> tuple[int, int]:
    """Retourne (bonus_fixe, intérêts) pour une fin de vague."""
    fixed = int((WAVE_BONUS_BASE + WAVE_BONUS_PER_WAVE * wave) * (1.0 + bonus_mult))
    interest = int(min(money * (INTEREST_RATE + interest_bonus), INTEREST_CAP))
    return fixed, max(0, interest)


def tower_cost(kind: TowerKind, owned_same_kind: int, discount: float = 0.0) -> int:
    """Prix d'une nouvelle tour : le coût monte avec le nombre de tours identiques."""
    scale = min(TOWER_COST_SCALING * owned_same_kind, TOWER_COST_SCALING_CAP)
    return max(1, round(TOWERS[kind].cost * (1.0 + scale) * (1.0 + discount)))


def sell_value(invested: int, refund_bonus: float = 0.0) -> int:
    return int(invested * min(SELL_REFUND + refund_bonus, SELL_REFUND_MAX))


# =============================================================================
# 9. DIFFICULTÉS ET NIVEAUX
# =============================================================================


@dataclass(frozen=True, slots=True)
class DifficultyDef:
    name: str
    hp_mult: float
    speed_mult: float
    reward_mult: float
    start_money: int
    start_lives: int
    xp_mult: float
    color: Color


DIFFICULTIES: Final[dict[Difficulty, DifficultyDef]] = {
    Difficulty.EASY: DifficultyDef("Easy", 0.80, 0.95, 1.15, 450, 30, 0.6, (90, 255, 160)),
    Difficulty.NORMAL: DifficultyDef("Normal", 1.00, 1.00, 1.00, 380, 20, 1.0, (90, 190, 255)),
    Difficulty.HARD: DifficultyDef("Hard", 1.25, 1.05, 0.92, 320, 15, 1.6, (255, 190, 70)),
    # Les deux modes extremes evitent la « double peine » (PV qui montent + argent
    # qui baisse + vies qui fondent) : assez de vies pour encaisser une fuite de boss
    # et un revenu un peu releve, tout en gardant des PV et une vitesse eleves.
    # Cauchemar+ reste STRICTEMENT plus dur que Cauchemar (PV, vitesse, vies,
    # revenu) sans tomber dans l'impossible : verifie gagnable avec un plateau
    # large comme avec un plateau etroit (voir compte rendu d'equilibrage).
    Difficulty.NIGHTMARE: DifficultyDef("Nightmare", 1.55, 1.10, 0.90, 300, 18, 2.5, (255, 70, 110)),
    Difficulty.NIGHTMARE_PLUS: DifficultyDef(
        "Nightmare+", 1.72, 1.16, 0.87, 300, 17, 3.5, (255, 40, 90)),
}
# Difficulté à partir de laquelle des ennemis « élites » nommés apparaissent.
ELITE_MIN_DIFFICULTY: Final = Difficulty.NIGHTMARE_PLUS

# Déblocage progressif : chaque difficulté demande d'avoir terminé la précédente
# au moins une fois (peu importe le niveau). None = disponible dès le début.
DIFFICULTY_UNLOCK_REQUIRES: Final[dict[Difficulty, "Difficulty | None"]] = {
    Difficulty.EASY: None,
    Difficulty.NORMAL: None,
    Difficulty.HARD: Difficulty.NORMAL,
    Difficulty.NIGHTMARE: Difficulty.HARD,
    Difficulty.NIGHTMARE_PLUS: Difficulty.NIGHTMARE,
}


@dataclass(frozen=True, slots=True)
class LevelMod:
    """Modificateurs d'équilibrage d'un niveau (la géométrie vit dans map.py)."""
    id: int
    name: str
    subtitle: str
    hp_mult: float = 1.0
    air_hp_mult: float = 1.0
    reward_mult: float = 1.0
    start_money_bonus: int = 0


LEVEL_MODS: Final[tuple[LevelMod, ...]] = (
    LevelMod(1, "Genesis", "A single path. Learn the basics.", 1.05, 1.0, 1.0, 0),
    LevelMod(2, "Fork", "The path splits: do not protect just one branch.", 1.08, 1.0, 1.0, 30),
    LevelMod(3, "Triad", "Three entrances converge on the base.", 1.12, 1.0, 1.05, 50),
    LevelMod(4, "Scarcity", "Only 14 slots: every tower counts.", 1.10, 1.0, 1.20, 100),
    LevelMod(5, "Labyrinth", "Build your own path. Flyers ignore it.", 1.00, 1.25, 1.00, 150),
    LevelMod(6, "Crossroads", "Two roads cross: cover the intersection.", 1.08, 1.0, 1.05, 60),
    LevelMod(7, "Coil", "A long winding path: travel time is your ally.", 1.16, 1.0, 1.10, 120),
    LevelMod(8, "Citadel", "Second maze: carve your path between the walls.", 1.12, 1.25, 1.05, 180),
    LevelMod(9, "Meridian", "Four entrances, one central base: hold all four lanes.", 1.14, 1.05, 1.15, 160),
    LevelMod(10, "Vault", "Tight corridors: one good spot covers several passages.", 1.28, 1.15, 1.15, 120),
)
TOTAL_LEVELS: Final = len(LEVEL_MODS)

# Étoiles : 1 = victoire, 2 = au moins 50 % des vies, 3 = au moins 90 % des vies.
STAR_LIVES_RATIO_2: Final = 0.50
STAR_LIVES_RATIO_3: Final = 0.90

# Mode infini
INFINITE_UNLOCK_LEVEL_STARS: Final = 1  # étoiles requises sur un niveau pour y jouer en infini
LEADERBOARD_SIZE: Final = 10

# =============================================================================
# 10. POUVOIRS ACTIFS
# =============================================================================


@dataclass(frozen=True, slots=True)
class PowerDef:
    kind: PowerKind
    name: str
    desc: str
    key: str
    cooldown: float
    duration: float
    value: float                       # dégâts / intensité selon le pouvoir
    radius: float
    color: Color


POWERS: Final[dict[PowerKind, PowerDef]] = {
    PowerKind.AIRSTRIKE: PowerDef(
        PowerKind.AIRSTRIKE, "Air Strike",
        "Devastating bombardment on the targeted area.", "power_1",
        cooldown=90.0, duration=0.0, value=450.0, radius=120.0, color=(255, 120, 60)),
    PowerKind.FREEZE: PowerDef(
        PowerKind.FREEZE, "Global Freeze",
        "Freezes all enemies (bosses are only slowed by 50%).", "power_2",
        cooldown=120.0, duration=4.0, value=0.5, radius=0.0, color=(130, 225, 255)),
    PowerKind.CASH_BOOST: PowerDef(
        PowerKind.CASH_BOOST, "Cash Boost",
        "+50% kill rewards for 15 s.", "power_3",
        cooldown=150.0, duration=15.0, value=0.5, radius=0.0, color=(255, 214, 90)),
    PowerKind.TIME_WARP: PowerDef(
        PowerKind.TIME_WARP, "Time Slow",
        "Slows the whole battlefield for 6 s: towers and projectiles keep their speed.",
        "power_4", cooldown=140.0, duration=6.0, value=0.35, radius=0.0, color=(170, 120, 255)),
}
# Multiplicateur de vitesse des ennemis pendant un Ralentissement temporel (value = facteur).
TIME_WARP_ENEMY_FACTOR: Final = 0.35

# =============================================================================
# 11. MÉTA-PROGRESSION : XP ET TALENTS
# =============================================================================

XP_PER_WAVE: Final = 8
XP_VICTORY: Final = 120
XP_PER_STAR: Final = 40
XP_INFINITE_PER_WAVE: Final = 12      # le mode infini rapporte un peu plus par vague
TALENT_POINTS_PER_LEVEL: Final = 1

# Score (classement local du mode infini et meilleur score par niveau)
SCORE_PER_WAVE: Final = 100
SCORE_PER_KILL: Final = 2
SCORE_PER_LIFE: Final = 50            # par vie restante
SCORE_VICTORY_BONUS: Final = 1000


def xp_for_level(level: int) -> int:
    """XP nécessaire pour passer du niveau `level` au suivant."""
    return 120 + 40 * level


def level_from_xp(total_xp: int) -> tuple[int, int, int]:
    """Retourne (niveau, xp_dans_le_niveau, xp_requise_pour_le_suivant)."""
    level, remaining = 1, max(0, total_xp)
    while remaining >= xp_for_level(level):
        remaining -= xp_for_level(level)
        level += 1
    return level, remaining, xp_for_level(level)


def run_xp(waves_cleared: int, victory: bool, stars: int, difficulty: Difficulty,
           infinite: bool = False) -> int:
    per_wave = XP_INFINITE_PER_WAVE if infinite else XP_PER_WAVE
    base = waves_cleared * per_wave + (XP_VICTORY if victory else 0) + stars * XP_PER_STAR
    return int(base * DIFFICULTIES[difficulty].xp_mult)


@dataclass(frozen=True, slots=True)
class TalentDef:
    id: str
    name: str
    desc: str
    branch: TalentBranch
    effect: str                        # clé agrégée par talent_bonus()
    per_rank: float
    max_rank: int
    cost: int = 1                      # points par rang
    requires: tuple[str, int] | None = None  # (id du talent requis, rang minimum)


_T = TalentDef
_ECO, _OFF, _UTL = TalentBranch.ECONOMY, TalentBranch.OFFENSE, TalentBranch.UTILITY

TALENTS: Final[dict[str, TalentDef]] = {t.id: t for t in (
    # Économie
    _T("bank", "Starting Funds", "+25 starting money per rank.", _ECO, "start_money", 25, 5),
    _T("savings", "Savings", "+0.5% interest per rank.", _ECO, "interest", 0.005, 4, 1, ("bank", 2)),
    _T("bounty", "Bounties", "+4% money per kill per rank.", _ECO, "kill_reward", 0.04, 5),
    _T("salvage", "Salvage", "+3% sell refund per rank.", _ECO, "sell_refund", 0.03, 4),
    _T("haggle", "Negotiation", "-2% tower prices per rank.", _ECO, "build_cost", -0.02, 5, 1, ("bounty", 2)),
    # Offensif
    _T("firepower", "Firepower", "+3% damage per rank.", _OFF, "damage", 0.03, 5),
    _T("tempo", "Fire Rate", "+3% fire rate per rank.", _OFF, "rate", 0.03, 5),
    _T("reach", "Reach", "+2% range per rank.", _OFF, "range", 0.02, 5),
    _T("pierce_t", "Penetration", "+4% armor penetration per rank.", _OFF, "armor_pen", 0.04, 4, 1, ("firepower", 2)),
    _T("elemental", "Elemental Mastery", "+5% fire/ice/electric/poison damage per rank.",
       _OFF, "elemental", 0.05, 3, 2, ("reach", 2)),
    # Utilité
    _T("hull", "Reinforced Hull", "+2 starting lives per rank.", _UTL, "start_lives", 2, 3, 2),
    _T("recharge", "Fast Recharge", "-5% power cooldown per rank.", _UTL, "power_cooldown", -0.05, 5),
    _T("potency", "Power Strength", "+10% power effectiveness per rank.",
       _UTL, "power_strength", 0.10, 4, 1, ("recharge", 2)),
    _T("rush_t", "Early Call", "+15% early-launch bonus per rank.", _UTL, "early_bonus", 0.15, 3),
    _T("wavebonus", "Wave Bonus", "+5% end-of-wave bonus per rank.", _UTL, "wave_bonus", 0.05, 4),
    # --- Ultimes : 1 seul rang, exigent un fort investissement dans la branche ---
    _T("tycoon", "Tycoon", "ULTIMATE: +20% gold per kill.", _ECO, "kill_reward", 0.20, 1, 3, ("haggle", 3)),
    _T("overdrive", "Overdrive", "ULTIMATE: +15% damage.", _OFF, "damage", 0.15, 1, 3, ("elemental", 2)),
    _T("aegis", "Aegis Protocol", "ULTIMATE: +4 starting lives.", _UTL, "start_lives", 4, 1, 3, ("potency", 2)),
)}
# Talents marqués « ultimes » (mis en avant dans l'IHM).
ULTIMATE_TALENTS: Final[frozenset[str]] = frozenset({"tycoon", "overdrive", "aegis"})


def talent_bonus(ranks: Mapping[str, int], effect: str) -> float:
    """Somme des bonus de tous les talents ayant l'effet `effect`."""
    total = 0.0
    for t in TALENTS.values():
        if t.effect == effect:
            total += t.per_rank * min(ranks.get(t.id, 0), t.max_rank)
    return total


def talent_can_buy(ranks: Mapping[str, int], talent_id: str, points: int) -> bool:
    t = TALENTS[talent_id]
    rank = ranks.get(talent_id, 0)
    if rank >= t.max_rank or points < t.cost:
        return False
    if t.requires is not None:
        req_id, req_rank = t.requires
        if ranks.get(req_id, 0) < req_rank:
            return False
    return True


# =============================================================================
# 11 bis. CONTENU AVANCÉ : MUTATIONS, ÉLITES, SUCCÈS, DÉFI QUOTIDIEN, GHOSTS
# =============================================================================


@dataclass(frozen=True, slots=True)
class MutationDef:
    """Modificateur aléatoire appliqué à une vague à partir de MUTATION_START_WAVE."""
    id: str
    name: str
    desc: str
    hp_mult: float = 1.0
    speed_mult: float = 1.0
    reward_mult: float = 1.0
    count_mult: float = 1.0
    color: Color = (255, 255, 255)


MUTATION_START_WAVE: Final = 20    # premières vagues susceptibles d'être mutagènes
MUTATION_CHANCE: Final = 0.5       # probabilité qu'une vague >= 20 soit mutagène
MUTATIONS: Final[tuple[MutationDef, ...]] = (
    MutationDef("tough", "Hardened", "Enemies +40% HP.", hp_mult=1.40, color=(255, 120, 120)),
    MutationDef("swift", "Swift", "Enemies +20% speed.", speed_mult=1.20, color=(120, 220, 255)),
    MutationDef("horde", "Horde", "+35% enemies, +15% gold.",
                count_mult=1.35, reward_mult=1.15, color=(255, 210, 120)),
    MutationDef("gilded", "Gilded", "Enemies +70% HP but +50% gold.",
                hp_mult=1.70, reward_mult=1.50, color=(255, 235, 120)),
    MutationDef("ancient", "Ancient", "Enemies +25% HP and +10% speed.",
                hp_mult=1.25, speed_mult=1.10, color=(205, 140, 255)),
)
MUTATION_BY_ID: Final[dict[str, MutationDef]] = {m.id: m for m in MUTATIONS}
# Les vagues de boss ne sont jamais mutées.
MUTATION_SKIPS_BOSS: Final = True


@dataclass(frozen=True, slots=True)
class EliteDef:
    """Variante « élite » nommée d'un ennemi ordinaire (hautes difficultés)."""
    id: str
    name: str
    hp_mult: float
    speed_mult: float
    reward_mult: float
    color: Color
    aura: str = ""          # "", "armor", "haste", "shield", "heal"


ELITES: Final[tuple[EliteDef, ...]] = (
    EliteDef("warden", "Guardian", 1.8, 1.0, 2.2, (255, 90, 90), "armor"),
    EliteDef("runner", "Courier", 1.4, 1.35, 2.0, (90, 255, 180), "haste"),
    EliteDef("juggernaut", "Ram", 2.4, 0.85, 3.0, (255, 160, 60)),
    EliteDef("phantom", "Phantom", 1.5, 1.2, 2.4, (180, 150, 255), "shield"),
    EliteDef("mender", "Bloodthirsty", 1.6, 1.0, 2.4, (120, 255, 140), "heal"),
)
ELITE_CHANCE: Final = 0.18         # part des ennemis promus en élite (hors boss / immunisés)


@dataclass(frozen=True, slots=True)
class AchievementDef:
    """Succès : seuil franchi sur une statistique → bonus d'XP."""
    id: str
    name: str
    desc: str
    xp: int
    stat: str            # clé de Stats, ou valeur dérivée : "stars", "levels", "towers"
    target: int
    category: str = "medium"   # easy | medium | hard | secret
    icon: str = "trophy"       # nom d'une icône de icons.py
    crowns: int = 0            # récompense en couronnes (monnaie des caisses)
    title: str = ""            # titre de profil débloqué par ce succès

    @property
    def secret(self) -> bool:
        return self.category == "secret"


ACHIEVEMENTS: Final[tuple[AchievementDef, ...]] = (
    AchievementDef("first_blood", "First Blood", "Repel a wave.", 30, "total_waves", 1),
    AchievementDef("veteran", "Veteran", "Finish 5 games.", 60, "games_played", 5),
    AchievementDef("victor", "Victor", "Win a game.", 80, "victories", 1),
    AchievementDef("perfect", "Without a Scratch", "Win without losing a single life.",
                   150, "perfect_victories", 1),
    AchievementDef("impeccable", "Flawless", "Win 3 games without losing a life.",
                   220, "perfect_victories", 3),
    AchievementDef("hunter", "Hunter", "1,000 total kills.", 90, "total_kills", 1000),
    AchievementDef("exterminator", "Exterminator", "10,000 total kills.",
                   250, "total_kills", 10000),
    AchievementDef("boss_slayer", "Boss Slayer", "Take down 5 bosses.", 120, "bosses_killed", 5),
    AchievementDef("elite_breaker", "Elite Breaker", "Eliminate 10 elites.", 140, "elites_killed", 10),
    AchievementDef("endless", "Endless", "Reach wave 50 in infinite mode.", 200, "best_infinite_wave", 50),
    AchievementDef("nightmare", "Nightmare Survivor", "Win on Nightmare or Nightmare+.",
                   220, "nightmare_wins", 1),
    AchievementDef("collector", "Collector", "Collect 16 stars.", 180, "stars", 16),
)
# Catégorie, icône, couronnes et titre des succès historiques (leurs conditions ne changent pas).
_LEGACY_META: Final[dict[str, tuple[str, str, int, str]]] = {
    "first_blood": ("easy", "chevrons", 15, ""), "veteran": ("easy", "play", 20, ""),
    "victor": ("easy", "trophy", 25, "Victor"), "perfect": ("hard", "shield", 60, "Untouchable"),
    "impeccable": ("hard", "shield", 120, "Flawless"), "hunter": ("medium", "skull", 40, "Hunter"),
    "exterminator": ("hard", "skull", 150, "Exterminator"),
    "boss_slayer": ("medium", "beast", 60, "Giant Slayer"),
    "elite_breaker": ("medium", "bolt", 70, ""), "endless": ("hard", "flame", 120, "Endless"),
    "nightmare": ("hard", "moon", 140, "Nightmare Survivor"),
    "collector": ("medium", "star", 90, "Stargazer"),
}


def _A(id: str, name: str, desc: str, xp: int, crowns: int, stat: str, target: int,
       category: str, icon: str, title: str = "") -> AchievementDef:
    return AchievementDef(id, name, desc, xp, stat, target, category, icon, crowns, title)


_NEW_ACHIEVEMENTS: Final[tuple[AchievementDef, ...]] = (
    # ---- faciles : premiers pas ----------------------------------------------------
    _A("first_steps", "First Steps", "Play your first game.", 20, 10, "games_played", 1,
       "easy", "play", "Recruit"),
    _A("warming_up", "Warming Up", "Repel 25 waves in total.", 30, 15, "total_waves", 25,
       "easy", "chevrons"),
    _A("lesson", "Lesson Learned", "Lose a game. It happens.", 20, 10, "defeats", 1,
       "easy", "skull"),
    _A("first_hundred", "First Hundred", "Reach 100 total kills.", 30, 15, "total_kills", 100,
       "easy", "skull"),
    _A("rising", "Rising", "Reach player level 3.", 40, 20, "player_level", 3, "easy", "star"),
    _A("arsenal", "Arsenal", "Unlock 4 towers.", 50, 25, "towers", 4, "easy", "tower"),
    _A("curious", "Curious", "Open your first crate.", 30, 15, "crates_opened", 1, "easy",
       "chest"),
    _A("fashion", "Fashion Sense", "Own your first skin.", 30, 15, "skins_owned", 1, "easy",
       "star"),
    _A("reporting", "Reporting In", "Claim your first daily reward.", 30, 15, "login_total", 1,
       "easy", "gift"),
    _A("pathfinder", "Pathfinder", "Clear 2 levels.", 40, 20, "levels", 2, "easy", "chevrons"),
    _A("star_pupil", "Star Pupil", "Collect 3 stars.", 40, 20, "stars", 3, "easy", "star"),
    _A("pocket_change", "Pocket Change", "Earn 100 crowns in total.", 30, 0, "crowns_earned",
       100, "easy", "crown"),
    # ---- intermédiaires ------------------------------------------------------------
    _A("wall_of_steel", "Wall of Steel", "Repel 200 waves in total.", 90, 40, "total_waves",
       200, "medium", "shield", "Wall of Steel"),
    _A("cull", "Cull", "Reach 3,000 total kills.", 100, 45, "total_kills", 3000, "medium",
       "skull"),
    _A("seasoned", "Seasoned", "Finish 25 games.", 100, 45, "games_played", 25, "medium", "play"),
    _A("conqueror", "Conqueror", "Win 5 games.", 110, 50, "victories", 5, "medium", "trophy",
       "Conqueror"),
    _A("warlord", "Warlord", "Win 10 games.", 160, 70, "victories", 10, "medium", "trophy"),
    _A("giant_slayer", "Giant Slayer", "Defeat your first boss.", 70, 30, "bosses_killed", 1,
       "medium", "beast"),
    _A("cartographer", "Cartographer", "Clear 5 levels.", 120, 55, "levels", 5, "medium",
       "chevrons", "Cartographer"),
    _A("constellation", "Constellation", "Collect 10 stars.", 110, 50, "stars", 10, "medium",
       "star"),
    _A("holding_line", "Holding the Line", "Repel 20 waves in a single run.", 90, 40,
       "max_run_waves", 20, "medium", "shield"),
    _A("rampage", "Rampage", "Get 500 kills in a single run.", 90, 40, "max_run_kills", 500,
       "medium", "bolt"),
    _A("on_a_roll", "On a Roll", "Win 3 games in a row.", 110, 50, "best_win_streak", 3,
       "medium", "flame", "On a Roll"),
    _A("unknown", "Into the Unknown", "Reach wave 20 in infinite mode.", 100, 45,
       "best_infinite_wave", 20, "medium", "flame"),
    _A("endurance", "Endurance Training", "Play 5 infinite runs.", 80, 35, "infinite_runs", 5,
       "medium", "flame"),
    _A("tempered", "Tempered", "Win on Hard or above.", 120, 55, "hard_wins", 1, "medium",
       "shield"),
    _A("gambler", "Gambler", "Open 10 crates.", 80, 35, "crates_opened", 10, "medium", "chest",
       "Gambler"),
    _A("wardrobe", "Wardrobe", "Own 10 skins.", 90, 40, "skins_owned", 10, "medium", "star"),
    _A("vet_tower", "Veteran Tower", "Unlock a prestige skin.", 80, 35, "prestige_unlocked",
       1, "medium", "tower"),
    _A("regular", "Regular", "Reach a 3-day login streak.", 60, 40, "login_best", 3, "medium",
       "calendar"),
    _A("habit", "Creature of Habit", "Reach a 7-day login streak.", 120, 80, "login_best", 7,
       "medium", "calendar", "Creature of Habit"),
    _A("challenger", "Challenger", "Complete 3 daily challenges.", 100, 45, "daily_runs", 3,
       "medium", "bolt"),
    _A("commander", "Seasoned Commander", "Reach player level 10.", 120, 55, "player_level",
       10, "medium", "star", "Commander"),
    # ---- difficiles ----------------------------------------------------------------
    _A("reaper", "Reaper", "Reach 25,000 total kills.", 300, 150, "total_kills", 25000,
       "hard", "skull", "Reaper"),
    _A("legend", "Legend", "Win 30 games.", 320, 160, "victories", 30, "hard", "trophy",
       "Legend"),
    _A("unbroken", "Unbroken", "Win a full campaign run (40 waves).", 200, 90, "max_run_waves",
       40, "hard", "shield", "Unbroken"),
    _A("iron_will", "Iron Will", "Win 10 times on Hard or above.", 260, 120, "hard_wins", 10,
       "hard", "shield", "Iron Will"),
    _A("tamer", "Nightmare Tamer", "Win 5 times on Nightmare or above.", 320, 160,
       "nightmare_wins", 5, "hard", "moon", "Nightmare Tamer"),
    _A("realm", "Conqueror of the Realm", "Clear all 10 levels.", 300, 150, "levels", 10,
       "hard", "chevrons", "Realm Conqueror"),
    _A("full_stars", "Full Constellation", "Collect 30 stars.", 320, 160, "stars", 30, "hard",
       "star", "Starbound"),
    _A("beyond", "Beyond Reason", "Reach wave 60 in infinite mode.", 300, 150,
       "best_infinite_wave", 60, "hard", "flame", "Beyond Reason"),
    _A("unstoppable", "Unstoppable", "Win 10 games in a row.", 320, 160, "best_win_streak", 10,
       "hard", "flame", "Unstoppable"),
    _A("overkill", "Overkill", "Get 2,000 kills in a single run.", 220, 100, "max_run_kills",
       2000, "hard", "bolt"),
    _A("titan_bane", "Titan Bane", "Defeat 25 bosses.", 260, 120, "bosses_killed", 25, "hard",
       "beast", "Titan Bane"),
    _A("immaculate", "Immaculate", "Win 10 games without losing a life.", 340, 170,
       "perfect_victories", 10, "hard", "shield", "Immaculate"),
    _A("hall_of_fame", "Hall of Fame", "Unlock 10 prestige skins.", 260, 120,
       "prestige_unlocked", 10, "hard", "tower"),
    _A("wardrobe_master", "Wardrobe Master", "Own 60 skins.", 260, 120, "skins_owned", 60,
       "hard", "star", "Fashion Icon"),
    _A("devoted", "Devoted", "Reach a 30-day login streak.", 400, 300, "login_best", 30, "hard",
       "calendar", "Faithful"),
    _A("grandmaster", "Grandmaster", "Reach player level 30.", 300, 150, "player_level", 30,
       "hard", "star", "Grandmaster"),
    _A("full_arsenal", "Full Arsenal", "Unlock all 12 towers.", 200, 90, "towers", 12, "hard",
       "tower"),
    # ---- secrets (cachés jusqu'au déblocage) ---------------------------------------------
    _A("hw_king", "Pumpkin King", "Complete the Halloween event reward track.", 300, 150,
       "event_halloween_points", 1800, "hard", "skull", "Pumpkin King"),
    _A("xm_hero", "Yuletide Hero", "Complete the Christmas event reward track.", 300, 150,
       "event_christmas_points", 1800, "hard", "star", "Yuletide Hero"),
    _A("su_champion", "Sun Champion", "Complete the Summer event reward track.", 300, 150,
       "event_summer_points", 1800, "hard", "flame", "Sun Champion"),
    _A("night_owl", "Night Owl", "Play a game between midnight and 5 AM.", 100, 60,
       "night_runs", 1, "secret", "moon", "Night Owl"),
    _A("early_bird", "Early Bird", "Play a game between 5 and 7 AM.", 100, 60, "early_runs",
       1, "secret", "moon", "Early Bird"),
    _A("by_a_thread", "By a Thread", "Win with exactly one life left.", 160, 90,
       "last_life_wins", 1, "secret", "heart", "Survivor"),
    _A("jackpot", "Jackpot", "Pull an Exotic skin from a crate.", 200, 120, "exotics_found", 1,
       "secret", "gift", "Fortune's Favourite"),
    _A("fashionista", "Fashionista", "Equip a prestige skin.", 80, 50, "prestige_equipped", 1,
       "secret", "star", "Fashionista"),
    _A("hoard", "Dragon's Hoard", "Hold 5,000 crowns at once.", 150, 0, "crowns_held", 5000,
       "secret", "crown", "Dragon's Hoard"),
    _A("bad_day", "Bad Day", "Lose 10 games.", 80, 50, "defeats", 10, "secret", "skull",
       "Stubborn"),
    _A("sleepless", "Sleepless", "Finish 100 games.", 200, 100, "games_played", 100, "secret",
       "play", "Sleepless"),
    _A("crowned", "Crowned", "Earn 10,000 crowns in total.", 180, 0, "crowns_earned", 10000,
       "secret", "crown", "The Crowned"),
)

ACHIEVEMENTS: Final[tuple[AchievementDef, ...]] = tuple(
    dataclasses.replace(a, category=_LEGACY_META[a.id][0], icon=_LEGACY_META[a.id][1],
                        crowns=_LEGACY_META[a.id][2], title=_LEGACY_META[a.id][3])
    for a in ACHIEVEMENTS) + _NEW_ACHIEVEMENTS
ACHIEVEMENT_CATEGORIES: Final[tuple[str, ...]] = ("easy", "medium", "hard", "secret")
ACHIEVEMENT_BY_ID: Final[dict[str, AchievementDef]] = {a.id: a for a in ACHIEVEMENTS}
TITLED_ACHIEVEMENTS: Final[tuple[AchievementDef, ...]] = tuple(a for a in ACHIEVEMENTS if a.title)


@dataclass(frozen=True, slots=True)
class DailyMod:
    """Modificateur du défi quotidien (deux tirés par jour, déterministes)."""
    id: str
    name: str
    desc: str
    hp_mult: float = 1.0
    speed_mult: float = 1.0
    reward_mult: float = 1.0
    start_money_bonus: int = 0
    xp_mult: float = 1.0
    color: Color = (255, 255, 255)


DAILY_MODS: Final[tuple[DailyMod, ...]] = (
    DailyMod("blitz", "Blitz", "-20% HP, +20% speed.",
             hp_mult=0.80, speed_mult=1.20, color=(120, 220, 255)),
    DailyMod("austerity", "Austerity", "-200 starting gold, +30% gold per kill.",
             start_money_bonus=-200, reward_mult=1.30, color=(255, 190, 120)),
    DailyMod("warchest", "War Chest", "+200 starting gold.",
             start_money_bonus=200, color=(255, 235, 120)),
    DailyMod("fortified", "Fortified", "Enemies +25% HP, +40% XP.",
             hp_mult=1.25, xp_mult=1.40, color=(255, 120, 150)),
    DailyMod("feather", "Feather", "Enemies -10% HP, +15% speed.",
             hp_mult=0.90, speed_mult=1.15, color=(160, 255, 200)),
    DailyMod("bounty", "Daily Bonus", "+25% gold per kill.",
             reward_mult=1.25, color=(255, 214, 90)),
)
DAILY_MOD_COUNT: Final = 2


def daily_mods_for(day: date) -> tuple[DailyMod, ...]:
    """Modificateurs du défi quotidien : même tirage pour tout le monde un jour donné."""
    n = len(DAILY_MODS)
    idx = day.toordinal() * 7
    picks = [DAILY_MODS[idx % n], DAILY_MODS[(idx + 3) % n]]
    if picks[0].id == picks[1].id:                     # collision improbable : on décale
        picks[1] = DAILY_MODS[(idx + 4) % n]
    return tuple(picks)


def daily_mod_multipliers(day: date) -> tuple[float, float, float, int, float]:
    """Facteurs cumulés du défi quotidien : (PV, vitesse, or, or_départ, XP)."""
    hp = speed = reward = xp = 1.0
    money = 0
    for m in daily_mods_for(day):
        hp *= m.hp_mult
        speed *= m.speed_mult
        reward *= m.reward_mult
        xp *= m.xp_mult
        money += m.start_money_bonus
    return hp, speed, reward, money, xp


def roll_mutation(wave: int, tag: WaveTag, rng) -> MutationDef | None:
    """Tire une mutation pour une vague (None si la vague n'est pas mutagène)."""
    if wave < MUTATION_START_WAVE or (MUTATION_SKIPS_BOSS and tag == WaveTag.BOSS):
        return None
    if rng.random() >= MUTATION_CHANCE:
        return None
    return rng.choice(MUTATIONS)


@dataclass(frozen=True, slots=True)
class GhostRun:
    """Trace minimale d'une partie, rejouable en défi asynchrone (ghost seedé)."""
    level_id: int
    difficulty: str
    infinite: bool
    seed: int
    waves_cleared: int
    score: int
    kills: int


REPLAY_MAX_GHOSTS: Final = 5       # ghosts conservés par niveau


# =============================================================================
# 12. SAUVEGARDE ET TUTORIEL
# =============================================================================

SAVE_FILE: Final = "neon_bastion_save.json"
SAVE_VERSION: Final = 1
TUTORIAL_LEVEL_ID: Final = 1

# Diapositives d'introduction (titre, 2 lignes courtes, schéma affiché).
# Le schéma est dessiné par ui.py à partir de la clé (aucune image externe).
TUTORIAL_SLIDES: Final[tuple[tuple[str, tuple[str, str], str], ...]] = (
    ("Your Objective",
     ("Defend the base at the end of the path.",
      "No enemy must reach it."),
     "objective"),
    ("Place a Tower",
     ("Pick a tower, then click a blue tile.",
      "Each tower covers a range around itself."),
     "tower"),
    ("Money",
     ("Killing enemies earns money.",
      "Spend it to place and upgrade your towers."),
     "money"),
    ("Enemies",
     ("Armored, flying, shielded: they are all different.",
      "Adapt your towers to their weaknesses."),
     "enemy"),
    ("Waves",
     ("Enemies arrive in successive waves.",
      "Launch one early to earn a gold bonus."),
     "wave"),
    ("Upgrade",
     ("Click a placed tower to open its panel.",
      "Upgrade it or choose a specialization."),
     "upgrade"),
)

# Session guidée en jeu : (identifiant, consigne, indication de clic).
TUTORIAL_STEPS: Final[tuple[tuple[str, str, str], ...]] = (
    ("build", "Pick a tower in the right-hand panel.", "Click a tower card"),
    ("place", "Place it on a build tile on the map.", "Click a blue tile"),
    ("panel", "Tower placed and selected: upgrade it.", "Click Upgrade"),
    ("wave", "Launch the first wave when you are ready.", "Click Launch now"),
    ("goal", "Goal: survive every wave!", ""),
)
TUTORIAL_START_MONEY: Final = 1500
TUTORIAL_START_LIVES: Final = 50
TUTORIAL_FIRST_WAVE_DELAY: Final = 90.0

# =============================================================================
# 13. OUTILS DE VALIDATION ET RAPPORT D'ÉQUILIBRAGE
# =============================================================================


def level_dps(lv: TowerLevel) -> float:
    """DPS théorique mono-cible (hors brûlure/poison/zone/chaîne)."""
    return lv.damage / lv.cooldown if lv.cooldown > 0 else 0.0


def validate_config() -> None:
    """Détecte les oublis grossiers dès l'import (lève AssertionError)."""
    assert set(TOWERS) == set(TowerKind), "Tower missing from TOWERS"
    assert set(ENEMIES) == set(EnemyKind), "Enemy missing from ENEMIES"
    assert set(TOWER_ORDER) == set(TowerKind) and len(TOWER_ORDER) == len(TowerKind)
    assert set(TOWER_UNLOCK_LEVEL) == set(TowerKind)
    assert set(TOWER_HOTKEY) == set(TowerKind), "Tower hotkey missing"
    assert set(LEVEL_BIOME) <= set(BIOMES), "Unknown biome in LEVEL_BIOME"
    for kind, tdef in TOWERS.items():
        assert tdef.kind == kind
        assert len(tdef.levels) == 3, f"{kind}: 3 levels expected"
        assert len(tdef.specs) == 2, f"{kind}: 2 specializations expected"
        assert tdef.levels[0].upgrade_cost == 0, f"{kind}: level 1 must cost 0"
    for kind, edef in ENEMIES.items():
        assert edef.kind == kind and edef.hp > 0 and edef.speed > 0
        assert set(edef.resist) == set(DamageType), f"{kind}: incomplete resistances"
        if edef.summon_kind is not None:
            assert edef.summon_interval > 0 and edef.summon_count > 0
        if edef.heal_radius > 0.0:
            assert edef.heal_amount > 0 and edef.heal_interval > 0, f"{kind}: incomplete healing"
        if edef.protect_radius > 0.0:
            assert edef.protect_armor > 0 or edef.protect_dr > 0, f"{kind}: empty protection"
        if edef.haste_radius > 0.0:
            assert edef.haste_mult > 1.0, f"{kind}: haste without effect"
        if edef.blink_interval > 0.0:
            assert edef.blink_distance > 0, f"{kind}: blink without distance"
    assert [w.number for w in WAVES] == list(range(1, TOTAL_WAVES + 1)), "Waves are not contiguous"
    for n in (10, 20, 30, 40, TOTAL_WAVES):
        assert WAVE_BY_NUMBER[n].tag == WaveTag.BOSS, f"Wave {n} must be a boss"
    assert set(DIFFICULTIES) == set(Difficulty)
    assert set(POWERS) == set(PowerKind)
    assert len(LEVEL_MODS) == TOTAL_LEVELS == 10
    for t in TALENTS.values():
        if t.requires:
            assert t.requires[0] in TALENTS and t.requires[1] <= TALENTS[t.requires[0]].max_rank
    assert ULTIMATE_TALENTS <= set(TALENTS), "Unknown ultimate talent"
    # Contenu avancé
    assert len(MUTATIONS) >= 1 and set(MUTATION_BY_ID) == {m.id for m in MUTATIONS}
    for m in MUTATIONS:
        assert m.hp_mult > 0 and m.speed_mult > 0 and m.reward_mult > 0 and m.count_mult > 0
    assert ELITE_MIN_DIFFICULTY in DIFFICULTIES
    assert len(ELITES) >= 1 and 0.0 < ELITE_CHANCE < 1.0
    for e in ELITES:
        assert e.hp_mult > 0 and e.speed_mult > 0 and e.reward_mult > 0
    assert set(ACHIEVEMENT_BY_ID) == {a.id for a in ACHIEVEMENTS}
    for a in ACHIEVEMENTS:
        assert a.xp > 0 and a.target > 0
    assert 1 <= DAILY_MOD_COUNT <= len(DAILY_MODS)
    for d in DAILY_MODS:
        assert d.hp_mult > 0 and d.speed_mult > 0 and d.reward_mult > 0 and d.xp_mult > 0
    # Synergies : paires distinctes, au moins un effet, et pas de doublon de paire.
    assert len(SYNERGY_BY_ID) == len(SYNERGIES)
    seen_pairs: set[frozenset[TowerKind]] = set()
    for s in SYNERGIES:
        assert s.a != s.b, f"synergy {s.id}: identical pair"
        assert s.damage or s.rate or s.range, f"synergy {s.id}: no effect"
        pair = frozenset((s.a, s.b))
        assert pair not in seen_pairs, f"synergy {s.id}: pair already used"
        seen_pairs.add(pair)


def wave_totals(wave: int) -> tuple[int, float, int]:
    """(nombre d'ennemis, PV totaux, argent total de kills) d'une vague, difficulté Normal."""
    wdef = WAVE_BY_NUMBER[wave]
    count, hp, gold = 0, 0.0, 0
    for g in wdef.groups:
        e = ENEMIES[g.kind]
        count += g.count
        hp += g.count * e.hp * wave_hp_mult(wave, e.is_boss)
        gold += int(g.count * e.reward * wave_reward_mult(wave))
    return count, hp, gold


def balance_report() -> None:
    print("=== TOWERS: cost / single-target DPS per level (L1, L2, L3, spec A, spec B) ===")
    for kind in TOWER_ORDER:
        t = TOWERS[kind]
        dps = [level_dps(lv) for lv in t.levels] + [level_dps(s.stats) for s in t.specs]
        total = t.cost + sum(lv.upgrade_cost for lv in t.levels) + t.specs[0].stats.upgrade_cost
        print(f"{t.name:<8} cost {t.cost:>4} | total spec A {total:>5} | "
              + " ".join(f"{d:6.1f}" for d in dps))
    print("\n=== WAVES: enemies / total HP / kill gold (Normal) ===")
    cumulative = 0
    for n in range(1, TOTAL_WAVES + 1):
        c, hp, gold = wave_totals(n)
        fixed, _ = wave_end_bonus(n, 0)
        cumulative += gold + fixed
        print(f"V{n:>2} {WAVE_BY_NUMBER[n].name:<22} {c:>3} enemies  HP {hp:>9.0f}  "
              f"or {gold:>5}  (cumulative income ~{cumulative})")


def _mute(c: Color) -> Color:
    """Desaturate and slightly darken a colour: flat, matte, never neon."""
    lum = 0.30 * c[0] + 0.59 * c[1] + 0.11 * c[2]
    out = []
    for v in c:
        v = lum + (v - lum) * 0.66
        out.append(max(0, min(235, int(v * 0.93))))
    return (out[0], out[1], out[2])


def _mute_all() -> None:
    import dataclasses
    global MUTATIONS
    for table in (TOWERS, ENEMIES, POWERS, DIFFICULTIES):
        for key, obj in list(table.items()):
            table[key] = dataclasses.replace(obj, color=_mute(obj.color))
    MUTATIONS = tuple(dataclasses.replace(m, color=_mute(m.color)) for m in MUTATIONS)
    MUTATION_BY_ID.clear()
    MUTATION_BY_ID.update({m.id: m for m in MUTATIONS})


_mute_all()

validate_config()

if __name__ == "__main__":
    balance_report()
