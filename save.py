"""save.py - Sauvegarde de la progression (JSON) et logique de méta-progression.

Contenu :
- SaveData      : l'état persistant (XP, talents, niveaux, classement, réglages, stats)
- RunResult     : ce que game.py transmet à la fin d'une partie
- RunReport     : ce que ui.py affiche sur l'écran de victoire / défaite
- SaveManager   : chargement tolérant aux fichiers corrompus, écriture atomique

Aucune dépendance à pygame. Fichier de sauvegarde de LASTKEEP (par défaut) :
    Windows : %APPDATA%/neon_bastion/      macOS : ~/Library/Application Support/neon_bastion/
    Linux   : $XDG_DATA_HOME ou ~/.local/share/neon_bastion/
Le nom de dossier « neon_bastion » (et celui du fichier) est conservé volontairement :
c'est l'identifiant des sauvegardes existantes, qu'un renommage rendrait illisibles.
La variable d'environnement NEON_BASTION_SAVE_DIR force un dossier (tests, mode portable).
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any

import config as cfg
import events
import battle_pass
import gameclock
import mpdata
import login
import skins
from config import Difficulty, GhostRun, TowerKind

# =============================================================================
# Utilitaires de lecture défensive (un JSON édité à la main ne doit jamais planter)
# =============================================================================


def _as_int(value: Any, default: int, lo: int = 0, hi: int = 10**9) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    return max(lo, min(hi, int(value)))


def _as_float(value: Any, default: float, lo: float = 0.0, hi: float = 1.0) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    return max(lo, min(hi, float(value)))


def _as_bool(value: Any, default: bool) -> bool:
    return value if isinstance(value, bool) else default


def _as_str(value: Any, default: str = "") -> str:
    return value if isinstance(value, str) else default


def default_save_dir() -> Path:
    override = os.environ.get("NEON_BASTION_SAVE_DIR")
    if override:
        return Path(override)
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", str(Path.home())))
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local" / "share")))
    return base / "neon_bastion"


# =============================================================================
# Structures de données persistantes
# =============================================================================


@dataclass(slots=True)
class LevelProgress:
    unlocked: bool = False
    stars: int = 0                     # meilleur nombre d'étoiles (0..3)
    best_score: int = 0
    best_infinite_wave: int = 0
    completed: list[str] = field(default_factory=list)  # difficultés terminées

    def to_dict(self) -> dict[str, Any]:
        return {
            "unlocked": self.unlocked, "stars": self.stars, "best_score": self.best_score,
            "best_infinite_wave": self.best_infinite_wave, "completed": list(self.completed),
        }

    @classmethod
    def from_dict(cls, raw: Any) -> "LevelProgress":
        if not isinstance(raw, dict):
            return cls()
        valid = {d.value for d in Difficulty}
        completed_raw = raw.get("completed", [])
        completed = [c for c in completed_raw if isinstance(c, str) and c in valid] \
            if isinstance(completed_raw, list) else []
        return cls(
            unlocked=_as_bool(raw.get("unlocked"), False),
            stars=_as_int(raw.get("stars"), 0, 0, 3),
            best_score=_as_int(raw.get("best_score"), 0),
            best_infinite_wave=_as_int(raw.get("best_infinite_wave"), 0),
            completed=sorted(set(completed)),
        )


@dataclass(slots=True)
class LeaderboardEntry:
    level_id: int
    difficulty: str
    wave: int
    score: int
    day: str                           # date ISO AAAA-MM-JJ

    def to_dict(self) -> dict[str, Any]:
        return {"level_id": self.level_id, "difficulty": self.difficulty,
                "wave": self.wave, "score": self.score, "day": self.day}

    @classmethod
    def from_dict(cls, raw: Any) -> "LeaderboardEntry | None":
        if not isinstance(raw, dict):
            return None
        level_id = _as_int(raw.get("level_id"), 0, 0, cfg.TOTAL_LEVELS)
        difficulty = _as_str(raw.get("difficulty"))
        if level_id < 1 or difficulty not in {d.value for d in Difficulty}:
            return None
        return cls(level_id, difficulty, _as_int(raw.get("wave"), 0),
                   _as_int(raw.get("score"), 0), _as_str(raw.get("day"), "?"))


@dataclass(slots=True)
class Settings:
    master_volume: float = cfg.AUDIO["master"]
    sfx_volume: float = cfg.AUDIO["sfx"]
    music_volume: float = cfg.AUDIO["music"]
    screen_shake: bool = True
    damage_numbers: bool = True
    range_preview: bool = True
    pause_on_focus_loss: bool = False
    reduced_effects: bool = False
    display_mode: str = "windowed"       # windowed | fullscreen | borderless
    window_size: int = 1                 # index dans cfg.WINDOW_SIZES (mode fenêtré)

    def to_dict(self) -> dict[str, Any]:
        return {"master_volume": self.master_volume, "sfx_volume": self.sfx_volume,
                "music_volume": self.music_volume, "screen_shake": self.screen_shake,
                "damage_numbers": self.damage_numbers, "range_preview": self.range_preview,
                "pause_on_focus_loss": self.pause_on_focus_loss,
                "reduced_effects": self.reduced_effects, "display_mode": self.display_mode,
                "window_size": self.window_size}

    @classmethod
    def from_dict(cls, raw: Any) -> "Settings":
        base = cls()
        if not isinstance(raw, dict):
            return base
        return cls(
            master_volume=_as_float(raw.get("master_volume"), base.master_volume),
            sfx_volume=_as_float(raw.get("sfx_volume"), base.sfx_volume),
            music_volume=_as_float(raw.get("music_volume"), base.music_volume),
            screen_shake=_as_bool(raw.get("screen_shake"), True),
            damage_numbers=_as_bool(raw.get("damage_numbers"), True),
            range_preview=_as_bool(raw.get("range_preview"), True),
            pause_on_focus_loss=_as_bool(raw.get("pause_on_focus_loss"), False),
            reduced_effects=_as_bool(raw.get("reduced_effects"), False),
            display_mode=(raw.get("display_mode") if raw.get("display_mode") in cfg.DISPLAY_MODES
                          else "windowed"),
            window_size=max(0, min(len(cfg.WINDOW_SIZES) - 1, _as_int(raw.get("window_size"), 1))),
        )


@dataclass(slots=True)
class Stats:
    games_played: int = 0
    victories: int = 0
    total_kills: int = 0
    total_waves: int = 0
    perfect_victories: int = 0          # victoires sans perdre une vie
    bosses_killed: int = 0
    elites_killed: int = 0
    nightmare_wins: int = 0             # victoires en Cauchemar / Cauchemar+
    achievements: list[str] = field(default_factory=list)
    counters: dict[str, int] = field(default_factory=dict)   # statistiques additionnelles (succès)

    def to_dict(self) -> dict[str, Any]:
        return {"games_played": self.games_played, "victories": self.victories,
                "total_kills": self.total_kills, "total_waves": self.total_waves,
                "perfect_victories": self.perfect_victories,
                "bosses_killed": self.bosses_killed, "elites_killed": self.elites_killed,
                "nightmare_wins": self.nightmare_wins,
                "achievements": list(self.achievements), "counters": dict(self.counters)}

    @classmethod
    def from_dict(cls, raw: Any) -> "Stats":
        if not isinstance(raw, dict):
            return cls()
        ach_raw = raw.get("achievements", [])
        achievements = sorted({a for a in ach_raw
                               if isinstance(a, str) and a in cfg.ACHIEVEMENT_BY_ID}) \
            if isinstance(ach_raw, list) else []
        cr = raw.get("counters", {})
        counters = {str(k): _as_int(v, 0) for k, v in cr.items()} if isinstance(cr, dict) else {}
        return cls(
            _as_int(raw.get("games_played"), 0), _as_int(raw.get("victories"), 0),
            _as_int(raw.get("total_kills"), 0), _as_int(raw.get("total_waves"), 0),
            _as_int(raw.get("perfect_victories"), 0), _as_int(raw.get("bosses_killed"), 0),
            _as_int(raw.get("elites_killed"), 0), _as_int(raw.get("nightmare_wins"), 0),
            achievements, counters)


@dataclass(slots=True)
class RunResult:
    """Résumé d'une partie terminée, fourni par game.py."""
    level_id: int
    difficulty: Difficulty
    infinite: bool
    waves_cleared: int                 # vagues entièrement terminées
    victory: bool
    lives_left: float
    lives_start: int
    kills: int
    bosses_killed: int = 0
    elites_killed: int = 0
    seed: int = 0                      # graine de la partie (rejeu en fantôme)
    daily: bool = False                # défi quotidien
    daily_day: str = ""                # jour ISO du défi
    xp_mult: float = 1.0               # multiplicateur d'XP (défi quotidien)
    tower_kills: dict[str, int] = field(default_factory=dict)   # kills par tour (prestige)
    event: str = ""                    # id d'événement saisonnier ("" = partie de campagne / infini)
    mp: bool = False                   # partie multijoueur (ne touche ni niveaux ni classement)
    training: bool = False
    tower_damage: dict[str, float] = field(default_factory=dict)
    wave_kills: dict[int, int] = field(default_factory=dict)
    wave_lives_lost: dict[int, float] = field(default_factory=dict)


