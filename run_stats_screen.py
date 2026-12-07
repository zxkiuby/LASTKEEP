"""Écran détaillé du bilan de partie : dégâts des tours et vagues difficiles."""
from __future__ import annotations

import pygame

import config as cfg
from save import RunResult
import sprites


def _u():
    import ui
    return ui


class RunStatsMixin:
    def draw_run_stats(self, surface: pygame.Surface, result: RunResult) -> None:
        u = _u()
        self._open_modal()
        self._draw_backdrop(surface)
        subtitle = "Training sandbox · no progression saved" if result.training else (
            f"{cfg.LEVEL_MODS[result.level_id - 1].name} · "
            f"{cfg.DIFFICULTIES[result.difficulty].name}")
        self._screen_header(surface, "RUN STATISTICS", subtitle)

        summary = pygame.Rect(128, 99, 1024, 52)
        u.draw_panel(surface, summary, u._C_PANEL, u._C_EDGE, 2)
        metrics = (("KILLS", result.kills), ("WAVES", result.waves_cleared),
                   ("BOSSES", result.bosses_killed),
                   ("LIVES LOST", max(0, result.lives_start - int(result.lives_left))))
        for i, (label, value) in enumerate(metrics):
            cx = summary.left + (i + .5) * summary.width / len(metrics)
            u.draw_text_mono(surface, self.fonts, f"{label}  {value}", (cx, summary.centery),
                             u._C_TEXT, "sm", "center")

        tower_panel = pygame.Rect(48, 166, 728, 478)
        wave_panel = pygame.Rect(792, 166, 440, 478)
        u.draw_panel(surface, tower_panel, u._C_PANEL, u._C_EDGE, 2)
        u.draw_panel(surface, wave_panel, u._C_PANEL, u._C_EDGE, 2)
        self._panel_header(surface, tower_panel, "DAMAGE BY TOWER", u._C_ACCENT)
        self._panel_header(surface, wave_panel, "TOUGHEST WAVES", u._C_GOLD)

        tower_rows = sorted(cfg.TOWER_ORDER,
                            key=lambda kind: result.tower_damage.get(kind.value, 0.0),
                            reverse=True)
        max_damage = max((result.tower_damage.get(k.value, 0.0) for k in tower_rows), default=0.0)
        u.draw_text(surface, self.fonts, "TOWER", (tower_panel.left + 18, tower_panel.top + 48),
                    u._C_MUTE, "xs", "topleft")
        u.draw_text(surface, self.fonts, "DAMAGE", (tower_panel.left + 504, tower_panel.top + 48),
                    u._C_MUTE, "xs", "topright")
        u.draw_text(surface, self.fonts, "KILLS", (tower_panel.right - 18, tower_panel.top + 48),
                    u._C_MUTE, "xs", "topright")
        tower_view = pygame.Rect(tower_panel.left + 8, tower_panel.top + 68,
                                 tower_panel.width - 16, tower_panel.height - 78)
        old_clip = surface.get_clip()
        surface.set_clip(tower_view)
        for i, kind in enumerate(tower_rows):
            row = pygame.Rect(tower_view.left, tower_view.top + i * 31,
                              tower_view.width, 29)
            if row.bottom <= tower_view.top or row.top >= tower_view.bottom:
                continue
            if i % 2 == 0:
                pygame.draw.rect(surface, u._C_PANEL_HI, row, border_radius=3)
            name = kind.value
            sprite_size = sprites.fit_size("towers", name, 12, 1.0)
            icon = sprites.sprite("towers", name, sprite_size, None, 255, 16,
                                  self.save.wardrobe.equipped.get(name))
            if icon is not None:
                sprites.blit_center(surface, icon, row.left + 18, row.centery)
            u.draw_text(surface, self.fonts, cfg.TOWERS[kind].name,
                        (row.left + 36, row.centery), u._C_TEXT, "xs", "midleft")
            damage = max(0.0, result.tower_damage.get(name, 0.0))
            bar = pygame.Rect(row.left + 186, row.centery - 4, 182, 8)
            pygame.draw.rect(surface, cfg.COL["bg_deep"], bar, border_radius=4)
            if max_damage > 0.0 and damage > 0.0:
                pygame.draw.rect(surface, cfg.TOWERS[kind].color,
                                 (bar.left, bar.top, max(2, int(bar.width * damage / max_damage)),
                                  bar.height), border_radius=4)
            u.draw_text_mono(surface, self.fonts, self._format_damage(damage),
                             (row.left + 496, row.centery), u._C_TEXT, "xs", "midright")
            u.draw_text_mono(surface, self.fonts,
                             str(result.tower_kills.get(name, 0)),
                             (row.right - 10, row.centery), u._C_TEXT, "xs", "midright")
        surface.set_clip(old_clip)

        wave_numbers = set(result.wave_kills) | set(result.wave_lives_lost)
        wave_rows = sorted(wave_numbers,
                           key=lambda wave: (result.wave_lives_lost.get(wave, 0.0),
                                             result.wave_kills.get(wave, 0), wave),
                           reverse=True)
        self._wrap_text(surface, "Ranked by lives lost, then enemies defeated",
                        pygame.Rect(wave_panel.left + 14, wave_panel.top + 44,
                                    wave_panel.width - 28, 32), wave_panel.top + 44,
                        u._C_MUTE, "xs", 15)
        wave_view = pygame.Rect(wave_panel.left + 10, wave_panel.top + 78,
                                wave_panel.width - 20, wave_panel.height - 90)
        scroll = self._scroll_offset("run_stats_waves", wave_view, len(wave_rows) * 36)
        old_clip = surface.get_clip()
        surface.set_clip(wave_view)
        if not wave_rows:
            u.draw_text(surface, self.fonts, "No waves completed",
                        wave_view.center, u._C_MUTE, "sm", "center")
        for i, wave in enumerate(wave_rows):
            row = pygame.Rect(wave_view.left, wave_view.top + i * 36 - scroll,
                              wave_view.width, 34)
            if row.bottom <= wave_view.top or row.top >= wave_view.bottom:
                continue
            lost = max(0.0, result.wave_lives_lost.get(wave, 0.0))
            if lost > 0:
                u.draw_panel(surface, row, u._C_PANEL_HI, u._C_BAD, 1)
            else:
                u.draw_panel(surface, row, u._C_PANEL_HI, u._C_EDGE, 1)
            u.draw_text(surface, self.fonts, f"WAVE {wave}",
                        (row.left + 10, row.centery), u._C_TEXT, "xs", "midleft")
            u.draw_text_mono(surface, self.fonts, f"-{lost:g} lives",
                             (row.right - 112, row.centery), u._C_BAD if lost else u._C_GOOD,
                             "xs", "midright")
            u.draw_text_mono(surface, self.fonts,
                             f"{result.wave_kills.get(wave, 0)} kills",
                             (row.right - 10, row.centery), u._C_DIM, "xs", "midright")
        surface.set_clip(old_clip)
        self._draw_scrollbar(surface, wave_view, len(wave_rows) * 36, scroll)

        back = pygame.Rect(24, cfg.LOGICAL_H - 58, 160, 40)
        self._btn(surface, back, "Back", "back")
        self._draw_toasts(surface, in_game=False)
        self._close_modal()

    @staticmethod
    def _format_damage(value: float) -> str:
        if value >= 1_000_000:
            return f"{value / 1_000_000:.1f}M"
        if value >= 10_000:
            return f"{value / 1_000:.1f}k"
        return f"{value:,.0f}"
