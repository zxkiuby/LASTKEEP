"""game.py - Orchestrateur : machine à états, boucle à pas fixe, économie, pouvoirs, HUD.

Rôle
----
`Game` relie tous les modules et ne contient **aucun chiffre d'équilibrage** (tout est
dans config.py). Il possède :

    - la machine à états : MENU / LEVEL_SELECT / TALENTS / BESTIARY / CODEX /
      ACHIEVEMENTS / TUTORIAL / PLAYING / PAUSED / VICTORY / DEFEAT,
    - la boucle à pas fixe (accumulateur + MAX_TICKS_PER_FRAME, jamais de « spirale »),
    - l'économie (argent, vies, bonus de vague, intérêts), le score et la sauvegarde,
    - les 3 pouvoirs actifs (recharge, durée, ciblage de la frappe aérienne),
    - le branchement des callbacks de enemies.py et waves.py,
    - le rendu : monde (carte + tours + ennemis + projectiles + particules) rendu sur une
      Surface de la taille de la carte, puis blittée avec l'offset de « screen shake »,
      l'IHM (ui.py) par-dessus, enfin l'infobulle.

Contrat avec ui.py
------------------
ui.py est une vue pure : il n'écrit jamais dans la sauvegarde et émet des chaînes
d'action drainées ici par `UI.end()`. Les actions « purement IHM » ("level:*",
"difficulty:*", "infinite_toggle", "settings", "settings_close") sont ignorées : ui.py
met déjà à jour son propre état. Les clics dans la zone de la carte (< MAP_W) ne sont
jamais consommés par ui.py : c'est `_handle_map_input()` qui les traite.

Contrat d'ordre de la simulation (une frame = N pas fixes) :
    enemies.update(dt)   -> reconstruit le spatial hash
    towers.update(dt)    -> cible et tire (le hash est frais)
    projectiles.update(dt)
    waves.update(dt)     -> apparitions, transitions de phase, callbacks
    effets, pouvoirs, tutoriel
Puis la saisie et le rendu (à la fréquence des frames, pas des ticks).
"""
from __future__ import annotations

import math
import random
import tempfile
import time
from dataclasses import dataclass, field
from datetime import date
from typing import Sequence

import pygame

import config as cfg
import battle_pass
import diagnostics
import events
import gameclock
import skins
from ambient import Ambient
from mp_game import MPGameMixin
from boss_intro import DURATION as BOSS_INTRO_TIME, SKIPPABLE_AFTER as BOSS_INTRO_SKIP
from audio import AudioManager, MusicTrack, SoundId
from config import (BossPhase, DamageType, Difficulty, EnemyKind, GameState, PowerKind,
                    TowerKind, WaveTag)
from enemies import Enemy, EnemyManager
from map import GameMap
from particles import Effects
from projectiles import ProjectileManager
from save import RunReport, RunResult, SaveManager, compute_score
from training import TrainingSetup, build_wave_table
from towers import Tower, TowerManager, TowerMods
from ui import UI, draw_text, draw_text_mono
from waves import WaveManager, WavePhase

# Couleurs de secours si la clé n'existe pas dans cfg.COL.
_C_BAD = cfg.COL["bad"]
_C_GOOD = cfg.COL["good"]
_C_GOLD = cfg.COL["gold"]
_C_INFO = cfg.COL["accent"]
_TOWER_KIND_IDS = frozenset(kind.value for kind in TowerKind)

# Actions purement IHM : un clic de confirmation les accompagne (les actions de jeu —
# construction, tir, vente, pouvoir, vague suivante — ont déjà leur propre son dédié).
# Les curseurs de volume sont volontairement exclus : ils émettent « set:* » en continu
# pendant le glissement, ce qui déclencherait une rafale de clics.
_UI_CLICK_ACTIONS = frozenset({
    "play", "talents", "bestiary", "codex", "achievements", "tutorial", "tutorial_begin",
    "tutorial_skip", "back", "menu", "retry", "restart", "talents_reset", "settings",
    "settings_close", "infinite_toggle", "pause", "daily_toggle", "target", "ui_nav",
    "training", "training_start", "run_stats", "training_setup_back",
})
_UI_CLICK_PREFIXES = ("level:", "difficulty:", "talent:", "start:", "ghost:", "toggle:",
                      "speed:", "armory", "skin_equip:", "daily", "ach_tab:", "title:",
                      "event", "mp:", "multiplayer", "bp_claim:", "training:")

# Cercle de portée de l'aperçu de construction (surfaces pré-rendues, purge automatique).
_RANGE_CACHE: dict[tuple[int, tuple[int, int, int], bool], pygame.Surface] = {}


# =============================================================================
# État affiché par l'IHM
# =============================================================================


@dataclass(slots=True)
class HudState:
    """Instantané lu par ui.py. Un seul objet, réécrit à chaque frame (zéro allocation)."""
    money: int = 0
    lives: float = 0.0
    lives_start: int = 0
    cash_boost: float = 0.0
    wave: int = 0
    total_waves: int = cfg.TOTAL_WAVES
    infinite: bool = False
    phase: WavePhase = WavePhase.PREPARE
    countdown: float = 0.0
    alive: int = 0
    remaining: int = 0
    wave_label: str = ""
    wave_tag: WaveTag = WaveTag.NORMAL
    speed_index: int = 0
    paused: bool = False
    build_kind: TowerKind | None = None
    selected: Tower | None = None
    power_cd: dict[PowerKind, float] = field(default_factory=dict)
    power_dur: dict[PowerKind, float] = field(default_factory=dict)
    next_wave_def: object | None = None
    early_bonus: int = 0
    boss_name: str | None = None
    boss_phase: str = ""
    mutation: object | None = None            # cfg.MutationDef de la vague en cours
    daily_label: str = ""                     # résumé du défi quotidien
    tutorial_step: str = ""                   # identifiant de l'étape guidée en cours ("" = aucune)
    tutorial_cell: tuple[int, int] | None = None   # case suggérée pendant l'étape « place »


class _DebugSilentAudio:
    """Audio muet des clients de test locaux; la partie hôte garde son vrai audio."""

    def __init__(self) -> None:
        self.current_track = None

    def play(self, *args, **kwargs) -> None:
        pass

    def play_music(self, track, *args, **kwargs) -> None:
        self.current_track = track

    def duck_music(self, *args, **kwargs) -> None:
        pass

    def apply_settings(self, *args, **kwargs) -> None:
        pass

    def update(self, *args, **kwargs) -> None:
        pass

    def shutdown(self) -> None:
        pass


def _build_key_map() -> dict[str, int]:
    """config.KEYS (noms de touches) -> codes pygame. Les noms inconnus sont ignorés."""
    out: dict[str, int] = {}
    for name, label in cfg.KEYS.items():
        try:
            out[name] = pygame.key.key_code(label)
        except (ValueError, pygame.error):       # pragma: no cover - pilote exotique
            continue
    return out


# =============================================================================
# Jeu
# =============================================================================