@dataclass(slots=True)
class RunReport:
    """Ce que l'écran de fin de partie affiche."""
    score: int = 0
    stars: int = 0
    xp_gained: int = 0
    level_before: int = 1
    level_after: int = 1
    talent_points_gained: int = 0
    stars_improved: bool = False
    new_best_score: bool = False
    unlocked_level: int | None = None
    new_towers: tuple[TowerKind, ...] = ()
    leaderboard_rank: int | None = None
    achievements: tuple[tuple[str, int], ...] = ()   # (nom, XP) débloqués pendant la partie
    ghost_saved: bool = False                        # fantôme enregistré pour ce niveau
    unlocked_difficulties: tuple[Difficulty, ...] = ()  # difficultés débloquées par la victoire
    crowns_gained: int = 0                           # couronnes gagnées (même en cas de défaite)
    prestige_unlocked: tuple[tuple[str, str], ...] = ()   # (tour, thème) de prestige débloqués
    event_points: int = 0                            # points d'événement gagnés
    event_rewards: tuple[str, ...] = ()              # libellés des paliers d'événement versés
    battle_pass_xp_gained: int = 0
    weekly_objectives_completed: tuple[str, ...] = ()


# =============================================================================
# Règles pures (score, étoiles)
# =============================================================================


def compute_stars(victory: bool, lives_left: float, lives_start: int) -> int:
    """1 étoile = victoire ; 2 = >= 50 % des vies ; 3 = >= 90 % des vies."""
    if not victory or lives_start <= 0:
        return 0
    ratio = max(0.0, lives_left) / lives_start
    if ratio >= cfg.STAR_LIVES_RATIO_3:
        return 3
    if ratio >= cfg.STAR_LIVES_RATIO_2:
        return 2
    return 1


