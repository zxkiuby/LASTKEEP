"""daily_screen.py - Écran « Récompense quotidienne » : série de connexion et calendrier de 30 jours.

Greffé à `ui.UI` par héritage (comme armory_screen.py) : mêmes helpers, même grille visuelle.
La logique (série, anti-triche, changement d'heure) est dans login.py ; ce module ne fait que
l'afficher et déclencher l'action `daily_claim` (traitée par game.py).
"""
from __future__ import annotations

import pygame

import config as cfg
import gameclock
import icons
import login
import skins
from particles import mix_color


def _u():
    import ui                    # import tardif : ui importe ce module
    return ui


def hms(seconds: int) -> str:
    return f"{seconds // 3600:02d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


class DailyMixin:
    def draw_daily(self, surface: pygame.Surface) -> None:
        u = _u()
        st = self.save.login
        today = gameclock.today()
        can = st.can_claim(today)
        self._open_modal()
        self._draw_backdrop(surface)
        self._screen_header(surface, "DAILY REWARD",
                            f"Streak {st.streak} day(s)  -  best {st.best_streak}  -  "
                            f"{st.total_claims} reward(s) collected  -  miss a day and the streak resets")

        # Bandeau : prochaine récompense + bouton / compte à rebours.
        nxt_day = st.next_day(today) if can else login.cycle_day(st.streak + 1)
        nxt = login.reward_for_day(nxt_day)
        band = pygame.Rect(51, 90, 1178, 58)
        u.draw_panel(surface, band, u._C_PANEL, u._C_GOLD if can else u._C_EDGE, 2)
        icons.draw(surface, "gift", band.left + 34, band.centery, 11.0, u._C_GOLD if can else u._C_DIM)
        title = f"Day {nxt_day}: {self._reward_text(nxt)}"
        u.draw_text(surface, self.fonts, "READY TO CLAIM" if can else "NEXT REWARD",
                    (band.left + 66, band.top + 8), u._C_GOLD if can else u._C_MUTE, "xs", "topleft")
        u.draw_text(surface, self.fonts, title, (band.left + 66, band.top + 28), u._C_TEXT, "sm",
                    "topleft")
        if st.clock_moved_back(today):
            u.draw_text(surface, self.fonts, "System date is earlier than your last claim.",
                        (band.right - 20, band.centery), u._C_BAD, "xs", "midright")
        elif can:
            if st.streak > 0 and not st.streak_alive(today):
                u.draw_text(surface, self.fonts, "Streak lost - restarting at day 1",
                            (band.right - 250, band.centery), u._C_BAD, "xs", "midright")
            r = pygame.Rect(band.right - 226, band.top + 7, 210, 44)
            self._btn(surface, r, f"Claim day {nxt_day}", "daily_claim", True, u._C_GOLD, "md")
        else:
            u.draw_text(surface, self.fonts, "Come back in", (band.right - 150, band.top + 8),
                        u._C_MUTE, "xs", "topright")
            u.draw_text_mono(surface, self.fonts, hms(st.seconds_until_next()),
                             (band.right - 20, band.centery + 4), u._C_TEXT, "md", "midright")

        # Calendrier de 30 jours.
        done = st.claimed_days(today)
        cols, cw, chh, gap = 6, 188, 80, 10
        x0, y0 = 51, 160
        for d in range(1, login.CYCLE + 1):
            rw = login.reward_for_day(d)
            r = pygame.Rect(x0 + ((d - 1) % cols) * (cw + gap), y0 + ((d - 1) // cols) * (chh + gap),
                            cw, chh)
            self._daily_card(surface, r, rw, claimed=d <= done, current=(d == nxt_day and can),
                             tomorrow=(d == nxt_day and not can))
        back = pygame.Rect(24, cfg.LOGICAL_H - 58, 160, 40)
        self._btn(surface, back, "Back", "back")
        self._draw_toasts(surface, in_game=False)
        self._close_modal()

    @staticmethod
    def _reward_text(rw: login.LoginReward) -> str:
        parts = [f"{rw.crowns} crowns"]
        if rw.xp:
            parts.append(f"{rw.xp} XP")
        if rw.ticket:
            parts.append(f"{skins.CRATES[rw.ticket].name} ticket")
        return "  +  ".join(parts)

    def _daily_card(self, surface: pygame.Surface, rect: pygame.Rect, rw: login.LoginReward,
                    claimed: bool, current: bool, tomorrow: bool) -> None:
        u = _u()
        edge = (u._C_GOOD if claimed else u._C_ACCENT if current
                else u._C_GOLD if rw.special else u._C_EDGE)
        fill = mix_color(u._C_PANEL, u._C_GOLD, 0.08) if rw.special and not claimed else u._C_PANEL
        u.draw_panel(surface, rect, fill, edge, 3 if (current or rw.special) else 2)
        dim = claimed
        u.draw_text(surface, self.fonts, f"DAY {rw.day}", (rect.left + 10, rect.top + 7),
                    u._C_MUTE if dim else u._C_TEXT, "xs", "topleft")
        tag = ("TODAY", u._C_ACCENT) if current else ("TOMORROW", u._C_DIM) if tomorrow else \
            ("BONUS", u._C_GOLD) if rw.special and not claimed else (None, u._C_DIM)
        if tag[0]:
            u.draw_text(surface, self.fonts, tag[0], (rect.right - 10, rect.top + 7), tag[1], "xs",
                        "topright")
        icons.draw(surface, "crown", rect.left + 24, rect.top + 44, 8.0,
                   u._C_DIM if dim else u._C_GOLD)
        u.draw_text_mono(surface, self.fonts, f"{rw.crowns}", (rect.left + 40, rect.top + 44),
                         u._C_DIM if dim else u._C_TEXT, "sm", "midleft")
        y = rect.top + 34
        if rw.xp:
            u.draw_text(surface, self.fonts, f"+{rw.xp} XP", (rect.right - 10, y), u._C_MUTE,
                        "xs", "topright")
            y += 16
        if rw.ticket:
            crate = skins.CRATES[rw.ticket]
            icons.draw(surface, "chest", rect.right - 100, y + 7, 6.0, crate.color)
            u.draw_text(surface, self.fonts, crate.name.split()[0], (rect.right - 10, y),
                        crate.color, "xs", "topright")
        if claimed:
            pygame.draw.lines(surface, u._C_GOOD, False,
                              [(rect.right - 26, rect.bottom - 18), (rect.right - 20, rect.bottom - 11),
                               (rect.right - 10, rect.bottom - 24)], 3)
