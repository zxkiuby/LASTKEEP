"""main.py - Point d'entrée : fenêtre redimensionnable, letterbox, boucle 60 FPS.

Rôle
----
Ce fichier ne contient **aucune logique de jeu** : il possède la fenêtre, l'horloge et
l'adaptation de résolution. Le jeu lui-même vit dans game.Game, qui travaille toujours
dans une résolution logique fixe de 1280 x 720.

Adaptation d'affichage (letterbox)
----------------------------------
Le jeu est rendu dans une Surface logique de 1280 x 720, puis mise à l'échelle (ratio
16:9 conservé) et centrée dans la fenêtre, avec des bandes noires si nécessaire. La
souris subit la transformation inverse via `Game.to_logical`, ce qui garantit que les
clics tombent toujours sur les bons éléments quelle que soit la taille de la fenêtre.

Boucle
------
    événements  -> Game.handle_events(events)
    souris      -> Game.to_logical(pygame.mouse.get_pos(), taille_fenetre)
    simulation + rendu -> Game.step(surface_logique, dt)
    présentation -> mise à l'échelle de la surface logique vers la fenêtre
`dt` est mesuré par l'horloge et borné côté simulation (MAX_FRAME_TIME) : les ralentissements
ne provoquent jamais de rattrapage massif.

Options de ligne de commande
----------------------------
    python main.py                      lancement normal (1280x720, redimensionnable)
    python main.py --fullscreen         plein écran (bureau étiré, ratio conservé)
    python main.py --seed 12345         partie déterministe (utile pour tester)
    python main.py --vsync              synchronisation verticale (si supportée)
    python main.py --selftest           test automatique sans fenêtre (voir _selftest)

Journaux et erreurs
-------------------
Le build Windows n'a pas de console : tout passe par diagnostics.py (fichier
`%LOCALAPPDATA%\\LASTKEEP\\logs\\lastkeep.log`). Une erreur fatale est journalisée avec sa
pile complète et signalée au joueur par une boîte de dialogue.
"""
from __future__ import annotations

import argparse
import os
import sys
import tempfile
import time
from datetime import date
from typing import Sequence

import pygame

import config as cfg
import diagnostics
import gameclock
import logo
import sprites
from audio import AudioManager
from game import Game
from save import SaveManager
from ui import Fonts, draw_text

# Couleur des bandes du letterbox (identiques au fond du jeu : pas de bord visible).
_LETTERBOX: tuple[int, int, int] = cfg.COL["bg"]


# =============================================================================
# Fenêtre
# =============================================================================


def _desktop() -> tuple[int, int]:
    try:
        return pygame.display.get_desktop_sizes()[0]
    except (AttributeError, IndexError, pygame.error):
        info = pygame.display.Info()
        return (info.current_w or 1920, info.current_h or 1080)


def _apply_display(mode: str, size_index: int, vsync: bool) -> pygame.Surface:
    """Crée la fenêtre selon le mode : windowed (16:9, redimensionnable), fullscreen (plein écran
    exclusif à la résolution du bureau) ou borderless (fenêtre sans bordure plein bureau).
    Le rendu logique 1280x720 est ensuite centré avec bandes (letterbox) quelle que soit la taille
    réelle : aucune déformation, aucune bande manquante."""
    dw, dh = _desktop()
    flags = 0
    if mode == "fullscreen":
        flags, size = pygame.FULLSCREEN, (0, 0)
    elif mode == "borderless":
        flags, size = pygame.NOFRAME, (dw, dh)
        os.environ["SDL_VIDEO_WINDOW_POS"] = "0,0"
    else:
        flags = pygame.RESIZABLE
        sizes = [s for s in cfg.WINDOW_SIZES if s[0] <= dw * 0.97 and s[1] <= dh * 0.92] or [cfg.WINDOW_SIZES[0]]
        want = cfg.WINDOW_SIZES[max(0, min(len(cfg.WINDOW_SIZES) - 1, size_index))]
        size = want if want in sizes else sizes[-1]
        os.environ.pop("SDL_VIDEO_WINDOW_POS", None)
    if vsync:
        flags |= pygame.SCALED
    try:
        return pygame.display.set_mode(size, flags, vsync=1 if vsync else 0)
    except (pygame.error, TypeError):
        try:
            return pygame.display.set_mode(size, flags)
        except pygame.error as exc:
            diagnostics.log.warning("mode d'affichage %s refusé (%s) : fenêtre classique", mode, exc)
            return pygame.display.set_mode(cfg.WINDOW_SIZES[1], pygame.RESIZABLE)


