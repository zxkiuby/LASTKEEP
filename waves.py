"""waves.py - Ordonnanceur des vagues : composition, apparitions, cadence, infini.

Responsabilités
---------------
- Dérouler une vague à partir d'une `WaveDef` de config.py : chaque `SpawnGroup`
  devient une suite d'événements (temps, type, entrée), distribués entre les
  points d'entrée quand le groupe n'en impose pas un.
- Gérer les phases PREPARE -> SPAWNING -> CLEARING -> PREPARE (ou DONE).
- Générer les vagues du mode infini au-delà de `TOTAL_WAVES` (composition cyclique
  croissante, boss tous les 10 paliers).
- Signaler les événements via des callbacks (comme enemies.py) : game.py y branche
  l'argent, les vies, le score et les bandeaux d'interface.

Ce module ne touche NI à l'argent NI aux vies : il appelle `enemies.spawn()` et
expose l'état pour l'affichage. La récompense de fin de vague est calculée ici
(`wave_bonus`) mais appliquée par game.py.
"""
from __future__ import annotations

import random
from enum import StrEnum
from typing import Callable

import config as cfg
from config import (Difficulty, EnemyKind, SpawnGroup, WaveDef, WaveTag)
from enemies import EnemyManager

WaveStartCB = Callable[[int, WaveDef], None]
WaveClearedCB = Callable[[int], None]
BossWaveCB = Callable[[EnemyKind], None]
FinishCB = Callable[[bool], None]

# Nombre maximal d'ennemis programmés pour une vague (garde-fou mémoire de l'infini).
_MAX_SCHEDULE = 2500

# Compositions du mode infini : 9 vagues « normales » cycliques, puis un boss.
# Les effectifs sont mis à l'échelle par (1 + INFINITE_COUNT_GROWTH) ** cycle.
_INF_TEMPLATES: tuple[tuple[SpawnGroup, ...], ...] = (
    (SpawnGroup(EnemyKind.DRONE, 20, 0.60), SpawnGroup(EnemyKind.ARMORED, 8, 1.00, 2.0)),
    (SpawnGroup(EnemyKind.SPRINTER, 30, 0.30), SpawnGroup(EnemyKind.GHOST, 6, 1.20, 3.0)),
    (SpawnGroup(EnemyKind.COLOSSUS, 6, 2.50), SpawnGroup(EnemyKind.SENTINEL, 8, 0.90, 2.0),
     SpawnGroup(EnemyKind.SWARM, 40, 0.12, 4.0), SpawnGroup(EnemyKind.CRUSHER, 4, 2.5, 5.0)),
    (SpawnGroup(EnemyKind.WISP, 20, 0.50), SpawnGroup(EnemyKind.NULLIFIER, 8, 1.00, 2.0)),
    (SpawnGroup(EnemyKind.ARMORED, 14, 0.90), SpawnGroup(EnemyKind.SIPHON, 8, 1.00, 2.0),
     SpawnGroup(EnemyKind.REGEN, 8, 1.00, 3.0), SpawnGroup(EnemyKind.MENDER, 6, 1.50, 2.0),
     SpawnGroup(EnemyKind.BULWARK, 4, 3.0, 4.0)),
    (SpawnGroup(EnemyKind.SWARM, 60, 0.10), SpawnGroup(EnemyKind.HUNTER, 18, 0.35, 2.0),
     SpawnGroup(EnemyKind.SPRINTER, 20, 0.35, 4.0)),
    (SpawnGroup(EnemyKind.GHOST, 14, 0.80), SpawnGroup(EnemyKind.COLOSSUS, 5, 2.50, 3.0),
     SpawnGroup(EnemyKind.BLINKER, 10, 0.80, 4.0)),
    (SpawnGroup(EnemyKind.NULLIFIER, 14, 0.80),
     SpawnGroup(EnemyKind.WISP, 18, 0.50, 2.0), SpawnGroup(EnemyKind.REGEN, 8, 1.00, 4.0),
     SpawnGroup(EnemyKind.STORMWING, 12, 0.50, 3.0)),
    (SpawnGroup(EnemyKind.DRONE, 25, 0.50),
     SpawnGroup(EnemyKind.ARMORED, 12, 0.90, 2.0), SpawnGroup(EnemyKind.GHOST, 8, 1.00, 4.0),
     SpawnGroup(EnemyKind.BULWARK, 4, 3.0, 4.0)),
)


