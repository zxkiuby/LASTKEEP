"""armory_screen.py - Écran « Armurerie » : caisses de skins, collection, révélation.

Greffé à `ui.UI` par héritage (ArmoryMixin) : mêmes helpers, même grille visuelle que les
autres écrans. Les fonctions de dessin de ui.py sont importées à l'appel (import tardif)
pour éviter la dépendance circulaire ui <-> armory_screen.

Écrans
------
- Caisses : six caisses sur deux pages (Standard / Special) : prix, contenu, probabilités,
  progression de la pitié, ouvrir x1 / x10.
- Collection : une tour à la fois, ses skins de caisse (défilement) ; un clic équipe un skin.
- Prestige : les sept paliers de chaque tour, débloqués par ses kills cumulés.
- Révélation : plein écran après chaque ouverture (carte face cachée puis retournée).
"""
from __future__ import annotations

import math

import pygame

import config as cfg
import icons
import skins
import sprites
from particles import mix_color

_TAB_Y = 94
_TOP = 146


def _u():
    import ui                    # import tardif : ui importe ce module
    return ui


def _theme_order() -> list[str]:
    """Classic, puis les thèmes de caisse du plus commun au plus rare."""
    return ([skins.CLASSIC] + [t.id for t in sorted(skins.CRATE_THEMES, key=lambda t: t.rarity)]
            + [t.id for t in skins.EVENT_THEMES])


def _fmt(n: int) -> str:
    return f"{n:,}".replace(",", " ")


def icons_gift(u):
    return u.icon_gift


def _rarity_of(theme_id: str) -> skins.Rarity:
    t = skins.THEME_BY_ID.get(theme_id)
    return t.rarity if t is not None else skins.Rarity.COMMON


