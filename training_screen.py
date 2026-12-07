"""Écran de réglage des vagues d'entraînement et de leurs modificateurs."""
from __future__ import annotations

import pygame

import config as cfg


def _u():
    import ui
    return ui


class TrainingMixin:
    def _training_init(self) -> None:
        self.training_enemy_kinds = {
            cfg.EnemyKind.DRONE, cfg.EnemyKind.SWARM, cfg.EnemyKind.COLOSSUS,
        }
        self.training_waves = 5
        self.training_count_mult = 1.0
        self.training_hp_mult = 1.0
        self.training_speed_mult = 1.0

    def draw_training(self, surface: pygame.Surface) -> None:
        u = _u()
        self._open_modal()
        self._draw_backdrop(surface)
        self._screen_header(surface, "TRAINING SANDBOX",
                            "Choose enemies, wave count and custom enemy modifiers  -  "
                            "no progression rewards are saved")

        self._training_choice_row(surface, "WAVES", 98, (1, 3, 5, 10, 20),
                                  self.training_waves, "training:waves:", "training_waves")
        self._training_choice_row(surface, "ENEMY COUNT", 147, (0.5, 1.0, 2.0, 4.0),
                                  self.training_count_mult, "training:count:",
                                  "training_count_mult")
        self._training_choice_row(surface, "ENEMY HP", 196, (0.5, 1.0, 2.0, 4.0),
                                  self.training_hp_mult, "training:hp:", "training_hp_mult")
        self._training_choice_row(surface, "ENEMY SPEED", 245, (0.75, 1.0, 1.5, 2.0),
                                  self.training_speed_mult, "training:speed:",
                                  "training_speed_mult")

        self._section_label(surface,
                            f"ENEMIES  -  {len(self.training_enemy_kinds)} selected",
                            128, 293, 1024)
        viewport = pygame.Rect(128, 313, 1024, 323)
        enemy_kinds = tuple(cfg.ENEMIES)
        cols, card_w, card_h, gap = 5, 192, 42, 8
        rows = (len(enemy_kinds) + cols - 1) // cols
        content_h = rows * (card_h + gap)
        scroll = self._scroll_offset("training_enemies", viewport, content_h)
        previous_clip = surface.get_clip()
        surface.set_clip(viewport)
        for i, kind in enumerate(enemy_kinds):
            rect = pygame.Rect(viewport.left + 4 + (i % cols) * (card_w + gap),
                               viewport.top + (i // cols) * (card_h + gap) - scroll,
                               card_w, card_h)
            if rect.bottom <= viewport.top or rect.top >= viewport.bottom:
                continue
            selected = kind in self.training_enemy_kinds
            enemy = cfg.ENEMIES[kind]
            label = enemy.name + ("  [BOSS]" if enemy.is_boss else "")
            color = u._C_GOLD if enemy.is_boss else u._C_ACCENT
            action = f"training:enemy:{kind.value}"
            if viewport.collidepoint(self.mouse) and self._button_state(
                    rect, label, action, True, color, "xs", None, ""):
                if selected:
                    if len(self.training_enemy_kinds) > 1:
                        self.training_enemy_kinds.remove(kind)
                else:
                    self.training_enemy_kinds.add(kind)
                selected = kind in self.training_enemy_kinds
            self.draw_button(surface, rect, label, action, True, color, "xs", None, "",
                             selected=selected)
        surface.set_clip(previous_clip)
        self._draw_scrollbar(surface, viewport, content_h, scroll)

        back = pygame.Rect(24, cfg.LOGICAL_H - 58, 160, 40)
        self._btn(surface, back, "Back", "back")
        start = pygame.Rect(cfg.LOGICAL_W - 184, cfg.LOGICAL_H - 58, 160, 40)
        self._btn(surface, start, "Start test", "training_start", True, u._C_GOOD, "sm")
        self._draw_toasts(surface, in_game=False)
        self._close_modal()

    def _training_choice_row(self, surface: pygame.Surface, title: str, y: int,
                             options: tuple, current, action_prefix: str,
                             attribute: str) -> None:
        u = _u()
        panel = pygame.Rect(128, y, 1024, 42)
        u.draw_panel(surface, panel, u._C_PANEL, u._C_EDGE, 1)
        u.draw_text(surface, self.fonts, title, (panel.left + 14, panel.centery),
                    u._C_DIM, "xs", "midleft")
        button_w, gap = 112, 8
        x0 = panel.left + 222
        for i, value in enumerate(options):
            label = (str(value) if attribute == "training_waves" else f"x{value:g}")
            selected = value == current
            rect = pygame.Rect(x0 + i * (button_w + gap), y + 4, button_w, 34)
            if self._button_state(rect, label, f"{action_prefix}{value}", True,
                                  u._C_ACCENT if selected else u._C_EDGE,
                                  "xs", None, ""):
                setattr(self, attribute, value)
                selected = True
            self.draw_button(surface, rect, label, f"{action_prefix}{value}", True,
                             u._C_ACCENT if selected else u._C_EDGE, "xs", None, "",
                             selected=selected)
