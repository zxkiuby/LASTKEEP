"""Configuration de l'entraînement : vagues choisies et règles sans enjeu."""
from __future__ import annotations

from dataclasses import dataclass

import config as cfg


@dataclass(frozen=True, slots=True)
class TrainingSetup:
    enemy_kinds: tuple[cfg.EnemyKind, ...]
    waves: int = 5
    count_mult: float = 1.0
    hp_mult: float = 1.0
    speed_mult: float = 1.0


WAVE_OPTIONS = (1, 3, 5, 10, 20)
COUNT_OPTIONS = (0.5, 1.0, 2.0, 4.0)
HP_OPTIONS = (0.5, 1.0, 2.0, 4.0)
SPEED_OPTIONS = (0.75, 1.0, 1.5, 2.0)


def build_wave_table(setup: TrainingSetup) -> dict[int, cfg.WaveDef]:
    kinds = tuple(kind for kind in setup.enemy_kinds if kind in cfg.ENEMIES)
    if not kinds:
        kinds = (cfg.EnemyKind.DRONE,)
    total = max(1, min(20, int(setup.waves)))
    count_mult = max(0.25, min(8.0, float(setup.count_mult)))
    table: dict[int, cfg.WaveDef] = {}
    for wave in range(1, total + 1):
        groups = []
        for i, kind in enumerate(kinds):
            base_count = 6 + wave * 2
            count = 1 if cfg.ENEMIES[kind].is_boss else max(
                1, min(240, round(base_count * count_mult)))
            groups.append(cfg.SpawnGroup(kind, count, 0.42, i * 0.5))
        tag = cfg.WaveTag.BOSS if any(cfg.ENEMIES[k].is_boss for k in kinds) else cfg.WaveTag.NORMAL
        table[wave] = cfg.WaveDef(wave, f"Training wave {wave}", tag, tuple(groups))
    return table