class ArmoryMixin:
    # ---- état ----------------------------------------------------------------
    def _armory_init(self) -> None:
        self.armory_tab = "crates"
        self.armory_page = "standard"
        self.armory_tower = next(iter(cfg.TowerKind)).value
        self.armory_reveal: list[skins.Pull] = []
        self.armory_reveal_t0 = 0

    def _btn(self, surface, rect, label, action, enabled=True, color=None, key="sm",
             tooltip=None, sub="", icon=None, selected=False, icon_color=None) -> None:
        u = _u()
        color = u._C_EDGE if color is None else color
        self._button_state(rect, label, action, enabled, color, key, tooltip, sub)
        self.draw_button(surface, rect, label, action, enabled, color, key, tooltip, sub,
                         icon=icon, selected=selected, icon_color=icon_color)

    # ---- écran -----------------------------------------------------------------
    def draw_armory(self, surface: pygame.Surface) -> None:
        u = _u()
        w = self.save.wardrobe
        self._open_modal()
        self._draw_backdrop(surface)
        total = len(skins.all_skin_ids())
        self._screen_header(surface, "ARMORY",
                            f"{len(w.owned)}/{total} skins collected  -  every run pays crowns, "
                            f"even a defeat")
        icons.draw(surface, "crown", cfg.LOGICAL_W - 168, 42, 10.0, u._C_GOLD)
        u.draw_text_mono(surface, self.fonts, f"{w.crowns}", (cfg.LOGICAL_W - 148, 42),
                         u._C_GOLD, "md", "midleft")

        if self.armory_reveal:
            self._armory_reveal(surface)
        else:
            cx = cfg.LOGICAL_W // 2
            tabs = (("Crates", "crates"), ("Collection", "collection"), ("Prestige", "prestige"))
            for i, (label, key) in enumerate(tabs):
                r = pygame.Rect(cx - 267 + i * 182, _TAB_Y, 170, 34)
                self._btn(surface, r, label, f"armory_tab:{key}", True,
                          u._C_ACCENT if self.armory_tab == key else u._C_EDGE, "sm",
                          selected=self.armory_tab == key)
            if self.armory_tab == "crates":
                self._armory_crates(surface, w)
            elif self.armory_tab == "collection":
                self._armory_collection(surface, w)
            else:
                self._armory_prestige(surface, w)
            back = pygame.Rect(24, cfg.LOGICAL_H - 58, 160, 40)
            self._btn(surface, back, "Back", "back")
        self._draw_toasts(surface, in_game=False)
        self._close_modal()

    # ---- caisses -----------------------------------------------------------------
    def _armory_crates(self, surface: pygame.Surface, w: skins.Wardrobe) -> None:
        u = _u()
        cx = cfg.LOGICAL_W // 2
        for i, (label, key) in enumerate((("Standard", "standard"), ("Special", "special"))):
            r = pygame.Rect(cx - 156 + i * 162, 134, 150, 28)
            self._btn(surface, r, label, f"armory_page:{key}", True,
                      u._C_GOLD if self.armory_page == key else u._C_EDGE, "xs",
                      selected=self.armory_page == key)
        crates = [c for c in skins.CRATES.values() if c.special == (self.armory_page == "special")]
        cw, ch, gap = 376, 480, 22
        x0 = (cfg.LOGICAL_W - (3 * cw + 2 * gap)) // 2
        for i, crate in enumerate(crates):
            rect = pygame.Rect(x0 + i * (cw + gap), 170, cw, ch)
            u.draw_panel(surface, rect, u._C_PANEL, mix_color(u._C_EDGE, crate.color, 0.5), 2)
            self._draw_crate_art(surface, crate, rect.centerx - 48, rect.top + 8)
            u.draw_text(surface, self.fonts, crate.name, (rect.centerx, rect.top + 116),
                        crate.color, "lg", "center")
            u.draw_text(surface, self.fonts, crate.blurb, (rect.centerx, rect.top + 140),
                        u._C_DIM, "xs", "center")
            self._wrap_text(surface, f"Finishes: {crate.theme_names()}",
                            pygame.Rect(rect.left + 20, 0, rect.width - 40, 0), rect.top + 160,
                            u._C_MUTE, "xs", 15)

            # Probabilités de base (la pitié les relève : voir plus bas).
            u.draw_text(surface, self.fonts, "DROP RATES", (rect.left + 20, rect.top + 194),
                        u._C_MUTE, "xs", "topleft")
            y = rect.top + 212
            for rar in skins.Rarity:
                p = crate.odds(rar)
                if p <= 0:
                    continue
                col = skins.RARITY_COLOR[rar]
                pygame.draw.rect(surface, col, (rect.left + 22, y + 4, 8, 8))
                u.draw_text(surface, self.fonts, skins.RARITY_NAME[rar], (rect.left + 40, y),
                            u._C_TEXT, "xs", "topleft")
                u.draw_text_mono(surface, self.fonts, f"{p * 100:.1f}%", (rect.right - 22, y),
                                 u._C_DIM, "xs", "topright")
                y += 18

            # Pitié : progression vers chaque garantie.
            u.draw_text(surface, self.fonts, "PITY - GUARANTEED", (rect.left + 20, rect.top + 326),
                        u._C_MUTE, "xs", "topleft")
            y = rect.top + 344
            for rar, every in crate.pity:
                have = min(every, w.pity_count(crate.id, rar))
                col = skins.RARITY_COLOR[rar]
                u.draw_text(surface, self.fonts, f"{skins.RARITY_NAME[rar]}+", (rect.left + 22, y),
                            col, "xs", "topleft")
                bar = pygame.Rect(rect.left + 112, y + 4, 170, 8)
                pygame.draw.rect(surface, cfg.COL["bg_deep"], bar, border_radius=2)
                if have > 0:
                    pygame.draw.rect(surface, col, (bar.left, bar.top,
                                                    max(2, int(bar.width * have / every)), bar.height),
                                     border_radius=2)
                u.draw_text_mono(surface, self.fonts, f"{have}/{every}", (rect.right - 22, y),
                                 u._C_DIM, "xs", "topright")
                y += 20

            # Achats (un ticket remplace l'ouverture x1 tant qu'il en reste).
            tickets = w.tickets.get(crate.id, 0)
            if tickets:
                u.draw_text(surface, self.fonts, f"Tickets: {tickets}", (rect.right - 20, rect.top + 12),
                            u._C_GOLD, "xs", "topright")
            for j, count in enumerate((1, 10)):
                price = skins.pull_price(crate, count)
                r = pygame.Rect(rect.left + 20 + j * 178, rect.bottom - 52, 168, 40)
                if j == 0 and tickets:
                    self._btn(surface, r, "Use ticket", f"crate:{crate.id}:1:t", True, u._C_GOLD,
                              "sm", "Free opening from your daily rewards",
                              icon=icons_gift(u), icon_color=u._C_GOLD)
                    continue
                ok = w.crowns >= price
                tip = None if ok else f"Need {price - w.crowns} more crowns"
                self._btn(surface, r, f"x{count}   {price}", f"crate:{crate.id}:{count}", ok,
                          crate.color, "sm", tip, icon=u.icon_coin, icon_color=u._C_GOLD)

    def _draw_crate_art(self, surface: pygame.Surface, crate: skins.CrateDef, x: int, y: int) -> None:
        """Coffre pixel-art (96 px) ; les détails annoncent le niveau de la caisse."""
        icons.paint(surface, "chest", x, y, 6, crate.color)
        dark = mix_color(crate.color, (0, 0, 0), 0.6)
        if crate.id == "iron":
            for rx, ry in ((14, 26), (74, 26), (14, 74), (74, 74)):
                pygame.draw.rect(surface, mix_color(crate.color, (255, 255, 255), 0.6),
                                 (x + rx, y + ry, 6, 6))
                pygame.draw.rect(surface, dark, (x + rx, y + ry + 6, 6, 2))
        elif crate.id in ("royal", "prism"):
            pygame.draw.rect(surface, (110, 236, 230), (x + 42, y + 42, 12, 12))
            pygame.draw.rect(surface, (230, 255, 252), (x + 44, y + 44, 4, 4))
            icons.draw(surface, "crown", x + 48, y - 2, 9.0, crate.color)
        elif crate.id in ("elemental", "arcane"):
            pygame.draw.rect(surface, mix_color(crate.color, (255, 255, 255), 0.5),
                             (x + 42, y + 42, 12, 12))
            pygame.draw.rect(surface, crate.color, (x + 44, y + 44, 8, 8))

    # ---- collection -----------------------------------------------------------------
    def _tower_column(self, surface: pygame.Surface, w: skins.Wardrobe, prestige: bool) -> None:
        """Colonne de sélection de la tour (même pour Collection et Prestige)."""
        u = _u()
        n_crate = len(_theme_order())
        for i, (kind, tdef) in enumerate(cfg.TOWERS.items()):
            r = pygame.Rect(24, _TOP + i * 40, 232, 36)
            sel = kind.value == self.armory_tower
            ico = (lambda surf, cx, cy, s, c, td=tdef: self._tower_glyph(surf, (cx, cy), s, td, True))
            self._btn(surface, r, tdef.name, f"armory_tower:{kind.value}", True,
                      u._C_ACCENT if sel else u._C_EDGE, "sm", icon=ico, selected=sel)
            info = (f"{_fmt(w.kills(kind.value))} {skins.prestige_unit(kind.value)}" if prestige
                    else f"{1 + w.owned_count(kind.value)}/{n_crate}")
            u.draw_text_mono(surface, self.fonts, info, (r.right - 10, r.centery),
                             u._C_DIM, "xs", "midright")

    def _armory_collection(self, surface: pygame.Surface, w: skins.Wardrobe) -> None:
        u = _u()
        order = _theme_order()
        self._tower_column(surface, w, False)
        kind = cfg.TowerKind(self.armory_tower)
        tdef = cfg.TOWERS[kind]
        eq = w.equipped.get(kind.value, skins.CLASSIC)
        u.draw_text(surface, self.fonts, f"{tdef.name}", (276, _TOP - 2), u._C_TEXT, "md", "topleft")
        u.draw_text(surface, self.fonts, f"Equipped: {self._theme_label(eq)}   -   applies from the next run",
                    (1256, _TOP + 4), u._C_DIM, "xs", "topright")

        cols, cw, chh, gap = 6, 156, 136, 12
        viewport = pygame.Rect(264, _TOP + 28, 1000, cfg.LOGICAL_H - _TOP - 28 - 66)
        rows = (len(order) + cols - 1) // cols
        content = rows * (chh + gap)
        scroll = self._scroll_offset("armory_grid", viewport, content)
        prev = surface.get_clip()
        surface.set_clip(viewport)
        for i, theme in enumerate(order):
            r = pygame.Rect(viewport.left + 4 + (i % cols) * (cw + gap),
                            viewport.top + (i // cols) * (chh + gap) - scroll, cw, chh)
            if r.bottom < viewport.top or r.top > viewport.bottom:
                continue
            self._skin_card(surface, r, kind, theme, w.owns(kind.value, theme), theme == eq,
                            viewport)
        surface.set_clip(prev)
        self._draw_scrollbar(surface, viewport, content, scroll)

    def _theme_label(self, theme_id: str) -> str:
        t = skins.THEME_BY_ID.get(theme_id)
        return t.name if t is not None else "Classic"

    def _skin_card(self, surface: pygame.Surface, rect: pygame.Rect, kind: cfg.TowerKind,
                   theme: str, owned: bool, equipped: bool, viewport: pygame.Rect) -> None:
        u = _u()
        rar = _rarity_of(theme)
        col = skins.RARITY_COLOR[rar]
        edge = u._C_GOLD if equipped else (mix_color(u._C_EDGE, col, 0.7) if owned else u._C_EDGE)
        live = viewport.collidepoint(self.mouse) and rect.collidepoint(self.mouse)
        hover = owned and not equipped and live
        u.draw_panel(surface, rect, u._C_PANEL_HI if hover else u._C_PANEL, edge,
                     3 if equipped else 2)
        name = kind.value
        size = sprites.fit_size("towers", name, 30, 1.0)
        spr = sprites.sprite("towers", name, size, None, 255 if owned else 70, 16,
                             None if theme == skins.CLASSIC else theme)
        if spr is not None:
            sprites.blit_center(surface, spr, rect.centerx, rect.top + 52)
        if not owned:
            icons.draw(surface, "lock", rect.centerx, rect.top + 52, 9.0, u._C_DIM)
        label = self._theme_label(theme) if owned or theme == skins.CLASSIC else "???"
        u.draw_text(surface, self.fonts, label, (rect.centerx, rect.top + 96),
                    u._C_TEXT if owned else u._C_MUTE, "sm", "center")
        et = skins.THEME_BY_ID.get(theme)
        rname = ("Default" if theme == skins.CLASSIC else skins.RARITY_NAME[rar]
                 + (" - Event" if et is not None and et.event else ""))
        if skins.theme_animated(theme):
            rname += "  *"
        u.draw_text(surface, self.fonts, rname, (rect.centerx, rect.top + 116),
                    col if owned else u._C_MUTE, "xs", "center")
        if equipped:
            u.draw_text(surface, self.fonts, "EQUIPPED", (rect.left + 10, rect.top + 8),
                        u._C_GOLD, "xs", "topleft")
        if owned and not equipped and live:
            self._button_state(rect, label, f"skin_equip:{name}:{theme}", True, edge, "sm",
                               "Click to equip", "")
        elif not owned and live and self._tooltip is None:
            t = skins.THEME_BY_ID[theme]
            self._tooltip = (f"{t.name} - {skins.RARITY_NAME[t.rarity]}"
                             f"{' (animated)' if t.animated else ''}\n{t.blurb}\n"
                             f"{'Seasonal event reward' if t.event else 'Found in crates'}",
                             self.mouse)

    # ---- prestige ---------------------------------------------------------------------
    def _armory_prestige(self, surface: pygame.Surface, w: skins.Wardrobe) -> None:
        u = _u()
        self._tower_column(surface, w, True)
        kind = cfg.TowerKind(self.armory_tower)
        tdef = cfg.TOWERS[kind]
        kills = w.kills(kind.value)
        eq = w.equipped.get(kind.value, skins.CLASSIC)
        u.draw_text(surface, self.fonts, tdef.name, (276, _TOP - 2), u._C_TEXT, "md", "topleft")
        nxt = next((t for t in skins.PRESTIGE_THEMES if t.prestige > kills), None)
        hint = (f"Next: {nxt.name} at {_fmt(nxt.prestige)} kills" if nxt is not None
                else "All prestige tiers unlocked")
        hint = hint.replace(" kills", f" {skins.prestige_unit(kind.value)}")
        unit = skins.prestige_unit(kind.value)
        extra = "  (a support tower: it counts assists)" if unit == "assists" else ""
        u.draw_text(surface, self.fonts, f"{_fmt(kills)} {unit} with this tower{extra}   -   {hint}",
                    (1256, _TOP + 4), u._C_DIM, "xs", "topright")
        u.draw_text(surface, self.fonts, "Prestige skins unlock by total kills with each tower "
                    "(assists for Beacon and Nexus), across all runs. Never found in crates.",
                    (276, _TOP + 34),
                    u._C_MUTE, "xs", "topleft")
        cols, cw, chh, gap = 4, 236, 214, 12
        x0, y0 = 268, _TOP + 62
        for i, theme in enumerate(skins.PRESTIGE_THEMES):
            r = pygame.Rect(x0 + (i % cols) * (cw + gap), y0 + (i // cols) * (chh + gap), cw, chh)
            self._prestige_card(surface, r, kind, theme, kills, theme.id == eq)

    def _prestige_card(self, surface: pygame.Surface, rect: pygame.Rect, kind: cfg.TowerKind,
                       theme: skins.Theme, kills: int, equipped: bool) -> None:
        u = _u()
        owned = kills >= theme.prestige
        col = skins.RARITY_COLOR[theme.rarity]
        edge = u._C_GOLD if equipped else (mix_color(u._C_EDGE, col, 0.7) if owned else u._C_EDGE)
        hover = owned and not equipped and rect.collidepoint(self.mouse)
        u.draw_panel(surface, rect, u._C_PANEL_HI if hover else u._C_PANEL, edge,
                     3 if equipped else 2)
        name = kind.value
        size = sprites.fit_size("towers", name, 38, 1.0)
        spr = sprites.sprite("towers", name, size, None, 255 if owned else 70, 16, theme.id)
        if spr is not None:
            sprites.blit_center(surface, spr, rect.centerx, rect.top + 68)
        if not owned:
            icons.draw(surface, "lock", rect.centerx, rect.top + 68, 11.0, u._C_DIM)
        u.draw_text(surface, self.fonts, theme.name, (rect.centerx, rect.top + 124),
                    u._C_TEXT if owned else u._C_DIM, "md", "center")
        u.draw_text(surface, self.fonts, f"{_fmt(theme.prestige)} {skins.prestige_unit(kind.value)}"
                    f"{'   *' if theme.animated else ''}", (rect.centerx, rect.top + 148), col,
                    "xs", "center")
        bar = pygame.Rect(rect.left + 22, rect.top + 168, rect.width - 44, 8)
        pygame.draw.rect(surface, cfg.COL["bg_deep"], bar, border_radius=2)
        frac = min(1.0, kills / theme.prestige)
        if frac > 0.0:
            pygame.draw.rect(surface, col if owned else u._C_ACCENT,
                             (bar.left, bar.top, max(2, int(bar.width * frac)), bar.height),
                             border_radius=2)
        if equipped:
            status, scol = "EQUIPPED", u._C_GOLD
        elif owned:
            status, scol = "Click to equip", u._C_GOOD
        else:
            status, scol = f"{_fmt(theme.prestige - kills)} to go", u._C_MUTE
        u.draw_text(surface, self.fonts, status, (rect.centerx, rect.top + 190), scol, "xs", "center")
        if owned and not equipped:
            self._button_state(rect, theme.name, f"skin_equip:{name}:{theme.id}", True, edge, "sm",
                               theme.blurb, "")
        elif not owned and rect.collidepoint(self.mouse) and self._tooltip is None:
            self._tooltip = (f"{theme.name}\n{theme.blurb}", self.mouse)

    # ---- révélation ------------------------------------------------------------------
    def _armory_reveal(self, surface: pygame.Surface) -> None:
        u = _u()
        pulls = self.armory_reveal
        t = (pygame.time.get_ticks() - self.armory_reveal_t0) / 1000.0
        veil = pygame.Surface((cfg.LOGICAL_W, cfg.LOGICAL_H), pygame.SRCALPHA)
        veil.fill((6, 8, 14, 215))
        surface.blit(veil, (0, 0))
        n = len(pulls)
        if n == 1:
            rect = pygame.Rect(0, 0, 300, 380)
            rect.center = (cfg.LOGICAL_W // 2, 340)
            self._pull_card(surface, rect, pulls[0], t - 0.55, t)
            done = t > 0.55 + self.CARD_TOTAL
        else:
            cw, chh, gap = 168, 214, 14
            x0 = (cfg.LOGICAL_W - (5 * cw + 4 * gap)) // 2
            for i, p in enumerate(pulls):
                r = pygame.Rect(x0 + (i % 5) * (cw + gap), 128 + (i // 5) * (chh + gap), cw, chh)
                self._pull_card(surface, r, p, t - 0.25 - i * 0.14, t, small=True)
            done = t > 0.25 + (n - 1) * 0.14 + self.CARD_TOTAL
        total = sum(p.refund for p in pulls)
        if total and done:
            u.draw_text(surface, self.fonts, f"Duplicates refunded: +{total} crowns",
                        (cfg.LOGICAL_W // 2, cfg.LOGICAL_H - 92), u._C_GOLD, "sm", "center")
        btn = pygame.Rect(cfg.LOGICAL_W // 2 - 110, cfg.LOGICAL_H - 70, 220, 44)
        self._btn(surface, btn, "Continue", "armory_continue", done, u._C_ACCENT, "md")

    # Chronologie d'une carte (secondes après sa « révélation ») : retournement, la tour sort de la
    # carte puis y revient, la carte est « capturée » (crochets qui se resserrent).
    _FLIP, _POP, _SETTLE, _CAPTURE = 0.42, 0.42, 0.34, 0.38
    CARD_TOTAL = _FLIP + _POP + _SETTLE + _CAPTURE

    def _pull_card(self, surface: pygame.Surface, rect: pygame.Rect, pull: skins.Pull,
                   since_flip: float, now: float, small: bool = False) -> None:
        u = _u()
        col = skins.RARITY_COLOR[pull.rarity]
        if since_flip < 0.0:                                   # face cachée, légère vibration
            shake = int(2 * math.sin(now * 38.0)) if since_flip > -0.5 else 0
            r = rect.move(shake, 0)
            u.draw_panel(surface, r, u._C_PANEL, u._C_EDGE, 2)
            u.draw_text(surface, self.fonts, "?", r.center, u._C_MUTE, "huge", "center")
            return
        t = since_flip
        tower, theme = skins.split_id(pull.skin)
        flip, pop, settle, cap = self._FLIP, self._POP, self._SETTLE, self._CAPTURE

        # 1. Retournement : la carte se referme sur sa tranche (dos), puis s'ouvre (face).
        k = min(1.0, t / flip)
        wk = abs(math.cos(math.pi * k))
        showing_back = k < 0.5
        card = pygame.Surface(rect.size, pygame.SRCALPHA)
        local = pygame.Rect(0, 0, rect.width, rect.height)
        if showing_back:
            u.draw_panel(card, local, u._C_PANEL, u._C_EDGE, 2)
            u.draw_text(card, self.fonts, "?", local.center, u._C_MUTE, "huge", "center")
        else:
            flash = max(0.0, 1.0 - (t - flip / 2) / 0.3)
            self._card_face(card, local, pull, tower, theme, small, flash, with_sprite=t < flip)
        w = max(2, int(rect.width * (wk if t < flip else 1.0)))
        if w != rect.width:
            card = pygame.transform.scale(card, (w, rect.height))
        surface.blit(card, (rect.centerx - w // 2, rect.top))
        if t < flip:
            return

        # 2. La tour sort de la carte (elle grossit et monte), puis y revient en rebondissant.
        s = t - flip
        if s < pop:
            e = 1.0 - (1.0 - s / pop) ** 3
            lift, grow = e, e
        elif s < pop + settle:
            q = (s - pop) / settle
            back = 1.0 - (3 * q * q - 2 * q * q * q)                # lissage
            lift = grow = back + 0.07 * math.sin(q * math.pi)       # petit rebond à l'arrivée
        else:
            lift = grow = 0.0
        base_r = 24 if small else 46
        cy = rect.top + (66 if small else 130)
        spr = sprites.sprite("towers", tower, sprites.fit_size("towers", tower, base_r * (1.0 + 0.6 * grow), 1.0),
                             None, 255, 16, theme)
        up = int(lift * (rect.height * (0.20 if small else 0.18)))
        if spr is not None:
            sprites.blit_center(surface, spr, rect.centerx, cy - up)
        if pull.rarity >= skins.Rarity.RARE and s < pop + settle:   # éclats de pixels (raretés hautes)
            for n in range(8 + 2 * int(pull.rarity)):
                ang = n * 2.399
                dist = (6 + 34 * min(1.0, s / pop)) * (0.6 + 0.4 * ((n * 37) % 10) / 10)
                px = rect.centerx + int(math.cos(ang) * dist * (1.4 if not small else 1.0))
                py = cy - up + int(math.sin(ang) * dist)
                size = 3 if n % 3 else 2
                if s < pop or n % 2:
                    pygame.draw.rect(surface, col, (px, py, size, size))

        # 3. Capture : quatre crochets se resserrent sur la carte, la bordure s'éclaire.
        c = t - (flip + pop + settle)
        if c >= 0.0:
            k2 = min(1.0, c / cap)
            gap = int(26 * (1.0 - k2) ** 2)
            r2 = rect.inflate(gap * 2, gap * 2)
            arm = 14 if small else 20
            bright = mix_color(col, (255, 255, 255), 0.6 * (1.0 - k2))
            for (x0, y0, dx, dy) in ((r2.left, r2.top, 1, 1), (r2.right - 1, r2.top, -1, 1),
                                     (r2.left, r2.bottom - 1, 1, -1), (r2.right - 1, r2.bottom - 1, -1, -1)):
                pygame.draw.line(surface, bright, (x0, y0), (x0 + dx * arm, y0), 3)
                pygame.draw.line(surface, bright, (x0, y0), (x0, y0 + dy * arm), 3)
            if k2 >= 1.0:
                tag, tag_col = ("NEW", u._C_GOOD) if pull.new else (f"DUPLICATE  +{pull.refund}", u._C_MUTE)
                u.draw_text(surface, self.fonts, tag, (rect.centerx, rect.bottom - (16 if small else 26)),
                            tag_col, "xs" if small else "sm", "center")
                if pull.pity_hit:
                    u.draw_text(surface, self.fonts, "PITY", (rect.right - 10, rect.top + 8), u._C_GOLD,
                                "xs", "topright")

    def _card_face(self, card: pygame.Surface, local: pygame.Rect, pull: skins.Pull, tower: str,
                   theme: str, small: bool, flash: float, with_sprite: bool) -> None:
        u = _u()
        col = skins.RARITY_COLOR[pull.rarity]
        tdef = cfg.TOWERS[cfg.TowerKind(tower)]
        fill = mix_color(u._C_PANEL, col, 0.10 + 0.35 * flash)
        u.draw_panel(card, local, fill, col, 3)
        if pull.rarity >= skins.Rarity.EPIC:
            u.draw_panel(card, local.inflate(-10, -10), fill, mix_color(col, fill, 0.55), 1)
        if with_sprite:
            spr = sprites.sprite("towers", tower, sprites.fit_size("towers", tower, 24 if small else 46, 1.0),
                                 None, 255, 16, theme)
            if spr is not None:
                sprites.blit_center(card, spr, local.centerx, 66 if small else 130)
        y = 112 if small else 214
        u.draw_text(card, self.fonts, tdef.name, (local.centerx, y), u._C_DIM, "xs" if small else "sm", "center")
        u.draw_text(card, self.fonts, self._theme_label(theme), (local.centerx, y + (20 if small else 28)), col,
                    "sm" if small else "lg", "center")
        u.draw_text(card, self.fonts, skins.RARITY_NAME[pull.rarity].upper(),
                    (local.centerx, y + (40 if small else 62)), col, "xs", "center")
