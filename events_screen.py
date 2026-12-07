"""events_screen.py - Écran « Événement » : carte, ennemis exclusifs, piste de récompenses.

Greffé à `ui.UI` par héritage (comme armory_screen.py / daily_screen.py). Toute la logique
(calendrier, points, paliers) est dans events.py ; ici on affiche et on déclenche
`event_play:<id>`. Hors période, l'écran annonce le prochain événement et son compte à rebours.
"""
from __future__ import annotations

import pygame

import config as cfg
import events
import gameclock
import icons
import skins
import sprites
from particles import mix_color


def _u():
    import ui                    # import tardif : ui importe ce module
    return ui


class EventMixin:
    def _event_init(self) -> None:
        self._event_preview: dict[str, pygame.Surface] = {}
        self._menu_amb = None
        self._menu_amb_t = 0

    # ---- aperçu de la carte (rendu une fois, mis en cache) --------------------------------
    def _map_preview(self, ev: events.EventDef) -> pygame.Surface:
        surf = self._event_preview.get(ev.id)
        if surf is None:
            import map as M
            events.register_maps()
            full = M.GameMap(ev.map_id).static_surface()
            surf = pygame.transform.smoothscale(full, (480, 346))
            self._event_preview[ev.id] = surf
        return surf

    # ---- ambiance du menu ---------------------------------------------------------------------
    def draw_menu_ambient(self, surface: pygame.Surface) -> None:
        """Ambiance saisonnière derrière le menu (neige, lucioles, soleil) pendant l'événement."""
        ev = events.active_event()
        if ev is None or not gameclock.CLOCK.is_trusted():
            self._menu_amb = None
            return
        from ambient import Ambient
        if self._menu_amb is None or self._menu_amb[0] != ev.id:
            self._menu_amb = (ev.id, Ambient(ev.ambient, cfg.LOGICAL_W, cfg.LOGICAL_H, 5))
            self._menu_amb_t = pygame.time.get_ticks()
        now = pygame.time.get_ticks()
        self._menu_amb[1].update(min(0.1, (now - self._menu_amb_t) / 1000.0))
        self._menu_amb_t = now
        self._menu_amb[1].draw(surface)

    def draw_event_banner(self, surface: pygame.Surface, rect: pygame.Rect) -> None:
        """Bandeau du menu : événement en cours (cliquable) ou prochain événement."""
        u = _u()
        ev = events.active_event()
        ok = ev is not None and gameclock.CLOCK.is_trusted()
        if ok:
            label = f"{ev.name} event"
            sub = f"{events.fmt_span(events.seconds_left(ev))} left"
            col = ev.accent
        else:
            nxt, start = events.next_event()
            label = f"Next event: {nxt.name}"
            sub = f"in {events.fmt_span(int((start - gameclock.now()).total_seconds()))}"
            col = u._C_EDGE
        self._button_state(rect, label, "event", True, col, "sm", None, sub)
        self.draw_button(surface, rect, label, "event", True, col, "sm", None, sub,
                         icon=u.icon_gift, icon_color=ev.accent if ok else u._C_DIM)

    # ---- écran ----------------------------------------------------------------------------------
    def draw_event(self, surface: pygame.Surface) -> None:
        u = _u()
        self._open_modal()
        self._draw_backdrop(surface)
        ev = events.active_event()
        trusted = gameclock.CLOCK.is_trusted()
        if ev is None or not trusted:
            self._event_idle(surface, trusted)
        else:
            self._event_active(surface, ev)
        back = pygame.Rect(24, cfg.LOGICAL_H - 58, 160, 40)
        self._btn(surface, back, "Back", "back")
        self._draw_toasts(surface, in_game=False)
        self._close_modal()

    def _event_idle(self, surface: pygame.Surface, trusted: bool) -> None:
        u = _u()
        self._screen_header(surface, "EVENTS", "Seasonal events open automatically on their dates")
        cx = cfg.LOGICAL_W // 2
        if not trusted:
            back_on = gameclock.CLOCK.resumes_on()
            u.draw_text(surface, self.fonts, "System clock looks wrong", (cx, 130), u._C_BAD, "md",
                        "center")
            u.draw_text(surface, self.fonts,
                        f"Your PC date is earlier than one the game has already seen. Events resume "
                        f"on {back_on}." if back_on else "Check your PC date and time.",
                        (cx, 160), u._C_DIM, "xs", "center")
        nxt, start = events.next_event()
        secs = int((start - gameclock.now()).total_seconds())
        panel = pygame.Rect(cx - 380, 200, 760, 300)
        u.draw_panel(surface, panel, u._C_PANEL, nxt.accent, 2)
        u.draw_text(surface, self.fonts, f"Next: {nxt.name}", (cx, panel.top + 34), nxt.accent,
                    "lg", "center")
        u.draw_text(surface, self.fonts, nxt.tagline, (cx, panel.top + 70), u._C_DIM, "sm", "center")
        u.draw_text(surface, self.fonts, f"Starts in {events.fmt_span(secs)}",
                    (cx, panel.top + 106), u._C_TEXT, "md", "center")
        names = ", ".join(t.name for t in nxt.themes)
        u.draw_text(surface, self.fonts, f"Map: {nxt.map_name}   -   Exclusive skins: {names}",
                    (cx, panel.top + 150), u._C_MUTE, "xs", "center")
        u.draw_text(surface, self.fonts, "Skins you earn stay yours after the event ends.",
                    (cx, panel.top + 180), u._C_MUTE, "xs", "center")
        x = cx - 150
        for k in (*nxt.enemies, nxt.boss):                    # aperçu des ennemis à venir
            self._enemy_chip(surface, k, x, panel.top + 232)
            x += 100

    def _enemy_chip(self, surface: pygame.Surface, kind: cfg.EnemyKind, x: int, y: int) -> None:
        sheet = cfg.ENEMY_SHEET.get(kind, "mobs")
        spr = sprites.sprite(sheet, kind.value, sprites.fit_size(sheet, kind.value, 14, 1.0))
        if spr is not None:
            sprites.blit_center(surface, spr, x, y)
        u = _u()
        u.draw_text(surface, self.fonts, cfg.ENEMIES[kind].name, (x, y + 28), u._C_DIM, "xs",
                    "center")

    def _event_active(self, surface: pygame.Surface, ev: events.EventDef) -> None:
        u = _u()
        now = gameclock.now()
        left = events.seconds_left(ev, now)
        self._screen_header(surface, f"{ev.name.upper()} EVENT",
                            f"{ev.tagline}   -   ends in {events.fmt_span(left)}")
        prog = self.save.events.get(events.progress_key(ev, now.year), events.EventProgress())

        # Colonne gauche : carte, ennemis, bouton jouer.
        prev = self._map_preview(ev)
        pr = pygame.Rect(40, 104, prev.get_width() + 8, prev.get_height() + 8)
        u.draw_panel(surface, pr, u._C_PANEL, ev.accent, 2)
        surface.blit(prev, (pr.left + 4, pr.top + 4))
        u.draw_text(surface, self.fonts, f"{ev.map_name}  -  {ev.total_waves} waves, 2 bosses",
                    (pr.left, pr.bottom + 8), u._C_TEXT, "sm", "topleft")
        x = pr.left + 50
        for k in (*ev.enemies, ev.boss):
            self._enemy_chip(surface, k, x, pr.bottom + 62)
            x += 112
        play = pygame.Rect(pr.left, pr.bottom + 112, pr.width, 46)
        self._btn(surface, play, f"Play {ev.map_name}", f"event_play:{ev.id}", True, ev.accent, "md",
                  "Event runs never change campaign progress, stars or leaderboards.",
                  icon=u.icon_play, icon_color=ev.accent)

        # Colonne droite : points + piste de récompenses.
        rx, rw = 580, 660
        nxt = next((r for i, r in enumerate(ev.rewards) if i not in prog.claimed), None)
        u.draw_text(surface, self.fonts, f"Event points: {prog.points}", (rx, 104), u._C_TEXT, "md",
                    "topleft")
        sub = (f"Next reward at {nxt.points} points" if nxt else "Reward track complete")
        u.draw_text(surface, self.fonts, sub, (rx + rw, 112), u._C_DIM, "xs", "topright")
        bar = pygame.Rect(rx, 138, rw, 8)
        pygame.draw.rect(surface, cfg.COL["bg_deep"], bar, border_radius=3)
        top = ev.rewards[-1].points
        pygame.draw.rect(surface, ev.accent, (bar.left, bar.top, max(3, int(bar.width * min(1.0,
                         prog.points / top))), bar.height), border_radius=3)
        for i, rw_ in enumerate(ev.rewards):
            self._reward_row(surface, pygame.Rect(rx, 158 + i * 46, rw, 42), ev, rw_,
                             i in prog.claimed, prog.points)

    def _reward_row(self, surface: pygame.Surface, rect: pygame.Rect, ev: events.EventDef,
                    rw: events.EventReward, claimed: bool, points: int) -> None:
        u = _u()
        reachable = points >= rw.points
        edge = u._C_GOOD if claimed else (ev.accent if rw.skin else u._C_EDGE)
        u.draw_panel(surface, rect, u._C_PANEL, edge, 2)
        u.draw_text_mono(surface, self.fonts, f"{rw.points}", (rect.left + 14, rect.centery),
                         u._C_DIM if claimed else u._C_TEXT, "sm", "midleft")
        ix = rect.left + 120
        if rw.skin:
            theme = skins.THEME_BY_ID[rw.skin]
            spr = sprites.sprite("towers", "pulse", 26, None, 255, 16, theme.id)
            if spr is not None:
                sprites.blit_center(surface, spr, ix, rect.centery)
            text = f"{theme.name}  -  {skins.RARITY_NAME[theme.rarity]} skin, all towers"
            col = skins.RARITY_COLOR[theme.rarity]
        else:
            icons.draw(surface, "gift" if rw.ticket else "crown", ix, rect.centery, 8.0, u._C_GOLD)
            text = rw.label
            col = u._C_TEXT
        u.draw_text(surface, self.fonts, text, (ix + 24, rect.centery), col, "sm", "midleft")
        extra = []
        if rw.crowns and not rw.skin:
            extra.append(f"+{rw.crowns} crowns")
        elif rw.crowns:
            extra.append(f"+{rw.crowns}")
        if rw.xp:
            extra.append(f"+{rw.xp} XP")
        u.draw_text(surface, self.fonts, "   ".join(extra), (rect.right - 56, rect.centery),
                    u._C_GOLD, "xs", "midright")
        if claimed:
            pygame.draw.lines(surface, u._C_GOOD, False, [(rect.right - 40, rect.centery),
                              (rect.right - 34, rect.centery + 7), (rect.right - 22, rect.centery - 8)], 3)
        elif not reachable:
            icons.draw(surface, "lock", rect.right - 30, rect.centery, 6.0, u._C_DIM)