def compute_score(result: RunResult) -> int:
    base = (result.waves_cleared * cfg.SCORE_PER_WAVE
            + result.kills * cfg.SCORE_PER_KILL
            + int(max(0.0, result.lives_left)) * cfg.SCORE_PER_LIFE)
    if result.victory:
        base += cfg.SCORE_VICTORY_BONUS
    return int(base * cfg.DIFFICULTIES[result.difficulty].xp_mult)


# =============================================================================
# SaveData
# =============================================================================


@dataclass(slots=True)
class SaveData:
    version: int = cfg.SAVE_VERSION
    xp: int = 0
    battle_pass_xp: int = 0
    battle_pass_claimed: list[int] = field(default_factory=list)
    battle_pass_season: str = ""
    battle_pass_week: str = ""
    battle_pass_weekly_progress: dict[str, int] = field(default_factory=dict)
    bonus_talent_points: int = 0
    talents: dict[str, int] = field(default_factory=dict)
    levels: dict[int, LevelProgress] = field(default_factory=dict)
    leaderboard: list[LeaderboardEntry] = field(default_factory=list)
    settings: Settings = field(default_factory=Settings)
    stats: Stats = field(default_factory=Stats)
    tutorial_done: bool = False
    ghosts: dict[int, list[GhostRun]] = field(default_factory=dict)   # fantômes par niveau
    wardrobe: skins.Wardrobe = field(default_factory=skins.Wardrobe)  # couronnes, skins, pitié
    login: login.LoginState = field(default_factory=login.LoginState)  # série de connexion
    profile_title: str = ""                       # id du succès dont le titre est affiché
    events: dict[str, events.EventProgress] = field(default_factory=dict)  # "id:année" -> progrès
    clock_hw: str = ""                            # date la plus avancée observée (voir gameclock)
    mp: mpdata.MPData = field(default_factory=mpdata.MPData)   # profil / historique / stats multijoueur
    neutral_progression: bool = False             # parties multijoueur : ni talents ni déblocages (non sauvegardé)
    recent_unlocks: list[str] = field(default_factory=list)  # succès à annoncer (non sauvegardé)

    # ---- construction ------------------------------------------------------
    def __post_init__(self) -> None:
        self.ensure_defaults()

    def ensure_defaults(self) -> None:
        # Premier lancement (aucune sauvegarde) : le profil multijoueur est créé tout de suite.
        self.mp.ensure_profile(gameclock.now().isoformat(timespec="seconds"))
        for level_id in range(1, cfg.TOTAL_LEVELS + 1):
            self.levels.setdefault(level_id, LevelProgress())
        self.refresh_unlocks()

    def refresh_unlocks(self) -> None:
        """Strict linear progression: level 1 is always open; level N+1 opens only once
        level N has been beaten (at least one star = a campaign victory)."""
        self.levels[1].unlocked = True
        for level_id in range(2, cfg.TOTAL_LEVELS + 1):
            self.levels[level_id].unlocked = self.levels[level_id - 1].stars > 0

    # ---- joueur / talents --------------------------------------------------
    @property
    def player_level(self) -> int:
        return cfg.level_from_xp(self.xp)[0]

    @property
    def points_total(self) -> int:
        return (self.player_level - 1) * cfg.TALENT_POINTS_PER_LEVEL + self.bonus_talent_points

    def sync_battle_pass_season(self, season: str) -> bool:
        """Change de piste au mois suivant sans retirer les récompenses déjà gagnées."""
        valid = battle_pass.valid_season(season)
        if valid is None or valid == self.battle_pass_season:
            return False
        # Une ancienne sauvegarde n'a pas encore de saison : elle démarre proprement
        # sur le pass mensuel. Les objets déjà réclamés restent dans la garde-robe.
        self.battle_pass_xp = 0
        self.battle_pass_claimed.clear()
        self.battle_pass_season = valid
        return True

    def sync_battle_pass_week(self, week: str) -> bool:
        valid = battle_pass.valid_week(week)
        if valid is None or valid == self.battle_pass_week:
            return False
        self.battle_pass_week = valid
        self.battle_pass_weekly_progress.clear()
        return True

    def advance_battle_pass_weeklies(self, result: RunResult) -> tuple[int, tuple[str, ...]]:
        """Ajoute les stats de la partie et crédite une seule fois les objectifs terminés."""
        run_date = (gameclock.today() if gameclock.CLOCK.is_trusted()
                    else gameclock.CLOCK.high_water or gameclock.today())
        self.sync_battle_pass_week(battle_pass.week_key(run_date))
        won = result.victory and not result.infinite
        increments = {
            "waves": max(0, result.waves_cleared),
            "kills": max(0, result.kills),
            "runs": 1,
            "wins": int(won),
            "bosses": max(0, result.bosses_killed),
            "daily_runs": int(result.daily),
            "perfect_wins": int(won and result.lives_left >= result.lives_start),
            "pulse_kills": max(0, result.tower_kills.get("pulse", 0)),
            "mortar_kills": max(0, result.tower_kills.get("mortar", 0)),
            "cryo_kills": max(0, result.tower_kills.get("cryo", 0)),
            "arc_kills": max(0, result.tower_kills.get("arc", 0)),
        }
        earned = 0
        completed: list[str] = []
        for objective in battle_pass.weekly_objectives_for(self.battle_pass_week):
            before = self.battle_pass_weekly_progress.get(objective.id, 0)
            after = min(objective.target, before + increments[objective.metric])
            self.battle_pass_weekly_progress[objective.id] = after
            if before < objective.target <= after:
                earned += objective.xp_reward
                completed.append(objective.id)
        self.battle_pass_xp += earned
        return earned, tuple(completed)

    @property
    def points_spent(self) -> int:
        return sum(cfg.TALENTS[tid].cost * rank for tid, rank in self.talents.items()
                   if tid in cfg.TALENTS)

    @property
    def points_available(self) -> int:
        return max(0, self.points_total - self.points_spent)

    def buy_talent(self, talent_id: str) -> bool:
        if talent_id not in cfg.TALENTS or not cfg.talent_can_buy(
                self.talents, talent_id, self.points_available):
            return False
        self.talents[talent_id] = self.talents.get(talent_id, 0) + 1
        return True

    def reset_talents(self) -> None:
        """Réinitialisation gratuite : tous les points sont rendus."""
        self.talents.clear()

    def sanitize_talents(self) -> None:
        """Retire les talents inconnus, au-dessus du plafond ou impayables (fichier trafiqué)."""
        clean: dict[str, int] = {}
        remaining = self.points_total
        for tid, tdef in cfg.TALENTS.items():          # ordre de définition : prérequis d'abord
            wanted = min(self.talents.get(tid, 0), tdef.max_rank)
            for _ in range(wanted):
                if not cfg.talent_can_buy(clean, tid, remaining):
                    break
                clean[tid] = clean.get(tid, 0) + 1
                remaining -= tdef.cost
        self.talents = clean

    def talent(self, effect: str) -> float:
        if self.neutral_progression:         # multijoueur : état de jeu identique chez tous
            return 0.0
        return cfg.talent_bonus(self.talents, effect)

    # ---- déblocages --------------------------------------------------------
    def unlocked_towers(self) -> list[TowerKind]:
        level = self.player_level
        return [k for k in cfg.TOWER_ORDER if level >= cfg.TOWER_UNLOCK_LEVEL[k]]

    def is_tower_unlocked(self, kind: TowerKind) -> bool:
        return self.neutral_progression or self.player_level >= cfg.TOWER_UNLOCK_LEVEL[kind]

    def is_level_unlocked(self, level_id: int) -> bool:
        lp = self.levels.get(level_id)
        return bool(lp and lp.unlocked)

    def is_infinite_unlocked(self, level_id: int) -> bool:
        lp = self.levels.get(level_id)
        return bool(lp and lp.stars >= cfg.INFINITE_UNLOCK_LEVEL_STARS)

    # ---- déblocage progressif des difficultés ------------------------------
    def cleared_difficulties(self) -> set[Difficulty]:
        """Difficultés terminées au moins une fois (toutes parties confondues).

        Dérivé de ``LevelProgress.completed`` (déjà persisté) : aucun état
        supplémentaire à sauvegarder, les déblocages survivent au redémarrage.
        """
        done: set[Difficulty] = set()
        for lp in self.levels.values():
            for name in lp.completed:
                try:
                    done.add(Difficulty(name))
                except ValueError:                     # valeur inconnue : ignorée
                    continue
        return done

    def is_difficulty_unlocked(self, difficulty: Difficulty) -> bool:
        """Facile et Normal d'emblée ; les suivantes après la précédente réussie."""
        need = cfg.DIFFICULTY_UNLOCK_REQUIRES.get(difficulty)
        if need is None:
            return True
        return need in self.cleared_difficulties()

    def difficulty_unlock_requirement(self, difficulty: Difficulty) -> Difficulty | None:
        """Difficulté à terminer pour débloquer `difficulty` (None = disponible)."""
        return cfg.DIFFICULTY_UNLOCK_REQUIRES.get(difficulty)

    def unlocked_difficulties(self) -> list[Difficulty]:
        return [d for d in Difficulty if self.is_difficulty_unlocked(d)]

    def total_stars(self) -> int:
        return sum(lp.stars for lp in self.levels.values())

    # ---- classement local --------------------------------------------------
    def leaderboard_for(self, level_id: int) -> list[LeaderboardEntry]:
        rows = [e for e in self.leaderboard if e.level_id == level_id]
        rows.sort(key=lambda e: (-e.score, -e.wave))
        return rows[:cfg.LEADERBOARD_SIZE]

    def _add_leaderboard(self, entry: LeaderboardEntry) -> int | None:
        """Ajoute l'entrée ; retourne son rang (1 = meilleur) ou None si hors du top."""
        self.leaderboard.append(entry)
        top = self.leaderboard_for(entry.level_id)
        others = [e for e in self.leaderboard if e.level_id != entry.level_id]
        self.leaderboard = others + top
        for rank, e in enumerate(top, start=1):
            if e is entry:
                return rank
        return None

    # ---- fantômes (rejeu asynchrone) ---------------------------------------
    def ghosts_for(self, level_id: int) -> list[GhostRun]:
        rows = list(self.ghosts.get(level_id, ()))
        rows.sort(key=lambda g: -g.score)
        return rows[:cfg.REPLAY_MAX_GHOSTS]

    def _add_ghost(self, result: RunResult, score: int) -> bool:
        """Enregistre la trace de la partie ; retourne True si elle entre au tableau."""
        row = GhostRun(result.level_id, result.difficulty.value, result.infinite,
                       int(result.seed), max(0, result.waves_cleared), int(score),
                       max(0, result.kills))
        current = self.ghosts.setdefault(result.level_id, [])
        current.append(row)
        current.sort(key=lambda g: -g.score)
        del current[cfg.REPLAY_MAX_GHOSTS:]
        return row in current

    # ---- statistiques additionnelles (succès) ---------------------------------
    def _update_counters(self, result: RunResult, victory: bool) -> None:
        c = self.stats.counters
        c["defeats"] = c.get("defeats", 0) + (0 if victory else 1)
        c["max_run_kills"] = max(c.get("max_run_kills", 0), max(0, result.kills))
        if victory and not result.infinite:
            c["max_run_waves"] = max(c.get("max_run_waves", 0), max(0, result.waves_cleared))
        elif not result.infinite:
            c["max_run_waves"] = max(c.get("max_run_waves", 0), max(0, result.waves_cleared))
        c["win_streak"] = c.get("win_streak", 0) + 1 if victory else 0
        c["best_win_streak"] = max(c.get("best_win_streak", 0), c["win_streak"])
        rank = list(Difficulty).index(result.difficulty)
        if victory and rank >= list(Difficulty).index(Difficulty.HARD):
            c["hard_wins"] = c.get("hard_wins", 0) + 1
        if victory and 0.0 < result.lives_left <= 1.0:
            c["last_life_wins"] = c.get("last_life_wins", 0) + 1
        if result.infinite:
            c["infinite_runs"] = c.get("infinite_runs", 0) + 1
        if result.daily:
            c["daily_runs"] = c.get("daily_runs", 0) + 1
        hour = gameclock.now().hour
        if hour < 5:
            c["night_runs"] = c.get("night_runs", 0) + 1
        elif hour < 7:
            c["early_runs"] = c.get("early_runs", 0) + 1

    # ---- récompense quotidienne --------------------------------------------------
    def claim_daily(self, today: date | None = None) -> login.LoginReward | None:
        """Récupère la récompense du jour (couronnes, XP, ticket) ; None si indisponible."""
        reward = self.login.claim(today or gameclock.today())
        if reward is None:
            return None
        self.wardrobe.crowns += reward.crowns
        self.wardrobe.earned += reward.crowns
        self.xp += reward.xp
        if reward.ticket:
            self.wardrobe.tickets[reward.ticket] = self.wardrobe.tickets.get(reward.ticket, 0) + 1
        self.check_achievements()
        return reward

    # ---- succès ------------------------------------------------------------
    def stat_value(self, stat: str) -> int:
        """Valeur courante de la statistique suivie par un succès."""
        if stat == "stars":
            return self.total_stars()
        if stat == "levels":
            return sum(1 for lp in self.levels.values() if lp.completed)
        if stat == "towers":
            return len(self.unlocked_towers())
        if stat == "best_infinite_wave":
            return max((lp.best_infinite_wave for lp in self.levels.values()), default=0)
        derived = {
            "player_level": lambda: self.player_level,
            "crowns_earned": lambda: self.wardrobe.earned,
            "crowns_held": lambda: self.wardrobe.crowns,
            "crates_opened": lambda: self.wardrobe.opened,
            "skins_owned": lambda: len(self.wardrobe.owned),
            "login_best": lambda: self.login.best_streak,
            "login_total": lambda: self.login.total_claims,
            "exotics_found": lambda: 1 if self.wardrobe.best_pull >= int(skins.Rarity.EXOTIC) else 0,
            "prestige_unlocked": lambda: sum(
                1 for k in self.wardrobe.tower_kills for th in skins.PRESTIGE_THEMES
                if self.wardrobe.tower_kills[k] >= th.prestige),
            "prestige_equipped": lambda: 1 if any(
                skins.prestige_tier(th) for th in self.wardrobe.equipped.values()) else 0,
        }
        if stat in derived:
            return int(derived[stat]())
        if stat in self.stats.counters:
            return self.stats.counters[stat]
        value = getattr(self.stats, stat, 0)
        return int(value) if isinstance(value, int) else 0

    def check_achievements(self) -> list[tuple[str, int]]:
        """Débloque les succès atteints ; retourne [(nom, XP gagnée)]."""
        newly: list[tuple[str, int]] = []
        for a in cfg.ACHIEVEMENTS:
            if a.id in self.stats.achievements:
                continue
            if self.stat_value(a.stat) >= a.target:
                self.stats.achievements.append(a.id)
                self.xp += a.xp
                if a.crowns:                                   # récompense en couronnes
                    self.wardrobe.crowns += a.crowns
                    self.wardrobe.earned += a.crowns
                self.recent_unlocks.append(a.id)
                newly.append((a.name, a.xp))
        self.stats.achievements.sort()
        return newly

    # ---- fin de partie -----------------------------------------------------
    def record_run(self, result: RunResult) -> RunReport:
        """Applique le résultat d'une partie et retourne le rapport pour l'interface."""
        report = RunReport()
        report.level_before = self.player_level
        towers_before = set(self.unlocked_towers())
        difficulties_before = set(self.unlocked_difficulties())

        victory = result.victory and not result.infinite
        season_date = (gameclock.today() if gameclock.CLOCK.is_trusted()
                       else gameclock.CLOCK.high_water or gameclock.today())
        self.sync_battle_pass_season(battle_pass.season_key(season_date))
        self.sync_battle_pass_week(battle_pass.week_key(season_date))
        report.score = compute_score(result)
        report.stars = 0 if result.infinite else compute_stars(
            result.victory, result.lives_left, result.lives_start)

        report.xp_gained = cfg.run_xp(result.waves_cleared, victory, report.stars,
                                      result.difficulty, result.infinite)
        report.xp_gained = int(report.xp_gained * max(0.1, result.xp_mult))
        self.xp += report.xp_gained

        report.battle_pass_xp_gained = battle_pass.xp_for_run(
            result.waves_cleared, result.kills, victory)
        self.battle_pass_xp += report.battle_pass_xp_gained
        weekly_xp, report.weekly_objectives_completed = self.advance_battle_pass_weeklies(result)
        report.battle_pass_xp_gained += weekly_xp

        # Couronnes : chaque partie paie, victoire ou défaite (monnaie des caisses de skins).
        report.crowns_gained = skins.run_crowns(
            result.waves_cleared, victory, report.stars, result.kills,
            cfg.DIFFICULTIES[result.difficulty].reward_mult, result.infinite)
        self.wardrobe.crowns += report.crowns_gained
        self.wardrobe.earned += report.crowns_gained
        report.prestige_unlocked = tuple(self.wardrobe.add_kills(result.tower_kills))

        if not (result.event or result.mp):   # événement / multijoueur : ni niveaux ni classement
            lp = self.levels.setdefault(result.level_id, LevelProgress())
            if result.infinite:
                lp.best_infinite_wave = max(lp.best_infinite_wave, result.waves_cleared)
                entry = LeaderboardEntry(result.level_id, result.difficulty.value,
                                         result.waves_cleared, report.score, gameclock.today().isoformat())
                report.leaderboard_rank = self._add_leaderboard(entry)
            else:
                if report.stars > lp.stars:
                    lp.stars = report.stars
                    report.stars_improved = True
                if report.score > lp.best_score:
                    lp.best_score = report.score
                    report.new_best_score = True
                if victory:
                    if result.difficulty.value not in lp.completed:
                        lp.completed.append(result.difficulty.value)
                        lp.completed.sort()
                    next_id = result.level_id + 1
                    if next_id <= cfg.TOTAL_LEVELS and not self.levels[next_id].unlocked:
                        self.levels[next_id].unlocked = True
                        report.unlocked_level = next_id

        self.stats.games_played += 1
        self.stats.victories += 1 if victory else 0
        self.stats.total_kills += max(0, result.kills)
        self.stats.total_waves += max(0, result.waves_cleared)
        self.stats.bosses_killed += max(0, result.bosses_killed)
        self.stats.elites_killed += max(0, result.elites_killed)
        if victory and result.lives_left >= result.lives_start:
            self.stats.perfect_victories += 1
        if victory and result.difficulty in (Difficulty.NIGHTMARE, Difficulty.NIGHTMARE_PLUS):
            self.stats.nightmare_wins += 1
        if result.level_id == cfg.TUTORIAL_LEVEL_ID and not (result.event or result.mp):
            self.tutorial_done = True

        self._update_counters(result, victory)
        if result.mp:                                  # statistiques multijoueur (séparées du solo)
            self.mp.record_result(victory, result.waves_cleared, result.kills)

        # Événement saisonnier : points, paliers de récompense (voir events.py).
        ev = events.EVENT_BY_ID.get(result.event) if result.event else None
        if ev is not None:
            report.event_points, granted = events.apply_run(
                self, ev, result.waves_cleared, result.kills, victory)
            report.event_rewards = tuple(rw.label for rw in granted)

        # Fantôme : trace rejouable (défi asynchrone seedé), campagne uniquement.
        if not (result.event or result.mp):
            report.ghost_saved = self._add_ghost(result, report.score)

        # Succès : évalués une fois toutes les statistiques à jour.
        newly = self.check_achievements()
        report.achievements = tuple(newly)
        report.xp_gained += sum(xp for _, xp in newly)

        report.level_after = self.player_level
        report.talent_points_gained = (report.level_after - report.level_before) \
            * cfg.TALENT_POINTS_PER_LEVEL
        report.new_towers = tuple(k for k in self.unlocked_towers() if k not in towers_before)
        report.unlocked_difficulties = tuple(
            d for d in self.unlocked_difficulties() if d not in difficulties_before)
        return report

    # ---- (dé)sérialisation -------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "xp": self.xp,
            "battle_pass_xp": self.battle_pass_xp,
            "battle_pass_claimed": list(self.battle_pass_claimed),
            "battle_pass_season": self.battle_pass_season,
            "battle_pass_week": self.battle_pass_week,
            "battle_pass_weekly_progress": dict(self.battle_pass_weekly_progress),
            "bonus_talent_points": self.bonus_talent_points,
            "talents": dict(self.talents),
            "levels": {str(i): lp.to_dict() for i, lp in sorted(self.levels.items())},
            "leaderboard": [e.to_dict() for e in self.leaderboard],
            "settings": self.settings.to_dict(),
            "stats": self.stats.to_dict(),
            "tutorial_done": self.tutorial_done,
            "wardrobe": self.wardrobe.to_dict(),
            "login": self.login.to_dict(),
            "profile_title": self.profile_title,
            "events": {k: v.to_dict() for k, v in self.events.items()},
            "clock_hw": self.clock_hw,
            "mp": self.mp.to_dict(),
            "ghosts": {str(i): [self._ghost_to_dict(g) for g in rows]
                       for i, rows in sorted(self.ghosts.items()) if rows},
        }

    @staticmethod
    def _ghost_to_dict(g: GhostRun) -> dict[str, Any]:
        return {"level_id": g.level_id, "difficulty": g.difficulty, "infinite": g.infinite,
                "seed": g.seed, "waves_cleared": g.waves_cleared, "score": g.score,
                "kills": g.kills}

    @staticmethod
    def _ghost_from_dict(raw: Any) -> GhostRun | None:
        if not isinstance(raw, dict):
            return None
        level_id = _as_int(raw.get("level_id"), 0, 0, cfg.TOTAL_LEVELS)
        difficulty = _as_str(raw.get("difficulty"))
        if level_id < 1 or difficulty not in {d.value for d in Difficulty}:
            return None
        return GhostRun(level_id, difficulty, _as_bool(raw.get("infinite"), False),
                        _as_int(raw.get("seed"), 0), _as_int(raw.get("waves_cleared"), 0),
                        _as_int(raw.get("score"), 0), _as_int(raw.get("kills"), 0))

    @classmethod
    def from_dict(cls, raw: Any) -> "SaveData":
        if not isinstance(raw, dict):
            raise ValueError("invalid JSON root")
        data = cls(xp=_as_int(raw.get("xp"), 0))
        data.battle_pass_xp = _as_int(raw.get("battle_pass_xp"), 0, 0, 10**9)
        data.battle_pass_season = battle_pass.valid_season(raw.get("battle_pass_season")) or ""
        data.battle_pass_week = battle_pass.valid_week(raw.get("battle_pass_week")) or ""
        data.bonus_talent_points = _as_int(raw.get("bonus_talent_points"), 0, 0, 999)
        claimed = raw.get("battle_pass_claimed", [])
        if isinstance(claimed, list):
            valid_claims = set()
            for value in claimed:
                tier_id = _as_int(value, 0)
                if 1 <= tier_id <= len(battle_pass.TIERS):
                    valid_claims.add(tier_id)
            data.battle_pass_claimed = sorted(valid_claims)
        weekly_raw = raw.get("battle_pass_weekly_progress", {})
        if isinstance(weekly_raw, dict):
            targets = {obj.id: obj.target for obj in battle_pass.WEEKLY_OBJECTIVE_POOL}
            data.battle_pass_weekly_progress = {
                key: _as_int(value, 0, 0, targets[key])
                for key, value in weekly_raw.items() if key in targets
            }

        talents_raw = raw.get("talents", {})
        if isinstance(talents_raw, dict):
            data.talents = {k: _as_int(v, 0, 0, 99) for k, v in talents_raw.items()
                            if isinstance(k, str)}

        levels_raw = raw.get("levels", {})
        if isinstance(levels_raw, dict):
            for key, value in levels_raw.items():
                try:
                    level_id = int(key)
                except (TypeError, ValueError):
                    continue
                if 1 <= level_id <= cfg.TOTAL_LEVELS:
                    data.levels[level_id] = LevelProgress.from_dict(value)

        board_raw = raw.get("leaderboard", [])
        if isinstance(board_raw, list):
            for item in board_raw:
                entry = LeaderboardEntry.from_dict(item)
                if entry is not None:
                    data.leaderboard.append(entry)
            for level_id in range(1, cfg.TOTAL_LEVELS + 1):
                top = data.leaderboard_for(level_id)
                data.leaderboard = [e for e in data.leaderboard if e.level_id != level_id] + top

        data.settings = Settings.from_dict(raw.get("settings"))
        data.stats = Stats.from_dict(raw.get("stats"))
        data.tutorial_done = _as_bool(raw.get("tutorial_done"), False)
        data.wardrobe = skins.Wardrobe.from_dict(raw.get("wardrobe"))
        data.login = login.LoginState.from_dict(raw.get("login"))
        evs = raw.get("events", {})
        if isinstance(evs, dict):
            data.events = {str(k): events.EventProgress.from_dict(v) for k, v in evs.items()
                           if isinstance(k, str) and len(k) < 40}
        data.mp = mpdata.MPData.from_dict(raw.get("mp"))
        data.mp.ensure_profile(gameclock.now().isoformat(timespec="seconds"))   # 1er lancement
        hw = raw.get("clock_hw", "")
        data.clock_hw = hw if isinstance(hw, str) and len(hw) <= 10 else ""
        pt = raw.get("profile_title", "")
        data.profile_title = pt if isinstance(pt, str) and pt in cfg.ACHIEVEMENT_BY_ID \
            and cfg.ACHIEVEMENT_BY_ID[pt].title else ""

        ghosts_raw = raw.get("ghosts", {})
        if isinstance(ghosts_raw, dict):
            for key, rows in ghosts_raw.items():
                try:
                    level_id = int(key)
                except (TypeError, ValueError):
                    continue
                if not (1 <= level_id <= cfg.TOTAL_LEVELS) or not isinstance(rows, list):
                    continue
                parsed = [g for g in (cls._ghost_from_dict(r) for r in rows) if g is not None]
                parsed.sort(key=lambda g: -g.score)
                if parsed:
                    data.ghosts[level_id] = parsed[:cfg.REPLAY_MAX_GHOSTS]

        data.ensure_defaults()
        data.sanitize_talents()
        # Cohérence : un niveau terminé (étoiles > 0) débloque forcément le suivant.
        for level_id in range(1, cfg.TOTAL_LEVELS):
            if data.levels[level_id].stars > 0:
                data.levels[level_id + 1].unlocked = True
        return data

    def claim_battle_pass_tier(self, tier_id: int) -> bool:
        tiers = battle_pass.tiers_for_season(self.battle_pass_season)
        tier = next((item for item in tiers if item.tier == tier_id), None)
        if tier is None or tier_id in self.battle_pass_claimed or self.battle_pass_xp < tier.xp:
            return False
        reward = tier.reward
        if reward.kind == "crowns":
            self.wardrobe.crowns += reward.amount
            self.wardrobe.earned += reward.amount
        elif reward.kind == "tickets":
            self.wardrobe.tickets["oak"] = self.wardrobe.tickets.get("oak", 0) + reward.amount
        elif reward.kind == "talent":
            self.bonus_talent_points += reward.amount
        elif reward.kind == "skin":
            for kind in cfg.TowerKind:
                self.wardrobe.owned.add(skins.skin_id(kind.value, reward.theme))
        else:
            return False
        self.battle_pass_claimed.append(tier_id)
        self.battle_pass_claimed.sort()
        return True


