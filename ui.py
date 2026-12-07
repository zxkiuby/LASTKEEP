"""ui.py - Interface : menu, sélection de niveau, talents, réglages, HUD, fin de partie.

Philosophie
-----------
ui.py est une **vue** : il ne modifie jamais l'état du jeu ni la sauvegarde. Toute
intention du joueur est émise sous forme de chaîne d'action, drainée par game.py
via `UI.end()` :

    "play"  "talents"  "bestiary"  "codex"  "achievements"
    "settings"  "quit"  "back"
    "start:<level_id>:<difficulty>:<0|1>"      lancer une partie (1 = infini)
    "level:<id>"  "difficulty:<nom>"           navigation de l'écran de niveaux
    "infinite_toggle"  "daily_toggle"  "talent:<id>"  "talents_reset"
    "set:master" "set:sfx" "set:music"         sliders (lecture de .value après coup)
    "toggle:shake" "toggle:damage" "toggle:range_preview"
    "toggle:focus_pause" "toggle:reduced_effects"
    "build:<tour>"  "upgrade"  "spec:<0|1>"  "sell"  "target"
    "pause"  "speed:<0|1|2>"  "next_wave"  "power:<nom>"  "menu"
    "ui_nav"                                   navigation du tutoriel (uniquement le clic)

`start` porte déjà tous les paramètres de la partie : game.py n'a rien à relire.
La navigation propre à l'IHM (niveau/difficulté/infini/défi sélectionnés, diapositive
du tutoriel, ouverture des réglages) est mise à jour ici même ; game.py peut ignorer
ces actions.

Les clics dans la zone de la carte (à gauche de la barre latérale) ne sont PAS
consommés : game.py les traite lui-même. `UI.consumed_click` indique si le clic a
été absorbé par un widget.

Mode immédiat : les widgets sont redessinés et testés à chaque frame ; aucun objet
n'est conservé entre deux frames (hormis caches de texte/surfaces).
"""
from __future__ import annotations

import math
import random
from datetime import date
from typing import Sequence

import pygame

import config as cfg
import battle_pass
import gameclock
import icons
import logo
from armory_screen import ArmoryMixin
from boss_intro import BossIntroMixin
from multiplayer_screen import MultiplayerMixin
from daily_screen import DailyMixin
from events_screen import EventMixin
from battle_pass_screen import BattlePassMixin
from training_screen import TrainingMixin
from run_stats_screen import RunStatsMixin
from config import (AttackStyle, DamageType, Difficulty, PowerKind, TargetMode, TowerKind,
                    WaveTag)
from particles import mix_color, scale_color
from save import RunReport, RunResult, SaveData
import sprites

# =============================================================================
# Thème
# =============================================================================

MAP_W = cfg.MAP_W
SIDEBAR_W = cfg.SIDEBAR_W
TOPBAR_H = 46
PAD = 8

_C_TEXT = cfg.COL["text"]
_C_DIM = cfg.COL["text_dim"]
_C_MUTE = cfg.COL["text_mute"]
_C_PANEL = cfg.COL["panel"]
_C_PANEL_HI = cfg.COL["panel_high"]
_C_EDGE = cfg.COL["panel_edge"]
_C_GOLD = cfg.COL["gold"]
_C_LIFE = cfg.COL["life"]
_C_GOOD = cfg.COL["good"]
_C_BAD = cfg.COL["bad"]
_C_ACCENT = cfg.COL["accent"]
_C_ACCENT_ALT = cfg.COL["accent_alt"]
_RADIUS = cfg.UI_RADIUS

# Libellés courts des pouvoirs (les cartes sont étroites dans la barre latérale).
_POWER_SHORT: dict[PowerKind, str] = {
    PowerKind.AIRSTRIKE: "Strike",
    PowerKind.FREEZE: "Freeze",
    PowerKind.CASH_BOOST: "Boost",
    PowerKind.TIME_WARP: "Slow",
}


class Fonts:
    """Polices mises en cache, réparties en trois familles cohérentes :

    - ``display`` : titres et en-têtes (semibold géométrique, forte présence) ;
    - ``body``    : textes courants (sans-serif humaniste, très lisible) ;
    - ``mono``    : chiffres et statistiques (largeur fixe, alignement stable).

    ``get(key)`` choisit automatiquement la famille selon la taille : les grandes
    clés passent en ``display``, les petites en ``body``.
    """

    _SIZES = {"xs": 13, "sm": 15, "md": 19, "lg": 26, "xl": 42, "huge": 64}
    _FAMILIES = {
        "display": "segoeuisemibold,bahnschrift,trebuchetms,franklingothicmedium",
        "body": "trebuchetms,segoeuisemilight,calibri,verdana",
        "mono": "cascadiamonoregular,consolas,lucidaconsole,couriernew",
    }
    _AUTO = {"xs": "body", "sm": "body", "md": "body",
             "lg": "display", "xl": "display", "huge": "display"}

    def __init__(self) -> None:
        self._f: dict[tuple[str, str], pygame.font.Font] = {}
        for fam, names in self._FAMILIES.items():
            try:
                path = pygame.font.match_font(names)
            except Exception:                   # pragma: no cover - pilote exotique
                path = None
            for key, size in self._SIZES.items():
                try:
                    self._f[(fam, key)] = (pygame.font.Font(path, size) if path
                                           else pygame.font.Font(None, int(size * 1.15)))
                except Exception:               # pragma: no cover
                    self._f[(fam, key)] = pygame.font.Font(None, size)

    def get(self, key: str, family: str | None = None) -> pygame.font.Font:
        fam = family or self._AUTO.get(key, "body")
        return self._f.get((fam, key)) or self._f[("body", "md")]

    def mono(self, key: str) -> pygame.font.Font:
        """Police à chasse fixe : à privilégier pour les valeurs numériques."""
        return self.get(key, "mono")


_TEXT_CACHE: dict[tuple[str, str, str, tuple[int, int, int]], pygame.Surface] = {}
_TEXT_CACHE_MAX = 1200


def text_surface(fonts: Fonts, s: str, key: str, color: tuple[int, int, int],
                 family: str | None = None) -> pygame.Surface:
    fam = family or Fonts._AUTO.get(key, "body")
    ck = (s, fam, key, color)
    surf = _TEXT_CACHE.get(ck)
    if surf is None:
        if len(_TEXT_CACHE) >= _TEXT_CACHE_MAX:
            _TEXT_CACHE.clear()
        surf = fonts.get(key, fam).render(s, True, color)
        _TEXT_CACHE[ck] = surf
    return surf


def draw_text(surface: pygame.Surface, fonts: Fonts, s: str, pos: tuple[float, float],
              color: tuple[int, int, int], key: str = "md",
              anchor: str = "topleft", family: str | None = None) -> pygame.Rect:
    surf = text_surface(fonts, s, key, color, family)
    rect = surf.get_rect(**{anchor: (int(pos[0]), int(pos[1]))})
    surface.blit(surf, rect)
    return rect


def draw_text_mono(surface: pygame.Surface, fonts: Fonts, s: str, pos: tuple[float, float],
                   color: tuple[int, int, int], key: str = "md",
                   anchor: str = "topleft") -> pygame.Rect:
    """Texte à chasse fixe : valeurs numériques dont l'alignement doit rester stable."""
    return draw_text(surface, fonts, s, pos, color, key, anchor, family="mono")


def draw_text_glow(surface: pygame.Surface, fonts: Fonts, s: str, pos: tuple[float, float],
                   color, key: str = "lg", anchor: str = "center",
                   halo=_C_ACCENT) -> pygame.Rect:
    """Titre : texte net sans halo ni effet néon.

    Anciennement cette fonction dessinait un halo lumineux autour des titres ; le
    rendu visuel (fond blanc illisible autour des titres) étant rejeté, elle se
    contente désormais d'un rendu texte simple. La signature est conservée pour ne
    pas avoir à modifier chaque appel."""
    return draw_text(surface, fonts, s, pos, color, key, anchor)


