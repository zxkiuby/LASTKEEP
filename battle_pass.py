"""Piste de récompenses gratuite, mensuelle et sans achat."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import random

import skins
from skins import Rarity, Theme


@dataclass(frozen=True, slots=True)
class PassReward:
    kind: str
    amount: int = 0
    theme: str = ""
    label: str = ""


@dataclass(frozen=True, slots=True)
class PassTier:
    tier: int
    xp: int
    reward: PassReward


@dataclass(frozen=True, slots=True)
class WeeklyObjective:
    id: str
    title: str
    metric: str
    target: int
    xp_reward: int
    group: str


# Thèmes des premiers paliers, conservés dans les collections déjà gagnées.
for _theme in (
    Theme("pass_ocean", "Deep Current", Rarity.RARE,
          ((4, 22, 38), (12, 72, 108), (32, 164, 190), (180, 246, 238)), .9,
          blurb="A free battle pass reward."),
    Theme("pass_ember", "Emberguard", Rarity.EPIC,
          ((34, 8, 8), (132, 28, 16), (238, 92, 24), (255, 220, 118)), .92,
          "pulse", blurb="A free battle pass reward."),
    Theme("pass_starlight", "Starlight", Rarity.LEGENDARY,
          ((16, 18, 54), (64, 82, 164), (154, 174, 246), (255, 244, 202)), .94,
          "sweep", blurb="A free battle pass reward."),
):
    skins.register_theme(_theme)


_MONTHS = ("January", "February", "March", "April", "May", "June", "July",
           "August", "September", "October", "November", "December")
_MONTH_PALETTES = (
    ((18, 30, 52), (52, 110, 178), (142, 208, 244), (238, 250, 255)),
    ((48, 20, 52), (134, 46, 126), (228, 112, 190), (255, 222, 242)),
    ((24, 54, 30), (68, 142, 66), (164, 216, 92), (246, 255, 188)),
    ((50, 26, 18), (158, 68, 28), (238, 148, 48), (255, 232, 150)),
    ((18, 50, 48), (34, 138, 116), (106, 218, 172), (224, 255, 218)),
    ((22, 38, 68), (62, 116, 206), (154, 198, 255), (242, 248, 255)),
    ((60, 28, 12), (184, 82, 18), (255, 172, 42), (255, 244, 170)),
    ((38, 48, 18), (116, 142, 34), (204, 218, 86), (250, 255, 190)),
    ((48, 18, 24), (154, 36, 58), (232, 104, 106), (255, 218, 194)),
    ((38, 24, 54), (108, 64, 164), (190, 132, 226), (250, 222, 255)),
    ((28, 34, 50), (86, 102, 132), (178, 190, 206), (244, 248, 255)),
    ((20, 44, 44), (44, 126, 124), (120, 206, 194), (226, 255, 244)),
)

# Deux variantes exclusives sont mises à l'armurerie pour chaque mois.
for _month_index, (_month_name, _palette) in enumerate(zip(_MONTHS, _MONTH_PALETTES), 1):
    _dark = tuple(tuple(max(0, int(channel * .58)) for channel in color)
                  for color in _palette)
    _bright = tuple(tuple(min(255, int(channel * 1.08)) for channel in color)
                    for color in _palette)
    skins.register_theme(Theme(
        f"pass_{_month_index:02d}_dawn", f"{_month_name} Dawn", Rarity.EPIC,
        _palette, .92, "pulse", blurb=f"Monthly free pass skin: {_month_name}."))
    skins.register_theme(Theme(
        f"pass_{_month_index:02d}_dusk", f"{_month_name} Dusk", Rarity.LEGENDARY,
        _dark if _month_index % 2 else _bright, .94, "sweep",
        blurb=f"Monthly free pass skin: {_month_name}."))


_REWARDS = (
    PassReward("crowns", 60, label="60 crowns"),
    PassReward("tickets", 1, label="1 crate ticket"),
    PassReward("talent", 1, label="1 talent point"),
    PassReward("crowns", 90, label="90 crowns"),
    PassReward("skin", theme="pass_ocean", label="Deep Current skin"),
    PassReward("tickets", 2, label="2 crate tickets"),
    PassReward("crowns", 120, label="120 crowns"),
    PassReward("talent", 1, label="1 talent point"),
    PassReward("skin", theme="pass_ember", label="Emberguard skin"),
    PassReward("crowns", 160, label="160 crowns"),
    PassReward("tickets", 3, label="3 crate tickets"),
    PassReward("talent", 1, label="1 talent point"),
    PassReward("crowns", 220, label="220 crowns"),
    PassReward("skin", theme="pass_starlight", label="Starlight skin"),
    PassReward("crowns", 300, label="300 crowns"),
)

XP_PER_TIER = 600
TIERS = tuple(PassTier(i + 1, (i + 1) * XP_PER_TIER, reward)
              for i, reward in enumerate(_REWARDS))
TIER_BY_ID = {tier.tier: tier for tier in TIERS}

WEEKLY_OBJECTIVE_POOL = (
    WeeklyObjective("waves_12", "Clear 12 waves", "waves", 12, 200, "gameplay"),
    WeeklyObjective("waves_24", "Clear 24 waves", "waves", 24, 200, "gameplay"),
    WeeklyObjective("kills_100", "Defeat 100 enemies", "kills", 100, 200, "gameplay"),
    WeeklyObjective("kills_200", "Defeat 200 enemies", "kills", 200, 200, "gameplay"),
    WeeklyObjective("runs_3", "Finish 3 runs", "runs", 3, 200, "gameplay"),
    WeeklyObjective("runs_5", "Finish 5 runs", "runs", 5, 200, "gameplay"),
    WeeklyObjective("wins_2", "Win 2 runs", "wins", 2, 200, "combat"),
    WeeklyObjective("bosses_2", "Defeat 2 bosses", "bosses", 2, 200, "combat"),
    WeeklyObjective("daily_1", "Finish a daily challenge", "daily_runs", 1, 200, "combat"),
    WeeklyObjective("perfect_1", "Win without losing a life", "perfect_wins", 1, 200, "combat"),
    WeeklyObjective("pulse_30", "Get 30 Pulse tower kills", "pulse_kills", 30, 200, "tower"),
    WeeklyObjective("mortar_25", "Get 25 Mortar tower kills", "mortar_kills", 25, 200, "tower"),
    WeeklyObjective("cryo_25", "Get 25 Cryo tower kills", "cryo_kills", 25, 200, "tower"),
    WeeklyObjective("arc_25", "Get 25 Arc tower kills", "arc_kills", 25, 200, "tower"),
)
WEEKLY_OBJECTIVE_BY_ID = {objective.id: objective for objective in WEEKLY_OBJECTIVE_POOL}


def weekly_objectives_for(week: str) -> tuple[WeeklyObjective, ...]:
    """Tire chaque semaine un objectif de gameplay, de combat et de tours."""
    valid = valid_week(week) or "0001-W01"
    year_text, week_text = valid.split("-W", 1)
    rng = random.Random(int(year_text) * 53 + int(week_text))
    selected = []
    for group in ("gameplay", "combat", "tower"):
        choices = [obj for obj in WEEKLY_OBJECTIVE_POOL if obj.group == group]
        selected.append(rng.choice(choices))
    return tuple(selected)


def season_key(day: date) -> str:
    return day.strftime("%Y-%m")


def week_key(day: date) -> str:
    year, week, _ = day.isocalendar()
    return f"{year:04d}-W{week:02d}"


def valid_week(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        year, week = value.split("-W", 1)
        year_num, week_num = int(year), int(week)
    except (TypeError, ValueError):
        return None
    if 1 <= year_num <= 9999 and 1 <= week_num <= 53:
        return f"{year_num:04d}-W{week_num:02d}"
    return None


def valid_season(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        year, month = (int(part) for part in value.split("-", 1))
    except (TypeError, ValueError):
        return None
    if 1 <= year <= 9999 and 1 <= month <= 12:
        return f"{year:04d}-{month:02d}"
    return None


def season_name(season: str) -> str:
    valid = valid_season(season) or "0001-01"
    year, month = (int(part) for part in valid.split("-", 1))
    return f"{_MONTHS[month - 1]} {year}"


def tiers_for_season(season: str) -> tuple[PassTier, ...]:
    """Change trois emplacements par mois : deux skins et un bonus variable."""
    try:
        season = valid_season(season) or ""
        _, month_text = season.split("-", 1)
        month = int(month_text)
    except (TypeError, ValueError):
        month = 1
    index = month - 1
    rewards = list(_REWARDS)
    rewards[4] = PassReward("skin", theme=f"pass_{month:02d}_dawn",
                            label=f"{_MONTHS[index]} Dawn skin")
    rewards[13] = PassReward("skin", theme=f"pass_{month:02d}_dusk",
                             label=f"{_MONTHS[index]} Dusk skin")
    monthly_bonus = (
        PassReward("crowns", 140 + 10 * (index % 3), label=f"{140 + 10 * (index % 3)} crowns"),
        PassReward("tickets", 2 + (index % 2),
                   label=f"{2 + (index % 2)} Oak crate tickets"),
        PassReward("talent", 1, label="1 bonus talent point"),
    )[index % 3]
    rewards[8] = monthly_bonus
    return tuple(PassTier(i + 1, (i + 1) * XP_PER_TIER, reward)
                 for i, reward in enumerate(rewards))


def xp_for_run(waves: int, kills: int, victory: bool) -> int:
    """Progression part modérée, attribuée après chaque partie réellement jouée."""
    return max(0, waves) * 45 + max(0, kills) // 4 + (100 if victory else 0)