class WavePhase(StrEnum):
    PREPARE = "prepare"      # compte à rebours avant l'apparition
    SPAWNING = "spawning"    # les ennemis arrivent
    CLEARING = "clearing"    # plus rien à faire apparaître, on nettoie le terrain
    DONE = "done"            # mode campagne terminé (victoire)


class WaveManager:
    def __init__(self, enemies: EnemyManager, game_map, audio: object | None = None,
                 difficulty: Difficulty = Difficulty.NORMAL, level_index: int = 0,
                 infinite: bool = False, rng: random.Random | None = None,
                 table: "dict[int, WaveDef] | None" = None, total: int | None = None,
                 mutations_enabled: bool = True) -> None:
        self.enemies = enemies
        # Événement saisonnier : table de vagues propre (None = campagne / mode infini).
        self.table = table
        self.total = total if total is not None else cfg.TOTAL_WAVES
        self.game_map = game_map
        self.audio = audio
        self.rng = rng if rng is not None else random.Random()
        self.infinite = infinite
        self.mutations_enabled = mutations_enabled

        diff = cfg.DIFFICULTIES[difficulty]
        lmod = cfg.LEVEL_MODS[level_index % len(cfg.LEVEL_MODS)]
        self.difficulty = difficulty
        self.level_mod = lmod
        self.hp_mult = diff.hp_mult * lmod.hp_mult
        self.air_hp_mult = diff.hp_mult * lmod.hp_mult * lmod.air_hp_mult
        self.speed_mult = diff.speed_mult
        self.reward_mult = diff.reward_mult * lmod.reward_mult

        # Bonus de talents renseignés par game.py (voir setters ci-dessous).
        self.early_bonus_mult = 0.0     # talent « Appel anticipé »
        self.bonus_mult = 0.0           # talent « Bonus de vague »
        self.interest_bonus = 0.0       # talent « Épargne »

        # Callbacks (branchés par game.py).
        self.on_wave_start: WaveStartCB | None = None
        self.on_wave_cleared: WaveClearedCB | None = None
        self.on_boss_wave: BossWaveCB | None = None
        self.on_finished: FinishCB | None = None

        self.reset()

    # ---- cycle de vie ------------------------------------------------------
    def reset(self) -> None:
        self.wave = 0
        self.phase = WavePhase.PREPARE
        self.timer = cfg.FIRST_WAVE_COUNTDOWN
        self._tick_sec = -1                 # dernière seconde « tic » jouée (compte à rebours)
        self.elapsed = 0.0
        self.pending: list[tuple[float, EnemyKind, int]] = []
        self._idx = 0
        self.wave_total = 0
        self.spawned = 0
        self._def: WaveDef | None = None
        self.mutation: cfg.MutationDef | None = None       # mutation de la vague en cours
        self.next_mutation = self._roll_mutation(1)        # tirée pendant le compte à rebours

    # ---- aperçu / composition ---------------------------------------------
    def preview(self, number: int | None = None) -> WaveDef | None:
        """Description de la vague `number` (None = la suivante). Utilisé par l'IHM."""
        n = self.wave + 1 if number is None else number
        if n < 1:
            return None
        if self.table is not None:
            return self.table.get(n)
        if n <= cfg.TOTAL_WAVES:
            return cfg.WAVE_BY_NUMBER[n]
        if not self.infinite:
            return None
        return self._infinite_wave(n)

    @property
    def next_number(self) -> int:
        return self.wave + 1

    @property
    def tag(self) -> WaveTag:
        return self._def.tag if self._def is not None else WaveTag.NORMAL

    @property
    def is_boss_next(self) -> bool:
        wdef = self.preview()
        return wdef is not None and wdef.tag == WaveTag.BOSS

    @property
    def has_next(self) -> bool:
        return self.infinite or self.next_number <= self.total

    @property
    def time_to_next(self) -> float:
        return max(0.0, self.timer) if self.phase == WavePhase.PREPARE else 0.0

    @property
    def remaining_to_spawn(self) -> int:
        return max(0, self.wave_total - self.spawned)

    @property
    def total_waves_display(self) -> int:
        return -1 if self.infinite else self.total

    # ---- lancement ---------------------------------------------------------
    def early_bonus(self) -> int:
        """Bonus d'argent pour un lancement anticipé (0 hors phase de préparation)."""
        if self.phase != WavePhase.PREPARE:
            return 0
        base = min(self.timer * cfg.EARLY_CALL_BONUS_PER_SEC, cfg.EARLY_CALL_BONUS_CAP)
        return int(base * (1.0 + self.early_bonus_mult))

    def force_start(self) -> int:
        """Lance immédiatement la prochaine vague ; retourne le bonus accordé."""
        if self.phase != WavePhase.PREPARE:
            return 0
        bonus = self.early_bonus()
        self._begin_wave()
        return bonus

    def _roll_mutation(self, number: int) -> cfg.MutationDef | None:
        """Tire la mutation d'une vague donnée (None si la vague n'est pas mutagène)."""
        if not self.mutations_enabled:
            return None
        wdef = self.preview(number)
        if wdef is None:
            return None
        return cfg.roll_mutation(number, wdef.tag, self.rng)

    def _begin_wave(self) -> None:
        self.wave += 1
        wdef = self.preview(self.wave)
        assert wdef is not None, "wave does not exist (campaign finished?)"
        self._def = wdef
        self.mutation = self.next_mutation
        self.pending = self._build_schedule(wdef, self.mutation)
        self._idx = 0
        self.spawned = 0
        self.wave_total = len(self.pending)
        self.elapsed = 0.0
        self.phase = WavePhase.SPAWNING
        self.audio_play(_SOUND_WAVE_START)
        if self.on_wave_start is not None:
            self.on_wave_start(self.wave, wdef)
        if wdef.tag == WaveTag.BOSS:
            boss = next((g.kind for g in wdef.groups if cfg.ENEMIES[g.kind].is_boss), None)
            self.audio_play(_SOUND_BOSS_WARNING)
            if boss is not None and self.on_boss_wave is not None:
                self.on_boss_wave(boss)

    def _build_schedule(self, wdef: WaveDef,
                        mutation: "cfg.MutationDef | None" = None
                        ) -> list[tuple[float, EnemyKind, int]]:
        entries = max(1, len(self.game_map.spawn_pixels))
        events: list[tuple[float, EnemyKind, int]] = []
        stagger = cfg.SPAWN_STAGGER
        for group in wdef.groups:
            # Une mutation « Horde » augmente les effectifs (jamais ceux d'un boss).
            cm = mutation.count_mult if mutation is not None else 1.0
            if cfg.ENEMIES[group.kind].is_boss:
                cm = 1.0
            count = max(1, int(round(group.count * cm)))
            for i in range(count):
                if len(events) >= _MAX_SCHEDULE:
                    break
                t = group.delay + i * group.interval
                if stagger > 0.0:
                    t += self.rng.uniform(0.0, stagger)
                if group.entry >= 0:
                    entry = min(group.entry, entries - 1)
                else:
                    entry = i % entries
                events.append((t, group.kind, entry))
        events.sort(key=lambda e: e[0])
        return events

    # ---- boucle ------------------------------------------------------------
    def update(self, dt: float) -> None:
        if self.phase == WavePhase.PREPARE:
            self.timer -= dt
            if self.timer <= 0.0:
                self._begin_wave()
            else:
                sec = int(self.timer) + 1               # 3, 2, 1 : un tic par seconde
                if sec <= 3 and sec != self._tick_sec:
                    self._tick_sec = sec
                    self.audio_play(_SOUND_WAVE_TICK)
        elif self.phase == WavePhase.SPAWNING:
            self.elapsed += dt
            pend = self.pending
            i = self._idx
            n = len(pend)
            while i < n and pend[i][0] <= self.elapsed:
                _, kind, entry = pend[i]
                self._spawn(kind, entry)
                self.spawned += 1
                i += 1
            self._idx = i
            if i >= n:
                self.phase = WavePhase.CLEARING
        elif self.phase == WavePhase.CLEARING:
            if self.enemies.alive_count == 0:
                self._wave_cleared()

    def _spawn(self, kind: EnemyKind, entry: int) -> None:
        edef = cfg.ENEMIES[kind]
        hp_mult = cfg.wave_hp_mult(self.wave, edef.is_boss)
        hp_mult *= self.air_hp_mult if edef.flying else self.hp_mult
        reward_mult = cfg.wave_reward_mult(self.wave) * self.reward_mult
        speed_mult = self.speed_mult
        mut = self.mutation
        if mut is not None:                            # vague mutagène
            hp_mult *= mut.hp_mult
            reward_mult *= mut.reward_mult
            speed_mult *= mut.speed_mult
        self.enemies.spawn(kind, entry=entry, hp_mult=hp_mult, speed_mult=speed_mult,
                           reward_mult=reward_mult)

    def _wave_cleared(self) -> None:
        self.audio_play(_SOUND_WAVE_CLEAR)
        if self.on_wave_cleared is not None:
            self.on_wave_cleared(self.wave)
        if not self.has_next:
            self.phase = WavePhase.DONE
            if self.on_finished is not None:
                self.on_finished(True)
        else:
            self.phase = WavePhase.PREPARE
            self.timer = cfg.WAVE_COUNTDOWN
            self.next_mutation = self._roll_mutation(self.wave + 1)

    # ---- récompenses de fin de vague --------------------------------------
    def wave_bonus(self, money: int) -> tuple[int, int]:
        """(bonus fixe, intérêts) pour la vague qui vient d'être nettoyée."""
        return cfg.wave_end_bonus(self.wave, money, self.interest_bonus, self.bonus_mult)

    # ---- mode infini -------------------------------------------------------
    def _infinite_wave(self, number: int) -> WaveDef:
        index_in_cycle = (number - 1) % 10
        cycle = (number - cfg.TOTAL_WAVES - 1) // 10
        count_mult = (1.0 + cfg.INFINITE_COUNT_GROWTH) ** max(0, cycle)

        if index_in_cycle == 9:
            boss = cfg.INFINITE_BOSS_CYCLE[(number // 10) % len(cfg.INFINITE_BOSS_CYCLE)]
            escorts = self._scale(
                (SpawnGroup(EnemyKind.ARMORED, 12, 1.0, 6.0),
                 SpawnGroup(EnemyKind.WISP, 12, 0.8, 10.0)), count_mult)
            return WaveDef(number, f"Infinite {number} : {cfg.ENEMIES[boss].name}",
                           WaveTag.BOSS, (SpawnGroup(boss, 1, 1.0),) + escorts)

        template = _INF_TEMPLATES[index_in_cycle]
        groups = self._scale(template, count_mult)
        tag = WaveTag.AIR if all(cfg.ENEMIES[g.kind].flying for g in groups) \
            else WaveTag.NORMAL
        return WaveDef(number, f"Infinite {number}", tag, groups)

    def _scale(self, groups: tuple[SpawnGroup, ...], mult: float) -> tuple[SpawnGroup, ...]:
        out: list[SpawnGroup] = []
        for g in groups:
            count = max(1, int(round(g.count * mult)))
            interval = max(0.08, g.interval / (1.0 + 0.06 * max(0.0, mult - 1.0)))
            out.append(SpawnGroup(g.kind, count, interval, g.delay, g.entry))
        return tuple(out)

    # ---- audio -------------------------------------------------------------
    def audio_play(self, sid: object) -> None:
        if self.audio is not None and sid is not None:
            self.audio.play(sid)  # type: ignore[attr-defined]


# =============================================================================
# Identifiants audio (import paresseux : évite un cycle d'import au démarrage)
# =============================================================================


def _init_audio_ids() -> tuple[object, object, object, object]:
    try:
        from audio import SoundId
        return (SoundId.WAVE_START, SoundId.WAVE_CLEAR, SoundId.BOSS_WARNING,
                SoundId.WAVE_TICK)
    except Exception:                       # pragma: no cover - audio indisponible
        return None, None, None, None


_SOUND_WAVE_START, _SOUND_WAVE_CLEAR, _SOUND_BOSS_WARNING, _SOUND_WAVE_TICK = _init_audio_ids()