def draw_panel(surface: pygame.Surface, rect: pygame.Rect, fill=_C_PANEL,
               edge=_C_EDGE, width: int = 2, alpha: int = 255,
               radius: int = _RADIUS) -> None:
    """Surface d'interface : rectangle arrondi, remplissage plein + bord net."""
    r = max(0, min(radius, rect.width // 2, rect.height // 2))
    if alpha < 255:
        tmp = pygame.Surface(rect.size, pygame.SRCALPHA)
        tmp_rect = tmp.get_rect()
        pygame.draw.rect(tmp, (*fill, alpha), tmp_rect, border_radius=r)
        if width > 0:
            pygame.draw.rect(tmp, (*edge, alpha), tmp_rect, width, border_radius=r)
        surface.blit(tmp, rect.topleft)
        return
    pygame.draw.rect(surface, fill, rect, border_radius=r)
    if width > 0:
        pygame.draw.rect(surface, edge, rect, width, border_radius=r)


def draw_accent_rule(surface: pygame.Surface, x1: float, x2: float, y: float,
                     color=_C_ACCENT, thickness: int = 2) -> None:
    """Fine règle lumineuse dégradée : sépare les blocs sans lourdeur."""
    length = max(1.0, x2 - x1)
    steps = 28
    for i in range(steps):
        t = i / (steps - 1)
        k = 0.15 + 0.85 * (1.0 - abs(t * 2.0 - 1.0))
        pygame.draw.line(surface, scale_color(color, k),
                         (x1 + length * t, y), (x1 + length * (t + 1.0 / steps), y), thickness)


def star_points(cx: float, cy: float, outer: float, inner: float) -> list[tuple[float, float]]:
    pts: list[tuple[float, float]] = []
    for i in range(10):
        r = outer if i % 2 == 0 else inner
        a = -math.pi / 2 + i * math.pi / 5
        pts.append((cx + math.cos(a) * r, cy + math.sin(a) * r))
    return pts


def draw_stars(surface: pygame.Surface, cx: float, cy: float, count: int,
               radius: float = 11.0) -> None:
    for i in range(3):
        x = cx + (i - 1) * radius * 2.2
        pts = star_points(x, cy, radius, radius * 0.44)
        if i < count:
            pygame.draw.polygon(surface, _C_GOLD, pts)
            pygame.draw.polygon(surface, (255, 244, 214), pts, 1)
        else:
            pygame.draw.polygon(surface, cfg.COL["panel_high"], pts)
            pygame.draw.polygon(surface, _C_EDGE, pts, 1)


# ---- icônes pixel-art (voir icons.py) -------------------------------------
# Contrat commun : (surface, cx, cy, taille, couleur). `taille` ≈ demi-boîte.
def icon_play(surface: pygame.Surface, cx: float, cy: float, s: float, color) -> None:
    """Triangle « lecture » : action principale."""
    icons.draw(surface, "play", cx, cy, s, color)


def icon_talent(surface: pygame.Surface, cx: float, cy: float, s: float, color) -> None:
    """Racine qui se divise en deux branches : arbre de talents."""
    icons.draw(surface, "talent", cx, cy, s, color)


def icon_book(surface: pygame.Surface, cx: float, cy: float, s: float, color) -> None:
    """Tête cornue : bestiaire."""
    icons.draw(surface, "beast", cx, cy, s, color)


def icon_codex(surface: pygame.Surface, cx: float, cy: float, s: float, color) -> None:
    """Tour crénelée : codex des tours."""
    icons.draw(surface, "tower", cx, cy, s, color)


def icon_trophy(surface: pygame.Surface, cx: float, cy: float, s: float, color) -> None:
    """Coupe : succès."""
    icons.draw(surface, "trophy", cx, cy, s, color)


def icon_coin(surface: pygame.Surface, cx: float, cy: float, s: float, color) -> None:
    """Pièce : ressource monétaire."""
    icons.draw(surface, "coin", cx, cy, s, color)


def icon_heart(surface: pygame.Surface, cx: float, cy: float, s: float, color) -> None:
    """Cœur : vies restantes."""
    icons.draw(surface, "heart", cx, cy, s, color)


def icon_wave(surface: pygame.Surface, cx: float, cy: float, s: float, color) -> None:
    """Chevrons : progression des vagues."""
    icons.draw(surface, "chevrons", cx, cy, s, color)


def icons_people(surface: pygame.Surface, cx: float, cy: float, s: float, color) -> None:
    """Deux joueurs : multijoueur."""
    icons.draw(surface, "people", cx, cy, s, color)


def icon_gift(surface: pygame.Surface, cx: float, cy: float, s: float, color) -> None:
    """Cadeau : récompense quotidienne."""
    icons.draw(surface, "gift", cx, cy, s, color)


def icon_chest(surface: pygame.Surface, cx: float, cy: float, s: float, color) -> None:
    """Coffre : armurerie et caisses."""
    icons.draw(surface, "chest", cx, cy, s, color)


def icon_lock(surface: pygame.Surface, cx: float, cy: float, s: float, color) -> None:
    """Cadenas : contenu verrouillé."""
    icons.draw(surface, "lock", cx, cy, s, color)


def bar_texture(fill_ratio: float, color: tuple[int, int, int], bg: tuple[int, int, int],
                width: int, height: int) -> pygame.Surface:
    """Barre pré-rendue (pour les jauges de vie / PV)."""
    surf = pygame.Surface((max(1, width), max(1, height)), pygame.SRCALPHA)
    surf.fill((*bg, 220))
    inner = int((width - 2) * max(0.0, min(1.0, fill_ratio)))
    if inner > 0:
        pygame.draw.rect(surf, color, (1, 1, inner, height - 2))
    pygame.draw.rect(surf, (255, 255, 255, 50), surf.get_rect(), 1)
    return surf


_BACKDROP: pygame.Surface | None = None


def backdrop_surface() -> pygame.Surface:
    """Fond étoilé SIMPLE des écrans hors-jeu, pré-rendu une seule fois.

    Noir profond avec une centaine d'étoiles de trois tailles. Aucun dégradé
    complexe, aucun paysage : juste l'espace. Le bas de l'écran reste sombre pour
    que l'interface soit toujours lisible."""
    global _BACKDROP
    if _BACKDROP is not None:
        return _BACKDROP
    w, h = cfg.LOGICAL_W, cfg.LOGICAL_H
    rng = random.Random(20261122)              # tirage déterministe = aspect stable

    surf = pygame.Surface((w, h))
    surf.fill(cfg.COL["bg_deep"])
    # Étoiles : trois populations (petites, moyennes, quelques brillantes).
    for _ in range(220):
        x = rng.randint(0, w - 1)
        y = rng.randint(0, h - 1)
        surf.set_at((x, y), (rng.randint(90, 150),) * 3)
    for _ in range(70):
        x = rng.randint(0, w - 1)
        y = rng.randint(0, h - 1)
        pygame.draw.circle(surf, (rng.randint(160, 210),) * 3, (x, y), 1)
    for _ in range(14):
        x = rng.randint(0, w - 1)
        y = rng.randint(0, h - 1)
        pygame.draw.circle(surf, (230, 230, 235), (x, y), 2)
    _BACKDROP = surf
    return surf


# =============================================================================
# État de saisie (mode immédiat)
# =============================================================================


class UI(ArmoryMixin, DailyMixin, EventMixin, BattlePassMixin, TrainingMixin,
        RunStatsMixin, BossIntroMixin, MultiplayerMixin):
    def __init__(self, save: SaveData) -> None:
        self.save = save
        self.fonts = Fonts()
        self._armory_init()
        self._event_init()
        self._mp_ui_init()
        self._training_init()
        self.mute_toasts = False
        self.ach_tab = "all"
        # saisie
        self.mouse: tuple[int, int] = (0, 0)
        self.clicked = False
        self.right_clicked = False
        self.wheel = 0
        self.consumed_click = False
        self.actions: list[str] = []
        self._tooltip: tuple[str, tuple[int, int]] | None = None
        self._slider_value = 0.0
        self._active_slider: str | None = None
        self._modal_click: bool | None = None   # clic réel mémorisé sous la modale
        self._menu_scroll: dict[str, int] = {}

        # état propre à l'IHM (pas au jeu)
        self.sel_level = 1
        self.sel_difficulty: Difficulty = Difficulty.NORMAL
        self.sel_infinite = False
        self.sel_daily = False
        self.slide_index = 0                    # diapositive du tutoriel en cours
        self.settings_open = False
        self.toasts: list[list] = []            # [texte, couleur, vie]
        self._sidebar = self._build_sidebar()
        # Zones cliquables du HUD, mémorisées pendant le dessin : le tutoriel y
        # accroche ses repères visuels (aucune constante de mise en page dupliquée).
        self.hud_rects: dict[str, pygame.Rect] = {}

    # ---- construction ------------------------------------------------------
    def _build_sidebar(self) -> pygame.Surface:
        """Fond de la barre latérale : légèrement plus clair que la carte, séparé
        par un filet net. Pré-rendu une fois (aucun coût par frame)."""
        surf = pygame.Surface((SIDEBAR_W, cfg.LOGICAL_H))
        surf.fill(_C_PANEL)
        pygame.draw.line(surf, _C_EDGE, (0, 0), (0, cfg.LOGICAL_H), 2)
        return surf

    # ---- boucle ------------------------------------------------------------
    def begin(self, mouse: tuple[int, int], events: Sequence[pygame.event.Event],
              dt: float = 0.0) -> None:
        self.mouse = mouse
        self.clicked = False
        self.right_clicked = False
        self.wheel = 0
        self.consumed_click = False
        self._tooltip = None
        for ev in events:
            if ev.type == pygame.MOUSEBUTTONDOWN:
                if ev.button == 1:
                    self.clicked = True
                elif ev.button == 3:
                    self.right_clicked = True
            elif ev.type == pygame.MOUSEWHEEL:
                self.wheel += ev.y
        if dt > 0.0:
            alive: list[list] = []
            for toast in self.toasts:
                toast[2] -= dt
                if toast[2] > 0.0:
                    alive.append(toast)
            self.toasts = alive

    def end(self) -> list[str]:
        actions = self.actions
        self.actions = []
        return actions

    net = None                         # NetManager (branché par Game) ; None tant qu'il n'existe pas

    def net_invites(self):
        return list(self.net.invites_in.values()) if self.net is not None else []

    def push_toast(self, text: str, color: tuple[int, int, int] = _C_TEXT, life: float = 2.4) -> None:
        if self.mute_toasts:                  # commande d'un autre joueur : pas de bruit d'interface
            return
        self.toasts.append([text, color, life])
        if len(self.toasts) > 5:
            self.toasts.pop(0)

    # ---- modale de réglages ------------------------------------------------
    def _open_modal(self) -> bool:
        """Capture l'état de la modale et neutralise les clics de la couche de base
        (dessinée en premier) : un clic ne doit jamais toucher deux widgets. L'état réel
        du clic est mémorisé pour être restitué par `_close_modal` : sans cela, la modale
        verrait un clic fantôme hérité du bouton qui vient de l'ouvrir (un curseur
        sauterait « tout seul » à l'ouverture)."""
        modal = self.settings_open
        if modal:
            self._modal_click = self.clicked
            self.clicked = False
        return modal

    def _close_modal(self) -> None:
        """Restaure l'état de clic de la couche de base sous la modale. La modale
        elle-même n'est pas dessinée ici : elle l'est une seule fois, au-dessus de tout,
        par `draw_modal` (sinon un écran composé de plusieurs couches la dessinerait
        plusieurs fois et traiterait chaque clic autant de fois)."""
        if self._modal_click is not None:
            self.clicked = self._modal_click
            self._modal_click = None

    def draw_modal(self, surface: pygame.Surface) -> None:
        """Dessine la modale de réglages si elle est ouverte. À appeler **une seule
        fois** par frame, après l'écran courant : un seul dessin = un seul traitement
        des clics, et la modale reste au-dessus de toutes les couches."""
        if self.settings_open:
            self._draw_settings(surface)

    def _scroll_offset(self, key: str, viewport: pygame.Rect, content_height: int) -> int:
        """Met à jour le défilement vertical d'un écran uniquement sous la souris."""
        max_scroll = max(0, content_height - viewport.height)
        offset = self._menu_scroll.get(key, 0)
        if self.wheel and viewport.collidepoint(self.mouse):
            offset -= self.wheel * 48
        offset = max(0, min(max_scroll, offset))
        self._menu_scroll[key] = offset
        return offset

    @staticmethod
    def _draw_scrollbar(surface: pygame.Surface, viewport: pygame.Rect,
                        content_height: int, offset: int) -> None:
        max_scroll = max(0, content_height - viewport.height)
        if max_scroll <= 0:
            return
        track = pygame.Rect(viewport.right - 8, viewport.top + 4, 4, viewport.height - 8)
        thumb_h = max(24, int(track.height * viewport.height / content_height))
        thumb_y = track.top + round((track.height - thumb_h) * offset / max_scroll)
        pygame.draw.rect(surface, _C_PANEL_HI, track, border_radius=2)
        pygame.draw.rect(surface, _C_ACCENT, (track.x, thumb_y, track.width, thumb_h),
                         border_radius=2)

    # ---- widgets -----------------------------------------------------------
    def _enabled_color(self, color, enabled: bool, hovered: bool) -> tuple[int, int, int]:
        if not enabled:
            return scale_color(color, 0.35)
        return mix_color(color, (255, 255, 255), 0.25) if hovered else color

    def _queue(self, action: str) -> None:
        """Émet une action et synchronise l'état de l'IHM qui en dépend."""
        self.actions.append(action)
        if action == "settings":
            self.settings_open = True
            self._active_slider = None      # aucun glissement hérité d'un écran précédent
        elif action == "settings_close":
            self.settings_open = False
            self._active_slider = None

    def close_settings(self) -> None:
        """Ferme la modale de réglages (raccourci clavier) en abandonnant tout
        glissement en cours. N'émet aucune action : l'appelant sauvegarde s'il y a lieu."""
        self.settings_open = False
        self._active_slider = None

    def _button_state(self, rect: pygame.Rect, label: str, action: str, enabled: bool,
                      color, key: str, tooltip: str | None = None, sub: str = "") -> bool:
        hovered = enabled and rect.collidepoint(self.mouse)
        if hovered:
            if tooltip:
                self._tooltip = (tooltip, self.mouse)
        if hovered and self.clicked:
            self.clicked = False
            self.consumed_click = True
            self._queue(action)
            return True
        return False

    def _unaffordable(self, rect: pygame.Rect, action: str, cost: int, money: int) -> None:
        """Bouton non abordable : le clic est tout de même relayé (sous forme
        d'action) pour que game.py explique le manque, et le survol affiche une
        infobulle discrète. Sans cela, un bouton grisé ne donnerait aucune raison."""
        if not rect.collidepoint(self.mouse):
            return
        if self._tooltip is None:
            self._tooltip = (f"Not enough money: $ {cost} requis, "
                             f"$ {money} available", self.mouse)
        if self.clicked:
            self.clicked = False
            self.consumed_click = True
            self._queue(action)

    def draw_button(self, surface: pygame.Surface, rect: pygame.Rect, label: str,
                    action: str, enabled: bool = True, color=_C_EDGE, key: str = "sm",
                    tooltip: str | None = None, sub: str = "", icon=None,
                    selected: bool = False, icon_color=None) -> None:
        """Dessine un bouton ; le clic est géré par `_button_state` (appelé avant).

        Style : socle plein teinté par la couleur de l'élément, bord net, et barre
        d'accent verticale à gauche lorsque l'option est sélectionnée. Aucun
        double cadre : la sélection se lit par la teinte et la barre.

        `icon` est un callable `(surface, cx, cy, taille, couleur)` : quand il est
        fourni, le texte est décalé pour laisser une gouttière à l'icône (teintée
        par `icon_color`, ou par la couleur du bouton à défaut)."""
        hovered = enabled and rect.collidepoint(self.mouse)
        base = color if enabled else scale_color(color, 0.45)
        if selected:
            fill = mix_color(_C_PANEL, base, 0.26)
            edge = mix_color(base, (255, 255, 255), 0.30)
        elif hovered:
            fill = mix_color(_C_PANEL, base, 0.16)
            edge = mix_color(base, (255, 255, 255), 0.16)
        else:
            fill = _C_PANEL
            edge = base
        draw_panel(surface, rect, fill, edge, 2)
        if selected:
            bar = pygame.Rect(rect.left + 5, rect.top + 7, 3, rect.height - 14)
            pygame.draw.rect(surface, base, bar, border_radius=2)
        elif hovered:
            # Survol : même repère que la sélection, en plus clair (réponse immédiate
            # au passage de la souris, sans jamais confondre survol et sélection).
            bar = pygame.Rect(rect.left + 5, rect.top + 7, 3, rect.height - 14)
            pygame.draw.rect(surface, mix_color(base, (255, 255, 255), 0.4), bar,
                             border_radius=2)
        cx, cy = rect.centerx, rect.centery
        if icon is not None:
            icol = icon_color if icon_color is not None else base
            if not enabled:
                icol = scale_color(icol, 0.5)
            icon(surface, rect.left + 24, cy, 9.0, icol)
        text_x = rect.left + 42 if icon is not None else rect.left + 14
        label_col = _C_TEXT if enabled else _C_MUTE
        if sub:
            # Libellé + sous-titre empilés et centrés verticalement : le bloc est mesuré
            # avant dessin (hauteur réelle des deux polices), donc le sous-titre ne peut
            # jamais recouvrir le libellé, quelle que soit la hauteur du bouton.
            lab_h = self.fonts.get(key).get_height()
            sub_h = self.fonts.get("xs").get_height()
            gap = 2
            top = rect.top + max(4, (rect.height - (lab_h + sub_h + gap)) // 2)
            draw_text(surface, self.fonts, label, (text_x, top), label_col, key, "topleft")
            draw_text(surface, self.fonts, sub, (text_x, top + lab_h + gap), _C_DIM, "xs",
                      "topleft")
        elif icon is not None:
            draw_text(surface, self.fonts, label, (text_x, cy), label_col, key, "midleft")
        else:
            draw_text(surface, self.fonts, label, (cx, cy), label_col, key, "center")

    def slider(self, surface: pygame.Surface, rect: pygame.Rect, value: float,
               action: str, label: str = "") -> float | None:
        """Curseur horizontal. Renvoie la nouvelle valeur (0..1) si le joueur vient de la
        modifier, sinon ``None``.

        Le glissement n'est amorcé que par un **vrai clic** sur le curseur (jamais par
        l'état global de la souris), puis suivi tant que le bouton reste enfoncé : aucune
        action ne peut donc se déclencher sans interaction réelle."""
        grabbed = False
        if self.clicked and rect.collidepoint(self.mouse):
            self.clicked = False                       # un clic ne touche qu'un widget
            self.consumed_click = True
            self._active_slider = action
            grabbed = True

        # Ne touche jamais au glissement d'un autre curseur : les trois se dessinent
        # dans la même boucle et partagent donc l'état `_active_slider`.
        dragging = False
        if self._active_slider == action:
            dragging = grabbed or pygame.mouse.get_pressed()[0]
            if not dragging:
                self._active_slider = None            # bouton relâché : fin du glissement
        if dragging:
            self._slider_value = max(0.0, min(1.0, (self.mouse[0] - rect.left)
                                          / max(1, rect.width)))
            self.consumed_click = True

        shown = self._slider_value if dragging else max(0.0, min(1.0, value))
        track = pygame.Rect(rect.left, rect.centery - 4, rect.width, 8)
        pygame.draw.rect(surface, cfg.COL["bg_deep"], track, border_radius=4)
        pygame.draw.rect(surface, _C_EDGE, track, 1, border_radius=4)
        fill_w = int(rect.width * shown)
        if fill_w > 0:
            pygame.draw.rect(surface, _C_ACCENT,
                             pygame.Rect(rect.left, rect.centery - 4, fill_w, 8), border_radius=4)
        knob_x = rect.left + fill_w
        pygame.draw.circle(surface, cfg.COL["bg_deep"], (knob_x, rect.centery), 8)
        pygame.draw.circle(surface, _C_TEXT, (knob_x, rect.centery), 7)
        if label:
            draw_text(surface, self.fonts, label, (rect.left, rect.top - 6), _C_DIM, "xs",
                      "bottomleft")
        draw_text_mono(surface, self.fonts, f"{int(shown * 100)}%", (rect.right, rect.top - 6),
                       _C_TEXT, "xs", "bottomright")
        return self._slider_value if dragging else None

    def toggle(self, surface: pygame.Surface, rect: pygame.Rect, value: bool, action: str,
               label: str) -> None:
        hovered = rect.collidepoint(self.mouse)
        edge = mix_color(_C_EDGE, (255, 255, 255), 0.22) if hovered else _C_EDGE
        draw_panel(surface, rect, _C_PANEL, edge, 2)
        box = pygame.Rect(rect.left + 10, rect.centery - 9, 18, 18)
        pygame.draw.rect(surface, _C_GOOD if value else cfg.COL["bg_deep"], box, border_radius=4)
        pygame.draw.rect(surface, _C_EDGE if not value else mix_color(_C_GOOD, (0, 0, 0), 0.3),
                         box, 1, border_radius=4)
        if value:
            pygame.draw.lines(surface, cfg.COL["bg_deep"], False,
                              [(box.left + 4, box.centery), (box.centerx, box.bottom - 5),
                               (box.right - 4, box.top + 5)], 2)
        draw_text(surface, self.fonts, label, (box.right + 12, rect.centery), _C_TEXT, "sm",
                  "midleft")
        if hovered and self.clicked:
            self.clicked = False
            self.consumed_click = True
            self._queue(action)

    # =========================================================================
    # MENU PRINCIPAL
    # =========================================================================
    def draw_main_menu(self, surface: pygame.Surface) -> None:
        self._open_modal()
        self._draw_backdrop(surface)
        cx = cfg.LOGICAL_W // 2
        self.draw_menu_ambient(surface)
        hero = pygame.Rect(cx - 280, 40, 560, 628)
        draw_panel(surface, hero, _C_PANEL, _C_EDGE, 2, radius=14)
        pygame.draw.rect(surface, _C_ACCENT,
                         (hero.left + 14, hero.top + 1, hero.width - 28, 3), border_radius=2)
        mark = logo.logo_surface()
        surface.blit(mark, (cx - mark.get_width() // 2, 96 - mark.get_height() // 2))
        draw_accent_rule(surface, cx - 220, cx + 220, 139)
        pt = cfg.ACHIEVEMENT_BY_ID.get(self.save.profile_title)
        if pt is not None and pt.title:
            draw_text(surface, self.fonts, pt.title, (cx, 155), _C_GOLD, "xs", "center")
        draw_text_mono(surface, self.fonts,
                       f"LEVEL {self.save.player_level}   ·   {self.save.total_stars()} STARS   ·   "
                       f"{self.save.points_available} TALENT POINTS",
                       (cx, 176), _C_DIM, "xs", "center")

        # Lancer une partie prend toute la largeur de la colonne.
        content_left, content_width = cx - 250, 500
        r = pygame.Rect(content_left, 198, content_width, 54)
        self._button_state(r, "Play", "play", True, _C_ACCENT, "md")
        self.draw_button(surface, r, "Play", "play", True, _C_ACCENT, "md",
                         icon=icon_play, icon_color=_C_ACCENT)
        # Multijoueur et entraînement sont deux accès secondaires de même importance.
        secondary_w, secondary_gap = 244, 12
        mr = pygame.Rect(content_left, 264, secondary_w, 48)
        pend = sum(1 for i in self.net_invites() if i.status == "pending")
        msub = f"{pend} invitation(s)" if pend else "co-op 2-4"
        mcol = _C_GOLD if pend else _C_EDGE
        self._button_state(mr, "Multiplayer", "multiplayer", True, mcol, "sm", None, msub)
        self.draw_button(surface, mr, "Multiplayer", "multiplayer", True, mcol, "sm", None, msub,
                         icon=icons_people, icon_color=mcol)
        tr = pygame.Rect(content_left + secondary_w + secondary_gap, 264, secondary_w, 48)
        self._button_state(tr, "Training", "training", True, _C_EDGE, "sm")
        self.draw_button(surface, tr, "Training", "training", True, _C_EDGE, "sm",
                         icon=icon_codex, icon_color=_C_ACCENT_ALT)

        # Consultation : titres et icônes suffisent ici ; les compteurs restent dans leurs pages.
        self._section_label(surface, "EXPLORE", content_left, 328, content_width)
        cards = [
            ("Talents", "talents", icon_talent, _C_GOLD),
            ("Bestiary", "bestiary", icon_book, cfg.DAMAGE_COLORS[DamageType.ICE]),
            ("Tower codex", "codex", icon_codex, _C_ACCENT),
            ("Achievements", "achievements", icon_trophy, _C_GOLD),
        ]
        cw, ch, g = 244, 50, 12
        gx0 = content_left
        for i, (label, action, ico, icol) in enumerate(cards):
            col, row = i % 2, i // 2
            cr = pygame.Rect(gx0 + col * (cw + g), 348 + row * (ch + 8), cw, ch)
            self._button_state(cr, label, action, True, _C_EDGE, "sm")
            self.draw_button(surface, cr, label, action, True, _C_EDGE, "sm",
                             icon=ico, icon_color=icol)
        # Récompenses et collection : accès compacts, mis en évidence seulement si quelque chose attend.
        self._section_label(surface, "REWARDS & COLLECTION", content_left, 474, content_width)
        service_y, tile_w, tile_gap = 494, 158, 13
        tile_x = content_left
        ar = pygame.Rect(tile_x, service_y, tile_w, 46)
        self._button_state(ar, "Armory", "armory", True, _C_EDGE, "sm")
        self.draw_button(surface, ar, "Armory", "armory", True, _C_EDGE, "sm",
                         icon=icon_chest, icon_color=_C_GOLD)
        dr = pygame.Rect(tile_x + tile_w + tile_gap, service_y, tile_w, 46)
        ready = self.save.login.can_claim(gameclock.today())
        self._button_state(dr, "Daily reward", "daily", True,
                           _C_GOLD if ready else _C_EDGE, "sm")
        self.draw_button(surface, dr, "Daily reward", "daily", True,
                         _C_GOLD if ready else _C_EDGE, "sm",
                         icon=icon_gift, icon_color=_C_GOLD if ready else _C_DIM)
        bp_x = tile_x + 2 * (tile_w + tile_gap)
        bp_tiers = battle_pass.tiers_for_season(self.save.battle_pass_season)
        bp_ready = any(t.tier not in self.save.battle_pass_claimed
                       and self.save.battle_pass_xp >= t.xp for t in bp_tiers)
        bp = pygame.Rect(bp_x, service_y, tile_w, 46)
        self._button_state(bp, "Battle pass", "battle_pass", True,
                           _C_GOLD if bp_ready else _C_EDGE, "sm")
        self.draw_button(surface, bp, "Battle pass", "battle_pass", True,
                         _C_GOLD if bp_ready else _C_EDGE, "sm",
                         icon=icon_gift, icon_color=_C_GOLD)

        self._section_label(surface, "MORE", content_left, 552, content_width)
        sys_items = [("Tutorial", "tutorial"), ("Settings", "settings"), ("Quit", "quit")]
        sw, sg = 158, 13
        sx0 = cx - (len(sys_items) * sw + (len(sys_items) - 1) * sg) // 2
        for i, (label, action) in enumerate(sys_items):
            cr = pygame.Rect(sx0 + i * (sw + sg), 572, sw, 36)
            self._button_state(cr, label, action, True, _C_EDGE, "sm", None, "")
            self.draw_button(surface, cr, label, action, True, _C_EDGE, "sm", None, "")
        # Le bandeau contient un titre et un compte à rebours : lui laisser assez de
        # hauteur évite que la seconde ligne soit rognée en bas du menu.
        self.draw_event_banner(surface, pygame.Rect(content_left, 612, content_width, 48))
        self._draw_toasts(surface, in_game=False)
        self._close_modal()

    def _draw_backdrop(self, surface: pygame.Surface) -> None:
        """Fond des écrans hors-jeu : fond étoilé simple, puis cadre discret aux coins."""
        surface.blit(backdrop_surface(), (0, 0))
        m, ln = 10, 28
        col = mix_color(cfg.COL["bg"], _C_GOLD, 0.40)
        for ax, ay, dx, dy in ((m, m, 1, 1), (cfg.LOGICAL_W - m, m, -1, 1),
                               (m, cfg.LOGICAL_H - m, 1, -1),
                               (cfg.LOGICAL_W - m, cfg.LOGICAL_H - m, -1, -1)):
            pygame.draw.line(surface, col, (ax, ay), (ax + dx * ln, ay), 2)
            pygame.draw.line(surface, col, (ax, ay), (ax, ay + dy * ln), 2)

    def _screen_header(self, surface: pygame.Surface, title: str, subtitle: str = "") -> None:
        """En-tête commun des écrans hors-jeu : titre display + filet d'accent.

        Une seule grille verticale pour tous les écrans (titre, filet, sous-titre),
        ce qui garantit une hiérarchie identique d'un écran à l'autre."""
        cx = cfg.LOGICAL_W // 2
        # Bandeau d'en-tête : titre et sous-titre sont posés sur une zone dédiée plutôt
        # qu'à nu sur le fond. Tous les écrans hors-jeu partagent cette même assise.
        band = pygame.Rect(0, 0, cfg.LOGICAL_W, 84)
        pygame.draw.rect(surface, mix_color(cfg.COL["bg"], _C_PANEL, 0.72), band)
        pygame.draw.line(surface, _C_EDGE, (0, band.bottom), (band.right, band.bottom), 2)
        draw_text_glow(surface, self.fonts, title, (cx, 32), _C_TEXT, "lg", "center")
        draw_accent_rule(surface, cx - 200, cx + 200, 58, _C_ACCENT)
        if subtitle:
            draw_text(surface, self.fonts, subtitle, (cx, 72), _C_DIM, "xs", "center")

    # =========================================================================
    # SÉLECTION DE NIVEAU
    # =========================================================================
    def draw_level_select(self, surface: pygame.Surface) -> None:
        self._open_modal()
        self._draw_backdrop(surface)
        self._screen_header(surface, "LEVEL SELECT")

        # La difficulté choisie doit toujours être débloquée (sécurité après chargement).
        if not self.save.is_difficulty_unlocked(self.sel_difficulty):
            self.sel_difficulty = Difficulty.NORMAL

        card_w, card_h = 226, 156
        gap = 14
        total = cfg.TOTAL_LEVELS
        cols = min(total, 5)                    # au-delà de 5 cartes : plusieurs rangées
        rows = (total + cols - 1) // cols
        row_w = cols * card_w + (cols - 1) * gap
        x0 = (cfg.LOGICAL_W - row_w) // 2
        top = 96
        for i, lmod in enumerate(cfg.LEVEL_MODS):
            r, c = divmod(i, cols)
            in_row = total - cols * (rows - 1) if r == rows - 1 else cols
            rx = (cfg.LOGICAL_W - (in_row * card_w + (in_row - 1) * gap)) // 2
            lp = self.save.levels.get(lmod.id)
            unlocked = bool(lp and lp.unlocked)
            rect = pygame.Rect(rx + c * (card_w + gap), top + r * (card_h + gap),
                               card_w, card_h)
            selected = (self.sel_level == lmod.id)
            edge = _C_GOLD if selected else _C_EDGE
            fill = mix_color(_C_PANEL, _C_GOLD, 0.10) if selected else _C_PANEL
            draw_panel(surface, rect, fill, edge, 3 if selected else 2,
                       alpha=255 if unlocked else 170)
            if selected:                            # même repère que les boutons : barre nette
                pygame.draw.rect(surface, _C_GOLD,
                                 (rect.left + 5, rect.top + 9, 3, rect.height - 18),
                                 border_radius=2)
            # Pastille numérotée puis nom : l'identité du niveau se lit avant tout.
            badge_col = edge if unlocked else scale_color(edge, 0.7)
            num = pygame.Rect(rect.left + 12, rect.top + 12, 26, 26)
            pygame.draw.rect(surface, mix_color(fill, badge_col, 0.35), num, border_radius=7)
            pygame.draw.rect(surface, badge_col, num, 2, border_radius=7)
            draw_text_mono(surface, self.fonts, f"{lmod.id}", num.center,
                           _C_TEXT if unlocked else _C_MUTE, "sm", "center")
            # Niveau terminé : liseré vert en tête de carte + coche au coin droit.
            # Le nom est tronqué si nécessaire : il ne peut jamais passer sous la coche.
            completed = bool(lp and lp.completed)
            if unlocked and completed:
                pygame.draw.rect(surface, _C_GOOD,
                                 (rect.left + 8, rect.top + 4, rect.width - 16, 3),
                                 border_radius=2)
            name_x = num.right + 10
            name_room = rect.right - 12 - name_x - (26 if (unlocked and completed) else 0)
            name = lmod.name
            if text_surface(self.fonts, name, "md", _C_TEXT).get_width() > name_room:
                while name and text_surface(self.fonts, name + "..", "md",
                                            _C_TEXT).get_width() > name_room:
                    name = name[:-1]
                name = name.rstrip() + ".."
            draw_text(surface, self.fonts, name, (name_x, num.centery),
                      _C_TEXT if unlocked else _C_DIM, "md", "midleft")
            if unlocked and completed:
                ckc = (rect.right - 24, num.centery)
                pygame.draw.circle(surface, mix_color(_C_PANEL, _C_GOOD, 0.25), ckc, 10)
                pygame.draw.circle(surface, _C_GOOD, ckc, 10, 2)
                pygame.draw.lines(surface, _C_GOOD, False,
                                  [(ckc[0] - 4, ckc[1]), (ckc[0] - 1, ckc[1] + 3),
                                   (ckc[0] + 4, ckc[1] - 3)], 2)
            self._wrap_text(surface, lmod.subtitle,
                            pygame.Rect(rect.left + 12, rect.top + 44, rect.width - 24, 0),
                            rect.top + 44, _C_DIM, "xs")
            if unlocked:
                draw_stars(surface, rect.centerx, rect.bottom - 54, lp.stars if lp else 0, 10)
                yb = rect.bottom - 34
                if lp and lp.best_score:
                    draw_text_mono(surface, self.fonts, f"best {lp.best_score}",
                                   (rect.centerx, yb), _C_DIM, "xs", "midtop")
                if lp and lp.best_infinite_wave:
                    draw_text_mono(surface, self.fonts, f"infinite w{lp.best_infinite_wave}",
                                   (rect.centerx, rect.bottom - 14), _C_ACCENT_ALT, "xs",
                                   "midtop")
            else:
                label = "LOCKED"
                tw = text_surface(self.fonts, label, "sm", _C_DIM).get_width()
                icon_lock(surface, rect.centerx - tw // 2 - 13, rect.bottom - 22, 7, _C_DIM)
                draw_text(surface, self.fonts, label, (rect.centerx + 7, rect.bottom - 22),
                          _C_DIM, "sm", "center")
            if unlocked and rect.collidepoint(self.mouse) and self.clicked:
                self.clicked = False
                self.consumed_click = True
                self.sel_level = lmod.id
                self.sel_infinite = False       # l'infini est propre au niveau choisi
                self._queue(f"level:{lmod.id}")

        # Difficulté : les difficultés verrouillées restent lisibles mais inertes,
        # avec leur condition de déblocage affichée directement sur le bouton.
        y = top + rows * card_h + (rows - 1) * gap + 20
        draw_text(surface, self.fonts, "Difficulty", (x0, y), _C_DIM, "sm", "topleft")
        bx = x0 + 100
        for d in Difficulty:
            ddef = cfg.DIFFICULTIES[d]
            unlocked_d = self.save.is_difficulty_unlocked(d)
            need = self.save.difficulty_unlock_requirement(d)
            sel = (self.sel_difficulty == d) and unlocked_d
            r = pygame.Rect(bx, y - 6, 148, 44)
            tip = (f"{ddef.name}: HP x{ddef.hp_mult}, lives {ddef.start_lives}, "
                   f"XP x{ddef.xp_mult}")
            if not unlocked_d and need is not None:
                tip += f"\nLocked: finish a run on {cfg.DIFFICULTIES[need].name}."
            if self._button_state(r, ddef.name, f"difficulty:{d.value}", unlocked_d,
                                  ddef.color, "sm", tip, ""):
                self.sel_difficulty = d
            if not unlocked_d and r.collidepoint(self.mouse) and self._tooltip is None:
                self._tooltip = (tip, self.mouse)
            self._draw_difficulty_button(surface, r, d, ddef, unlocked_d, sel, need)
            bx += 152

        # Infini
        unlocked_inf = self.save.is_infinite_unlocked(self.sel_level)
        ir = pygame.Rect(x0, y + 46, 300, 34)
        label = "Infinite mode" + ("" if unlocked_inf else " (locked)")
        if self._button_state(ir, label, "infinite_toggle", unlocked_inf, _C_ACCENT_ALT, "sm",
                              "Chain waves beyond 30. Local leaderboard per level.",
                              ""):
            self.sel_infinite = not self.sel_infinite
        self.draw_button(surface, ir, label, "infinite_toggle", unlocked_inf,
                         _C_ACCENT_ALT, "sm", None, "", selected=self.sel_infinite)

        # Défi quotidien : deux modificateurs tirés pour tout le monde chaque jour.
        daily_mods = cfg.daily_mods_for(gameclock.today())
        dr = pygame.Rect(x0 + 310, y + 46, 330, 34)
        dlabel = "Daily challenge: " + " + ".join(m.name for m in daily_mods)
        dtip = "\n".join(f"{m.name} : {m.desc}" for m in daily_mods) + \
            "\nDaily modifiers applied to the run (XP bonus included)."
        if self._button_state(dr, dlabel, "daily_toggle", True, _C_GOLD, "xs", dtip, ""):
            self.sel_daily = not self.sel_daily
        self.draw_button(surface, dr, dlabel, "daily_toggle", True, _C_GOLD, "xs", None, "",
                         selected=self.sel_daily)

        # Fantômes du niveau : traces rejouables en défi asynchrone.
        ghosts = self.save.ghosts_for(self.sel_level)
        gr = pygame.Rect(x0, y + 88, 640, 34 + 20 * max(1, min(3, len(ghosts))))
        draw_panel(surface, gr, _C_PANEL, _C_EDGE, 2)
        draw_text(surface, self.fonts, f"Level ghosts {self.sel_level}",
                  (gr.left + 10, gr.top + 8), _C_ACCENT_ALT, "xs", "topleft")
        if not ghosts:
            draw_text(surface, self.fonts, "no trace - finish a run to create one",
                      (gr.left + 12, gr.top + 28), _C_DIM, "xs", "topleft")
        for gi, g in enumerate(ghosts[:3]):
            row = pygame.Rect(gr.left + 8, gr.top + 24 + gi * 20, gr.width - 16, 18)
            hovered = row.collidepoint(self.mouse)
            tag = f"#{gi + 1}  v{g.waves_cleared:<3} {g.score:>6} pts  {g.kills} kills  " \
                  f"{cfg.DIFFICULTIES[Difficulty(g.difficulty)].name}" + \
                  ("  [infinite]" if g.infinite else "")
            draw_text_mono(surface, self.fonts, tag, (row.left + 4, row.centery),
                           _C_TEXT if hovered else _C_DIM, "xs", "midleft")
            if hovered:
                if self._tooltip is None:
                    self._tooltip = ("Replay this trace: same seed, same level.\n"
                                     "Challenge: beat the ghost.", self.mouse)
                if self.clicked:
                    self.clicked = False
                    self.consumed_click = True
                    self._queue(f"ghost:{gi}")

        # Aperçu de la difficulté + classement
        ddef = cfg.DIFFICULTIES[self.sel_difficulty]
        info = pygame.Rect(cfg.LOGICAL_W - x0 - 300, y - 8, 300, 210)
        draw_panel(surface, info, _C_PANEL, _C_EDGE, 2)
        draw_text(surface, self.fonts, f"{ddef.name}", (info.left + 12, info.top + 10),
                  ddef.color, "md", "topleft")
        draw_accent_rule(surface, info.left + 12, info.right - 12, info.top + 38, ddef.color, 1)
        lines = [
            f"Enemy HP     x{ddef.hp_mult:.2f}",
            f"Speed        x{ddef.speed_mult:.2f}",
            f"Rewards      x{ddef.reward_mult:.2f}",
            f"Money        {ddef.start_money}",
            f"Lives        {ddef.start_lives}",
            f"XP           x{ddef.xp_mult:.2f}",
        ]
        yy = info.top + 48
        for ln in lines:
            draw_text_mono(surface, self.fonts, ln, (info.left + 12, yy), _C_DIM, "xs", "topleft")
            yy += 18
        if unlocked_inf:
            draw_text(surface, self.fonts, "Infinite leaderboard", (info.left + 12, yy + 6),
                      _C_ACCENT_ALT, "sm", "topleft")
            yy += 26
            rows = self.save.leaderboard_for(self.sel_level)
            if not rows:
                draw_text(surface, self.fonts, "no score", (info.left + 12, yy), _C_DIM,
                          "xs", "topleft")
            for rank, e in enumerate(rows[:5], start=1):
                draw_text_mono(surface, self.fonts,
                               f"{rank}. v{e.wave:<3} {e.score:>6}  {e.difficulty[:4]}",
                               (info.left + 12, yy), _C_DIM, "xs", "topleft")
                yy += 16

        # Boutons bas
        # Le bouton de lancement n'est actif que si le niveau sélectionné est
        # réellement débloqué : impossible de démarrer un niveau verrouillé.
        can_start = self.save.is_level_unlocked(self.sel_level)
        start_action = (f"start:{self.sel_level}:{self.sel_difficulty.value}:"
                        f"{1 if self.sel_infinite else 0}:{1 if self.sel_daily else 0}")
        start_rect = pygame.Rect(cfg.LOGICAL_W // 2 - 130, cfg.LOGICAL_H - 74, 260, 50)
        start_sub = (f"{cfg.LEVEL_MODS[self.sel_level - 1].name} - "
                     f"{cfg.DIFFICULTIES[self.sel_difficulty].name}"
                     + (" - infinite" if self.sel_infinite else "")
                     + (" - daily challenge" if self.sel_daily else ""))
        if can_start:
            self._button_state(start_rect, "START", start_action, True, _C_GOOD, "md",
                               None, "")
        self.draw_button(surface, start_rect, "START", start_action, can_start, _C_GOOD,
                         "md", None, start_sub)
        back = pygame.Rect(x0, cfg.LOGICAL_H - 74, 160, 40)
        self._button_state(back, "Back", "back", True, _C_EDGE, "sm", None, "")
        self.draw_button(surface, back, "Back", "back", True, _C_EDGE, "sm", None, "")

        self._draw_toasts(surface, in_game=False)
        self._close_modal()

    def _draw_difficulty_button(self, surface: pygame.Surface, rect: pygame.Rect, d: Difficulty,
                                ddef, unlocked: bool, selected: bool, need) -> None:
        """Bouton de difficulté : sélection, survol et verrouillage lisibles d'un coup d'œil."""
        base = ddef.color
        hovered = unlocked and rect.collidepoint(self.mouse)
        if not unlocked:
            fill, edge = _C_PANEL, scale_color(base, 0.35)
        elif selected:
            fill, edge = mix_color(_C_PANEL, base, 0.26), mix_color(base, (255, 255, 255), 0.30)
        elif hovered:
            fill, edge = mix_color(_C_PANEL, base, 0.16), mix_color(base, (255, 255, 255), 0.16)
        else:
            fill, edge = _C_PANEL, base
        draw_panel(surface, rect, fill, edge, 2)
        if selected:
            pygame.draw.rect(surface, base, (rect.left + 5, rect.top + 7, 3, rect.height - 14),
                             border_radius=2)
        if unlocked:
            draw_text(surface, self.fonts, ddef.name, (rect.centerx, rect.centery), _C_TEXT,
                      "sm", "center")
            return
        # Verrouillé : nom puis condition empilés, hauteur mesurée → jamais superposés
        # sur un bouton court. Le cadenas est placé à gauche, hors de la colonne de texte.
        name_h = self.fonts.get("sm").get_height()
        cond_h = self.fonts.get("xs").get_height()
        gap = 2
        top = rect.top + max(3, (rect.height - (name_h + cond_h + gap)) // 2)
        cond = f"{cfg.DIFFICULTIES[need].name} required" if need is not None else "locked"
        room = pygame.Rect(rect.left + 26, rect.top, rect.width - 34, rect.height)
        draw_text(surface, self.fonts, ddef.name, (room.centerx, top), _C_MUTE, "sm", "midtop")
        draw_text(surface, self.fonts, cond, (room.centerx, top + name_h + gap), _C_DIM,
                  "xs", "midtop")
        self._lock_glyph(surface, (rect.left + 14, rect.centery))

    def _lock_glyph(self, surface: pygame.Surface, center: tuple[float, float],
                    color=_C_DIM) -> None:
        """Cadenas pixel-art : signal de verrouillage."""
        icons.draw(surface, "lock", center[0], center[1], 8.0, color)

    # =========================================================================
    # TALENTS
    # =========================================================================
    def draw_talents(self, surface: pygame.Surface) -> None:
        self._open_modal()
        self._draw_backdrop(surface)
        self._screen_header(surface, "TALENT TREE",
                            f"Level {self.save.player_level}   -   points available: "
                            f"{self.save.points_available}")

        branches = list(cfg.TalentBranch)
        col_w = cfg.LOGICAL_W // len(branches)
        row_counts = {
            branch: sum(1 for tdef in cfg.TALENTS.values() if tdef.branch == branch)
            for branch in branches
        }
        content_height = max(row_counts.values(), default=0) * 100
        viewport = pygame.Rect(8, 138, cfg.LOGICAL_W - 16, cfg.LOGICAL_H - 216)
        scroll = self._scroll_offset("talents", viewport, content_height)
        previous_clip = surface.get_clip()
        surface.set_clip(viewport)
        for bi, branch in enumerate(branches):
            x = bi * col_w
            head = self._branch_color(branch)
            draw_text(surface, self.fonts, self._branch_name(branch), (x + col_w // 2, 104),
                      head, "md", "center")
            draw_accent_rule(surface, x + 40, x + col_w - 40, 126, head, 2)
            y = 142 - scroll
            for tdef in cfg.TALENTS.values():
                if tdef.branch != branch:
                    continue
                rect = pygame.Rect(x + 16, y, col_w - 32, 92)
                self._draw_talent_card(surface, rect, tdef, viewport)
                y += 100
        surface.set_clip(previous_clip)
        self._draw_scrollbar(surface, viewport, content_height, scroll)
        back = pygame.Rect(24, cfg.LOGICAL_H - 62, 160, 40)
        self._button_state(back, "Back", "back", True, _C_EDGE, "sm", None, "")
        self.draw_button(surface, back, "Back", "back", True, _C_EDGE, "sm", None, "")
        rst = pygame.Rect(cfg.LOGICAL_W - 264, cfg.LOGICAL_H - 62, 240, 40)
        can_reset = bool(self.save.talents)
        self._button_state(rst, "Reset (free)", "talents_reset", can_reset, _C_BAD,
                           "xs", "Refunds all invested points.", "")
        self.draw_button(surface, rst, "Reset (free)", "talents_reset", can_reset,
                         _C_BAD, "xs", None, "")
        self._draw_toasts(surface, in_game=False)
        self._close_modal()

    def _branch_color(self, branch) -> tuple[int, int, int]:
        return {cfg.TalentBranch.ECONOMY: _C_GOLD,
                cfg.TalentBranch.OFFENSE: cfg.DAMAGE_COLORS[DamageType.FIRE],
                cfg.TalentBranch.UTILITY: _C_ACCENT}.get(branch, _C_TEXT)

    def _branch_name(self, branch) -> str:
        return {cfg.TalentBranch.ECONOMY: "ECONOMY", cfg.TalentBranch.OFFENSE: "OFFENSE",
                cfg.TalentBranch.UTILITY: "UTILITY"}.get(branch, "?")

    def _draw_talent_card(self, surface: pygame.Surface, rect: pygame.Rect, tdef,
                          clip_rect: pygame.Rect | None = None) -> None:
        rank = self.save.talents.get(tdef.id, 0)
        maxed = rank >= tdef.max_rank
        can = cfg.talent_can_buy(self.save.talents, tdef.id, self.save.points_available)
        edge = scale_color(self._branch_color(tdef.branch), 0.5)
        if maxed:
            edge = _C_GOOD
        elif can:
            edge = mix_color(edge, (255, 255, 255), 0.3)
        draw_panel(surface, rect, _C_PANEL, edge, 2)
        draw_text(surface, self.fonts, tdef.name, (rect.left + 12, rect.top + 10), _C_TEXT,
                  "sm", "topleft")
        rank_col = _C_GOOD if maxed else (_C_ACCENT if can else _C_DIM)
        draw_text_mono(surface, self.fonts, f"{rank}/{tdef.max_rank}",
                       (rect.right - 12, rect.top + 10), rank_col, "sm", "topright")
        self._wrap_text(surface, tdef.desc, rect.inflate(-24, 0), rect.top + 34, _C_DIM, "xs", 13)
        if tdef.requires and rank <= 0:
            req = cfg.TALENTS[tdef.requires[0]]
            draw_text(surface, self.fonts, f"requires {req.name} {tdef.requires[1]}",
                      (rect.left + 12, rect.bottom - 10), _C_BAD, "xs", "bottomleft")
        if maxed:
            draw_text(surface, self.fonts, "MAX", (rect.right - 12, rect.bottom - 10), _C_GOOD,
                      "xs", "bottomright")
        hit_rect = rect if clip_rect is None else rect.clip(clip_rect)
        hovered = hit_rect.width > 0 and hit_rect.height > 0 \
            and hit_rect.collidepoint(self.mouse)
        if hovered and self.clicked and not maxed:
            self.clicked = False
            self.consumed_click = True
            self._queue(f"talent:{tdef.id}")
        if hovered and self._tooltip is None:
            self._tooltip = (f"{tdef.desc}  ({int(tdef.per_rank * 100)}% / rank, cost "
                             f"{tdef.cost} pt)", self.mouse)

    # =========================================================================
    # BESTIAIRE
    # =========================================================================
    def draw_bestiary(self, surface: pygame.Surface) -> None:
        self._open_modal()
        self._draw_backdrop(surface)
        bosses = sum(1 for e in cfg.ENEMIES.values() if e.is_boss)
        self._screen_header(surface, "BESTIARY",
                            f"{len(cfg.ENEMIES)} enemies - {bosses} boss | "
                            "P physical, F fire, I ice, E electric, X poison | "
                            "x0.5 resistant, x1.5 vulnerable")

        kinds = list(cfg.ENEMIES)
        cols = 4
        card_w, card_h, gap = 296, 140, 10
        row_w = cols * card_w + (cols - 1) * gap
        x0 = (cfg.LOGICAL_W - row_w) // 2
        top = 90
        rows = (len(kinds) + cols - 1) // cols
        content_height = rows * (card_h + gap)
        viewport = pygame.Rect(8, 86, cfg.LOGICAL_W - 16, cfg.LOGICAL_H - 154)
        scroll = self._scroll_offset("bestiary", viewport, content_height)
        previous_clip = surface.get_clip()
        surface.set_clip(viewport)
        for i, kind in enumerate(kinds):
            r, c = divmod(i, cols)
            rect = pygame.Rect(x0 + c * (card_w + gap), top + r * (card_h + gap) - scroll,
                               card_w, card_h)
            self._draw_bestiary_card(surface, rect, cfg.ENEMIES[kind], viewport)
        surface.set_clip(previous_clip)
        self._draw_scrollbar(surface, viewport, content_height, scroll)

        back = pygame.Rect(24, cfg.LOGICAL_H - 58, 160, 40)
        self._button_state(back, "Back", "back", True, _C_EDGE, "sm", None, "")
        self.draw_button(surface, back, "Back", "back", True, _C_EDGE, "sm", None, "")
        self._draw_toasts(surface, in_game=False)
        self._close_modal()

    def _enemy_role(self, edef) -> tuple[str, tuple[int, int, int]]:
        """Badge de catégorie : identifie le rôle d'un ennemi d'un coup d'œil.

        L'ordre des tests compte : un boss volant reste « BOSS », un invoqueur
        furtif reste « FURTIF », etc."""
        if edef.is_boss:
            return "BOSS", _C_BAD
        if edef.invisible:
            return "STEALTH", cfg.DAMAGE_COLORS[DamageType.ELECTRIC]
        if edef.flying:
            return "FLYING", cfg.DAMAGE_COLORS[DamageType.ICE]
        if edef.split_kind is not None or edef.summon_kind is not None:
            return "SUMMONER", _C_GOLD
        if (edef.protect_radius > 0.0 or edef.heal_radius > 0.0 or edef.haste_radius > 0.0):
            return "SUPPORT", _C_GOOD
        if edef.blink_interval > 0.0:
            return "BLINKER", (215, 130, 255)
        if edef.armor >= 6:
            return "ARMORED", (198, 210, 236)
        if edef.regen > 0:
            return "REGEN", _C_GOOD
        if edef.radius <= 6:
            return "SWARM", (255, 150, 150)
        return "STANDARD", _C_ACCENT

    def _draw_bestiary_card(self, surface: pygame.Surface, rect: pygame.Rect, edef,
                            clip_rect: pygame.Rect | None = None) -> None:
        color = edef.color
        role, role_col = self._enemy_role(edef)
        edge = role_col if edef.is_boss else scale_color(color, 0.75)
        draw_panel(surface, rect, _C_PANEL, edge, 3 if edef.is_boss else 2)
        # Rail de couleur à gauche : même repère que la silhouette sur le terrain.
        pygame.draw.rect(surface, role_col, (rect.left + 5, rect.top + 8, 3, rect.height - 16),
                         border_radius=2)
        # Silhouette : sprite PNG de l'ennemi (même rendu qu'en jeu).
        cx, cy = rect.left + 34, rect.top + 40
        er = max(13.0, min(22.0, edef.radius * 1.5))
        esheet = cfg.ENEMY_SHEET.get(edef.kind, "mobs")
        esprite = sprites.sprite(esheet, edef.kind.value,
                                 sprites.fit_size(esheet, edef.kind.value, er, 1.0))
        if esprite is not None:
            sprites.blit_center(surface, esprite, cx, cy)
        else:
            pygame.draw.circle(surface, color, (int(cx), int(cy)), 16)
            pygame.draw.circle(surface, scale_color(color, 0.6), (int(cx), int(cy)), 16, 2)
        # Badge de rôle (haut droit) et nom.
        draw_text(surface, self.fonts, role, (rect.right - 12, rect.top + 10), role_col, "xs",
                  "topright")
        draw_text(surface, self.fonts, edef.name, (rect.left + 58, rect.top + 10), _C_TEXT,
                  "sm", "topleft")
        draw_text_mono(surface, self.fonts, f"HP {edef.hp:g}   SPD {edef.speed:g}",
                       (rect.left + 58, rect.top + 30), _C_DIM, "xs", "topleft")
        draw_text_mono(surface, self.fonts,
                       f"ARM {edef.armor:g}   GOLD {edef.reward}   -{edef.life_penalty:g} life",
                       (rect.left + 58, rect.top + 45), _C_DIM, "xs", "topleft")
        # Résistances : une lettre par type de dégâts, colorée selon le multiplicateur
        # (vert = exploitable, bleu = résistant).
        letters = {DamageType.PHYSICAL: "P", DamageType.FIRE: "F", DamageType.ICE: "I",
                   DamageType.ELECTRIC: "E", DamageType.POISON: "X"}
        weak_col = cfg.DAMAGE_COLORS[DamageType.POISON]
        res_col = cfg.DAMAGE_COLORS[DamageType.ICE]
        bx = rect.left + 58
        for dtype, letter in letters.items():
            mult = edef.resist.get(dtype, 1.0)
            col = weak_col if mult > 1.0 else (res_col if mult < 1.0 else _C_MUTE)
            draw_text_mono(surface, self.fonts, f"{letter}{mult:.1f}", (bx, rect.top + 64), col,
                           "xs", "topleft")
            bx += 46
        # Capacités spéciales (les statuts volant/furtif sont déjà dans le badge).
        flags: list[str] = []
        if edef.regen > 0:
            flags.append(f"heal {edef.regen:g}/s")
        if edef.split_kind is not None:
            flags.append(f"splits x{edef.split_count}")
        if edef.summon_kind is not None:
            flags.append(f"summons {cfg.ENEMIES[edef.summon_kind].name}")
        if edef.shield_interval > 0:
            flags.append("bouclier")
        if edef.protect_radius > 0:
            flags.append(f"protects +{edef.protect_armor:g} arm / -{edef.protect_dr * 100:.0f}% damage")
        if edef.heal_radius > 0:
            flags.append(f"heals ally {edef.heal_amount:g} hp / {edef.heal_interval:g}s")
        if edef.haste_radius > 0:
            flags.append(f"hastes allies x{edef.haste_mult:g}")
        if edef.blink_interval > 0:
            flags.append(f"blink {edef.blink_distance:g} px / {edef.blink_interval:g}s")
        if getattr(edef, "phases", ()):
            flags.append(f"{len(edef.phases)} phases")
        if edef.elite_immune:
            flags.append("immune to elites")
        self._wrap_text(surface, "  ".join(flags) or "no special ability",
                        pygame.Rect(rect.left + 58, rect.top + 82, rect.width - 70, 34),
                        rect.top + 82, _C_DIM, "xs", 13)
        hit_rect = rect if clip_rect is None else rect.clip(clip_rect)
        if (hit_rect.width > 0 and hit_rect.height > 0 and hit_rect.collidepoint(self.mouse)
                and self._tooltip is None):
            self._tooltip = (f"{edef.name} - escape penalty {edef.life_penalty:g} life(s)\n"
                             f"counter: {edef.desc or 'none'} ({edef.name})", self.mouse)

    # =========================================================================
    # CODEX DES TOURS
    # =========================================================================
    def draw_codex(self, surface: pygame.Surface) -> None:
        """Codex : fiche de chaque tour (rôle, faiblesse, spécialisations, synergies).

        Réutilise la grille défilante du bestiaire ; la seule donnée propre au Codex
        est la liste des synergies de chaque tour (lue dans cfg.SYNERGIES)."""
        self._open_modal()
        self._draw_backdrop(surface)
        self._screen_header(
            surface, "TOWER CODEX",
            f"{len(cfg.TOWERS)} towers - 2 specializations each | a synergy "
            f"activates when two towers of a pair are within "
            f"{int(cfg.SYNERGY_RADIUS)} px")

        kinds = list(cfg.TOWER_ORDER)
        cols = 4
        card_w, card_h, gap = 300, 196, 12
        row_w = cols * card_w + (cols - 1) * gap
        x0 = (cfg.LOGICAL_W - row_w) // 2
        top = 96
        rows = (len(kinds) + cols - 1) // cols
        content_height = rows * (card_h + gap)
        viewport = pygame.Rect(8, 88, cfg.LOGICAL_W - 16, cfg.LOGICAL_H - 156)
        scroll = self._scroll_offset("codex", viewport, content_height)
        previous_clip = surface.get_clip()
        surface.set_clip(viewport)
        for i, kind in enumerate(kinds):
            r, c = divmod(i, cols)
            rect = pygame.Rect(x0 + c * (card_w + gap), top + r * (card_h + gap) - scroll,
                               card_w, card_h)
            self._draw_codex_card(surface, rect, cfg.TOWERS[kind], viewport)
        surface.set_clip(previous_clip)
        self._draw_scrollbar(surface, viewport, content_height, scroll)

        back = pygame.Rect(24, cfg.LOGICAL_H - 58, 160, 40)
        self._button_state(back, "Back", "back", True, _C_EDGE, "sm", None, "")
        self.draw_button(surface, back, "Back", "back", True, _C_EDGE, "sm", None, "")
        self._draw_toasts(surface, in_game=False)
        self._close_modal()

    def _tower_synergies(self, kind: TowerKind) -> list[str]:
        """Synergies impliquant `kind` : « Nom (partenaire) », dans l'ordre de config."""
        out: list[str] = []
        for s in cfg.SYNERGIES:
            if s.a == kind:
                partner = s.b
            elif s.b == kind:
                partner = s.a
            else:
                continue
            out.append(f"{s.name} ({cfg.TOWERS[partner].name})")
        return out

    def _draw_codex_card(self, surface: pygame.Surface, rect: pygame.Rect, tdef,
                         clip_rect: pygame.Rect | None = None) -> None:
        color = tdef.color
        draw_panel(surface, rect, _C_PANEL, scale_color(color, 0.75), 2)
        # Rail de couleur à gauche : le même repère que la palette de construction.
        pygame.draw.rect(surface, color, (rect.left + 5, rect.top + 8, 3, rect.height - 16),
                         border_radius=2)
        # En-tête : même glyphe que la palette, nom et coût d'achat.
        self._tower_glyph(surface, (rect.left + 28, rect.top + 32), 16, tdef, True)
        draw_text(surface, self.fonts, tdef.name, (rect.left + 54, rect.top + 8), _C_TEXT,
                  "sm", "topleft")
        cost = f"{tdef.cost}"
        cw = text_surface(self.fonts, cost, "xs", _C_GOLD).get_width()
        icon_coin(surface, rect.right - 12 - cw - 13, rect.top + 16, 6, _C_GOLD)
        draw_text_mono(surface, self.fonts, cost, (rect.right - 12, rect.top + 9),
                       _C_GOLD, "xs", "topright")
        # Ligne technique : type de dégâts, cibles couvertes, détection.
        dtype = tdef.damage_type.value if tdef.damage_type else "none"
        targets = ("ground + air" if (tdef.hits_ground and tdef.hits_air)
                   else ("sol" if tdef.hits_ground else "air"))
        tech = f"{dtype} - {targets}"
        if tdef.detects:
            tech += " - detects"
        draw_text_mono(surface, self.fonts, tech, (rect.left + 54, rect.top + 28), _C_DIM,
                       "xs", "topleft")
        # Rôle puis faiblesse : blocs empilés selon la hauteur réellement occupée.
        y = self._wrap_text(surface, tdef.role,
                            pygame.Rect(rect.left + 54, rect.top + 46, rect.width - 66, 0),
                            rect.top + 46, _C_DIM, "xs")
        y = self._wrap_text(surface, "Weak: " + tdef.weakness,
                            pygame.Rect(rect.left + 12, y + 3, rect.width - 24, 0), y + 3,
                            _C_MUTE, "xs")
        # Spécialisations (niveau 4) : une ligne chacune, teintées à la couleur de la tour.
        sy = y + 5
        for i, spec in enumerate(tdef.specs):
            draw_text_mono(surface, self.fonts, f"{'AB'[i]}  {spec.name}", (rect.left + 12, sy),
                           color, "xs", "topleft")
            sy += 16
        # Synergies : nom + tour partenaire (le détail des bonus est dans le panneau de tour).
        names = self._tower_synergies(tdef.kind)
        syn = "Synergies: " + (", ".join(names) if names else "none")
        self._wrap_text(surface, syn,
                        pygame.Rect(rect.left + 12, sy + 4, rect.width - 24, 0), sy + 4,
                        _C_ACCENT_ALT, "xs")
        hit_rect = rect if clip_rect is None else rect.clip(clip_rect)
        if (hit_rect.width > 0 and hit_rect.height > 0
                and hit_rect.collidepoint(self.mouse) and self._tooltip is None):
            self._tooltip = (f"{tdef.name} - {tdef.role}\nWeakness: {tdef.weakness}",
                             self.mouse)

    # =========================================================================
    # SUCCÈS
    # =========================================================================
    _ACH_TABS = (("all", "All"), ("easy", "Easy"), ("medium", "Medium"), ("hard", "Hard"),
                 ("secret", "Secret"), ("titles", "Titles"))
    _ACH_COLORS = {"easy": _C_GOOD, "medium": _C_ACCENT, "hard": (232, 110, 90),
                   "secret": (172, 112, 226)}

    def draw_achievements(self, surface: pygame.Surface) -> None:
        self._open_modal()
        self._draw_backdrop(surface)
        unlocked = set(self.save.stats.achievements)
        secrets_left = sum(1 for a in cfg.ACHIEVEMENTS if a.secret and a.id not in unlocked)
        self._screen_header(surface, "ACHIEVEMENTS",
                            f"{len(unlocked)}/{len(cfg.ACHIEVEMENTS)} unlocked  -  XP, crowns and "
                            f"titles  -  {secrets_left} secret(s) left to find")

        tw, tg = 130, 10
        tx0 = (cfg.LOGICAL_W - (len(self._ACH_TABS) * tw + (len(self._ACH_TABS) - 1) * tg)) // 2
        for n, (key, label) in enumerate(self._ACH_TABS):
            r = pygame.Rect(tx0 + n * (tw + tg), 84, tw, 30)
            sel = self.ach_tab == key
            col = self._ACH_COLORS.get(key, _C_ACCENT if sel else _C_EDGE)
            self._button_state(r, label, f"ach_tab:{key}", True, col, "xs", None, "")
            self.draw_button(surface, r, label, f"ach_tab:{key}", True, col, "xs", None, "",
                             selected=sel)

        if self.ach_tab == "titles":
            items: list = [None] + list(cfg.TITLED_ACHIEVEMENTS)
        elif self.ach_tab == "all":
            items = list(cfg.ACHIEVEMENTS)
        else:
            items = [a for a in cfg.ACHIEVEMENTS if a.category == self.ach_tab]

        cols = 2
        card_w, card_h, gap = 600, 56, 10
        x0 = (cfg.LOGICAL_W - (cols * card_w + (cols - 1) * gap)) // 2
        rows = (len(items) + cols - 1) // cols
        content_height = rows * (card_h + gap)
        viewport = pygame.Rect(8, 122, cfg.LOGICAL_W - 16, cfg.LOGICAL_H - 190)
        scroll = self._scroll_offset("achievements", viewport, content_height)
        previous_clip = surface.get_clip()
        surface.set_clip(viewport)
        for i, a in enumerate(items):
            r, c = divmod(i, cols)
            rect = pygame.Rect(x0 + c * (card_w + gap), viewport.top + r * (card_h + gap) - scroll,
                               card_w, card_h)
            if rect.bottom < viewport.top or rect.top > viewport.bottom:
                continue
            live = viewport.collidepoint(self.mouse)
            if self.ach_tab == "titles":
                self._draw_title_card(surface, rect, a, unlocked, live)
            else:
                self._draw_achievement_card(surface, rect, a, a.id in unlocked)
        surface.set_clip(previous_clip)
        self._draw_scrollbar(surface, viewport, content_height, scroll)

        back = pygame.Rect(24, cfg.LOGICAL_H - 58, 160, 40)
        self._button_state(back, "Back", "back", True, _C_EDGE, "sm", None, "")
        self.draw_button(surface, back, "Back", "back", True, _C_EDGE, "sm", None, "")
        self._draw_toasts(surface, in_game=False)
        self._close_modal()

    def _draw_title_card(self, surface: pygame.Surface, rect: pygame.Rect, a, unlocked: set,
                         live: bool) -> None:
        """Ligne du sélecteur de titres (a=None : aucun titre)."""
        owned = a is None or a.id in unlocked
        tid = "" if a is None else a.id
        equipped = self.save.profile_title == tid
        edge = _C_GOLD if equipped else (_C_EDGE if owned else cfg.COL["bg_deep"])
        hover = owned and not equipped and live and rect.collidepoint(self.mouse)
        draw_panel(surface, rect, _C_PANEL_HI if hover else _C_PANEL, edge, 3 if equipped else 2)
        if a is None:
            name, src = "No title", "Show nothing under your name."
        elif owned:
            name, src = a.title, f"Achievement: {a.name}"
        else:
            name = "???" if a.secret else a.title
            src = "Secret achievement." if a.secret else f"Unlock: {a.desc}"
        icons.draw(surface, "star" if a is None else a.icon if owned else "lock", rect.left + 28,
                   rect.centery, 9.0, _C_GOLD if owned else _C_DIM)
        draw_text(surface, self.fonts, name, (rect.left + 54, rect.top + 8),
                  _C_TEXT if owned else _C_DIM, "sm", "topleft")
        draw_text(surface, self.fonts, src, (rect.left + 54, rect.top + 31), _C_MUTE, "xs", "topleft")
        status, col = (("EQUIPPED", _C_GOLD) if equipped else
                       ("Click to equip", _C_GOOD) if owned else ("Locked", _C_MUTE))
        draw_text(surface, self.fonts, status, (rect.right - 14, rect.centery), col, "xs",
                  "midright")
        if owned and not equipped and live and rect.collidepoint(self.mouse):
            self._button_state(rect, name, f"title:{tid or '-'}", True, edge, "sm",
                               "Display this title on your profile", "")

    def _draw_achievement_card(self, surface: pygame.Surface, rect: pygame.Rect, a,
                               unlocked: bool) -> None:
        hidden = a.secret and not unlocked              # secret : rien ne filtre avant le déblocage
        cat = self._ACH_COLORS[a.category]
        edge = cat if unlocked else _C_EDGE
        draw_panel(surface, rect, _C_PANEL, edge, 2)
        icons.draw(surface, "lock" if hidden else a.icon, rect.left + 28, rect.centery - 2, 9.0,
                   cat if unlocked else _C_DIM)
        name = "???" if hidden else a.name
        desc = "Secret achievement. Keep playing to find it." if hidden else a.desc
        draw_text(surface, self.fonts, name, (rect.left + 54, rect.top + 8),
                  _C_TEXT if unlocked else _C_DIM, "sm", "topleft")
        draw_text(surface, self.fonts, desc, (rect.left + 54, rect.top + 30), _C_MUTE, "xs",
                  "topleft")
        if not hidden:
            cur = min(self.save.stat_value(a.stat), a.target)
            frac = cur / a.target if a.target > 0 else 1.0
            draw_text_mono(surface, self.fonts, f"{cur}/{a.target}",
                           (rect.right - 170, rect.centery - 6), _C_GOOD if unlocked else _C_DIM,
                           "xs", "midright")
            bar = pygame.Rect(rect.left + 54, rect.bottom - 9, rect.width - 200, 3)
            pygame.draw.rect(surface, cfg.COL["bg_deep"], bar, border_radius=2)
            if frac > 0.0:
                pygame.draw.rect(surface, _C_GOOD if unlocked else _C_ACCENT,
                                 pygame.Rect(bar.left, bar.top, int(bar.width * frac), bar.height),
                                 border_radius=2)
            rew = f"+{a.xp} XP" + (f"  +{a.crowns}" if a.crowns else "")
            draw_text(surface, self.fonts, rew, (rect.right - 12, rect.top + 10), _C_GOLD, "xs",
                      "topright")
            if a.title:
                draw_text(surface, self.fonts, f"Title: {a.title}", (rect.right - 12, rect.top + 30),
                          cat, "xs", "topright")
        else:
            draw_text(surface, self.fonts, "?", (rect.right - 14, rect.centery), _C_MUTE, "md",
                      "midright")

    # =========================================================================
    # RÉGLAGES
    # =========================================================================
    def _draw_settings(self, surface: pygame.Surface) -> None:
        overlay = pygame.Surface((cfg.LOGICAL_W, cfg.LOGICAL_H), pygame.SRCALPHA)
        overlay.fill((0, 0, 0, 180))
        surface.blit(overlay, (0, 0))
        rect = pygame.Rect(cfg.LOGICAL_W // 2 - 240, 24, 480, 672)
        draw_panel(surface, rect, _C_PANEL, _C_EDGE, 3)
        draw_text(surface, self.fonts, "SETTINGS", (rect.centerx, rect.top + 30), _C_TEXT,
                  "lg", "center")
        draw_accent_rule(surface, rect.left + 30, rect.right - 30, rect.top + 62, _C_ACCENT)
        draw_text(surface, self.fonts, "AUDIO", (rect.left + 30, rect.top + 76), _C_MUTE,
                  "xs", "topleft")
        st = self.save.settings
        y = rect.top + 86
        for key, label, attr in (("master", "Master volume", "master_volume"),
                                 ("sfx", "Sound effects", "sfx_volume"),
                                 ("music", "Music", "music_volume")):
            r = pygame.Rect(rect.left + 30, y + 22, rect.width - 60, 16)
            value = getattr(st, attr)
            new = self.slider(surface, r, value, f"set:{key}", label)
            if new is not None:
                new = round(new, 3)
                if new != value:                    # une seule action par changement réel
                    setattr(st, attr, new)
                    self.actions.append(f"set:{key}")
            y += 64
        tr = pygame.Rect(rect.left + 30, y + 6, 420, 34)
        self.toggle(surface, tr, st.screen_shake, "toggle:shake", "Screen shake")
        tr2 = pygame.Rect(rect.left + 30, y + 48, 420, 34)
        self.toggle(surface, tr2, st.damage_numbers, "toggle:damage", "Damage numbers")
        tr3 = pygame.Rect(rect.left + 30, y + 90, 420, 34)
        self.toggle(surface, tr3, st.range_preview, "toggle:range_preview",
                    "Range on hover")
        tr4 = pygame.Rect(rect.left + 30, y + 132, 420, 34)
        self.toggle(surface, tr4, st.pause_on_focus_loss, "toggle:focus_pause",
                    "Pause when window inactive")
        tr5 = pygame.Rect(rect.left + 30, y + 174, 420, 34)
        self.toggle(surface, tr5, st.reduced_effects, "toggle:reduced_effects",
                    "Reduced effects (performance)")
        draw_text(surface, self.fonts, "DISPLAY", (rect.left + 30, y + 222), _C_MUTE, "xs", "topleft")
        mode_names = {"windowed": "Windowed", "fullscreen": "Fullscreen", "borderless": "Borderless window"}
        b1 = pygame.Rect(rect.left + 30, y + 242, 420, 34)
        self._button_state(b1, "", "display:mode", True, _C_EDGE, "sm", "F11 toggles fullscreen", "")
        self.draw_button(surface, b1, f"Display: {mode_names[st.display_mode]}", "display:mode", True, _C_EDGE,
                         "sm", "F11 toggles fullscreen", "")
        w, h = cfg.WINDOW_SIZES[st.window_size]
        b2 = pygame.Rect(rect.left + 30, y + 284, 420, 34)
        on = st.display_mode == "windowed"
        self._button_state(b2, "", "display:size", on, _C_EDGE, "sm", None, "")
        self.draw_button(surface, b2, f"Window size: {w} x {h}", "display:size", on, _C_EDGE, "sm", None, "")
        back = pygame.Rect(rect.centerx - 90, rect.bottom - 58, 180, 40)
        self._button_state(back, "Close", "settings_close", True, _C_EDGE, "sm", None, "")
        self.draw_button(surface, back, "Close", "settings_close", True, _C_EDGE, "sm", None, "")

    # =========================================================================
    # HUD EN JEU
    # =========================================================================
    def draw_hud(self, surface: pygame.Surface, hud, towers) -> None:
        self._open_modal()
        surface.blit(self._sidebar, (MAP_W, 0))
        self._draw_topbar(surface, hud)
        self._draw_wave_strip(surface, hud)
        self._draw_sidebar(surface, hud, towers)
        self._draw_boss_banner(surface, hud)
        self._draw_toasts(surface, in_game=True)
        self._close_modal()

    def _draw_wave_strip(self, surface: pygame.Surface, hud) -> None:
        """Bandeau des modificateurs de la vague : mutation et défi du jour."""
        y = TOPBAR_H
        if hud.mutation is not None:
            mut = hud.mutation
            txt = f"Mutation {mut.name} : {mut.desc}"
            w = text_surface(self.fonts, txt, "xs", _C_TEXT).get_width() + 20
            strip = pygame.Surface((w, 22), pygame.SRCALPHA)
            strip.fill((*scale_color(mut.color, 0.35), 190))
            surface.blit(strip, (0, y))
            pygame.draw.rect(surface, mut.color, (0, y, w, 22), 1)
            draw_text(surface, self.fonts, txt, (10, y + 11), mut.color, "xs", "midleft")
        if hud.daily_label:
            txt = f"Daily challenge: {hud.daily_label}"
            w = text_surface(self.fonts, txt, "xs", _C_TEXT).get_width() + 20
            strip = pygame.Surface((w, 22), pygame.SRCALPHA)
            strip.fill((60, 50, 10, 190))
            surface.blit(strip, (MAP_W - w, y))
            pygame.draw.rect(surface, _C_GOLD, (MAP_W - w, y, w, 22), 1)
            draw_text(surface, self.fonts, txt, (MAP_W - w + 10, y + 11), _C_GOLD, "xs",
                      "midleft")

    def _draw_topbar(self, surface: pygame.Surface, hud) -> None:
        """Barre supérieure : trois pastilles lisibles (ressources, vie, vague).

        Chaque bloc est posé sur une pastille arrondie teintée à sa fonction : les
        valeurs ne se confondent plus entre elles et l'état de la partie se lit d'un
        seul regard. La pastille de vague porte la jauge de progression de campagne."""
        rect = pygame.Rect(0, 0, MAP_W, TOPBAR_H)
        self.hud_rects["topbar"] = rect.copy()
        draw_panel(surface, rect, cfg.COL["bg_deep"], _C_EDGE, 2, radius=0)
        mid = TOPBAR_H // 2
        ty = mid - 5

        def pill(x: int, w: int, color) -> pygame.Rect:
            """Pastille arrondie teintée : socle commun des trois blocs."""
            r = pygame.Rect(x, 7, w, TOPBAR_H - 14)
            draw_panel(surface, r, mix_color(cfg.COL["bg"], color, 0.13),
                       scale_color(color, 0.72), 2, radius=10)
            return r

        # --- Bloc ressources : pièce, montant, puis bonus d'or en étiquette. ---
        pr = pill(8, 226, _C_GOLD)
        icon_coin(surface, pr.left + 18, mid, 8.0, _C_GOLD)
        money = f"{hud.money}"
        draw_text_mono(surface, self.fonts, money, (pr.left + 32, mid), _C_GOLD, "md", "midleft")
        if hud.cash_boost > 0.0:
            mw = text_surface(self.fonts, money, "md", _C_GOLD, "mono").get_width()
            draw_text_mono(surface, self.fonts, f"+{int(hud.cash_boost * 100)}%",
                           (pr.left + 40 + mw, mid), _C_GOOD, "xs", "midleft")

        # --- Bloc vies ---
        life_col = _C_LIFE if hud.lives > hud.lives_start * 0.34 else _C_BAD
        pr = pill(242, 150, life_col)
        icon_heart(surface, pr.left + 18, mid, 8.0, life_col)
        draw_text_mono(surface, self.fonts, f"{int(math.ceil(hud.lives))}/{hud.lives_start}",
                       (pr.left + 32, mid), life_col, "md", "midleft")

        # --- Bloc vague : compteur, étiquette de type, phase, progression. ---
        num_x = 484
        pr = pill(400, MAP_W - 296 - 400, _C_ACCENT)
        icon_wave(surface, pr.left + 18, mid - 3, 7.0, _C_ACCENT)
        draw_text(surface, self.fonts, "WAVE", (pr.left + 34, ty), _C_MUTE, "xs", "midleft")
        total = "infini" if hud.infinite else str(hud.total_waves)
        num = f"{hud.wave}/{total}"
        draw_text_mono(surface, self.fonts, num, (num_x, ty), _C_TEXT, "md", "midleft")
        nw = text_surface(self.fonts, num, "md", _C_TEXT, "mono").get_width()
        if hud.phase == "prepare":
            info = f"starts in {max(0, int(math.ceil(hud.countdown)))}s"
        elif hud.phase == "clearing":
            info = f"{hud.alive} remaining"
        else:
            info = f"{hud.remaining} incoming"
        info_w = text_surface(self.fonts, info, "xs", _C_DIM).get_width()
        # Étiquette de vague : tronquée si le type de vague et la phase se croisent.
        tag_colors = {WaveTag.RUSH: cfg.DAMAGE_COLORS[DamageType.FIRE],
                      WaveTag.AIR: cfg.DAMAGE_COLORS[DamageType.ICE],
                      WaveTag.BOSS: _C_BAD, WaveTag.NORMAL: _C_DIM}
        tcol = tag_colors.get(hud.wave_tag, _C_DIM)
        tag_x = num_x + nw + 6
        room = pr.right - 12 - info_w - 10 - tag_x
        label = hud.wave_label
        if room <= 0:
            label = ""
        elif text_surface(self.fonts, label, "xs", tcol).get_width() > room:
            while label and text_surface(self.fonts, label + "..", "xs", tcol).get_width() > room:
                label = label[:-1]
            label = label.rstrip() + ".."
        if label:
            draw_text(surface, self.fonts, label, (tag_x, ty), tcol, "xs", "midleft")
        draw_text(surface, self.fonts, info, (pr.right - 12, ty), _C_DIM, "xs", "midright")
        # Jauge de progression de la campagne, à l'intérieur de la pastille.
        bar = pygame.Rect(pr.left + 12, pr.bottom - 8, pr.width - 24, 4)
        pygame.draw.rect(surface, cfg.COL["bg"], bar, border_radius=2)
        frac = 1.0 if hud.infinite else (hud.wave / hud.total_waves
                                         if hud.total_waves > 0 else 0.0)
        fillw = int(bar.width * max(0.0, min(1.0, frac)))
        if fillw > 0:
            pygame.draw.rect(surface, _C_ACCENT,
                             pygame.Rect(bar.left, bar.top, fillw, bar.height), border_radius=2)

        # Vitesse / pause / menu (à droite de la barre supérieure)
        bx = MAP_W - 14
        mb = pygame.Rect(bx - 60, 8, 60, 30)
        self._button_state(mb, "Menu", "menu", True, _C_EDGE, "xs", None, "")
        self.draw_button(surface, mb, "Menu", "menu", True, _C_EDGE, "xs", None, "")
        bx -= 66
        pb = pygame.Rect(bx - 84, 8, 84, 30)
        plabel = "Resume" if hud.paused else "Pause"
        self._button_state(pb, plabel, "pause", True, _C_EDGE, "xs", "Space", "")
        self.draw_button(surface, pb, plabel, "pause", True, _C_EDGE, "xs", None, "")
        bx -= 90
        speeds = cfg.GAME_SPEEDS
        for i in range(len(speeds) - 1, -1, -1):
            r = pygame.Rect(bx - 34, 8, 30, 30)
            sel = (hud.speed_index == i)
            self._button_state(r, f"x{speeds[i]}", f"speed:{i}", True, _C_EDGE, "xs",
                               "F: change speed", "")
            self.draw_button(surface, r, f"x{speeds[i]}", f"speed:{i}", True, _C_EDGE, "xs",
                             None, "", selected=sel)
            bx -= 36

    def _section_label(self, surface: pygame.Surface, text: str, x: float, y: float,
                       w: float) -> None:
        """Intitulé de section de la barre latérale : puce d'accent + texte + filet."""
        pygame.draw.rect(surface, _C_ACCENT, (int(x), int(y) + 3, 3, 9), border_radius=1)
        draw_text(surface, self.fonts, text, (x + 9, y), _C_MUTE, "xs", "topleft")
        text_w = text_surface(self.fonts, text, "xs", _C_MUTE).get_width()
        pygame.draw.line(surface, scale_color(_C_EDGE, 0.7),
                         (x + 9 + text_w + 8, y + 7), (x + w, y + 7), 1)

    def _draw_sidebar(self, surface: pygame.Surface, hud, towers) -> None:
        x = MAP_W + PAD
        w = SIDEBAR_W - PAD * 2
        y = PAD
        # --- palette de construction : grille 3 colonnes (12 tours) ---
        self._section_label(surface, "BUILD", x, y, w)
        y += 18
        cols, gap, card_h = 3, 5, 58
        card_w = (w - gap * (cols - 1)) // cols
        rows = (len(cfg.TOWER_ORDER) + cols - 1) // cols
        self.hud_rects["build"] = pygame.Rect(x, y, w, rows * (card_h + gap) - gap)
        for i, kind in enumerate(cfg.TOWER_ORDER):
            col = i % cols
            row = i // cols
            r = pygame.Rect(x + col * (card_w + gap), y + row * (card_h + gap), card_w, card_h)
            self._draw_build_card(surface, r, kind, hud, towers)
        y += rows * (card_h + gap) + 2

        # --- panneau de la tour sélectionnée ---
        # 224 px : la ligne de synergie décale les widgets, le bouton Vendre doit rester
        # sous les boutons de spécialisation (sans chevauchement).
        panel_h = 224
        pr = pygame.Rect(x, y, w, panel_h)
        self.hud_rects["panel"] = pr.copy()
        draw_panel(surface, pr, _C_PANEL, _C_EDGE, 2)
        self._draw_tower_panel(surface, pr, hud, towers)
        y += panel_h + 6

        # --- pouvoirs ---
        self._section_label(surface, "POWERS", x, y, w)
        y += 20
        pw = (w - 4 * (len(cfg.POWERS) - 1)) // max(1, len(cfg.POWERS))
        for i, (pk, pdef) in enumerate(cfg.POWERS.items()):
            r = pygame.Rect(x + i * (pw + 4), y, pw, 50)
            self._draw_power_card(surface, r, pk, pdef, hud)
        y += 58

        # --- vague suivante / appel ---
        wr = pygame.Rect(x, y, w, cfg.LOGICAL_H - y - PAD)
        draw_panel(surface, wr, _C_PANEL, _C_EDGE, 2)
        self._draw_wave_card(surface, wr, hud)

    def _draw_build_card(self, surface: pygame.Surface, r: pygame.Rect, kind: TowerKind,
                         hud, towers) -> None:
        tdef = cfg.TOWERS[kind]
        unlocked = self.save.is_tower_unlocked(kind)
        cost = towers.build_cost(kind)
        afford = hud.money >= cost
        selected = (hud.build_kind == kind)
        base = tdef.color if unlocked else scale_color(tdef.color, 0.4)
        # Même langage visuel que les boutons : teinte à la sélection, filet supérieur.
        if selected:
            fill = mix_color(_C_PANEL, base, 0.24)
            edge = mix_color(base, (255, 255, 255), 0.30)
        else:
            fill = _C_PANEL
            edge = base if (unlocked and afford) else scale_color(base, 0.6)
        draw_panel(surface, r, fill, edge, 2)
        if selected:
            pygame.draw.rect(surface, base, (r.left + 4, r.top + 4, r.width - 8, 3),
                             border_radius=2)
        self._tower_glyph(surface, (r.centerx, r.top + 18), 14, tdef, unlocked)
        draw_text(surface, self.fonts, tdef.name, (r.centerx, r.top + 33),
                  _C_TEXT if unlocked else _C_MUTE, "xs", "midtop")
        if unlocked:
            col = _C_GOLD if afford else _C_MUTE
            txt = f"{cost}"
            tw = text_surface(self.fonts, txt, "xs", col).get_width()
            gx = r.centerx - (tw + 11) // 2        # coin + value centered together
            icon_coin(surface, gx, r.bottom - 8, 5.0, col)
            draw_text_mono(surface, self.fonts, txt, (gx + 11, r.bottom - 8), col, "xs", "midleft")
        else:
            need = f"lv.{cfg.TOWER_UNLOCK_LEVEL[kind]}"
            nw = text_surface(self.fonts, need, "xs", _C_MUTE).get_width()
            gx = r.centerx - (nw + 11) // 2
            icon_lock(surface, gx, r.bottom - 8, 5.0, _C_MUTE)
            draw_text_mono(surface, self.fonts, need, (gx + 11, r.bottom - 8), _C_MUTE, "xs",
                           "midleft")
        # Touche de raccourci : petite puce discrète dans l'angle de la carte.
        chip = pygame.Rect(r.right - 19, r.top + 3, 15, 13)
        pygame.draw.rect(surface, cfg.COL["bg_deep"], chip, border_radius=3)
        pygame.draw.rect(surface, _C_EDGE, chip, 1, border_radius=3)
        draw_text_mono(surface, self.fonts, cfg.TOWER_HOTKEY[kind], chip.center, _C_DIM, "xs",
                       "center")
        hovered = r.collidepoint(self.mouse)
        if hovered and self._tooltip is None:
            tip = self._tower_tooltip(kind)
            if unlocked and not afford:
                tip += f"\nNot enough money: $ {cost} required, $ {hud.money} available"
            self._tooltip = (tip, self.mouse)
        if hovered and self.clicked and unlocked:
            self.clicked = False
            self.consumed_click = True
            self._queue(f"build:{kind.value}")
        elif hovered and self.clicked and not unlocked:
            self.clicked = False
            self.consumed_click = True
            self._queue(f"locked:{kind.value}")

    def _tower_tooltip(self, kind: TowerKind) -> str:
        t = cfg.TOWERS[kind]
        lv = t.levels[0]
        dtype = t.damage_type.value if t.damage_type else "none"
        return (f"{t.name} - {t.role}\nWeakness: {t.weakness}\nDamage {lv.damage:g} "
                f"({dtype}), range {lv.range_px:g}, fire rate {lv.cooldown:g}s, "
                f"DPS {cfg.level_dps(lv):.1f}")

    def _draw_tower_panel(self, surface: pygame.Surface, pr: pygame.Rect, hud, towers) -> None:
        sel = hud.selected
        if sel is None and hud.build_kind is not None:
            # Build mode: preview the tower that is about to be placed.
            bd = cfg.TOWERS[hud.build_kind]
            lv = bd.levels[0]
            self._tower_glyph(surface, (pr.left + 30, pr.top + 34), 16, bd, True)
            draw_text(surface, self.fonts, bd.name, (pr.left + 56, pr.top + 14), _C_TEXT, "sm",
                      "topleft")
            dtype = bd.damage_type.value if bd.damage_type else "none"
            draw_text_mono(surface, self.fonts, f"{dtype}", (pr.left + 56, pr.top + 34),
                           _C_DIM, "xs", "topleft")
            y = self._wrap_text(surface, bd.role, pygame.Rect(pr.left + 12, pr.top + 62,
                                                              pr.width - 24, 0),
                                pr.top + 62, _C_DIM, "xs", 15)
            y = self._wrap_text(surface, "Weak: " + bd.weakness,
                                pygame.Rect(pr.left + 12, y + 4, pr.width - 24, 0), y + 4,
                                _C_MUTE, "xs", 15)
            draw_text_mono(surface, self.fonts,
                           f"Dmg {lv.damage:g}  Rng {lv.range_px:g}  DPS {cfg.level_dps(lv):.1f}",
                           (pr.centerx, pr.bottom - 18), _C_TEXT, "xs", "center")
            return
        if sel is None:
            draw_text(surface, self.fonts, "No tower selected", (pr.centerx, pr.top + 24),
                      _C_DIM, "sm", "center")
            self._wrap_text(surface, "Click a placed tower to upgrade it, change its "
                                     "targeting or sell it.", pr.inflate(-24, 0), pr.top + 50,
                            _C_MUTE, "xs", 15)
            draw_text(surface, self.fonts, "U upgrade   S sell   T targeting",
                      (pr.centerx, pr.bottom - 18), _C_MUTE, "xs", "center")
            return
        tdef = sel.tdef
        draw_text(surface, self.fonts, sel.name(), (pr.left + 12, pr.top + 10), _C_TEXT, "sm",
                  "topleft")
        draw_text_mono(surface, self.fonts, sel.level_label, (pr.right - 12, pr.top + 10),
                       _C_GOLD if sel.has_spec else _C_DIM, "xs", "topright")
        self._tower_glyph(surface, (pr.left + 30, pr.top + 46), 16, tdef, True)
        # Statistiques en deux colonnes, en chasse fixe (valeurs alignées).
        dps = sel.damage / sel.cooldown_time if sel.cooldown_time > 0 else 0.0
        x1, x2 = pr.left + 56, pr.left + 152
        draw_text_mono(surface, self.fonts, f"Damage  {sel.damage:g}", (x1, pr.top + 34),
                       _C_DIM, "xs", "topleft")
        draw_text_mono(surface, self.fonts, f"Range   {sel.range_px:g}", (x1, pr.top + 51),
                       _C_DIM, "xs", "topleft")
        draw_text_mono(surface, self.fonts, f"Rate    {sel.cooldown_time:.2f}s", (x2, pr.top + 34),
                       _C_DIM, "xs", "topleft")
        draw_text_mono(surface, self.fonts, f"DPS     {dps:.1f}", (x2, pr.top + 51),
                       _C_DIM, "xs", "topleft")
        # Bonus Nexus : sur sa propre ligne, pour rester lisible dans la colonne étroite.
        if sel.buff_damage > 0 or sel.buff_rate > 0 or sel.buff_range > 0 or sel.buff_detect:
            parts: list[str] = []
            if sel.buff_damage > 0:
                parts.append(f"+{int(sel.buff_damage * 100)}% dmg")
            if sel.buff_rate > 0:
                parts.append(f"+{int(sel.buff_rate * 100)}% rate")
            if sel.buff_range > 0:
                parts.append(f"+{int(sel.buff_range * 100)}% rng")
            if sel.buff_detect:
                parts.append("detection")
            draw_text(surface, self.fonts, "Nexus " + ", ".join(parts),
                      (pr.left + 12, pr.top + 70), _C_GOOD, "xs", "topleft")
        # Synergie : paire de tours active (le detail des bonus est dans le Codex).
        if sel.synergy:
            name = sel.synergy
            if len(name) > 30:
                name = name[:28] + ".."
            draw_text(surface, self.fonts, f"Synergy {name}",
                      (pr.left + 12, pr.top + 87), _C_ACCENT_ALT, "xs", "topleft")

        # ciblage
        tm = sel.target_mode
        mode_rect = pygame.Rect(pr.left + 12, pr.top + 104, pr.width - 24, 26)
        self._button_state(mode_rect, f"Targeting: {self._mode_label(tm)}", "target", True,
                           _C_EDGE, "xs", "T: next mode", "")
        self.draw_button(surface, mode_rect, f"Targeting: {self._mode_label(tm)}", "target", True,
                         _C_EDGE, "xs", None, "")

        # amélioration ou spécialisations
        y = pr.top + 134
        if sel.has_spec:
            draw_text(surface, self.fonts, "Final specialization reached", (pr.centerx, y + 10),
                      _C_GOOD, "xs", "center")
        else:
            info = towers.next_upgrade(sel)
            if info is not None:
                label, cost = info
                r = pygame.Rect(pr.left + 12, y, pr.width - 24, 30)
                self.hud_rects["upgrade"] = r.copy()
                afford = hud.money >= cost
                self._button_state(r, f"{label}  -  $ {cost}", "upgrade", afford, _C_GOOD, "xs",
                                   "U: upgrade", "")
                self.draw_button(surface, r, f"{label}  -  $ {cost}", "upgrade", afford, _C_GOOD,
                                 "xs", None, "")
                if not afford:
                    self._unaffordable(r, "upgrade", cost, hud.money)
            else:
                specs = towers.available_specs(sel)
                if len(specs) == 2:
                    half = (pr.width - 30) // 2
                    for i, spec in enumerate(specs):
                        r = pygame.Rect(pr.left + 12 + i * (half + 6), y, half, 48)
                        cost = towers.spec_cost(sel, i)
                        afford = hud.money >= cost
                        edge = mix_color(tdef.color, (255, 255, 255), 0.2)
                        self._button_state(r, spec.name, f"spec:{i}", afford, edge, "xs",
                                           f"{spec.name} : {spec.desc} (cost $ {cost})", "")
                        self.draw_button(surface, r, spec.name, f"spec:{i}", afford, edge, "xs",
                                         None, f"{spec.desc[:26]}...  $ {cost}")
                        if not afford:
                            self._unaffordable(r, f"spec:{i}", cost, hud.money)
        # vendre
        sell = pygame.Rect(pr.left + 12, pr.bottom - 40, pr.width - 24, 28)
        refund = towers.sell_value(sel)
        self._button_state(sell, f"Sell  + $ {refund}", "sell", True, _C_BAD, "xs",
                           "S: sell (partial refund)", "")
        self.draw_button(surface, sell, f"Sell  + $ {refund}", "sell", True, _C_BAD, "xs",
                         None, "")

    def _mode_label(self, mode: TargetMode) -> str:
        return {TargetMode.FIRST: "First", TargetMode.LAST: "Last",
                TargetMode.STRONGEST: "Strongest", TargetMode.WEAKEST: "Weakest",
                TargetMode.CLOSEST: "Closest"}.get(mode, str(mode))

    def _draw_power_card(self, surface: pygame.Surface, r: pygame.Rect, pk: PowerKind,
                         pdef, hud) -> None:
        cd = hud.power_cd.get(pk, 0.0)
        active = hud.power_dur.get(pk, 0.0)
        ready = cd <= 0.0
        draw_panel(surface, r, _C_PANEL, pdef.color if ready else _C_EDGE, 2)
        label = _POWER_SHORT.get(pk, pdef.name.split()[0])
        draw_text(surface, self.fonts, label, (r.centerx, r.top + 16),
                  _C_TEXT if ready else _C_DIM, "xs", "center")
        key = cfg.KEYS[pdef.key].upper()
        draw_text_mono(surface, self.fonts, f"[{key}]", (r.right - 6, r.bottom - 4), _C_MUTE,
                       "xs", "bottomright")
        if not ready:
            frac = 1.0 - (cd / pdef.cooldown if pdef.cooldown > 0 else 0.0)
            h = int((r.height - 4) * max(0.0, min(1.0, frac)))
            pygame.draw.rect(surface, (*scale_color(pdef.color, 0.5), 90),
                             (r.left + 2, r.bottom - 2 - h, r.width - 4, h))
            draw_text_mono(surface, self.fonts, f"{int(math.ceil(cd))}s",
                           (r.centerx, r.centery + 4), _C_TEXT, "xs", "center")
        elif active > 0.0:
            draw_text_mono(surface, self.fonts, f"{active:.0f}s", (r.centerx, r.centery + 4),
                           _C_GOOD, "xs", "center")
        hovered = r.collidepoint(self.mouse)
        if hovered and self._tooltip is None:
            self._tooltip = (f"{pdef.name} : {pdef.desc}  (cooldown {pdef.cooldown:.0f}s)",
                             self.mouse)
        if hovered and self.clicked:
            self.clicked = False
            self.consumed_click = True
            self._queue(f"power:{pk.value}")

    def _draw_wave_card(self, surface: pygame.Surface, wr: pygame.Rect, hud) -> None:
        self._section_label(surface, "NEXT WAVE", wr.left + 10, wr.top + 10,
                            wr.width - 20)
        # Bouton placé d'abord : la composition s'écrit dans l'espace restant.
        btn = pygame.Rect(wr.left + 10, wr.bottom - 44, wr.width - 20, 36)
        self.hud_rects["wave"] = btn.copy()
        wdef = hud.next_wave_def
        if wdef is not None:
            draw_text(surface, self.fonts, wdef.name, (wr.left + 10, wr.top + 34), _C_TEXT,
                      "sm", "topleft")
            # Composition sur une ligne, repliée automatiquement (jamais de débordement).
            comp = "   ".join(f"{group.count}x {cfg.ENEMIES[group.kind].name}"
                              for group in wdef.groups)
            body = pygame.Rect(wr.left + 10, wr.top + 58, wr.width - 20, btn.top - wr.top - 62)
            self._wrap_text(surface, comp, body, body.top, _C_DIM, "xs", 15)
        else:
            draw_text(surface, self.fonts, "last wave", (wr.left + 10, wr.top + 34),
                      _C_MUTE, "xs", "topleft")

        if hud.phase == "prepare":
            label = f"Launch now  + $ {hud.early_bonus}"
            enabled = True
        elif hud.phase == "done":
            label = "Campaign complete"
            enabled = False
        else:
            label = "Wave in progress"
            enabled = False
        self._button_state(btn, label, "next_wave", enabled, _C_GOLD, "xs",
                           "N: launch the wave and collect the early-call bonus", "")
        self.draw_button(surface, btn, label, "next_wave", enabled, _C_GOLD, "xs", None, "")

    def _draw_boss_banner(self, surface: pygame.Surface, hud) -> None:
        if not hud.boss_name:
            return
        pulse = 0.5 + 0.5 * math.sin(pygame.time.get_ticks() * 0.004)
        cx, cy = MAP_W // 2, 116
        w, h = 440, 58
        rect = pygame.Rect(cx - w // 2, cy - h // 2, w, h)
        draw_panel(surface, rect, cfg.COL["bg_deep"], _C_BAD, 2, alpha=234)
        # Liseré supérieur qui pulse doucement : signal net, sans surcharge lumineuse.
        draw_accent_rule(surface, rect.left + 16, rect.right - 16, rect.top + 9,
                         mix_color(_C_BAD, cfg.COL["bg_deep"], 0.4 + 0.3 * pulse), 2)
        draw_text_mono(surface, self.fonts, "BOSS", (rect.left + 16, rect.top + 14),
                       _C_BAD, "xs")
        draw_text(surface, self.fonts, hud.boss_name, (rect.centerx, rect.top + 12),
                  _C_TEXT, "md", "midtop")
        if hud.boss_phase:
            draw_text_mono(surface, self.fonts, hud.boss_phase, (rect.centerx, rect.bottom - 9),
                           _C_GOLD, "xs", "midbottom")

    # ---- pause / fin -------------------------------------------------------
    def draw_pause_overlay(self, surface: pygame.Surface, hud) -> None:
        self._open_modal()
        overlay = pygame.Surface((cfg.LOGICAL_W, cfg.LOGICAL_H), pygame.SRCALPHA)
        overlay.fill((0, 0, 0, 150))
        surface.blit(overlay, (0, 0))
        cx = cfg.LOGICAL_W // 2
        rect = pygame.Rect(cx - 170, 216, 340, 248)
        draw_panel(surface, rect, _C_PANEL, _C_EDGE, 2)
        draw_text(surface, self.fonts, "PAUSED", (rect.centerx, rect.top + 26), _C_TEXT, "lg",
                  "midtop")
        draw_accent_rule(surface, rect.left + 28, rect.right - 28, rect.top + 62, _C_ACCENT)
        # Action principale mise en avant, les autres restent neutres.
        opts = [("Resume", "pause", _C_ACCENT), ("Restart", "restart", _C_EDGE),
                ("Settings", "settings", _C_EDGE), ("Main menu", "menu", _C_EDGE)]
        y = rect.top + 78
        for label, action, col in opts:
            r = pygame.Rect(cx - 130, y, 260, 36)
            self._button_state(r, label, action, True, col, "sm", None, "")
            self.draw_button(surface, r, label, action, True, col, "sm", None, "")
            y += 42
        self._close_modal()

    # =========================================================================
    # TUTORIEL
    # =========================================================================
    def draw_tutorial(self, surface: pygame.Surface) -> None:
        """Écran d'introduction du tutoriel : une idée courte par diapositive.

        La navigation entre les diapositives est un état propre à l'IHM (aucune
        action émise) ; seuls « Commencer » (``tutorial_begin``) et « Passer »
        (``tutorial_skip``) remontent à game.py."""
        self._open_modal()
        self._draw_backdrop(surface)
        cx = cfg.LOGICAL_W // 2
        slides = cfg.TUTORIAL_SLIDES
        n = len(slides)
        i = max(0, min(n - 1, self.slide_index))
        title, lines, key = slides[i]

        draw_text(surface, self.fonts, "TUTORIAL", (cx, 28), _C_TEXT, "lg", "center")
        draw_accent_rule(surface, cx - 210, cx + 210, 56, _C_ACCENT)
        draw_text(surface, self.fonts, f"Game basics  -  {i + 1} / {n}", (cx, 74), _C_DIM,
                  "xs", "center")

        panel = pygame.Rect(cx - 440, 104, 880, 424)
        draw_panel(surface, panel, _C_PANEL, _C_EDGE, 2)

        # Colonne gauche : schéma dessiné en code (aucun asset externe).
        dia = pygame.Rect(panel.left + 24, panel.top + 24, 392, panel.height - 48)
        draw_panel(surface, dia, cfg.COL["bg_deep"], scale_color(_C_ACCENT, 0.5), 2)
        self._draw_tutorial_diagram(surface, dia, key)

        # Colonne droite : titre de la diapositive + deux phrases courtes.
        tx = dia.right + 30
        tw = panel.right - 26 - tx
        draw_text(surface, self.fonts, title, (tx, panel.top + 44), _C_ACCENT, "lg", "topleft")
        draw_accent_rule(surface, tx, tx + 200, panel.top + 86, _C_ACCENT, 2)
        y = panel.top + 118
        for ln in lines:
            y = self._wrap_text(surface, ln, pygame.Rect(tx, y, tw, 0), y, _C_TEXT, "md", 26)
            y += 12
        draw_text(surface, self.fonts, "Use the Previous / Next buttons to navigate.",
                  (tx, panel.bottom - 36), _C_MUTE, "xs", "topleft")

        # Points de progression : avancement lisible d'un coup d'œil.
        dot_y = panel.bottom - 20
        dot_x0 = cx - (n - 1) * 9
        for d in range(n):
            col = _C_ACCENT if d == i else _C_EDGE
            pygame.draw.circle(surface, col, (dot_x0 + d * 18, dot_y), 4 if d == i else 3)

        # Boutons
        by = cfg.LOGICAL_H - 62
        skip = pygame.Rect(cx - 440, by, 150, 42)
        self._button_state(skip, "Skip", "tutorial_skip", True, _C_EDGE, "sm",
                           "Skip and mark the tutorial as seen.", "")
        self.draw_button(surface, skip, "Skip", "tutorial_skip", True, _C_EDGE, "sm", None, "")

        prev = pygame.Rect(cx + 120, by, 150, 42)
        if i > 0 and self._tut_nav(prev):
            i = max(0, i - 1)
            self.slide_index = i
        self.draw_button(surface, prev, "Previous", "tutorial_prev", i > 0, _C_EDGE, "sm",
                         None, "")

        nxt = pygame.Rect(cx + 290, by, 150, 42)
        if i < n - 1:
            if self._tut_nav(nxt):
                self.slide_index = min(n - 1, i + 1)
            self.draw_button(surface, nxt, "Next", "tutorial_next", True, _C_ACCENT, "sm",
                             None, "")
        else:
            self._button_state(nxt, "Start", "tutorial_begin", True, _C_ACCENT, "sm",
                               "Start a short guided game.", "")
            self.draw_button(surface, nxt, "Start", "tutorial_begin", True, _C_ACCENT,
                             "sm", None, "")
        self._close_modal()

    def _tut_nav(self, rect: pygame.Rect) -> bool:
        """Clic sur un bouton de navigation de diapositive (état purement IHM).

        Émet aussi « ui_nav » : game.py s'en sert uniquement pour jouer le clic de
        confirmation, la diapositive étant déjà mise à jour ici même."""
        if rect.collidepoint(self.mouse) and self.clicked:
            self.clicked = False
            self.consumed_click = True
            self._queue("ui_nav")
            return True
        return False

    def _draw_tutorial_diagram(self, surface: pygame.Surface, rect: pygame.Rect,
                               key: str) -> None:
        """Schéma pédagogique par diapositive, en primitives pygame.

        Réutilise le langage visuel du jeu (cases de construction, encoches de tour,
        ennemis, chemin) : aucune image externe, aucune nouvelle constante."""
        cx, cy = rect.centerx, rect.centery
        build_col = _C_ACCENT_ALT

        def cell(x: float, y: float, r: int = 22) -> None:
            pygame.draw.rect(surface, scale_color(build_col, 0.18),
                             pygame.Rect(x - r, y - r, 2 * r, 2 * r), border_radius=4)
            pygame.draw.rect(surface, scale_color(build_col, 0.6),
                             pygame.Rect(x - r, y - r, 2 * r, 2 * r), 2, border_radius=4)

        def tower(x: float, y: float, col=_C_ACCENT) -> None:
            pygame.draw.polygon(surface, col, [(x, y - 16), (x - 14, y + 12), (x + 14, y + 12)])
            pygame.draw.circle(surface, scale_color(col, 0.6), (int(x), int(y)), 4)

        def enemy(x: float, y: float, col=_C_BAD, r: int = 7) -> None:
            pygame.draw.circle(surface, col, (int(x), int(y)), r)
            pygame.draw.circle(surface, scale_color(col, 0.6), (int(x), int(y)), r, 1)

        def arrow(x1: float, y1: float, x2: float, y2: float, col=_C_DIM) -> None:
            pygame.draw.line(surface, col, (x1, y1), (x2, y2), 2)
            ang = math.atan2(y2 - y1, x2 - x1)
            for s in (-1, 1):
                pygame.draw.line(surface, col, (x2, y2),
                                 (x2 - 10 * math.cos(ang - s * 0.5),
                                  y2 - 10 * math.sin(ang - s * 0.5)), 2)

        if key == "objective":
            path = [(rect.left + 36, cy + 44), (cx - 30, cy + 44),
                    (cx - 30, cy - 34), (rect.right - 66, cy - 34)]
            pygame.draw.lines(surface, scale_color(_C_ACCENT, 0.45), False, path, 12)
            pygame.draw.lines(surface, _C_ACCENT, False, path, 2)
            enemy(path[0][0], path[0][1], r=8)
            enemy(path[2][0], path[2][1], r=8)
            bx, by = path[-1]
            pts = [(bx + 34, by), (bx + 16, by - 22), (bx + 16, by + 22)]
            pygame.draw.polygon(surface, _C_GOOD, pts)
            pygame.draw.polygon(surface, scale_color(_C_GOOD, 0.6), pts, 2)
            draw_text(surface, self.fonts, "BASE", (bx + 8, by + 30), _C_GOOD, "xs", "midtop")
            draw_text(surface, self.fonts, "enemies follow the path",
                      (rect.left + 30, cy + 70), _C_DIM, "xs", "topleft")

        elif key == "tower":
            pygame.draw.circle(surface, scale_color(_C_ACCENT, 0.4), (cx, cy), 72, 1)
            cell(cx, cy)
            tower(cx, cy)
            enemy(rect.right - 46, cy - 44)
            arrow(rect.left + 40, cy + 74, cx - 30, cy + 30)
            draw_text(surface, self.fonts, "blue tile", (cx, cy + 40), build_col, "xs",
                      "midtop")
            draw_text(surface, self.fonts, "tower range", (cx, cy - 80), _C_DIM, "xs",
                      "midtop")

        elif key == "money":
            pygame.draw.circle(surface, _C_GOLD, (rect.left + 64, cy - 34), 26)
            pygame.draw.circle(surface, scale_color(_C_GOLD, 0.5), (rect.left + 64, cy - 34),
                               26, 2)
            draw_text(surface, self.fonts, "$", (rect.left + 64, cy - 34), cfg.COL["bg_deep"],
                      "md", "center")
            enemy(rect.left + 64, cy + 48, r=8)
            arrow(rect.left + 64, cy + 34, rect.left + 64, cy + 2)
            card = pygame.Rect(rect.right - 150, cy - 48, 118, 96)
            draw_panel(surface, card, _C_PANEL, _C_EDGE, 2)
            tower(card.centerx, card.top + 32, _C_GOLD)
            draw_text(surface, self.fonts, "Tower", (card.centerx, card.bottom - 18), _C_DIM,
                      "xs", "center")
            arrow(card.left - 20, cy, rect.left + 104, cy)
            draw_text(surface, self.fonts, "kills  ->  gold  ->  towers",
                      (rect.centerx, rect.bottom - 26), _C_DIM, "xs", "center")

        elif key == "enemy":
            specs = [(_C_BAD, "Fast"), (cfg.DAMAGE_COLORS[DamageType.ICE], "Armored"),
                     (_C_ACCENT_ALT, "Flying")]
            x = rect.left + 76
            for idx, (col, name) in enumerate(specs):
                if idx == 1:
                    pygame.draw.polygon(surface, col, [(x, cy - 12), (x + 12, cy),
                                                       (x, cy + 12), (x - 12, cy)])
                elif idx == 2:
                    pygame.draw.polygon(surface, col, [(x, cy - 13), (x + 13, cy + 11),
                                                       (x - 13, cy + 11)])
                else:
                    enemy(x, cy, col, 10)
                draw_text(surface, self.fonts, name, (x, cy + 34), _C_DIM, "xs", "center")
                x += 112
            draw_text(surface, self.fonts, "Adapt your towers to each type!",
                      (rect.centerx, rect.top + 30), _C_ACCENT, "sm", "center")

        elif key == "wave":
            x = rect.left + 42
            for _ in range(2):
                for k in range(3):
                    enemy(x + k * 26, cy - 26, _C_BAD, 7)
                x += 96
            enemy(x - 96 + 78, cy + 8, _C_BAD, 7)
            arrow(rect.left + 40, cy + 66, rect.right - 40, cy + 66, _C_ACCENT)
            btn = pygame.Rect(rect.right - 172, rect.top + 26, 142, 34)
            draw_panel(surface, btn, mix_color(_C_PANEL, _C_GOLD, 0.16), _C_GOLD, 2)
            draw_text(surface, self.fonts, "Launch now", (btn.centerx, btn.centery),
                      _C_GOLD, "xs", "center")
            draw_text(surface, self.fonts, "successive waves", (rect.left + 42, cy + 80),
                      _C_DIM, "xs", "topleft")

        elif key == "upgrade":
            tower(rect.left + 92, cy + 18)
            for lvl in range(3):
                pygame.draw.circle(surface, _C_GOOD if lvl < 1 else _C_EDGE,
                                   (rect.left + 72 + lvl * 20, cy + 60), 5)
            arrow(cx + 4, cy + 26, cx + 4, cy - 30, _C_GOOD)
            t2 = rect.right - 116
            tower(t2, cy + 18, _C_GOOD)
            for lvl in range(3):
                pygame.draw.circle(surface, _C_GOOD, (t2 - 20 + lvl * 20, cy + 60), 5)
            draw_text(surface, self.fonts, "level 1", (rect.left + 92, cy + 76), _C_DIM, "xs",
                      "center")
            draw_text(surface, self.fonts, "level 3", (t2, cy + 76), _C_GOOD, "xs", "center")
            draw_text(surface, self.fonts, "Upgrade", (cx + 4, cy - 48), _C_GOOD, "xs",
                      "center")

    def draw_tutorial_overlay(self, surface: pygame.Surface, hud) -> None:
        """Repères de la session guidée : consigne + zone exacte à cliquer surlignée.

        Lit uniquement ``hud.tutorial_step`` / ``hud.tutorial_cell`` et les zones
        mémorisées dans ``self.hud_rects`` (aucune constante de mise en page
        dupliquée ; le surlignage suit donc la vraie position des widgets)."""
        step = next((s for s in cfg.TUTORIAL_STEPS if s[0] == hud.tutorial_step), None)
        if step is None:
            return
        sid, consigne, indication = step
        pulse = 0.5 + 0.5 * math.sin(pygame.time.get_ticks() * 0.006)

        # Zone cible : une case de la carte (étape « place ») ou une zone du HUD.
        target: pygame.Rect | None = None
        if sid == "place" and hud.tutorial_cell is not None:
            cxx, cyy = hud.tutorial_cell
            target = pygame.Rect(cxx * cfg.TILE, cyy * cfg.TILE, cfg.TILE, cfg.TILE)
        elif sid == "panel":
            target = self.hud_rects.get("upgrade") or self.hud_rects.get("panel")
        elif sid in ("build", "wave"):
            target = self.hud_rects.get(sid)

        # Consigne : bandeau discret en haut de la carte.
        bw = text_surface(self.fonts, consigne, "sm", _C_TEXT).get_width() + 34
        banner = pygame.Rect(0, TOPBAR_H + 10, bw, 32)
        banner.centerx = MAP_W // 2
        draw_panel(surface, banner, cfg.COL["bg_deep"], _C_ACCENT, 2, alpha=238)
        draw_text(surface, self.fonts, consigne, (banner.centerx, banner.centery), _C_TEXT,
                  "sm", "center")

        if sid == "goal" or target is None:
            if indication:
                draw_text(surface, self.fonts, indication, (banner.centerx, banner.bottom + 12),
                          _C_ACCENT, "xs", "midtop")
            return

        # Surlignage : contour pulsant + coins, autour de la zone à cliquer.
        ring = pygame.Rect(target).inflate(10, 10)
        ring.clamp_ip(pygame.Rect(0, 0, cfg.LOGICAL_W, cfg.LOGICAL_H))
        col = mix_color(_C_ACCENT, (255, 255, 255), 0.25 + 0.35 * pulse)
        pygame.draw.rect(surface, col, ring, 3, border_radius=8)
        for px, py in ((ring.left, ring.top), (ring.right, ring.top),
                       (ring.left, ring.bottom), (ring.right, ring.bottom)):
            pygame.draw.circle(surface, col, (px, py), 4)

        # Étiquette d'action + connecteur vers la cible.
        if indication:
            iw = text_surface(self.fonts, indication, "xs", _C_ACCENT).get_width() + 22
            ih = 26
            above = target.top - ih - 14 > TOPBAR_H + 4
            lx = target.centerx - iw // 2
            ly = (target.top - ih - 14) if above else (target.bottom + 14)
            lx = max(8, min(lx, cfg.LOGICAL_W - iw - 8))
            ly = max(TOPBAR_H + 4, min(ly, cfg.LOGICAL_H - ih - 8))
            lab = pygame.Rect(lx, ly, iw, ih)
            draw_panel(surface, lab, cfg.COL["bg_deep"], _C_ACCENT, 2, alpha=238)
            draw_text(surface, self.fonts, indication, (lab.centerx, lab.centery), _C_ACCENT,
                      "xs", "center")
            sx = lab.centerx
            sy = lab.bottom if above else lab.top
            ex = max(target.left, min(sx, target.right))
            ey = target.top if above else target.bottom
            pygame.draw.line(surface, scale_color(_C_ACCENT, 0.85), (sx, sy), (ex, ey), 2)

    def draw_end(self, surface: pygame.Surface, report: RunReport, result: RunResult) -> None:
        self._open_modal()
        surface.fill(cfg.COL["bg"])
        self._draw_backdrop(surface)
        cx = cfg.LOGICAL_W // 2
        victory = result.victory and not result.infinite
        title = (("TRAINING COMPLETE" if victory else "TRAINING ENDED") if result.training else
                 ("VICTORY" if victory else ("GAME OVER" if not result.infinite else "INFINITE")))
        col = _C_ACCENT_ALT if (result.infinite and result.victory) else (
            _C_GOOD if victory else _C_BAD)
        draw_text_glow(surface, self.fonts, title, (cx, 74), col, "huge", "center", col)
        draw_accent_rule(surface, cx - 240, cx + 240, 128, col)
        lmod = cfg.LEVEL_MODS[result.level_id - 1]
        draw_text(surface, self.fonts,
                  ("TRAINING SANDBOX  -  " if result.training else "")
                  + f"{lmod.name} - {cfg.DIFFICULTIES[result.difficulty].name}"
                  + ("  (infinite)" if result.infinite else ""),
                  (cx, 138), _C_DIM, "md", "midtop")
        if not result.infinite and not result.training:
            draw_stars(surface, cx, 180, report.stars, 16)

        # Deux volets côte à côte : le résultat brut à gauche, la progression à droite.
        # Cette répartition exploite la largeur libre (1280 px) et remplace l'empilement
        # vertical, qui finissait par toucher la rangée de boutons quand beaucoup de
        # récompenses tombaient d'un coup.
        top, ph = 214, 330
        left = pygame.Rect(cx - 560, top, 520, ph)
        right = pygame.Rect(cx + 40, top, 520, ph)
        edge = mix_color(_C_EDGE, col, 0.45)
        draw_panel(surface, left, _C_PANEL, edge, 2)
        draw_panel(surface, right, _C_PANEL, edge, 2)

        # --- volet gauche : résultat de la partie ---
        self._panel_header(surface, left, "RESULT", col)
        rows = [
            ("Score", f"{report.score}"),
            ("Waves cleared", f"{result.waves_cleared}"),
            ("Kills", f"{result.kills}"),
            ("Lives left", f"{int(max(0.0, result.lives_left))}/{result.lives_start}"),
            ("XP earned", f"+{report.xp_gained}"),
            ("Battle pass XP", f"+{report.battle_pass_xp_gained}"),
            ("Crowns earned", f"+{report.crowns_gained}"),
            ("Player level", f"{report.level_before} -> {report.level_after}"),
            ("Talent points", f"+{report.talent_points_gained}"),
        ]
        yy = left.top + 52
        for i, (label, value) in enumerate(rows):
            if i % 2 == 0:                          # bandes alternées : lecture ligne à ligne
                band = pygame.Rect(left.left + 8, yy - 4, left.width - 16, 24)
                pygame.draw.rect(surface, _C_PANEL_HI, band, border_radius=3)
            draw_text(surface, self.fonts, label, (left.left + 18, yy), _C_DIM, "sm", "topleft")
            draw_text_mono(surface, self.fonts, value, (left.right - 18, yy), _C_TEXT, "sm",
                           "topright")
            yy += 28
        badge = left.bottom - 44                    # badges empilés : jamais superposés
        if report.new_best_score:
            draw_text(surface, self.fonts, "NEW BEST SCORE", (left.centerx, badge),
                      _C_GOLD, "xs", "center")
            badge += 20
        if report.leaderboard_rank is not None:
            draw_text_mono(surface, self.fonts, f"Infinite rank: #{report.leaderboard_rank}",
                           (left.centerx, badge), _C_ACCENT_ALT, "xs", "center")

        # --- volet droit : déblocages et progression ---
        self._panel_header(surface, right, "PROGRESSION", _C_ACCENT)
        ry = right.top + 52
        if report.unlocked_level is not None:
            nxt = cfg.LEVEL_MODS[report.unlocked_level - 1]
            ry = self._progression_line(surface, right, f"New level: {nxt.name}",
                                        _C_GOOD, ry)
        if report.new_towers:
            names = ", ".join(cfg.TOWERS[k].name for k in report.new_towers)
            ry = self._progression_line(surface, right, f"New towers: {names}",
                                        _C_GOOD, ry)
        for d in report.unlocked_difficulties:
            ry = self._progression_line(
                surface, right, f"Difficulty unlocked: {cfg.DIFFICULTIES[d].name}", _C_GOOD, ry)
        for name, xp in report.achievements[:3]:
            ry = self._progression_line(surface, right, f"Achievement: {name}   +{xp} XP",
                                        _C_GOLD, ry)
        objective_by_id = battle_pass.WEEKLY_OBJECTIVE_BY_ID
        for objective_id in report.weekly_objectives_completed:
            objective = objective_by_id.get(objective_id)
            if objective is not None:
                ry = self._progression_line(
                    surface, right,
                    f"Weekly goal: {objective.title}   +{objective.xp_reward} pass XP",
                    _C_GOLD, ry)
        if result.daily:
            ry = self._progression_line(
                surface, right, f"Daily challenge ({result.daily_day}) : XP x{result.xp_mult:.2f}",
                _C_ACCENT_ALT, ry)
        if report.ghost_saved:
            ry = self._progression_line(surface, right,
                                        "Trace saved: ghost challenge available", _C_ACCENT_ALT,
                                        ry)
        if ry == right.top + 52:
            draw_text(surface, self.fonts, "nothing unlocked this time",
                      (right.centerx, right.top + 70), _C_MUTE, "sm", "center")

        # --- actions : « Rejouer » mise en avant, les deux sorties en retrait ---
        by = cfg.LOGICAL_H - 68
        items = [("Retry", "retry", _C_GOOD, icon_play),
                 (("Adjust test" if result.training else "Level select"),
                  ("training_setup_back" if result.training else "back"), _C_EDGE, None),
                 ("Statistics", "run_stats", _C_ACCENT_ALT, icon_book),
                 ("Main menu", "menu", _C_EDGE, None)]
        bw, g = 190, 12
        bx = cx - (len(items) * bw + (len(items) - 1) * g) // 2
        for label, action, c, ico in items:
            r = pygame.Rect(bx, by, bw, 46)
            self._button_state(r, label, action, True, c, "sm", None, "")
            self.draw_button(surface, r, label, action, True, c, "sm", None, "",
                             icon=ico, icon_color=c)
            bx += bw + g
        self._close_modal()

    def _panel_header(self, surface: pygame.Surface, rect: pygame.Rect, title: str,
                      color) -> None:
        """Bandeau d'intitulé d'un volet de fin de partie : intitulé + filet teinté."""
        draw_text(surface, self.fonts, title, (rect.left + 16, rect.top + 12), color, "sm",
                  "topleft")
        draw_accent_rule(surface, rect.left + 16, rect.right - 16, rect.top + 34, color, 1)

    def _progression_line(self, surface: pygame.Surface, rect: pygame.Rect, text: str,
                          color, y: float) -> float:
        """Ligne de déblocage (puce + texte replié) ; renvoie l'ordonnée suivante."""
        pygame.draw.rect(surface, color, (rect.left + 16, int(y) + 5, 4, 4), border_radius=1)
        return self._wrap_text(surface, text, pygame.Rect(rect.left + 28, y, rect.width - 44, 20),
                               y, color, "xs", 15) + 8

    # =========================================================================
    # Aides au dessin
    # =========================================================================
    def _tower_glyph(self, surface: pygame.Surface, center: tuple[float, float], r: float,
                     tdef, enabled: bool) -> None:
        color = tdef.color if enabled else scale_color(tdef.color, 0.3)
        name = tdef.kind.value
        size = sprites.fit_size("towers", name, r, 1.0)
        ts = sprites.sprite("towers", name, size, None, 255 if enabled else 90,
                            variant=self.save.wardrobe.equipped.get(name))
        if ts is not None:
            sprites.blit_center(surface, ts, center[0], center[1])
        else:
            sides = 0 if tdef.attack == AttackStyle.BULLET else (
                6 if tdef.attack in (AttackStyle.MORTAR, AttackStyle.FROST) else 3)
            if sides > 0:
                pts = [(center[0] + r * math.cos(i * 2 * math.pi / sides),
                        center[1] + r * math.sin(i * 2 * math.pi / sides))
                       for i in range(sides)]
                pygame.draw.polygon(surface, color, pts)
            else:
                pygame.draw.circle(surface, color, (int(center[0]), int(center[1])), int(r))
            pygame.draw.circle(surface, scale_color(color, 0.6),
                               (int(center[0]), int(center[1])), max(1, int(r * 0.3)))

    def _wrap_text(self, surface: pygame.Surface, text: str, rect: pygame.Rect, y: float,
                   color, key: str = "xs", line_h: int | None = None) -> float:
        """Texte replié à la largeur de `rect`, renvoie l'ordonnée du bloc suivant.

        L'interligne ne peut jamais être inférieur à la hauteur de ligne réelle de la
        police (sinon les jambages d'une ligne empiètent sur la suivante) : `line_h`
        ne sert donc qu'à *élargir* l'espacement."""
        step = max(line_h or 0, self.fonts.get(key).get_linesize())
        words = text.split()
        line = ""
        for word in words:
            trial = f"{line} {word}".strip()
            if text_surface(self.fonts, trial, key, color).get_width() > rect.width and line:
                draw_text(surface, self.fonts, line, (rect.left, y), color, key, "topleft")
                y += step
                line = word
            else:
                line = trial
        if line:
            draw_text(surface, self.fonts, line, (rect.left, y), color, key, "topleft")
            y += step
        return y

    def _draw_toasts(self, surface: pygame.Surface, in_game: bool = False) -> None:
        # En jeu, les toasts s'arrêtent à gauche de la barre latérale.
        x = MAP_W - 16 if in_game else cfg.LOGICAL_W - 16
        y = cfg.LOGICAL_H - 200
        for toast in self.toasts:
            txt, color, life = toast[0], toast[1], toast[2]
            alpha = max(0.0, min(1.0, life / 0.6))
            col = mix_color(cfg.COL["bg"], color, alpha)
            draw_text(surface, self.fonts, txt, (x, y), col, "sm", "bottomright")
            y -= 22

    def draw_tooltip(self, surface: pygame.Surface) -> None:
        if self._tooltip is None:
            return
        text, pos = self._tooltip
        lines = [ln for ln in text.split("\n") if ln]
        if not lines:
            return
        w = max(text_surface(self.fonts, ln, "xs", _C_TEXT).get_width() for ln in lines) + 16
        h = 8 + len(lines) * 16
        x = min(pos[0] + 16, cfg.LOGICAL_W - w - 6)
        y = min(pos[1] + 16, cfg.LOGICAL_H - h - 6)
        rect = pygame.Rect(x, y, w, h)
        draw_panel(surface, rect, cfg.COL["bg_deep"], _C_EDGE, 2, alpha=240)
        yy = rect.top + 4
        for ln in lines:
            draw_text(surface, self.fonts, ln, (rect.left + 8, yy), _C_TEXT, "xs", "topleft")
            yy += 16