# =============================================================================
# SaveManager
# =============================================================================


class SaveManager:
    """Charge et écrit la sauvegarde. Ne lève jamais d'exception vers le jeu."""

    def __init__(self, directory: Path | None = None) -> None:
        self.directory = directory if directory is not None else default_save_dir()
        self.path = self.directory / cfg.SAVE_FILE
        self.data = SaveData()
        self.last_error: str | None = None

    def load(self) -> SaveData:
        self.last_error = None
        if not self.path.exists():
            self.data = SaveData()
            return self.data
        try:
            with open(self.path, "r", encoding="utf-8") as fh:
                self.data = SaveData.from_dict(json.load(fh))
        except (OSError, ValueError) as exc:        # JSONDecodeError hérite de ValueError
            self.last_error = f"Unreadable save ({exc}): starting a new game."
            self._quarantine()
            self.data = SaveData()
        return self.data

    def save(self) -> bool:
        """Écriture atomique : fichier temporaire puis remplacement."""
        tmp_name: str | None = None
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            fd, tmp_name = tempfile.mkstemp(prefix="save_", suffix=".tmp", dir=self.directory)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(self.data.to_dict(), fh, ensure_ascii=False, indent=2)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp_name, self.path)
            self.last_error = None
            return True
        except OSError as exc:
            self.last_error = f"Could not save: {exc}"
            if tmp_name is not None:
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass
            return False

    def reset(self) -> None:
        """Efface toute la progression (le fichier corrompu éventuel est déjà en quarantaine)."""
        self.data = SaveData()
        self.save()

    def record_and_save(self, result: RunResult) -> RunReport:
        report = self.data.record_run(result)
        self.save()
        return report

    def _quarantine(self) -> None:
        """Conserve le fichier illisible sous un autre nom au lieu de le perdre."""
        try:
            self.path.replace(self.path.with_suffix(".corrupt.json"))
        except OSError:
            pass
