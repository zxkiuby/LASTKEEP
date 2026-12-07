"""Piste verticale défilante avec aperçu visuel des récompenses du pass."""
from __future__ import annotations

from datetime import timedelta

import pygame

import battle_pass
import config as cfg
import gameclock
import icons
import skins
import sprites


def _u():
    import ui
    return ui


class BattlePassMixin:
    def draw_battle_pass(self, surface: pygame.Surface) -> None:
        u = _u()
        self._open_modal()
        self._draw_backdrop(surface)
        xp = self.save.battle_pass_xp
        tiers = battle_pass.tiers_for_season(self.save.battle_pass_season)
        current = min(len(tiers), xp // battle_pass.XP_PER_TIER)
        next_xp = ((current + 1) * battle_pass.XP_PER_TIER
                   if current < len(tiers) else xp)
        now = gameclock.now()
        month_end = (now.replace(day=28) + timedelta(days=4)).replace(
            day=1, hour=0, minute=0, second=0, microsecond=0)
        self._screen_header(surface, "FREE BATTLE PASS",
                            f"{battle_pass.season_name(self.save.battle_pass_season)}  -  "
                            f"resets in {self._time_left(month_end - now)}  -  "
                            f"{xp:,} pass XP  -  Tier {current}/{len(tiers)}")

        progress = pygame.Rect(128, 99, 1024, 38)
        u.draw_panel(surface, progress, u._C_PANEL, u._C_EDGE, 2)
        done = min(1.0, xp / (len(tiers) * battle_pass.XP_PER_TIER))
        fill = pygame.Rect(progress.left + 4, progress.top + 4,
                           int((progress.width - 8) * done), progress.height - 8)
        if fill.width:
            pygame.draw.rect(surface, u._C_ACCENT, fill, border_radius=8)
        label = ("All rewards unlocked  -  scroll to browse" if current == len(tiers)
                 else f"{max(0, next_xp - xp)} XP to next tier  -  scroll to browse")
        u.draw_text(surface, self.fonts, label, progress.center, u._C_TEXT, "xs", "center")

        next_week = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(
            days=8 - now.isoweekday())
        self._draw_weekly_objectives(surface, next_week - now)

        viewport = pygame.Rect(128, 280, 1024, cfg.LOGICAL_H - 360)
        row_h, gap = 82, 10
        content_h = len(tiers) * (row_h + gap)
        scroll = self._scroll_offset("battle_pass", viewport, content_h)
        previous_clip = surface.get_clip()
        surface.set_clip(viewport)
        for i, tier in enumerate(tiers):
            row = pygame.Rect(viewport.left + 4,
                              viewport.top + i * (row_h + gap) - scroll,
                              viewport.width - 20, row_h)
            if row.bottom <= viewport.top or row.top >= viewport.bottom:
                continue
            unlocked = xp >= tier.xp
            claimed = tier.tier in self.save.battle_pass_claimed
            color = self._battle_pass_color(tier.reward)
            edge = u._C_GOOD if claimed else (u._C_GOLD if unlocked else color)
            u.draw_panel(surface, row, u._C_PANEL, edge, 2)
            self._battle_pass_preview(surface, row, tier.reward, color)

            u.draw_text(surface, self.fonts, f"TIER {tier.tier}  -  {tier.xp:,} XP",
                        (row.left + 96, row.top + 12), u._C_DIM, "xs", "topleft")
            u.draw_text(surface, self.fonts, tier.reward.label,
                        (row.left + 96, row.top + 30), u._C_TEXT, "sm", "topleft")
            u.draw_text(surface, self.fonts, self._battle_pass_detail(tier.reward),
                        (row.left + 96, row.top + 54), u._C_MUTE, "xs", "topleft")

            button = pygame.Rect(row.right - 126, row.top + 21, 112, 40)
            if claimed:
                u.draw_text(surface, self.fonts, "CLAIMED", button.center,
                            u._C_GOOD, "xs", "center")
            else:
                label = "Claim" if unlocked else f"{tier.xp:,} XP"
                if viewport.collidepoint(self.mouse):
                    self._button_state(button, label, f"bp_claim:{tier.tier}",
                                       unlocked, edge, "sm", None, "")
                self.draw_button(surface, button, label, f"bp_claim:{tier.tier}",
                                 unlocked, edge, "sm", None, "")
        surface.set_clip(previous_clip)
        self._draw_scrollbar(surface, viewport, content_h, scroll)

        back = pygame.Rect(24, cfg.LOGICAL_H - 58, 160, 40)
        self._btn(surface, back, "Back", "back")
        self._draw_toasts(surface, in_game=False)
        self._close_modal()

    @staticmethod
    def _time_left(remaining: timedelta) -> str:
        hours_total = max(0, int(remaining.total_seconds()) // 3600)
        days, hours = divmod(hours_total, 24)
        return f"{days}d {hours}h" if days else f"{hours}h"

    def _draw_weekly_objectives(self, surface: pygame.Surface,
                                remaining: timedelta) -> None:
        u = _u()
        panel = pygame.Rect(128, 148, 1024, 120)
        u.draw_panel(surface, panel, u._C_PANEL, u._C_EDGE, 2)
        title = f"WEEKLY GOALS  -  reset in {self._time_left(remaining)}"
        u.draw_text(surface, self.fonts, title, (panel.left + 14, panel.top + 10),
                    u._C_ACCENT, "xs", "topleft")
        card_w, card_h, gap = 324, 76, 12
        x0, y = panel.left + 14, panel.top + 33
        objectives = battle_pass.weekly_objectives_for(self.save.battle_pass_week)
        for i, objective in enumerate(objectives):
            rect = pygame.Rect(x0 + i * (card_w + gap), y, card_w, card_h)
            value = min(objective.target,
                        self.save.battle_pass_weekly_progress.get(objective.id, 0))
            complete = value >= objective.target
            color = u._C_GOOD if complete else u._C_EDGE
            u.draw_panel(surface, rect, cfg.COL["bg_deep"], color, 1)
            u.draw_text(surface, self.fonts, objective.title,
                        (rect.left + 10, rect.top + 8), u._C_TEXT, "xs", "topleft")
            bar = pygame.Rect(rect.left + 10, rect.top + 31, 205, 8)
            pygame.draw.rect(surface, u._C_PANEL_HI, bar, border_radius=4)
            filled = int(bar.width * value / objective.target)
            if filled:
                pygame.draw.rect(surface, color, (bar.left, bar.top, filled, bar.height),
                                 border_radius=4)
            u.draw_text_mono(surface, self.fonts, f"{value}/{objective.target}",
                             (rect.right - 10, bar.centery), u._C_TEXT, "xs", "midright")
            status = (f"COMPLETE  +{objective.xp_reward} pass XP" if complete
                      else f"Reward: +{objective.xp_reward} pass XP")
            u.draw_text(surface, self.fonts, status,
                        (rect.left + 10, rect.top + 51), color if complete else u._C_MUTE,
                        "xs", "topleft")

    @staticmethod
    def _battle_pass_color(reward: battle_pass.PassReward) -> tuple[int, int, int]:
        if reward.kind == "skin":
            theme = skins.THEME_BY_ID.get(reward.theme)
            if theme is not None:
                return skins.RARITY_COLOR[theme.rarity]
        if reward.kind == "crowns":
            return cfg.COL["gold"]
        if reward.kind == "talent":
            return cfg.COL["accent"]
        return cfg.COL["accent_alt"]

    @staticmethod
    def _battle_pass_detail(reward: battle_pass.PassReward) -> str:
        return {
            "crowns": "Spend crowns on tower skin crates",
            "tickets": "Free opening for an Oak crate",
            "talent": "Use it to upgrade a talent",
            "skin": "Unlocks this finish for every tower",
        }.get(reward.kind, "Free reward")

    def _battle_pass_preview(self, surface: pygame.Surface, row: pygame.Rect,
                             reward: battle_pass.PassReward,
                             color: tuple[int, int, int]) -> None:
        u = _u()
        box = pygame.Rect(row.left + 8, row.top + 7, 76, row.height - 14)
        u.draw_panel(surface, box, cfg.COL["bg_deep"], color, 1)
        cx, cy = box.centerx, box.centery + 1
        if reward.kind == "skin":
            size = sprites.fit_size("towers", cfg.TowerKind.PULSE.value, 25, 1.0)
            sample = sprites.sprite("towers", cfg.TowerKind.PULSE.value, size,
                                    None, 255, 16, reward.theme)
            if sample is not None:
                sprites.blit_center(surface, sample, cx, cy)
            theme = skins.THEME_BY_ID.get(reward.theme)
            if theme is not None and theme.ramp:
                swatch_y = box.bottom - 9
                swatch_w = 12
                for j, swatch in enumerate(theme.ramp[:4]):
                    pygame.draw.rect(surface, swatch,
                                     (box.left + 12 + j * 13, swatch_y, swatch_w, 5))
            u.draw_text(surface, self.fonts, "SKIN", (cx, box.top + 2),
                        color, "xs", "midtop")
            return

        if reward.kind == "crowns":
            u.icon_coin(surface, cx, cy, 10, color)
            amount = f"+{reward.amount}"
        elif reward.kind == "tickets":
            icons.draw(surface, "chest", cx, cy, 9.0, color)
            amount = f"x{reward.amount}"
        else:
            u.icon_talent(surface, cx, cy, 10, color)
            amount = f"+{reward.amount}"
        u.draw_text(surface, self.fonts, amount, (cx, box.bottom - 7),
                    u._C_TEXT, "xs", "midbottom")