class Game(MPGameMixin):
    def __init__(self, save_manager: SaveManager, audio: AudioManager,
                 seed: int | None = None) -> None:
        self.save_manager = save_manager
        self.save_data = save_manager.data
        self.audio = audio
        self.rng = random.Random(seed)
        self.keys = _build_key_map()

        self.ui = UI(self.save_data)
        self.effects = Effects(self.ui.fonts.get("sm"), self.ui.fonts.get("md"), seed)
        self._apply_effect_settings()
        self.world = pygame.Surface((cfg.MAP_W, cfg.MAP_H))

        self.state = GameState.MENU
        self.running = True
        self.quit_requested = False
        self.mouse: tuple[int, int] = (0, 0)
        self.speed_index = 0
        self.hover_cell: tuple[int, int] | None = None
        self.hud = HudState()
        # Événements saisonniers : cartes enregistrées une fois ; horloge locale + garde-fou.
        events.register_maps()
        gameclock.CLOCK.load(self.save_data.clock_hw)
        self.save_data.clock_hw = gameclock.CLOCK.sync()
        self._sync_battle_pass_season()
        self.event: events.EventDef | None = None
        self.event_preview = False
        self.ambient: Ambient | None = None
        self.map_id = 1
        self.display_request = False             # la boucle principale applique le mode d'affichage
        self._mp_init()                          # multijoueur (mp_game.py) : réseau + lockstep
        self.debug_mode = False                  # diagnostic temporaire, activable par F3
        self.debug_script_enabled = False
        self._debug_clients: list[dict] = []     # Game réels reliés au lobby par des sockets locales
        self.ui.debug_script_enabled = False
        self.ui.debug_client_count = 0
        self.boss_intro: dict | None = None      # séquence « le boss arrive » (voir boss_intro.py)
        self._swallow = False                    # ignore les clics de la frame qui ferme la séquence
        # Tirages des caisses : graine fournie = reproductible (tests), sinon vrai hasard.
        self._crate_rng = random.Random(seed) if seed is not None else random.Random()

        self._events: Sequence[pygame.event.Event] = ()
        self._acc = 0.0
        self._settings_dirty = False
        # Transition entre écrans : fondu croisé d'une frame mémorisée vers le nouvel
        # écran (durée : cfg.SCREEN_TRANSITION_TIME). Aucun coût quand rien ne change.
        self._fade_snap = pygame.Surface((cfg.LOGICAL_W, cfg.LOGICAL_H))
        self._fade_t = 0.0

        # Tout ce qui suit est (re)créé par start_run().
        self.map: GameMap | None = None
        self.enemies: EnemyManager | None = None
        self.projectiles: ProjectileManager | None = None
        self.towers: TowerManager | None = None
        self.waves: WaveManager | None = None
        self.mods = TowerMods()
        self.level_id = 1
        self.difficulty = Difficulty.NORMAL
        self.infinite = False
        self.training_mode = False
        self.training_setup: TrainingSetup | None = None
        self._stats_return_state = GameState.VICTORY
        self.money = 0
        self.lives = 0.0
        self.lives_start = 0
        self.kills = 0
        self.tower_kills: dict[str, int] = {}
        self.bosses_killed = 0
        self.elites_killed = 0
        self.waves_cleared = 0
        self.cash_boost = 0.0
        self.run_seed = 0
        self.daily = False
        self.daily_day = ""
        self.xp_mult = 1.0
        self.ghost: object | None = None          # cfg.GhostRun en cours de défi
        self.boss_phase = ""
        self.power_cd: dict[PowerKind, float] = {k: 0.0 for k in PowerKind}
        self.power_dur: dict[PowerKind, float] = {k: 0.0 for k in PowerKind}
        self.pending_power: PowerKind | None = None
        self.build_kind: TowerKind | None = None
        self.selected: Tower | None = None
        self.boss_name: str | None = None
        self.result: RunResult | None = None
        self.report: RunReport | None = None
        # Tutoriel : session guidée en jeu (uniquement sur la toute première partie).
        self.tutorial_active = False
        self.tutorial_index = 0
        self.tutorial_timer = 0.0
        self.tutorial_mode = False          # la partie en cours est la session guidée

        self.audio.play_music(MusicTrack.MENU)

        # Tutoriel automatique : à la toute première ouverture, le joueur arrive sur
        # les diapositives avant de pouvoir jouer. Une fois vu (ou passé), il passe
        # directement au menu et reste accessible depuis celui-ci.
        if not self.save_data.tutorial_done:
            self.ui.slide_index = 0
            self.state = GameState.TUTORIAL
        # Référence du fondu : l'état réellement rendu au démarrage (pas de fondu initial).
        self._fade_state = self.state

    # =========================================================================
    # Entrée : événements et souris
    # =========================================================================
    def handle_events(self, events: Sequence[pygame.event.Event]) -> None:
        """À appeler une fois par frame, avant `step()`. Les événements sont conservés
        pour `UI.begin()` (qui ne lit que les types/boutons, jamais les positions)."""
        self._events = events
        for ev in events:
            if ev.type == pygame.QUIT:
                self.quit_requested = True
            elif ev.type == pygame.KEYDOWN and ev.key == getattr(pygame, "K_F3", -1):
                self._toggle_debug_mode()
            elif (ev.type == pygame.KEYDOWN and ev.key == getattr(pygame, "K_F4", -1)
                  and self.debug_mode and self.ui.tf_key is None):
                self._debug_drop_client_link()
            elif (ev.type == pygame.WINDOWFOCUSLOST
                  and self.save_data.settings.pause_on_focus_loss
                  and self.state == GameState.PLAYING):
                self._action_pause()
            elif ev.type == pygame.MOUSEBUTTONDOWN and self.boss_intro is not None:
                self._skip_boss_intro()
            elif ev.type == pygame.KEYDOWN and ev.key == pygame.K_F11 and self.ui.tf_key is None:
                st = self.save_data.settings           # F11 : plein écran <-> fenêtré
                st.display_mode = "windowed" if st.display_mode != "windowed" else "fullscreen"
                self.display_request = True
                self._settings_dirty = True
            elif ev.type == pygame.KEYDOWN and self.ui.tf_key is not None:
                self.ui.text_key(ev)                     # saisie dans un champ (pseudo, code, serveur)
            elif ev.type == pygame.KEYDOWN:
                self._on_key(ev.key)

    @staticmethod
    def to_logical(pos: tuple[int, int], window_size: tuple[int, int]) -> tuple[int, int]:
        """Convertit une position fenêtre en coordonnées de la résolution logique
        (letterbox : la fenêtre garde le ratio 16:9 de 1280 x 720)."""
        win_w, win_h = max(1, window_size[0]), max(1, window_size[1])
        scale = min(win_w / cfg.LOGICAL_W, win_h / cfg.LOGICAL_H)
        draw_w, draw_h = cfg.LOGICAL_W * scale, cfg.LOGICAL_H * scale
        off_x, off_y = (win_w - draw_w) * 0.5, (win_h - draw_h) * 0.5
        return (int((pos[0] - off_x) / scale), int((pos[1] - off_y) / scale))

    # =========================================================================
    # Frame
    # =========================================================================
    def step(self, surface: pygame.Surface, dt: float) -> None:
        """Une frame complète : saisie IHM, simulation à pas fixe, rendu, actions."""
        self._sync_battle_pass_season()
        self.ui.begin(self.mouse, self._events, dt)
        self._events = ()

        if self.enemies is not None:
            self.enemies.begin_frame()
        self._simulate(dt)
        self.mp_update(dt)
        self._debug_clients_update(dt)
        if not self._intro_blocks() and not self._swallow:
            self._handle_map_input()
        self._refresh_hud()
        self._render(surface)
        actions = self.ui.end()
        if not self._intro_blocks() and not self._swallow:
            self._handle_actions(actions)
        self._swallow = False
        self._update_screen_transition(surface, dt)
        self.audio.update(dt)

        if self._settings_dirty:
            self._settings_dirty = False
            self.save_manager.save()

    def close(self) -> None:
        """Fin de session : sauvegarde des réglages et arrêt propre de l'audio."""
        self._debug_stop_clients()
        self.net.shutdown()                                    # ferme lobby / sockets / threads réseau
        if self.save_manager.save():
            self.audio.shutdown()

    def _sync_battle_pass_season(self) -> None:
        """Réinitialise la piste au changement de mois selon l'horloge protégée."""
        today = gameclock.today()
        trusted = gameclock.CLOCK.is_trusted()
        high_water = gameclock.CLOCK.high_water
        if trusted and (high_water is None or today > high_water):
            self.save_data.clock_hw = gameclock.CLOCK.sync()
            high_water = gameclock.CLOCK.high_water
        season_date = today if trusted else (high_water or today)
        season_changed = self.save_data.sync_battle_pass_season(
            battle_pass.season_key(season_date))
        week_changed = self.save_data.sync_battle_pass_week(battle_pass.week_key(season_date))
        if season_changed or week_changed:
            self.save_manager.save()

    # =========================================================================
    # Simulation
    # =========================================================================
    def _skip_boss_intro(self) -> bool:
        """Ferme la séquence d'apparition (clic / touche) ; vrai si elle a été fermée."""
        if self.boss_intro is not None and self.boss_intro["t"] >= BOSS_INTRO_SKIP:
            self.boss_intro = None
            self._swallow = True
            return True
        return self.boss_intro is not None

    def _simulate(self, dt: float) -> None:
        if self.mp is not None:                              # coopératif : simulation lockstep
            self._simulate_mp(dt)
            return
        if self.boss_intro is not None:                      # séquence en cours : tout est gelé
            intro = self.boss_intro
            intro["t"] += min(dt, 0.1)
            if intro["t"] >= 0.7 and not intro["sfx"]:
                intro["sfx"] = True
                self.audio.play(SoundId.ELITE)
            if intro["t"] >= BOSS_INTRO_TIME:
                self.boss_intro = None
            return
        if self.state == GameState.PLAYING:
            speed = cfg.GAME_SPEEDS[min(self.speed_index, len(cfg.GAME_SPEEDS) - 1)]
            self._acc += min(dt, cfg.MAX_FRAME_TIME) * speed
            ticks = 0
            while (self._acc >= cfg.FIXED_DT and ticks < cfg.MAX_TICKS_PER_FRAME
                   and self.state == GameState.PLAYING and self.boss_intro is None):
                self._step(cfg.FIXED_DT)
                self._acc -= cfg.FIXED_DT
                ticks += 1
            if self.state != GameState.PLAYING or ticks >= cfg.MAX_TICKS_PER_FRAME:
                self._acc = 0.0          # on abandonne le retard : jamais de rattrapage massif
        elif self.state in (GameState.VICTORY, GameState.DEFEAT):
            self._acc = 0.0
            self.effects.update(dt)      # les particules finissent de s'éteindre
        else:
            self._acc = 0.0

    def _step(self, dt: float) -> None:
        assert self.enemies is not None and self.towers is not None
        assert self.projectiles is not None and self.waves is not None
        # Ralentissement temporel : seuls les ennemis subissent un temps ralenti
        # (tours, projectiles et particules gardent leur cadence normale).
        enemy_dt = dt
        if self.power_dur.get(PowerKind.TIME_WARP, 0.0) > 0.0:
            enemy_dt = dt * cfg.TIME_WARP_ENEMY_FACTOR
        self.enemies.update(enemy_dt)    # 1. déplacement + spatial hash frais
        self.towers.update(dt)           # 2. ciblage et tir
        self.projectiles.update(dt)      # 3. projectiles et nappes
        # Une fuite létale met fin à la partie AVANT la détection de victoire de
        # waves.update : sinon, si le dernier ennemi de la vague finale est celui qui
        # achève le joueur, la vague serait vue comme « nettoyée » (le fuyard ne
        # compte plus parmi les vivants) et une victoire serait déclarée à tort avec
        # des vies à zéro ou négatives.
        if self.lives <= 0.0:
            self._end_run(victory=False)
            return
        if self.ambient is not None:
            self.ambient.update(dt)
        self.waves.update(dt)            # 4. apparitions et phases (callbacks)
        if self.state != GameState.PLAYING:
            return
        self._update_powers(dt)
        self._update_tutorial(dt)
        self.effects.update(dt)
        if self.boss_name is not None and not self.enemies.boss_alive:
            self.boss_name = None

    def _update_powers(self, dt: float) -> None:
        for kind, cd in self.power_cd.items():
            if cd > 0.0:
                self.power_cd[kind] = max(0.0, cd - dt)
        for kind, dur in self.power_dur.items():
            if dur > 0.0:
                left = max(0.0, dur - dt)
                self.power_dur[kind] = left
                if left == 0.0 and kind == PowerKind.CASH_BOOST:
                    self.cash_boost = 0.0

    def _update_tutorial(self, dt: float) -> None:
        """Fait avancer la session guidée quand le joueur réalise l'action demandée."""
        if not self.tutorial_active:
            return
        self.tutorial_timer += dt
        step = cfg.TUTORIAL_STEPS[self.tutorial_index][0]
        done = False
        if step == "build":
            done = self.build_kind is not None
        elif step == "place":
            done = self.towers is not None and len(self.towers.towers) > 0
        elif step == "panel":
            done = (self.selected is not None and getattr(self.selected, "level", 1) > 1)
        elif step == "wave":
            done = self.waves is not None and self.waves.wave >= 1
        elif step == "goal":
            done = self.tutorial_timer >= 8.0
        if done:
            self.tutorial_index += 1
            self.tutorial_timer = 0.0
            if self.tutorial_index >= len(cfg.TUTORIAL_STEPS):
                self._finish_tutorial()

    def _finish_tutorial(self) -> None:
        """Session guidée terminée : le tutoriel ne se relancera plus automatiquement."""
        self.tutorial_active = False
        if not self.save_data.tutorial_done:
            self.save_data.tutorial_done = True
            self.save_manager.save()
        self.ui.push_toast("Tutorial complete: good luck!", _C_GOOD, 5.0)

    def _tutorial_step(self) -> tuple[str, str, str] | None:
        if not self.tutorial_active or self.tutorial_index >= len(cfg.TUTORIAL_STEPS):
            return None
        return cfg.TUTORIAL_STEPS[self.tutorial_index]

    # =========================================================================
    # Callbacks des gestionnaires
    # =========================================================================
    def _on_kill(self, enemy: Enemy) -> None:
        gain = (enemy.reward * (1.0 + self.save_data.talent("kill_reward"))
                * (1.0 + self.cash_boost))
        self.money = min(cfg.MONEY_CAP, self.money + int(gain))
        self.kills += 1
        if self.waves is not None:
            wave = self.waves.wave
            self.wave_kills[wave] = self.wave_kills.get(wave, 0) + 1
        if self.mp is not None and enemy.last_hit_owner:
            owner = enemy.last_hit_owner
            self.mp.kills[owner] = self.mp.kills.get(owner, 0) + 1
        if enemy.last_hit_by:                              # prestige : kill crédité à la tour
            self.tower_kills[enemy.last_hit_by] = self.tower_kills.get(enemy.last_hit_by, 0) + 1
        # Assistances (tours de soutien) : Beacon si la cible était marquée, Nexus si le tueur
        # bénéficiait d'un buff Nexus au moment du kill.
        if enemy.is_marked:
            self.tower_kills["beacon"] = self.tower_kills.get("beacon", 0) + 1
        if enemy.last_hit_by and any(
                t.kind.value == enemy.last_hit_by and (t.buff_damage > 0.0 or t.buff_rate > 0.0)
                for t in self.towers.towers):
            self.tower_kills["nexus"] = self.tower_kills.get("nexus", 0) + 1
        if enemy.edef.is_boss:
            self.bosses_killed += 1
        if enemy.is_elite:
            self.elites_killed += 1

    def _on_damage(self, enemy: Enemy, amount: float, owner_pid: str) -> None:
        if self.mp is not None and owner_pid:
            self.mp.damage[owner_pid] = self.mp.damage.get(owner_pid, 0.0) + amount

    def _on_tower_damage(self, enemy: Enemy, amount: float, source: str) -> None:
        if source in _TOWER_KIND_IDS and amount > 0.0:
            self.tower_damage[source] = self.tower_damage.get(source, 0.0) + amount

    def _on_leak(self, enemy: Enemy) -> None:
        self.lives -= enemy.life_penalty
        if self.waves is not None:
            wave = self.waves.wave
            self.wave_lives_lost[wave] = (self.wave_lives_lost.get(wave, 0.0)
                                          + enemy.life_penalty)
        if enemy.edef.is_boss:
            self.ui.push_toast(f"{enemy.edef.name} reached the base!", _C_BAD, 3.0)

    def _on_wave_start(self, wave: int, wdef) -> None:
        self.ui.push_toast(f"Wave {wave} : {wdef.name}", _C_INFO, 2.6)
        mut = self.waves.mutation if self.waves is not None else None
        if mut is not None:                       # vague mutagène
            self.ui.push_toast(f"Mutation {mut.name}: {mut.desc}", mut.color, 3.6)

    def _on_boss_phase(self, enemy: Enemy, phase: BossPhase) -> None:
        self.boss_phase = phase.label or "New phase"
        self.ui.push_toast(f"{enemy.edef.name} : {self.boss_phase} !", _C_BAD, 3.2)

    def _on_wave_cleared(self, wave: int) -> None:
        fixed, interest = self.waves.wave_bonus(self.money)  # type: ignore[union-attr]
        self.money = min(cfg.MONEY_CAP, self.money + fixed + interest)
        self.waves_cleared += 1
        text = f"Wave {wave} cleared  +${fixed}"
        if interest > 0:
            text += f"  (+${interest} interest)"
        self.ui.push_toast(text, _C_GOOD, 2.6)
        self.boss_name = None
        self.boss_intro = None
        self.boss_phase = ""
        if self.audio.current_track == MusicTrack.BOSS:
            self.audio.play_music(self._battle_track(), 1200)

    def _battle_track(self) -> MusicTrack:
        """Musique de combat : celle de l'événement en cours, sinon la musique classique."""
        return MusicTrack(self.event.music) if self.event is not None else MusicTrack.BATTLE

    def _on_boss_wave(self, kind: EnemyKind) -> None:
        self.boss_name = cfg.ENEMIES[kind].name
        self.boss_phase = ""
        self.audio.play_music(MusicTrack.BOSS, 600)
        self.ui.push_toast(f"BOSS: {self.boss_name}", _C_BAD, 4.0)
        # Séquence d'apparition : la simulation est gelée tant qu'elle dure.
        final = (not self.infinite) and self.waves.wave >= self.waves.total
        self.boss_intro = {"kind": kind, "t": 0.0, "final": final, "wave": self.waves.wave,
                           "sfx": False, "nofreeze": self.mp is not None}
        if self.mp is None:
            self._acc = 0.0

    def _on_finished(self, victory: bool) -> None:
        if victory:
            self._end_run(victory=True)

    # =========================================================================
    # Cycle d'une partie
    # =========================================================================
    def start_run(self, level_id: int, difficulty: Difficulty, infinite: bool,
                  daily: bool = False, seed: int | None = None,
                  tutorial: bool = False, event_id: str = "",
                  allow_event_preview: bool = False,
                  training_setup: TrainingSetup | None = None) -> None:
        # Événement saisonnier : carte, vagues et ambiance propres, modificateurs d'un niveau de
        # campagne de référence ; refusé hors période ou si l'horloge est incohérente.
        ev = events.EVENT_BY_ID.get(event_id) if event_id else None
        if event_id and (ev is None or (not events.is_available(ev) and not allow_event_preview)):
            self.ui.push_toast("This event is not available right now", _C_BAD, 3.0)
            return
        self.event = ev
        self.training_setup = training_setup
        self.training_mode = training_setup is not None
        self.event_preview = bool(ev and not events.is_available(ev))
        if ev is not None:
            level_id, infinite, daily, difficulty = ev.base_level, False, False, Difficulty.NORMAL
        self.map_id = ev.map_id if ev is not None else level_id
        self.level_id = max(1, min(cfg.TOTAL_LEVELS, level_id))
        self.difficulty = difficulty
        self.infinite = infinite and (self.save_data.neutral_progression
                                      or self.save_data.is_infinite_unlocked(self.level_id))

        # Graine : conservée pour rejouer la partie en « fantôme » (défi asynchrone).
        self.run_seed = int(seed) if seed is not None else self.rng.randrange(1 << 30)
        self.rng = random.Random(self.run_seed)

        # Défi quotidien : modificateurs déterministes du jour.
        self.daily = daily
        self.daily_day = gameclock.today().isoformat() if daily else ""
        mods = cfg.daily_mods_for(gameclock.today()) if daily else ()
        daily_hp, daily_speed, daily_reward, daily_money, self.xp_mult = (
            cfg.daily_mod_multipliers(gameclock.today()) if daily else (1.0, 1.0, 1.0, 0, 1.0))

        self.effects.clear()
        self.map = GameMap(self.map_id)
        self.ambient = (Ambient(ev.ambient, 1000, 720, self.rng.randrange(1 << 20))
                        if ev is not None else None)
        self.effects.set_backdrop(self.map.biome.ground)
        self.enemies = EnemyManager(self.effects, self.audio, self.rng)
        self.enemies.set_map(self.map)
        self.enemies.on_kill = self._on_kill
        self.enemies.on_damage = self._on_damage
        self.enemies.on_tower_damage = self._on_tower_damage
        self.enemies.on_leak = self._on_leak
        self.enemies.on_boss_phase = self._on_boss_phase
        # Élites nommées : uniquement à partir de la difficulté seuil.
        order = list(Difficulty)
        self.enemies.elite_chance = (cfg.ELITE_CHANCE
                                     if order.index(self.difficulty)
                                     >= order.index(cfg.ELITE_MIN_DIFFICULTY) else 0.0)
        self.projectiles = ProjectileManager(self.effects, self.enemies, self.audio, self.rng)

        # Le coop neutralise les talents : chaque pair doit construire des tours
        # avec les mêmes statistiques, même si les sauvegardes des joueurs diffèrent.
        self.mods = (TowerMods() if self.save_data.neutral_progression
                     else TowerMods.from_talents(self.save_data.talents))
        self.towers = TowerManager(self.map, self.effects, self.enemies, self.projectiles,
                                   self.audio, self.mods)
        self.towers.skins = dict(self.save_data.wardrobe.equipped)     # skins équipés

        self.waves = WaveManager(self.enemies, self.map, self.audio, self.difficulty,
                                 self.level_id - 1, self.infinite, self.rng,
                                 table=(build_wave_table(training_setup) if training_setup else
                                        events.wave_table(ev) if ev is not None else None),
                                 total=(training_setup.waves if training_setup else
                                        ev.total_waves if ev is not None else None),
                                 mutations_enabled=training_setup is None)
        if ev is not None:
            self.waves.hp_mult *= ev.hp_mult
            self.waves.air_hp_mult *= ev.hp_mult
        self.waves.hp_mult *= daily_hp
        self.waves.air_hp_mult *= daily_hp
        self.waves.speed_mult *= daily_speed
        self.waves.reward_mult *= daily_reward
        if training_setup is not None:
            self.waves.hp_mult = cfg.DIFFICULTIES[self.difficulty].hp_mult * training_setup.hp_mult
            self.waves.air_hp_mult = self.waves.hp_mult
            self.waves.speed_mult = (cfg.DIFFICULTIES[self.difficulty].speed_mult
                                     * training_setup.speed_mult)
        self.waves.early_bonus_mult = self.save_data.talent("early_bonus")
        self.waves.bonus_mult = self.save_data.talent("wave_bonus")
        self.waves.interest_bonus = self.save_data.talent("interest")
        self.waves.on_wave_start = self._on_wave_start
        self.waves.on_wave_cleared = self._on_wave_cleared
        self.waves.on_boss_wave = self._on_boss_wave
        self.waves.on_finished = self._on_finished

        diff = cfg.DIFFICULTIES[self.difficulty]
        lmod = cfg.LEVEL_MODS[self.level_id - 1]
        self.money = min(cfg.MONEY_CAP, int(diff.start_money + lmod.start_money_bonus
                                            + daily_money
                                            + self.save_data.talent("start_money")))
        if training_setup is not None:
            self.money = cfg.MONEY_CAP
        self.lives_start = max(1, diff.start_lives + int(self.save_data.talent("start_lives")))
        self.lives = float(self.lives_start)

        self.kills = 0
        self.tower_kills: dict[str, int] = {}
        self.tower_damage: dict[str, float] = {}
        self.wave_kills: dict[int, int] = {}
        self.wave_lives_lost: dict[int, float] = {}
        self.bosses_killed = 0
        self.elites_killed = 0
        self.waves_cleared = 0
        self.cash_boost = 0.0
        self.power_cd = {k: 0.0 for k in PowerKind}
        self.power_dur = {k: 0.0 for k in PowerKind}
        self.pending_power = None
        self.build_kind = None
        self.selected = None
        self.boss_name = None
        self.boss_intro = None
        self.boss_phase = ""
        self.result = None
        self.report = None
        self.hover_cell = None
        self._acc = 0.0

        # Session guidée : activée sur la toute première partie, et à la demande
        # (« Revoir le tutoriel » depuis le menu).
        self.tutorial_mode = bool(tutorial)
        self.tutorial_active = self.tutorial_mode
        self.tutorial_index = 0
        self.tutorial_timer = 0.0
        if self.tutorial_mode:
            # Conditions confortables : assez d'or, de vies et de temps pour apprendre.
            self.money = cfg.TUTORIAL_START_MONEY
            self.lives_start = cfg.TUTORIAL_START_LIVES
            self.lives = float(cfg.TUTORIAL_START_LIVES)
            if self.waves is not None:
                self.waves.timer = cfg.TUTORIAL_FIRST_WAVE_DELAY

        self.state = GameState.PLAYING
        self.audio.play_music(self._battle_track(), 600)
        title = f"{ev.name} - {ev.map_name}" if ev is not None else f"{lmod.name} - {diff.name}"
        self.ui.push_toast(title + ("  (infinite)" if self.infinite else ""), _C_INFO, 3.0)
        if mods:
            self.ui.push_toast("Daily challenge: " + ", ".join(m.name for m in mods),
                               _C_GOLD, 4.0)
        if self.ghost is not None:
            self.ui.push_toast(f"Ghost challenge: beat {self.ghost.score} points "
                               f"(v{self.ghost.waves_cleared})", cfg.COL["accent_alt"], 4.5)

    def start_ghost_run(self, ghost) -> None:
        """Rejoue la partie d'un fantôme : même niveau, même graine, même difficulté."""
        self.ghost = ghost
        self.start_run(ghost.level_id, Difficulty(ghost.difficulty), ghost.infinite,
                       seed=ghost.seed)

    def start_tutorial_run(self) -> None:
        """Lance la session guidée : niveau 1 en Facile, conditions confortables."""
        self.ghost = None
        self.start_run(cfg.TUTORIAL_LEVEL_ID, Difficulty.EASY, False, tutorial=True)

    def _end_run(self, victory: bool) -> None:
        if self.state not in (GameState.PLAYING, GameState.PAUSED):
            return
        self.state = GameState.VICTORY if victory else GameState.DEFEAT
        self._stats_return_state = self.state
        self.build_kind = None
        self.pending_power = None
        self.selected = None
        self.tutorial_active = False
        self.result = RunResult(
            level_id=self.level_id, difficulty=self.difficulty, infinite=self.infinite,
            waves_cleared=self.waves_cleared, victory=victory,
            lives_left=max(0.0, self.lives), lives_start=self.lives_start, kills=self.kills,
            bosses_killed=self.bosses_killed, elites_killed=self.elites_killed,
            seed=self.run_seed, daily=self.daily, daily_day=self.daily_day,
            xp_mult=self.xp_mult, tower_kills=dict(self.tower_kills),
            event=(self.event.id if self.event is not None and not self.event_preview else ""),
            mp=self.mp is not None,
            training=self.training_mode,
            tower_damage=dict(self.tower_damage),
            wave_kills=dict(self.wave_kills),
            wave_lives_lost=dict(self.wave_lives_lost),
        )
        if self.training_mode:
            self.report = RunReport(score=compute_score(self.result),
                                    level_before=self.save_data.player_level,
                                    level_after=self.save_data.player_level)
        else:
            self.report = self.save_manager.record_and_save(self.result)
            self._announce_unlocks(play_sound=False)
        for d in self.report.unlocked_difficulties:
            self.ui.push_toast(f"Difficulty unlocked: {cfg.DIFFICULTIES[d].name}",
                               _C_GOOD, 5.5)
        if self.report.achievements or self.report.unlocked_difficulties:
            self.audio.play(SoundId.ACHIEVEMENT)
        if self.report.crowns_gained:
            self.ui.push_toast(f"+{self.report.crowns_gained} crowns", _C_GOLD, 4.5)
        if self.report.event_points:
            self.ui.push_toast(f"+{self.report.event_points} event points", _C_GOLD, 5.0)
        for label in self.report.event_rewards:
            self.ui.push_toast(f"Event reward: {label}", _C_GOLD, 6.0)
            self.audio.play(SoundId.REVEAL_RARE)
        for tower, theme in self.report.prestige_unlocked:
            tname = cfg.TOWERS[cfg.TowerKind(tower)].name
            self.ui.push_toast(f"Prestige skin: {tname} - {skins.THEME_BY_ID[theme].name}",
                               skins.RARITY_COLOR[skins.THEME_BY_ID[theme].rarity], 6.0)
            self.audio.play(SoundId.REVEAL_RARE)
        self.audio.play(SoundId.VICTORY if victory else SoundId.DEFEAT)
        self.audio.play_music(MusicTrack.MENU, 1500)

    def restart_run(self) -> None:
        if self.mp is not None:                    # pas de « rejouer » en coopératif : retour au menu
            self._to_menu()
            return
        if self.training_mode and self.training_setup is not None:
            self.start_run(1, Difficulty.NORMAL, False,
                           training_setup=self.training_setup)
            return
        seed = self.ghost.seed if self.ghost is not None else None
        self.start_run(self.level_id, self.difficulty, self.infinite, self.daily, seed,
                       event_id=self.event.id if self.event is not None else "")

    # ---- armurerie : caisses et skins --------------------------------------------
    def _action_crate(self, action: str) -> None:
        """`crate:<caisse>:<nombre>` : achète et ouvre, enregistre, prépare la révélation."""
        parts = action.split(":")
        try:
            crate_id, count = parts[1], int(parts[2])
        except (IndexError, ValueError):
            return
        use_ticket = len(parts) > 3 and parts[3] == "t"
        pulls = self.save_data.wardrobe.open_crate(crate_id, count, self._crate_rng, use_ticket)
        if not pulls:
            self.ui.push_toast("No ticket left" if use_ticket else "Not enough crowns", _C_BAD, 2.4)
            return
        self.save_data.check_achievements()
        self.save_manager.save()
        self.ui.armory_reveal = pulls
        self.ui.armory_reveal_t0 = pygame.time.get_ticks()
        best = max(p.rarity for p in pulls)
        self.audio.play(SoundId.CRATE_OPEN)
        if best >= skins.Rarity.LEGENDARY:
            self.audio.play(SoundId.REVEAL_TOP)
        elif best >= skins.Rarity.EPIC:
            self.audio.play(SoundId.REVEAL_RARE)
        self._announce_unlocks(play_sound=False)

    def _action_skin_equip(self, action: str) -> None:
        """`skin_equip:<tour>:<thème>` : équipe un skin possédé (effectif à la prochaine partie)."""
        try:
            _, tower, theme = action.split(":")
        except ValueError:
            return
        if self.save_data.wardrobe.equip(tower, theme):
            self.save_data.check_achievements()
            self.save_manager.save()
            self._announce_unlocks()

    def _action_daily_claim(self) -> None:
        """Récupère la récompense du jour ; la date est enregistrée immédiatement (anti-doublon)."""
        reward = self.save_data.claim_daily()
        if reward is None:
            self.ui.push_toast("Nothing to claim right now", _C_BAD, 2.4)
            return
        self.save_manager.save()
        extra = f"  +{reward.xp} XP" if reward.xp else ""
        extra += f"  +{skins.CRATES[reward.ticket].name} ticket" if reward.ticket else ""
        self.ui.push_toast(f"Day {reward.day}: +{reward.crowns} crowns{extra}", _C_GOLD, 5.0)
        self.audio.play(SoundId.REVEAL_TOP if reward.special else SoundId.REVEAL_RARE)
        self._announce_unlocks(play_sound=False)

    def _announce_unlocks(self, play_sound: bool = True) -> None:
        """Annonce les succès débloqués (XP, couronnes, titre) puis vide la file."""
        ids, self.save_data.recent_unlocks = list(self.save_data.recent_unlocks), []
        for aid in ids:
            a = cfg.ACHIEVEMENT_BY_ID[aid]
            bonus = f"  +{a.crowns} crowns" if a.crowns else ""
            self.ui.push_toast(f"Achievement: {a.name}  +{a.xp} XP{bonus}", _C_GOLD, 5.0)
            if a.title:
                self.ui.push_toast(f"Title unlocked: {a.title}", _C_GOLD, 5.0)
        if ids and play_sound:
            self.audio.play(SoundId.ACHIEVEMENT)
        if ids:
            self.save_manager.save()

    def _to_menu(self) -> None:
        if self.mp is not None:
            self._mp_leave("ended")                # ferme proprement la session réseau
        self.state = GameState.MENU
        self.build_kind = None
        self.pending_power = None
        self.selected = None
        self.ghost = None
        self.tutorial_active = False
        self.event = None
        self.event_preview = False
        self.ambient = None
        self.boss_intro = None
        self.effects.clear()
        self.audio.play_music(MusicTrack.MENU, 900)

    # =========================================================================
    # Saisie : clavier, carte
    # =========================================================================
    def _on_key(self, key: int) -> None:
        if self.boss_intro is not None:                  # la séquence absorbe toutes les touches
            self._skip_boss_intro()
            return
        k = self.keys
        if key == k.get("cancel"):                       # Échap : contextuel
            if self.ui.settings_open:                    # la modale se ferme en premier
                self.ui.close_settings()
                self.save_manager.save()
                return
            if self.pending_power is not None:
                self.pending_power = None
                self.ui.push_toast("Power cancelled", _C_INFO)
            elif self.build_kind is not None:
                self.build_kind = None
            elif self.state == GameState.PLAYING:
                self._handle_actions(["pause"])
            elif self.state == GameState.PAUSED:
                self._handle_actions(["pause"])
            return
        if self.state not in (GameState.PLAYING, GameState.PAUSED):
            return
        if key == k.get("pause"):
            self._handle_actions(["pause"])
        elif key == k.get("upgrade"):
            self._handle_actions(["upgrade"])
        elif key == k.get("sell"):
            self._handle_actions(["sell"])
        elif key == k.get("cycle_target"):
            self._handle_actions(["target"])
        elif key == k.get("speed"):
            i = (self.speed_index + 1) % len(cfg.GAME_SPEEDS)
            self._handle_actions([f"speed:{i}"])
        elif key == k.get("next_wave"):
            self._handle_actions(["next_wave"])
        elif key == k.get("power_1"):
            self._handle_actions([f"power:{PowerKind.AIRSTRIKE.value}"])
        elif key == k.get("power_2"):
            self._handle_actions([f"power:{PowerKind.FREEZE.value}"])
        elif key == k.get("power_3"):
            self._handle_actions([f"power:{PowerKind.CASH_BOOST.value}"])
        elif key == k.get("power_4"):
            self._handle_actions([f"power:{PowerKind.TIME_WARP.value}"])
        else:
            for index, kind in enumerate(cfg.TOWER_ORDER):
                if key == k.get(f"tower_{index + 1}"):
                    self._handle_actions([f"build:{kind.value}"])
                    return

    def _handle_map_input(self) -> None:
        """Clics et survol dans la zone de la carte (jamais consommés par ui.py)."""
        self.hover_cell = None
        if self.state != GameState.PLAYING or self.map is None:
            return
        mx, my = self.mouse
        # La barre supérieure du HUD (Menu / Pause / Vitesse) est dessinée par-dessus
        # la carte : ses clics doivent revenir à l'IHM, sinon le bouton « Menu » ne
        # répond jamais. On lit la zone mémorisée par ui.py (aucune constante dupliquée).
        topbar = self.ui.hud_rects.get("topbar")
        if topbar is not None and topbar.collidepoint(mx, my):
            return
        if mx < 0 or my < 0 or mx >= cfg.MAP_W or my >= cfg.MAP_H:
            return
        cell = (mx // cfg.TILE, my // cfg.TILE)
        self.hover_cell = cell

        if self.ui.clicked:
            self.ui.clicked = False
            self.ui.consumed_click = True
            if self.pending_power == PowerKind.AIRSTRIKE:
                self._do_airstrike(float(mx), float(my))
            elif self.build_kind is not None:
                self._try_build(cell)
            else:
                self.selected = self.towers.at(cell[0], cell[1]) if self.towers else None
        elif self.ui.right_clicked:
            self.ui.right_clicked = False
            if self.pending_power is not None:
                self.pending_power = None
            elif self.build_kind is not None:
                self.build_kind = None
            else:
                self.selected = None

    # ---- construction / tours ---------------------------------------------
    def _try_build(self, cell: tuple[int, int]) -> None:
        if self._mp_route(self._mp_cmd_build(cell)):
            return
        assert self.towers is not None
        kind = self.build_kind
        if kind is None:
            return
        unlocked = self.save_data.is_tower_unlocked(kind)
        ok, msg, cost = self.towers.can_build(cell[0], cell[1], kind, int(self.money), unlocked)
        if not ok:
            # can_build ne renvoie un coût non nul que pour un manque d'argent : on
            # précise alors le prix requis et la somme réellement disponible.
            if cost > 0 and int(self.money) < cost:
                msg = (f"Not enough money: $ {cost} requis, "
                       f"$ {int(self.money)} available")
            self.ui.push_toast(msg, _C_BAD, 1.8)
            self.audio.play(SoundId.ERROR)
            return
        self.money -= cost
        tower = self.towers.build(cell[0], cell[1], kind)
        if tower is None:
            self.money += cost                      # remboursement si la pose a échoué
            return
        tower.owner_pid = getattr(self, "_mp_actor", "")
        if tower.owner_pid:
            self.towers.refresh_all()
        self.selected = tower
        self.ui.push_toast(f"{cfg.TOWERS[kind].name} built  -${cost}", _C_GOOD, 1.8)

    def _do_airstrike(self, x: float, y: float) -> None:
        if self._mp_route({"k": "strike", "x": int(round(x)), "y": int(round(y))}):
            return
        assert self.enemies is not None
        pdef = cfg.POWERS[PowerKind.AIRSTRIKE]
        strength = 1.0 + self.save_data.talent("power_strength")
        self.enemies.damage_area(x, y, pdef.radius, pdef.value * strength, DamageType.FIRE,
                                 falloff=True, owner_pid=getattr(self, "_mp_actor", ""))
        self.effects.airstrike(x, y, pdef.radius)
        self.audio.play(SoundId.POWER_AIRSTRIKE, 1.0, x)
        self.pending_power = None
        self._start_power_cooldown(PowerKind.AIRSTRIKE)
        self.ui.push_toast("Air strike!", _C_GOLD)

    # ---- pouvoirs ----------------------------------------------------------
    def _start_power_cooldown(self, kind: PowerKind) -> None:
        pdef = cfg.POWERS[kind]
        self.power_cd[kind] = pdef.cooldown * (1.0 + self.save_data.talent("power_cooldown"))

    def _activate_power(self, kind: PowerKind) -> None:
        if kind != PowerKind.AIRSTRIKE and self._mp_route({"k": "power", "p": kind.value}):
            return
        assert self.enemies is not None
        pdef = cfg.POWERS[kind]
        cd = self.power_cd.get(kind, 0.0)
        if cd > 0.0:
            self.ui.push_toast(f"{pdef.name}: cooldown {int(math.ceil(cd))}s", _C_BAD, 1.6)
            self.audio.play(SoundId.ERROR)
            return
        strength = 1.0 + self.save_data.talent("power_strength")
        if kind == PowerKind.AIRSTRIKE:
            self.pending_power = PowerKind.AIRSTRIKE
            self.build_kind = None
            self.ui.push_toast("Click the area to bomb (Esc to cancel)", _C_GOLD, 3.0)
            return
        if kind == PowerKind.FREEZE:
            self.enemies.freeze_all(pdef.duration * strength)
            self.power_dur[kind] = pdef.duration * strength
            self.audio.play(SoundId.POWER_FREEZE)
            self.ui.push_toast("Global freeze!", cfg.DAMAGE_COLORS[DamageType.ICE])
        elif kind == PowerKind.CASH_BOOST:
            self.cash_boost = pdef.value * strength
            self.power_dur[kind] = pdef.duration
            self.audio.play(SoundId.POWER_CASH)
            self.ui.push_toast(f"Cash boost +{int(self.cash_boost * 100)}%", _C_GOLD)
        elif kind == PowerKind.TIME_WARP:
            self.power_dur[kind] = pdef.duration
            self.audio.play(SoundId.POWER_FREEZE)
            factor = cfg.TIME_WARP_ENEMY_FACTOR
            self.ui.push_toast(f"Time slow! (enemies at "
                               f"{int(factor * 100)} %)", pdef.color)
        self._start_power_cooldown(kind)

    # =========================================================================
    # Actions émises par l'IHM
    # =========================================================================
    def _handle_actions(self, actions: Sequence[str]) -> None:
        ui_click = False
        for action in actions:
            # Un seul clic de confirmation par frame, et seulement pour les actions
            # purement IHM (cf. `_UI_CLICK_ACTIONS`).
            if not ui_click and (action in _UI_CLICK_ACTIONS
                                 or action.startswith(_UI_CLICK_PREFIXES)):
                self.audio.play(SoundId.UI_CLICK)
                ui_click = True
            if action == "quit":
                self.quit_requested = True
            elif action == "play":
                self.state = GameState.LEVEL_SELECT
            elif action == "talents":
                self.state = GameState.TALENTS
            elif action == "bestiary":
                self.state = GameState.BESTIARY
            elif action == "codex":
                self.state = GameState.CODEX
            elif action == "achievements":
                self.state = GameState.ACHIEVEMENTS
            elif action == "armory":
                self.state = GameState.ARMORY
            elif action == "daily":
                self.state = GameState.DAILY
            elif action == "battle_pass":
                self.state = GameState.BATTLE_PASS
            elif action == "training":
                self.state = GameState.TRAINING
            elif action == "training_start":
                self._action_training_start()
            elif action == "training_setup_back":
                self.state = GameState.TRAINING
            elif action == "run_stats":
                if self.result is not None and self.report is not None:
                    self._stats_return_state = self.state
                    self.state = GameState.RUN_STATS
            elif action.startswith("bp_claim:"):
                try:
                    tier_id = int(action.split(":", 1)[1])
                except ValueError:
                    tier_id = 0
                if self.save_data.claim_battle_pass_tier(tier_id):
                    self.save_manager.save()
                    tier = battle_pass.TIER_BY_ID[tier_id]
                    self.ui.push_toast(f"Tier {tier_id}: {tier.reward.label}", _C_GOLD)
            elif action == "multiplayer":
                self.state = GameState.MULTIPLAYER
                self.ui.mp_screen = "lobby" if self.net.phase in ("lobby", "joining") else "hub"
            elif action.startswith("mp:"):
                self._action_mp(action)
            elif action == "event":
                self.state = GameState.EVENT
            elif action.startswith("event_play:"):
                self.start_run(1, Difficulty.NORMAL, False, event_id=action[len("event_play:"):])
            elif action == "daily_claim":
                self._action_daily_claim()
            elif action.startswith("ach_tab:"):
                self.ui.ach_tab = action[len("ach_tab:"):]
            elif action.startswith("title:"):
                tid = action[len("title:"):]
                self.save_data.profile_title = "" if tid == "-" else tid
                self.save_manager.save()
            elif action.startswith("armory_tab:"):
                self.ui.armory_tab = action[len("armory_tab:"):]
            elif action.startswith("armory_page:"):
                self.ui.armory_page = action[len("armory_page:"):]
            elif action.startswith("armory_tower:"):
                self.ui.armory_tower = action[len("armory_tower:"):]
            elif action == "armory_continue":
                self.ui.armory_reveal = []
            elif action.startswith("crate:"):
                self._action_crate(action)
            elif action.startswith("skin_equip:"):
                self._action_skin_equip(action)
            elif action == "tutorial":
                self.ui.slide_index = 0
                self.state = GameState.TUTORIAL
            elif action == "tutorial_begin":
                self.start_tutorial_run()
            elif action == "tutorial_skip":
                self.save_data.tutorial_done = True
                self.save_manager.save()
                self._to_menu()
            elif action.startswith("ghost:"):
                self._action_ghost(action[6:])
            elif action == "back":
                if self.state == GameState.RUN_STATS:
                    self.state = self._stats_return_state
                elif self.state in (GameState.LEVEL_SELECT, GameState.TALENTS,
                                  GameState.BESTIARY, GameState.CODEX,
                                  GameState.ACHIEVEMENTS, GameState.ARMORY, GameState.DAILY,
                                  GameState.EVENT, GameState.MULTIPLAYER, GameState.BATTLE_PASS,
                                  GameState.TRAINING):
                    self.ui.armory_reveal = []
                    self._to_menu()
                elif self.state in (GameState.VICTORY, GameState.DEFEAT):
                    self.state = GameState.LEVEL_SELECT
            elif action == "menu":
                self._to_menu()
            elif action == "retry" or action == "restart":
                self.restart_run()
            elif action.startswith("start:"):
                self._action_start(action)
            elif action.startswith("talent:"):
                self._action_talent(action[7:])
            elif action == "talents_reset":
                self.save_data.reset_talents()
                self.save_manager.save()
                self.ui.push_toast("Talents reset", _C_INFO)
            elif action.startswith("set:"):
                self.audio.apply_settings(self.save_data.settings)
                self._settings_dirty = True
            elif action == "toggle:shake":
                st = self.save_data.settings
                st.screen_shake = not st.screen_shake
                self._apply_effect_settings()
                self._settings_dirty = True
            elif action == "toggle:damage":
                st = self.save_data.settings
                st.damage_numbers = not st.damage_numbers
                self._apply_effect_settings()
                self._settings_dirty = True
            elif action == "toggle:range_preview":
                self.save_data.settings.range_preview = \
                    not self.save_data.settings.range_preview
                self._settings_dirty = True
            elif action == "toggle:focus_pause":
                self.save_data.settings.pause_on_focus_loss = \
                    not self.save_data.settings.pause_on_focus_loss
                self._settings_dirty = True
            elif action == "toggle:reduced_effects":
                self.save_data.settings.reduced_effects = \
                    not self.save_data.settings.reduced_effects
                self._apply_effect_settings()
                self._settings_dirty = True
            elif action == "display:mode":
                st = self.save_data.settings
                modes = cfg.DISPLAY_MODES
                st.display_mode = modes[(modes.index(st.display_mode) + 1) % len(modes)]
                self.display_request = True
                self._settings_dirty = True
            elif action == "display:size":
                st = self.save_data.settings
                st.window_size = (st.window_size + 1) % len(cfg.WINDOW_SIZES)
                self.display_request = True
                self._settings_dirty = True
            elif action == "settings_close":
                self.save_manager.save()
            elif action.startswith("build:"):
                self._action_build(action[6:])
            elif action.startswith("locked:"):
                self._action_locked(action[7:])
            elif action == "upgrade":
                self._action_upgrade()
            elif action.startswith("spec:"):
                self._action_spec(int(action[5:]))
            elif action == "sell":
                self._action_sell()
            elif action == "target":
                self._action_target()
            elif action == "pause":
                self._action_pause()
            elif action.startswith("speed:"):
                self._action_speed(int(action[6:]))
            elif action == "next_wave":
                self._action_next_wave()
            elif action.startswith("power:"):
                self._action_power(action[6:])
            # "settings", "level:*", "difficulty:*", "infinite_toggle", "settings_close" :
            # état interne à ui.py, rien à faire ici.

    def _apply_effect_settings(self) -> None:
        st = self.save_data.settings
        density = 0.35 if st.reduced_effects else 1.0
        self.effects.apply_settings(st.screen_shake, st.damage_numbers, density)

    def _action_start(self, action: str) -> None:
        try:
            parts = action.split(":")
            _, level, diff = parts[0], parts[1], parts[2]
            inf = parts[3] if len(parts) > 3 else "0"
            daily = parts[4] == "1" if len(parts) > 4 else False
            difficulty = Difficulty(diff)
        except (ValueError, KeyError, IndexError):
            return
        if not self.save_data.tutorial_done:
            # Première partie : le tutoriel doit avoir été proposé avant de jouer.
            self.ui.push_toast("Complete the tutorial first", _C_INFO, 3.0)
            self.ui.slide_index = 0
            self.state = GameState.TUTORIAL
            return
        if not self.save_data.is_level_unlocked(int(level)):
            self.ui.push_toast("Level locked", _C_BAD)
            return
        if not self.save_data.is_difficulty_unlocked(difficulty):
            need = self.save_data.difficulty_unlock_requirement(difficulty)
            name = cfg.DIFFICULTIES[need].name if need is not None else "?"
            self.ui.push_toast(f"Finish a run on {name} to unlock "
                               f"{cfg.DIFFICULTIES[difficulty].name}", _C_BAD, 2.8)
            return
        self.ghost = None
        self.start_run(int(level), difficulty, inf == "1", daily)

    def _action_training_start(self) -> None:
        setup = TrainingSetup(
            tuple(sorted(self.ui.training_enemy_kinds, key=lambda kind: kind.value)),
            int(self.ui.training_waves), float(self.ui.training_count_mult),
            float(self.ui.training_hp_mult), float(self.ui.training_speed_mult))
        self.ghost = None
        self.start_run(1, Difficulty.NORMAL, False, training_setup=setup)

    def _action_ghost(self, index_str: str) -> None:
        """Défi asynchrone : rejouer la trace d'un fantôme du niveau sélectionné."""
        try:
            index = int(index_str)
        except ValueError:
            return
        rows = self.save_data.ghosts_for(self.ui.sel_level)
        if not (0 <= index < len(rows)):
            return
        ghost = rows[index]
        if not self.save_data.is_level_unlocked(ghost.level_id):
            self.ui.push_toast("Level locked", _C_BAD)
            return
        self.start_ghost_run(ghost)

    def _action_talent(self, talent_id: str) -> None:
        if self.save_data.buy_talent(talent_id):
            self.save_manager.save()
            tdef = cfg.TALENTS[talent_id]
            rank = self.save_data.talents.get(talent_id, 0)
            self.ui.push_toast(f"{tdef.name} {rank}/{tdef.max_rank}", _C_GOOD, 1.6)
        else:
            self.ui.push_toast("Not enough points or missing prerequisite", _C_BAD, 1.6)
            self.audio.play(SoundId.ERROR)

    def _action_build(self, kind_str: str) -> None:
        if self.state != GameState.PLAYING:
            return
        try:
            kind = TowerKind(kind_str)
        except ValueError:
            return
        self.pending_power = None
        self.build_kind = None if self.build_kind == kind else kind

    def _action_locked(self, kind_str: str) -> None:
        try:
            kind = TowerKind(kind_str)
        except ValueError:
            return
        need = cfg.TOWER_UNLOCK_LEVEL[kind]
        self.ui.push_toast(f"{cfg.TOWERS[kind].name} unlocks at level {need}", _C_BAD, 2.4)
        self.audio.play(SoundId.ERROR)

    # ---- panneau de la tour sélectionnée ----------------------------------
    def _action_upgrade(self) -> None:
        if self._mp_route(self._mp_cmd_sel("upgrade")):
            return
        tower = self.selected
        if tower is None or self.towers is None:
            return
        info = self.towers.next_upgrade(tower)
        if info is None:
            if self.towers.available_specs(tower):
                self.ui.push_toast("Choose a specialization", _C_INFO)
            return
        label, cost = info
        if self.money < cost:
            self.ui.push_toast(f"Not enough money: $ {cost} requis, "
                               f"$ {int(self.money)} available", _C_BAD, 1.6)
            self.audio.play(SoundId.ERROR)
            return
        if self.towers.apply_upgrade(tower):
            self.money -= cost
            self.ui.push_toast(f"{tower.name()} : {label}  -${cost}", _C_GOOD, 1.6)

    def _action_spec(self, index: int) -> None:
        if self._mp_route(self._mp_cmd_sel("spec", i=int(index))):
            return
        tower = self.selected
        if tower is None or self.towers is None:
            return
        cost = self.towers.spec_cost(tower, index)
        if self.money < cost:
            self.ui.push_toast(f"Not enough money: $ {cost} requis, "
                               f"$ {int(self.money)} available", _C_BAD, 1.6)
            self.audio.play(SoundId.ERROR)
            return
        if self.towers.apply_spec(tower, index):
            self.money -= cost
            self.ui.push_toast(f"Specialization: {tower.name()}  -${cost}", _C_GOLD, 2.4)

    def _action_sell(self) -> None:
        if self._mp_route(self._mp_cmd_sel("sell")):
            return
        tower = self.selected
        if tower is None or self.towers is None:
            return
        refund = self.towers.sell(tower)
        self.money = min(cfg.MONEY_CAP, self.money + refund)
        self.selected = None
        self.ui.push_toast(f"Sold  +${refund}", _C_GOLD, 1.6)

    def _action_target(self) -> None:
        if self._mp_route(self._mp_cmd_sel("target")):
            return
        tower = self.selected
        if tower is None or self.towers is None:
            return
        mode = self.towers.cycle_target(tower)
        self.ui.push_toast(f"Targeting: {self.ui._mode_label(mode)}", _C_INFO, 1.4)

    # ---- partie ------------------------------------------------------------
    def _action_pause(self) -> None:
        if self.state == GameState.PLAYING:
            self.state = GameState.PAUSED
            self.audio.duck_music(0.35)
            self.audio.play(SoundId.PAUSE)
        elif self.state == GameState.PAUSED:
            self.state = GameState.PLAYING
            self.audio.duck_music(1.0)
            self.audio.play(SoundId.RESUME)

    def _action_speed(self, index: int) -> None:
        if self._mp_route({"k": "speed", "i": int(index)}):
            return
        self.speed_index = max(0, min(len(cfg.GAME_SPEEDS) - 1, index))

    def _action_next_wave(self) -> None:
        if self._mp_route({"k": "wave"}):
            return
        if self.state != GameState.PLAYING or self.waves is None:
            return
        bonus = self.waves.force_start()
        if bonus > 0:
            self.money = min(cfg.MONEY_CAP, self.money + bonus)
            self.ui.push_toast(f"Early call  +${bonus}", _C_GOLD, 1.8)

    def _action_power(self, kind_str: str) -> None:
        if self.state != GameState.PLAYING:
            return
        try:
            kind = PowerKind(kind_str)
        except ValueError:
            return
        self._activate_power(kind)

    # =========================================================================
    # HUD
    # =========================================================================
    def _suggest_build_cell(self) -> tuple[int, int] | None:
        """Première case de construction libre : sert de repère au tutoriel."""
        if self.map is None:
            return None
        for cell in self.map.slots:
            if self.map.is_free_slot(cell[0], cell[1]):
                return (cell[0], cell[1])
        return None

    def _refresh_hud(self) -> None:
        hud = self.hud
        hud.money = int(self.money)
        hud.lives = self.lives
        hud.lives_start = self.lives_start
        hud.cash_boost = self.cash_boost
        hud.speed_index = self.speed_index
        hud.paused = self.state == GameState.PAUSED
        hud.build_kind = self.build_kind
        hud.selected = self.selected
        hud.power_cd = self.power_cd
        hud.power_dur = self.power_dur
        hud.boss_name = self.boss_name
        hud.boss_phase = self.boss_phase
        step = self._tutorial_step()
        hud.tutorial_step = step[0] if step is not None else ""
        hud.tutorial_cell = (self._suggest_build_cell()
                             if step is not None and step[0] == "place" else None)
        hud.total_waves = self.event.total_waves if self.event is not None else cfg.TOTAL_WAVES
        hud.mutation = self.waves.mutation if self.waves is not None else None
        hud.daily_label = (", ".join(m.name for m in cfg.daily_mods_for(gameclock.today()))
                           if self.daily else "")
        if self.waves is not None and self.enemies is not None:
            hud.wave = self.waves.wave
            hud.infinite = self.waves.infinite
            hud.phase = self.waves.phase
            hud.countdown = self.waves.time_to_next
            hud.alive = self.enemies.alive_count
            hud.remaining = self.waves.remaining_to_spawn
            hud.wave_tag = self.waves.tag
            current = self.waves.preview(self.waves.wave)
            hud.wave_label = current.name if current is not None else ""
            hud.next_wave_def = self.waves.preview()
            hud.early_bonus = self.waves.early_bonus()

    # =========================================================================
    # Rendu
    # =========================================================================
    def _render(self, surface: pygame.Surface) -> None:
        state = self.state
        if state == GameState.MENU:
            self.ui.draw_main_menu(surface)
        elif state == GameState.LEVEL_SELECT:
            self.ui.draw_level_select(surface)
        elif state == GameState.TALENTS:
            self.ui.draw_talents(surface)
        elif state == GameState.BESTIARY:
            self.ui.draw_bestiary(surface)
        elif state == GameState.CODEX:
            self.ui.draw_codex(surface)
        elif state == GameState.ACHIEVEMENTS:
            self.ui.draw_achievements(surface)
        elif state == GameState.ARMORY:
            self.ui.draw_armory(surface)
        elif state == GameState.DAILY:
            self.ui.draw_daily(surface)
        elif state == GameState.EVENT:
            self.ui.draw_event(surface)
        elif state == GameState.MULTIPLAYER:
            self.ui.draw_multiplayer(surface)
        elif state == GameState.BATTLE_PASS:
            self.ui.draw_battle_pass(surface)
        elif state == GameState.TRAINING:
            self.ui.draw_training(surface)
        elif state == GameState.RUN_STATS and self.result is not None:
            self.ui.draw_run_stats(surface, self.result)
        elif state == GameState.TUTORIAL:
            self.ui.draw_tutorial(surface)
        else:
            self._render_world(surface)
            if state in (GameState.PLAYING, GameState.PAUSED):
                self.ui.draw_hud(surface, self.hud, self.towers)
                if self.mp is not None:
                    self.ui.draw_mp_hud(surface, self.mp, self.lock, self.net)
                if self.boss_intro is not None:
                    self.ui.draw_boss_intro(surface, self.boss_intro)
                if self.hud.tutorial_step:
                    self.ui.draw_tutorial_overlay(surface, self.hud)
                if state == GameState.PAUSED:
                    self.ui.draw_pause_overlay(surface, self.hud)
            elif self.report is not None and self.result is not None:
                self.ui.draw_end(surface, self.report, self.result)
        # Modale de réglages : dessinée une seule fois, après toutes les couches, pour
        # qu'un clic ne soit traité qu'une fois et qu'elle reste toujours au-dessus.
        self.ui.draw_modal(surface)
        self.ui.draw_tooltip(surface)
        if self.debug_mode:
            self._draw_debug_overlay(surface)

    def _toggle_debug_mode(self) -> None:
        self.debug_mode = not self.debug_mode
        self.ui.debug_mode = self.debug_mode
        self.ui.push_toast("Network debug overlay " + ("on" if self.debug_mode else "off"),
                           cfg.COL["gold"] if self.debug_mode else cfg.COL["text_dim"], 2.0)

    def _debug_drop_client_link(self) -> None:
        """Coupe le lien d'un client en jeu pour éprouver reconnexion et rejeu."""
        if self.mp is not None and self.mp.is_host and self.net.phase == "playing":
            target = next((row["game"] for row in self._debug_clients
                           if row["game"].net.link is not None and row["game"].net.link.alive), None)
            if target is not None:
                target.net.link.close()
                self.ui.push_toast("Debug: local client link dropped; reconnecting now",
                                   cfg.COL["gold"], 4.0)
                return
        if (self.mp is None or self.mp.is_host or self.net.phase != "playing"
                or self.net.link is None or not self.net.link.alive):
            self.ui.push_toast("F4 works on a connected client during a co-op game",
                               cfg.COL["bad"], 3.0)
            return
        self.net.link.close()
        self.ui.push_toast("Debug: client link dropped; reconnecting now", cfg.COL["gold"], 4.0)

    def _debug_spawn_clients(self) -> None:
        """Remplit les places libres avec de vraies instances Game clientes locales."""
        if self.net.role != "host" or self.net.phase != "lobby":
            self.ui.push_toast("Open a host lobby before adding local test clients", cfg.COL["bad"], 3.0)
            return
        free = self.net.max_players - len(self.net.members)
        if free <= 0:
            self.ui.push_toast("No open player slots", cfg.COL["bad"], 2.5)
            return

        import netcore
        from pathlib import Path
        code = netcore.encode_direct("127.0.0.1", self.net._port)
        added = 0
        for _ in range(free):
            temp = tempfile.TemporaryDirectory(prefix="lastkeep_debug_mp_")
            bot = None
            try:
                save = SaveManager(Path(temp.name))
                save.load()
                index = len(self._debug_clients) + 1
                save.data.mp.set_nick(f"DebugBot{index:02d}")
                bot = type(self)(save, _DebugSilentAudio(), seed=1000 + index)
                if not bot.net.join(code):
                    bot.close()
                    temp.cleanup()
                    continue
                self._debug_clients.append({"game": bot, "temp": temp, "index": index,
                                            "script_time": 0.0, "script_step": 0})
                added += 1
            except Exception:
                diagnostics.log.exception("creation d'un client multijoueur de debug")
                if bot is not None:
                    try:
                        bot.close()
                    except Exception:
                        diagnostics.log.exception("nettoyage d'un client de debug incomplet")
                temp.cleanup()
        self.ui.debug_client_count = len(self._debug_clients)
        if added:
            self.ui.push_toast(f"Connecting {added} local test client(s)", cfg.COL["good"], 3.0)
        else:
            self.ui.push_toast("Could not start a local test client; see the log", cfg.COL["bad"], 4.0)

    def _debug_stop_clients(self) -> None:
        clients, self._debug_clients = self._debug_clients, []
        self.ui.debug_client_count = 0
        for row in clients:
            try:
                row["game"].close()
            except Exception:
                diagnostics.log.exception("arrêt d'un client multijoueur de debug")
            finally:
                row["temp"].cleanup()

    def _debug_clients_update(self, dt: float) -> None:
        if not self._debug_clients:
            return
        if self.net.role != "host" or self.net.phase not in ("lobby", "playing"):
            self._debug_stop_clients()
            return
        alive = []
        for row in self._debug_clients:
            bot = row["game"]
            try:
                bot.mp_update(dt)
                if bot.net.phase == "lobby":
                    bot.net.set_ready(True)
                bot._simulate(dt)
                if (self.debug_script_enabled and bot.mp is not None
                        and bot.state == cfg.GameState.PLAYING):
                    self._debug_script_client(row, dt)
                alive.append(row)
            except Exception:
                diagnostics.log.exception("mise à jour d'un client multijoueur de debug")
                try:
                    bot.close()
                except Exception:
                    diagnostics.log.exception("fermeture d'un client multijoueur de debug")
                finally:
                    row["temp"].cleanup()
        self._debug_clients = alive
        self.ui.debug_client_count = len(alive)

    def _debug_script_client(self, row: dict, dt: float) -> None:
        """Quelques commandes réalistes, émises par le même chemin que les clics clients."""
        bot = row["game"]
        if bot.map is None:
            return
        slots = bot.map.slots
        index = row["index"]
        cell_index = index * 2
        if cell_index >= len(slots):
            return
        cell = slots[cell_index]
        x, y = int(cell[0]), int(cell[1])
        row["script_time"] += max(0.0, dt)
        step = row["script_step"]
        actions = ((0.8, {"k": "build", "t": cfg.TowerKind.PULSE.value, "x": x, "y": y}),
                   (1.8, {"k": "wave"} if index == 1 else None),
                   (2.8, {"k": "upgrade", "x": x, "y": y}),
                   (4.0, {"k": "target", "x": x, "y": y}),
                   (5.2, {"k": "power", "p": cfg.PowerKind.FREEZE.value} if index == 1 else None))
        if step >= len(actions) or row["script_time"] < actions[step][0]:
            return
        cmd = actions[step][1]
        if cmd is not None:
            bot._mp_route(cmd)
        row["script_step"] += 1

    def _draw_debug_overlay(self, surface: pygame.Surface) -> None:
        """Panneau de diagnostic réseau et lockstep, sans interaction avec la partie."""
        net = self.net
        rect = pygame.Rect(660, 92, 600, 538)
        pygame.draw.rect(surface, cfg.COL["bg_deep"], rect, border_radius=8)
        pygame.draw.rect(surface, cfg.COL["accent"], rect, 2, border_radius=8)
        draw_text(surface, self.ui.fonts, "NETWORK DEBUG  (F3 closes)",
                  (rect.left + 14, rect.top + 10), cfg.COL["gold"], "sm", "topleft")

        rows: list[tuple[str, str, tuple[int, int, int]]] = []
        rows.append(("SESSION", f"{net.role or '-'} / {net.phase}", cfg.COL["text"]))
        rows.append(("HOST PORT", str(net._port) if net.role == "host" and net._listener else "-",
                     cfg.COL["text"]))
        target = (str(net._target.get("code", "")) if net._target else "-")
        rows.append(("JOIN TARGET", target, cfg.COL["text"]))
        rows.append(("SERVER", f"{net.server_state}  {net.mp.server or cfg.DEFAULT_SERVER or '(not set)'}",
                     cfg.COL["text"]))
        server_link = net.server_link
        rows.append(("SERVER LINK", (f"up  {server_link.rtt * 1000:.0f} ms" if server_link and server_link.alive
                                      else "down / not configured"), cfg.COL["text"]))
        if net.role == "client":
            link = net.link
            age = max(0.0, time.monotonic() - link.last_rx) if link else 0.0
            rows.append(("HOST LINK", (f"up  {link.rtt * 1000:.0f} ms  rx {age:.1f}s ago"
                                       if link and link.alive else "down"),
                         cfg.COL["good"] if link and link.alive else cfg.COL["bad"]))
        else:
            rows.append(("PENDING", str(len(net._pending)), cfg.COL["text"]))

        if net.role == "host":
            for key, label in (("lan", "LAN CODE"), ("public", "INTERNET CODE"), ("server", "SHORT CODE")):
                if key in net.codes:
                    rows.append((label, net.codes[key], cfg.COL["gold"]))
        elif net.codes:
            rows.append(("CODES", ", ".join(f"{k}:{v}" for k, v in net.codes.items()), cfg.COL["gold"]))

        rows.append(("PLAYERS", f"{len(net.members)}/{net.max_players}", cfg.COL["text"]))
        rows.append(("LOCAL TEST CLIENTS", f"{len(self._debug_clients)}  |  auto actions "
                     f"{'ON' if self.debug_script_enabled else 'OFF'}", cfg.COL["gold"]))
        for member in net.roster()[:4]:
            state = "host" if member["host"] else "away" if member["state"] == "away" else (
                "ready" if member["ready"] else "not ready")
            rows.append(("PLAYER", f"{member['name']} [{member['pid'][:8]}]  {state}  {member['rtt']} ms",
                         cfg.COL["text_dim"]))

        if self.mp is not None and self.lock is not None:
            rows.append(("LOCKSTEP", f"tick {self.lock.tick}  horizon {self.lock.horizon}  "
                         f"backlog {self.lock.runnable()}  catch-up {self.mp.catching}", cfg.COL["text"]))
            last_hash = self.lock.hashes.get(self.lock.tick)
            hash_text = f"{last_hash:08X}" if last_hash is not None else "not sampled yet"
            rows.append(("CHECKSUM", f"samples {len(self.lock.hashes)}  latest {hash_text}",
                         cfg.COL["text"]))

        issue = net.error or (net.link.error if net.link and net.link.error else "")
        if not issue and server_link and server_link.error:
            issue = "server: " + server_link.error
        rows.append(("LAST ERROR", issue or "none", cfg.COL["bad"] if issue else cfg.COL["good"]))
        rows.append(("TEST", "F4 drops a local test client link (host) or your link (client)",
                     cfg.COL["gold"]))

        y = rect.top + 38
        for label, value, color in rows:
            draw_text(surface, self.ui.fonts, label, (rect.left + 14, y), cfg.COL["text_mute"], "xs", "topleft")
            draw_text_mono(surface, self.ui.fonts, value[:54], (rect.left + 142, y), color, "xs", "topleft")
            y += 20

    def _update_screen_transition(self, surface: pygame.Surface, dt: float) -> None:
        """Fondu croisé d'un écran vers le suivant (durée : cfg.SCREEN_TRANSITION_TIME).

        Appelée juste après le rendu de la frame : si l'état vient de changer, la frame
        affichée appartient encore à l'ancien écran ; on la mémorise, puis on la
        superpose en s'effaçant sur les frames suivantes pour révéler le nouvel écran.
        Aucun travail (ni allocation) tant que l'état ne change pas.
        """
        if self.state != self._fade_state:
            self._fade_snap.blit(surface, (0, 0))   # la frame courante = ancien écran
            self._fade_state = self.state
            self._fade_t = cfg.SCREEN_TRANSITION_TIME
        if self._fade_t > 0.0:
            alpha = int(255 * (self._fade_t / cfg.SCREEN_TRANSITION_TIME))
            self._fade_t = max(0.0, self._fade_t - dt)
            if alpha > 0:
                self._fade_snap.set_alpha(alpha)
                surface.blit(self._fade_snap, (0, 0))

    def _render_world(self, surface: pygame.Surface) -> None:
        world = self.world
        world.fill(cfg.COL["bg"])
        build = self.build_kind is not None

        self.map.draw(world, hover=self.hover_cell, build_mode=build)  # type: ignore[union-attr]
        self._draw_overlays(world)
        self.towers.draw(world)              # type: ignore[union-attr]
        self.enemies.draw(world)            # type: ignore[union-attr]
        self.projectiles.draw(world)         # type: ignore[union-attr]
        self.effects.draw(world)
        if self.ambient is not None:
            self.ambient.draw(world)

        ox, oy = self.effects.shake.offset
        surface.blit(world, (ox, oy))
        if self.pending_power is not None:
            self._draw_power_cursor(surface, ox, oy)

    def _draw_overlays(self, world: pygame.Surface) -> None:
        """Cercles de portée : aperçu de construction ou tour sélectionnée."""
        cell = self.hover_cell
        if cell is None:
            if self.selected is not None and self.towers is not None:
                self.towers.draw_range(world, self.selected, True)
            return
        px = cell[0] * cfg.TILE + cfg.TILE * 0.5
        py = cell[1] * cfg.TILE + cfg.TILE * 0.5
        if self.build_kind is not None and self.towers is not None:
            unlocked = self.save_data.is_tower_unlocked(self.build_kind)
            ok, _, _ = self.towers.can_build(cell[0], cell[1], self.build_kind,
                                             int(self.money), unlocked)
            tdef = cfg.TOWERS[self.build_kind]
            radius = tdef.levels[0].range_px * (1.0 + self.mods.range)
            if self.save_data.settings.range_preview:
                self._blit_range(world, px, py, radius, tdef.color, ok)
        elif self.selected is not None and self.towers is not None:
            self.towers.draw_range(world, self.selected, True)

    def _draw_power_cursor(self, surface: pygame.Surface, ox: int, oy: int) -> None:
        mx, my = self.mouse
        if not (0 <= mx < cfg.MAP_W and 0 <= my < cfg.MAP_H):
            return
        pdef = cfg.POWERS[self.pending_power]     # type: ignore[index]
        self._blit_range(surface, mx + ox, my + oy, pdef.radius, pdef.color, True)

    @staticmethod
    def _blit_range(surface: pygame.Surface, x: float, y: float, radius: float,
                    color: tuple[int, int, int], valid: bool = True) -> None:
        r = int(radius)
        if r < 3:
            return
        col = color if valid else _C_BAD
        key = (r, col, valid)
        overlay = _RANGE_CACHE.get(key)
        if overlay is None:
            overlay = pygame.Surface((r * 2 + 4, r * 2 + 4), pygame.SRCALPHA)
            center = (r + 2, r + 2)
            pygame.draw.circle(overlay, (*col, 24), center, r)
            pygame.draw.circle(overlay, (*col, 120), center, r, 2)
            if len(_RANGE_CACHE) >= 48:
                _RANGE_CACHE.clear()
            _RANGE_CACHE[key] = overlay
        surface.blit(overlay, (int(x) - r - 2, int(y) - r - 2))