ASPECT_W, ASPECT_H = 16, 9


def _set_dpi_aware() -> None:
    """Windows : sans cela, un affichage à 125 % / 150 % agrandit la fenêtre de façon floue et
    peut la rendre plus grande que l'écran (proportions faussées)."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)      # par moniteur
        except (AttributeError, OSError):
            ctypes.windll.user32.SetProcessDPIAware()
    except Exception as exc:                                    # noqa: BLE001 - consigné
        diagnostics.log.warning("DPI awareness indisponible : %s", exc)


def _snap_16_9(w: int, h: int, prev: tuple[int, int] | None = None) -> tuple[int, int]:
    """Plus proche taille 16:9 (utilisé par --size)."""
    w, h = max(640, w), max(360, h)
    if prev is not None and abs(w - prev[0]) < abs(h - prev[1]):
        return int(round(h * ASPECT_W / ASPECT_H)), h
    return w, int(round(w * ASPECT_H / ASPECT_W))


def _build_icon() -> pygame.Surface:
    """Icône cohérente avec l'asset : blason doré et forteresse en pierre."""
    size = 64
    icon = pygame.Surface((size, size), pygame.SRCALPHA)
    sky_top, sky_low = (10, 13, 23), (38, 31, 51)
    for i in range(size):
        icon.fill((*mix(sky_top, sky_low, i / (size - 1)), 255), (0, i, size, 1))
    for pos, color in (((8, 11), (132, 147, 176)), ((55, 9), (250, 220, 150)),
                       ((53, 29), (132, 147, 176)), ((12, 49), (224, 184, 96))):
        pygame.draw.rect(icon, color, (*pos, 2, 2))
    outer = [(32, 4), (55, 13), (53, 41), (32, 60), (11, 41), (9, 13)]
    pygame.draw.polygon(icon, (3, 5, 11), [(x, y + 3) for x, y in outer])
    pygame.draw.polygon(icon, (108, 74, 40), [(x, y + 1) for x, y in outer])
    pygame.draw.polygon(icon, (224, 184, 96), outer)
    inner = [(32, 10), (49, 17), (47, 38), (32, 52), (17, 38), (15, 17)]
    pygame.draw.polygon(icon, (28, 33, 48), inner)

    stone, light = (204, 198, 185), (242, 235, 213)
    pygame.draw.rect(icon, (108, 74, 40), pygame.Rect(18, 43, 28, 7))
    pygame.draw.rect(icon, stone, pygame.Rect(19, 30, 7, 14))
    pygame.draw.rect(icon, stone, pygame.Rect(28, 25, 9, 19))
    pygame.draw.rect(icon, stone, pygame.Rect(39, 30, 7, 14))
    pygame.draw.rect(icon, light, pygame.Rect(18, 28, 8, 4))
    pygame.draw.rect(icon, light, pygame.Rect(27, 22, 11, 4))
    pygame.draw.rect(icon, light, pygame.Rect(39, 28, 8, 4))
    pygame.draw.polygon(icon, (224, 184, 96), [(18, 30), (22, 22), (26, 30)])
    pygame.draw.polygon(icon, (224, 184, 96), [(38, 30), (42, 22), (46, 30)])
    pygame.draw.polygon(icon, (250, 220, 150), [(27, 25), (32, 16), (38, 25)])
    pygame.draw.rect(icon, (250, 220, 150), pygame.Rect(31, 16, 3, 7))
    pygame.draw.rect(icon, (28, 33, 48), pygame.Rect(30, 35, 5, 9))
    pygame.draw.rect(icon, (28, 33, 48), pygame.Rect(21, 34, 3, 4))
    pygame.draw.rect(icon, (28, 33, 48), pygame.Rect(41, 34, 3, 4))
    for x, y, bottom in ((19, 30, 42), (28, 25, 42), (39, 30, 42)):
        pygame.draw.line(icon, light, (x, y), (x, bottom), 1)
    return icon


def mix(a, b, t: float):
    """Petit mélange linéaire local (évite d'importer particles.py dans main.py)."""
    return (int(a[0] + (b[0] - a[0]) * t), int(a[1] + (b[1] - a[1]) * t),
            int(a[2] + (b[2] - a[2]) * t))


def _present(logical: pygame.Surface, window: pygame.Surface) -> None:
    """Met la surface logique à l'échelle dans la fenêtre (letterbox centré)."""
    win_w, win_h = window.get_size()
    lw, lh = logical.get_size()
    scale = min(win_w / lw, win_h / lh)
    dw, dh = max(1, int(lw * scale)), max(1, int(lh * scale))
    off_x, off_y = (win_w - dw) // 2, (win_h - dh) // 2

    window.fill(_LETTERBOX)
    if (dw, dh) == (lw, lh):
        window.blit(logical, (off_x, off_y))    # 1:1 : aucun coût de mise à l'échelle
    else:
        window.blit(pygame.transform.smoothscale(logical, (dw, dh)), (off_x, off_y))
    pygame.display.flip()


# =============================================================================
# Écran de chargement
# =============================================================================


class _LoadingScreen:
    """Logo, barre segmentée et étape en cours pendant l'initialisation.

    Chaque `step()` redessine l'écran et traite la fermeture de la fenêtre : le jeu reste
    réactif même si une étape est longue. L'écran reste affiché au moins MIN_SECONDS pour
    ne pas clignoter sur une machine rapide.
    """

    MIN_SECONDS = 1.2

    def __init__(self, window: pygame.Surface, logical: pygame.Surface) -> None:
        self.window, self.logical = window, logical
        self.fonts = Fonts()
        self.t0 = time.monotonic()

    def step(self, label: str, progress: float) -> None:
        self._draw(label, progress)
        pygame.event.pump()
        if pygame.event.get(pygame.QUIT):
            raise SystemExit(0)

    def finish(self) -> None:
        self.step("Ready", 1.0)
        while time.monotonic() - self.t0 < self.MIN_SECONDS:
            pygame.time.wait(20)
            self.step("Ready", 1.0)

    def _draw(self, label: str, progress: float) -> None:
        surf = self.logical
        w = cfg.LOGICAL_W
        surf.fill(cfg.COL["bg_deep"])
        mark = logo.logo_surface()
        surf.blit(mark, ((w - mark.get_width()) // 2, 250))
        draw_text(surf, self.fonts, "T O W E R   D E F E N S E", (w // 2, 334),
                  cfg.COL["accent"], "sm", "center")
        # Barre segmentée mate (même langage que l'interface : aplats, aucun halo).
        bx, by, bw, bh = w // 2 - 180, 410, 360, 14
        pygame.draw.rect(surf, cfg.COL["panel"], (bx, by, bw, bh))
        pygame.draw.rect(surf, cfg.COL["panel_edge"], (bx, by, bw, bh), 2)
        segs = 28
        seg_w = (bw - 8) / segs
        lit = int(round(segs * max(0.0, min(1.0, progress))))
        for i in range(lit):
            x = bx + 4 + int(i * seg_w)
            pygame.draw.rect(surf, cfg.COL["gold"], (x, by + 4, max(2, int(seg_w) - 2), bh - 8))
        draw_text(surf, self.fonts, label, (w // 2, by + bh + 14), cfg.COL["text_dim"],
                  "xs", "midtop")
        draw_text(surf, self.fonts, f"v{cfg.GAME_VERSION}", (w - 18, cfg.LOGICAL_H - 14),
                  cfg.COL["text_mute"], "xs", "bottomright")
        _present(surf, self.window)


def _warm_sprites() -> None:
    """Charge tous les sprites au démarrage : pas d'à-coup à la première partie."""
    from config import EnemyKind, TowerKind
    loaded = sum(1 for k in TowerKind if sprites.sprite("towers", k.value, 32) is not None)
    base = [k for k in EnemyKind if k not in cfg.ENEMY_SHEET]            # hors événements
    loaded += sum(1 for k in base if sprites.sprite("mobs", k.value, 32) is not None)
    diagnostics.log.info("sprites chargés : %d / %d (événements : à la demande)", loaded,
                         len(TowerKind) + len(base))


# =============================================================================
# Musiques du joueur
# =============================================================================

_MUSIC_README = """LASTKEEP - vos musiques / your music
=====================================
Deposez ici vos propres fichiers audio (.ogg, .mp3, .wav, .flac) : ils s'ajoutent aux
musiques fournies avec le jeu et jouent dans un ordre aleatoire.
Drop your own audio files here (.ogg, .mp3, .wav, .flac): they are added to the music that
ships with the game and play in random order.

  menu\\    -> musique des menus / menu music
  battle\\  -> musique en partie / in-game music   (alias : game, ingame, combat)
  boss\\    -> musique des boss / boss music        (sinon : battle / else: battle)

Des fichiers poses directement dans ce dossier servent pour le menu ET la partie.
Files placed directly in this folder are used for both the menu and in-game.
Retirez-les pour revenir aux musiques fournies / remove them to go back to the bundled music.

Utilisez uniquement des musiques dont vous avez les droits (vos fichiers, libres de droits...).
Only use music you have the rights to.
"""


def _setup_music(audio: AudioManager, save: SaveManager) -> None:
    """Branche les dossiers Music/ (installation + profil) ; crée celui du profil au besoin."""
    user_dir = save.directory / "Music"
    try:
        for sub in ("menu", "battle", "boss"):
            (user_dir / sub).mkdir(parents=True, exist_ok=True)
        readme = user_dir / "LISEZMOI-README.txt"
        if not readme.exists():
            readme.write_text(_MUSIC_README, encoding="utf-8")
    except OSError as exc:
        diagnostics.log.warning("dossier Music du profil indisponible (%s) : %s", user_dir, exc)
    audio.set_music_dirs([diagnostics.resource_path("Music"), user_dir])


# =============================================================================
# Boucle principale
# =============================================================================


def run(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="LASTKEEP - tower defense fantasy")
    parser.add_argument("--fullscreen", action="store_true", help="start in fullscreen")
    parser.add_argument("--vsync", action="store_true", help="enable vertical sync")
    parser.add_argument("--seed", type=int, default=None, help="deterministic seed (tests)")
    parser.add_argument("--size", type=str, default=None, metavar="WxH",
                        help="initial window size, e.g. 1600x900")
    parser.add_argument("--selftest", action="store_true",
                        help="headless self-check (resources, audio, maps, save); exit code 0 = OK")
    args = parser.parse_args(list(argv) if argv is not None else None)
    if args.selftest:
        return _selftest()

    # Latence audio faible : à faire AVANT pygame.init() (cf. audio.py).
    _set_dpi_aware()
    try:
        pygame.mixer.pre_init(44100, -16, 2, 512, allowedchanges=0)
    except TypeError:                                          # pygame très ancien
        pygame.mixer.pre_init(44100, -16, 2, 512)
    pygame.init()
    pygame.display.set_caption(cfg.WINDOW_TITLE)

    # La sauvegarde est lue AVANT la fenêtre : le mode d'affichage choisi (fenêtré / plein écran /
    # sans bordure) et la taille sont dans les réglages.
    save = SaveManager()
    save.load()
    st = save.data.settings
    mode, size_idx = ("fullscreen" if args.fullscreen else st.display_mode), st.window_size
    if args.size:                                              # --size WxH : force le mode fenêtré
        try:
            w_s, h_s = args.size.lower().split("x")
            fit = _snap_16_9(int(w_s), int(h_s))
            size_idx = min(range(len(cfg.WINDOW_SIZES)),
                           key=lambda i: abs(cfg.WINDOW_SIZES[i][0] - fit[0]))
            mode = "windowed"
        except ValueError:
            diagnostics.log.warning("--size ignored (expected format WxH, got %r).", args.size)
    window = _apply_display(mode, size_idx, args.vsync)
    pygame.display.set_icon(_build_icon())

    # Surface logique : le jeu y dessine toujours en 1280 x 720.
    logical = pygame.Surface((cfg.LOGICAL_W, cfg.LOGICAL_H)).convert()

    loading = _LoadingScreen(window, logical)
    loading.step("Starting", 0.04)

    # Sauvegarde puis audio (l'audio lit les volumes depuis les réglages sauvegardés).
    loading.step("Reading save", 0.12)
    diagnostics.log.info("save file: %s", save.path)
    if save.last_error:
        diagnostics.log.warning("[save] %s", save.last_error)

    loading.step("Preparing sound", 0.28)
    audio_problem = ""
    audio = AudioManager(seed=args.seed)
    audio.apply_settings(save.data.settings)
    if audio.init():
        diagnostics.log.info("audio: OK")
        _setup_music(audio, save)
        loading.step("Loading music", 0.52)
        audio.preload_music()
    else:
        audio_problem = audio.error or "disabled"
        diagnostics.log.warning("[audio] %s (the game continues without sound).", audio_problem)

    loading.step("Loading sprites", 0.74)
    _warm_sprites()

    loading.step("Building the keep", 0.9)
    game = Game(save, audio, seed=args.seed)
    if audio_problem:                       # le joueur doit voir pourquoi il n'y a pas de son
        game.ui.push_toast(f"Sound disabled: {audio_problem}", cfg.COL["bad"], 12.0)
        game.ui.push_toast("See logs: Start menu > LASTKEEP > Logs", cfg.COL["text_dim"], 12.0)
    elif audio.failed_sounds:
        game.ui.push_toast(f"{len(audio.failed_sounds)} sound effect(s) failed - see logs",
                           cfg.COL["bad"], 8.0)
    # Succès déjà remplis par la progression existante (nouveaux succès) + rappel quotidien.
    save.data.check_achievements()
    game._announce_unlocks(play_sound=False)
    if save.data.login.can_claim(gameclock.today()):
        game.ui.push_toast("Daily reward available - open Daily reward in the menu",
                           cfg.COL["gold"], 7.0)
    loading.finish()
    clock = pygame.time.Clock()

    try:
        while not game.quit_requested:
            dt = clock.tick(cfg.FPS) / 1000.0

            events = pygame.event.get()
            for ev in events:
                if ev.type == pygame.QUIT:
                    game.quit_requested = True
            game.handle_events(events)
            if game.display_request:                         # réglage d'affichage / F11
                game.display_request = False
                s_ = game.save_data.settings
                window = _apply_display(s_.display_mode, s_.window_size, args.vsync)
            # La surface d'affichage suit toujours la vraie taille de la fenêtre (agrandissement,
            # redimensionnement, plein écran) : le rendu logique est centré avec bandes, sans
            # jamais déborder ni laisser de bord manquant.
            window = pygame.display.get_surface() or window

            # Souris : position réelle -> coordonnées logiques (letterbox inverse).
            game.mouse = Game.to_logical(pygame.mouse.get_pos(), window.get_size())

            game.step(logical, dt)
            _present(logical, window)
    except KeyboardInterrupt:
        pass
    finally:
        game.close()
        pygame.quit()
    diagnostics.log.info("normal exit")
    return 0


# =============================================================================
# Auto-test (build Windows : `LASTKEEP.exe --selftest`)
# =============================================================================


def _selftest() -> int:
    """Vérifie, sans fenêtre ni sauvegarde réelle, qu'une installation est saine.

    Contrôles : ressources trouvées (36 sprites), audio opérationnel (numpy embarqué),
    sauvegarde écrite puis relue, 10 cartes + une partie simulée par niveau.
    Le résultat est journalisé ; code de sortie 0 = tout est bon, 1 = échec.
    """
    os.environ["SDL_VIDEODRIVER"] = "dummy"
    os.environ["SDL_AUDIODRIVER"] = "dummy"
    os.environ["NEON_BASTION_SAVE_DIR"] = tempfile.mkdtemp(prefix="lastkeep_selftest_")
    log = diagnostics.log
    problems: list[str] = []

    import sprites                                    # import tardif : après les variables SDL
    from config import EnemyKind, TowerKind

    try:
        pygame.mixer.pre_init(44100, -16, 2, 512, allowedchanges=0)
    except TypeError:                                          # pygame très ancien
        pygame.mixer.pre_init(44100, -16, 2, 512)
    pygame.init()
    pygame.display.set_mode((cfg.LOGICAL_W, cfg.LOGICAL_H))
    logical = pygame.Surface((cfg.LOGICAL_W, cfg.LOGICAL_H)).convert()

    missing = [f"towers/{k.value}" for k in TowerKind if sprites.sprite("towers", k.value, 32) is None]
    missing += [f"{cfg.ENEMY_SHEET.get(k, 'mobs')}/{k.value}" for k in EnemyKind
                if sprites.sprite(cfg.ENEMY_SHEET.get(k, "mobs"), k.value, 32) is None]
    if missing:
        problems.append(f"missing sprites: {', '.join(missing)}")
    log.info("selftest: sprites dir=%s, missing=%d", sprites._DIR, len(missing))

    save = SaveManager()
    save.load()
    if not save.save():
        problems.append(f"save write failed: {save.last_error}")
    else:
        again = SaveManager(save.directory)
        again.load()
        if again.last_error:
            problems.append(f"save reload failed: {again.last_error}")

    # Skins : recoloration de chaque thème sur un vrai sprite, achat de caisses, sauvegarde.
    import random
    import skins
    for theme in skins.THEMES:
        for phase in range(skins.ANIM_PHASES if theme.animated else 1):
            src = sprites._source("towers", "pulse")
            if src is None or skins.recolor(src, theme.id, phase).get_size() != src.get_size():
                problems.append(f"skin theme {theme.id} failed")
                break
    for crate in skins.CRATES.values():
        for rar in skins.Rarity:
            if crate.weights[int(rar)] > 0 and not skins.pool(rar, crate.themes):
                problems.append(f"crate {crate.id}: empty pool for {rar.name}")
    # Dix ouvertures de chaque caisse coûtent plus que 20 000 couronnes au total.
    # Le diagnostic doit disposer d'assez de monnaie pour tester chaque caisse.
    wardrobe = skins.Wardrobe(crowns=50000)
    for crate_id in skins.CRATES:
        if len(wardrobe.open_crate(crate_id, 10, random.Random(1))) != 10:
            problems.append(f"crate {crate_id}: opening failed")
    if not wardrobe.add_kills({"pulse": 100}) or not wardrobe.owns("pulse", "p_silver"):
        problems.append("prestige unlock failed")
    save.data.wardrobe = wardrobe
    # Événements saisonniers : fenêtres de dates, cartes, vagues, progression isolée.
    import events
    from datetime import datetime as _dt
    events.register_maps()
    windows = ((_dt(2026, 10, 1), "halloween"), (_dt(2026, 10, 31, 23, 59), "halloween"),
               (_dt(2026, 11, 1), None), (_dt(2026, 12, 24), "christmas"), (_dt(2027, 1, 1), None),
               (_dt(2026, 7, 15), "summer"), (_dt(2026, 8, 31, 23, 59), "summer"),
               (_dt(2026, 9, 1), None))
    for when, expected in windows:
        got = events.active_event(when)
        if (got.id if got else None) != expected:
            problems.append(f"event window {when}: expected {expected}, got {got and got.id}")
    import map as _map
    for ev in events.EVENTS:
        if len(events.wave_table(ev)) != ev.total_waves:
            problems.append(f"event {ev.id}: wave table incomplete")
        if not _map.GameMap(ev.map_id).static_surface().get_width():
            problems.append(f"event {ev.id}: map render failed")
    # Dates : toujours via gameclock ; points hors période = 0 (aucune récompense rejouée).
    os.environ["LASTKEEP_FAKE_NOW"] = "2026-11-15T12:00"
    if events.apply_run(save.data, events.EVENT_BY_ID["halloween"], 20, 1000, True)[0] != 0:
        problems.append("event points granted outside the event window")
    os.environ.pop("LASTKEEP_FAKE_NOW", None)
    # Multijoueur : profil, lobby réel sur sockets locales (hôte + client), validation des commandes.
    import mpdata as _mpd
    import netcore as _nc
    import netsession as _ns
    import lockstep as _ls
    pa, pb = _mpd.MPData(), _mpd.MPData()
    pa.ensure_profile("t"), pb.ensure_profile("t")
    pa.port = pb.port = 0
    pa.online = pb.online = False
    if pa.pid == pb.pid or not _mpd.sanitize_nick(pa.nick):
        problems.append("multiplayer profile generation failed")
    nh, nc_ = _ns.NetManager(pa), _ns.NetManager(pb)
    if not nh.host_create(2):
        problems.append(f"multiplayer: cannot open a listening port ({nh.error})")
    else:
        nh.codes["lan"] = _nc.encode_direct("127.0.0.1", nh._port)
        nc_.join(nh.codes["lan"])
        end = time.monotonic() + 6.0
        while time.monotonic() < end and not (nc_.phase == "lobby" and len(nh.members) == 2):
            nh.update(), nc_.update()
            time.sleep(0.01)
        if not (nc_.phase == "lobby" and len(nh.members) == 2):
            problems.append(f"multiplayer: loopback lobby failed ({nc_.error})")
    nh.shutdown(), nc_.shutdown()
    towers_v, powers_v = {k.value for k in cfg.TowerKind}, {p.value for p in cfg.PowerKind}
    if not _ls.validate_cmd({"k": "build", "t": "pulse", "x": 3, "y": 4}, towers_v, powers_v) \
            or _ls.validate_cmd({"k": "build", "t": "nope", "x": 3, "y": 4}, towers_v, powers_v) \
            or _ls.validate_cmd({"k": "strike", "x": 10**9, "y": 0}, towers_v, powers_v):
        problems.append("multiplayer: command validation broken")
    # Boss : fiche de pouvoirs de la séquence d'apparition + ratio 16:9 + fantôme détectable.
    import boss_intro
    icon_names = __import__("icons")._BUILDERS
    for edef in cfg.ENEMIES.values():
        if edef.is_boss:
            pw = boss_intro.boss_powers(edef)
            if len(pw) < 3 or any(ic not in icon_names for ic, _, _ in pw):
                problems.append(f"boss intro: bad power list for {edef.name}")
    # Une hauteur entière arrondie ne peut pas toujours donner un ratio exact 16:9 ;
    # on accepte donc l'écart maximal de demi-pixel reporté sur la largeur (8 unités).
    if any(abs(w * ASPECT_H - h * ASPECT_W) > ASPECT_W // 2
           for w, h in (_snap_16_9(1500, 700), _snap_16_9(1000, 900),
                        _snap_16_9(640, 480))):
        problems.append("window aspect ratio snap is not 16:9")
    if sum(1 for t in cfg.TOWERS.values() if t.detects) < 6:
        problems.append("too few towers can target invisible enemies")
    # Daily login : double récupération refusée, série, horloge reculée.
    import login
    from datetime import timedelta
    st = login.LoginState()
    day0 = date(2026, 3, 28)
    if st.claim(day0) is None or st.claim(day0) is not None or st.claim(day0 + timedelta(days=1)) is None:
        problems.append("daily login: claim rules broken")
    if st.streak != 2 or st.can_claim(day0 - timedelta(days=3)):
        problems.append("daily login: streak / clock rollback rules broken")
    for ach in cfg.ACHIEVEMENTS:
        if ach.icon not in __import__("icons")._BUILDERS:
            problems.append(f"achievement {ach.id}: unknown icon {ach.icon}")
    if not save.save():
        problems.append(f"save with wardrobe failed: {save.last_error}")

    audio = AudioManager(seed=1)
    if not audio.init():
        problems.append(f"audio disabled: {audio.error}")
    else:
        import audio as audio_mod
        import numpy as np
        absent = [sid.value for sid in audio_mod.SoundId if sid not in audio._sounds]
        if absent:
            problems.append(f"sound effects not built: {', '.join(absent)}")
        lib = audio_mod.MusicLibrary([diagnostics.resource_path("Music")])
        for track in audio_mod.BASE_TRACKS:
            if not lib.has(track):
                problems.append(f"no bundled music for {track.value}")
        for track in (audio_mod.MusicTrack.MENU, audio_mod.MusicTrack.BATTLE, audio_mod.MusicTrack.BOSS):
            path = lib.next(track)
            if path is not None:
                try:
                    pygame.mixer.music.load(str(path))      # vérifie le décodage mp3/ogg du build
                except pygame.error as exc:
                    problems.append(f"cannot decode {path.name}: {exc}")
        pygame.mixer.music.unload()
        for track in audio_mod.EVENT_TRACKS:                  # musiques d'événement
            left, right = audio_mod.render_music(audio._synth.sr, track, "breakcore")
            if not (len(left) > 44100 and np.isfinite(left).all()):
                problems.append(f"event music {track.value} invalid")
        for style in ("breakcore", "classic"):
            for track in audio_mod.BASE_TRACKS:
                left, right = audio_mod.render_music(audio._synth.sr, track, style)
                if not (len(left) > 44100 and np.isfinite(left).all() and np.isfinite(right).all()):
                    problems.append(f"music {style}/{track.value} invalid")

    try:
        game = Game(save, audio, seed=1)
        for _ in range(30):
            game.step(logical, 1 / 60)
        for level in range(1, cfg.TOTAL_LEVELS + 1):
            game.start_run(level, cfg.Difficulty.NORMAL, False)
            for _ in range(240):
                game.step(logical, 1 / 60)
        game.close()
    except Exception:                                  # noqa: BLE001 - consigné puis échec
        log.exception("selftest: exception pendant la simulation")
        problems.append("exception during simulation (see log)")
    pygame.quit()

    for p in problems:
        log.error("SELFTEST FAIL: %s", p)
    log.info("SELFTEST %s", "OK" if not problems else "FAILED")
    return 1 if problems else 0


def main() -> int:
    """Point d'entrée : journaux d'abord, puis le jeu ; toute erreur est consignée."""
    # Le dossier de sauvegarde suit NEON_BASTION_SAVE_DIR si défini (clé de compatibilité,
    # conservée pour ne pas perdre les sauvegardes existantes).
    os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
    diagnostics.setup_logging(cfg.GAME_VERSION)
    try:
        return run()
    except SystemExit:
        raise
    except BaseException:                              # noqa: BLE001 - jamais silencieux
        diagnostics.report_fatal()
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
