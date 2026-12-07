"""LASTKEEP launcher: welcome screen, version notes, folders and game start."""
from __future__ import annotations

import math
import os
import subprocess
import sys
import threading
from queue import Empty, Queue
from functools import lru_cache
from pathlib import Path

import pygame

import config
import logo
import launcher_updates


WIDTH, HEIGHT = 1000, 700
FPS = 60

BG = (10, 13, 23)
PANEL = (24, 30, 45)
PANEL_ALT = (30, 38, 56)
EDGE = (78, 91, 122)
GOLD = (224, 184, 96)
GOLD_HI = (250, 220, 150)
TEXT = (237, 239, 246)
DIM = (168, 178, 200)
MUTE = (112, 124, 149)
GREEN = (104, 210, 154)
RED = (228, 112, 110)


def resource_path(name: str) -> Path:
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return root / name


def install_root() -> Path:
    """Return the directory containing the installed game, including Launcher subfolder."""
    here = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
    for candidate in (here, here.parent):
        if (candidate / "LASTKEEP.exe").is_file() or (candidate / "main.py").is_file():
            return candidate
    return here


@lru_cache(maxsize=32)
def font(size: int, bold: bool = False) -> pygame.font.Font:
    return pygame.font.SysFont("segoeui", size, bold=bold)


def label(surface: pygame.Surface, text: str, pos: tuple[int, int], size: int = 18,
          color=TEXT, bold: bool = False, anchor: str = "topleft") -> pygame.Rect:
    image = font(size, bold).render(text, True, color)
    rect = image.get_rect(**{anchor: pos})
    surface.blit(image, rect)
    return rect


def wrap_text(text: str, text_font: pygame.font.Font, width: int) -> list[str]:
    lines: list[str] = []
    current = ""
    for word in text.split():
        candidate = f"{current} {word}".strip()
        if current and text_font.size(candidate)[0] > width:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    return lines


def panel(surface: pygame.Surface, rect: pygame.Rect, fill=PANEL, border=EDGE,
          radius: int = 14, width: int = 1) -> None:
    pygame.draw.rect(surface, fill, rect, border_radius=radius)
    pygame.draw.rect(surface, border, rect, width, border_radius=radius)


def button(surface: pygame.Surface, rect: pygame.Rect, text: str, mouse: tuple[int, int],
           primary: bool = False, disabled: bool = False) -> bool:
    hovered = rect.collidepoint(mouse) and not disabled
    fill = (61, 51, 72) if primary and hovered else (49, 39, 62) if primary else PANEL_ALT
    edge = GOLD_HI if primary and hovered else GOLD if primary else (132, 147, 176) if hovered else EDGE
    fg = MUTE if disabled else GOLD_HI if primary else TEXT
    panel(surface, rect, fill, edge, radius=12, width=2 if primary or hovered else 1)
    if primary:
        pygame.draw.rect(surface, GOLD, (rect.left + 12, rect.top + 13, 4, rect.height - 26),
                         border_radius=2)
    label(surface, text, rect.center, 18 if primary else 15, fg, primary, "center")
    return bool(hovered)


def open_path(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        os.startfile(str(path))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


def game_command(root: Path) -> tuple[list[str] | None, Path]:
    binary = root / "LASTKEEP.exe"
    if binary.is_file():
        return [str(binary)], root
    source = root / "main.py"
    if source.is_file():
        python = Path(sys.executable)
        if sys.platform == "win32":
            pythonw = python.with_name("pythonw.exe")
            if pythonw.is_file():
                python = pythonw
        return [str(python), str(source)], root
    return None, root


def copy_for(lang: str) -> dict[str, str]:
    if lang == "en":
        return {
            "tagline": "DEFEND THE KEEP. HOLD UNTIL DAWN.",
            "welcome": "Your next defence starts here.",
            "body": "Build your strategy, face the next wave, and keep the kingdom standing.",
            "ready": "GAME READY",
            "version": f"INSTALLED VERSION  {config.GAME_VERSION}",
            "news": "IN THE KEEP",
            "notes": "RELEASE NOTES",
            "logs": "Open logs",
            "quit": "Close",
            "play": "PLAY NOW",
            "missing": "Game files were not found next to the launcher.",
            "installed": "The game is installed and ready to launch.",
            "season": "Seasonal events",
            "coop": "Co-op and local test clients",
            "training": "Training, endless mode and challenges",
            "scroll": "Scroll for more",
            "language": "Language",
            "update": "Check for updates",
            "checking": "Checking GitHub...",
            "downloading": "Downloading update...",
            "install_update": "Install v{version}",
            "up_to_date": "You have the latest version",
            "update_error": "Update check failed",
        }
    return {
        "tagline": "DÉFENDEZ LE BASTION. TENEZ JUSQU’À L’AUBE.",
        "welcome": "Votre prochaine défense commence ici.",
        "body": "Préparez votre stratégie, affrontez la prochaine vague et protégez le royaume.",
        "ready": "JEU PRÊT",
        "version": f"VERSION INSTALLÉE  {config.GAME_VERSION}",
        "news": "AU BASTION",
        "notes": "NOTES DE VERSION",
        "logs": "Ouvrir les journaux",
        "quit": "Fermer",
        "play": "JOUER",
        "missing": "Les fichiers du jeu sont introuvables à côté du launcher.",
        "installed": "Le jeu est installé et prêt à démarrer.",
        "season": "Événements saisonniers",
        "coop": "Coopération et clients de test locaux",
        "training": "Entraînement, mode infini et défis",
        "scroll": "Défilez pour lire la suite",
        "language": "Langue",
        "update": "Mettre à jour",
        "checking": "Vérification GitHub...",
        "downloading": "Téléchargement...",
        "install_update": "Installer v{version}",
        "up_to_date": "Jeu déjà à jour",
        "update_error": "Échec de la mise à jour",
    }


def release_notes(lang: str) -> list[str]:
    strings = copy_for(lang)
    if lang == "en":
        return [
            strings["training"],
            strings["coop"],
            strings["season"],
            "Free battle pass: skins and crowns",
            "Detailed stats after each run",
            "Custom wave modifiers",
            "Ten campaign maps to master",
            "Your saves stay on this PC",
        ]
    return [
        strings["training"],
        strings["coop"],
        strings["season"],
        "Battle pass gratuit : skins et couronnes",
        "Statistiques détaillées après chaque partie",
        "Modificateurs de vagues personnalisés",
        "Dix cartes de campagne à maîtriser",
        "Vos sauvegardes restent sur ce PC",
    ]


def run() -> int:
    pygame.display.init()
    pygame.font.init()
    pygame.display.set_caption("LASTKEEP — Launcher")
    screen = pygame.display.set_mode((WIDTH, HEIGHT))
    pygame.display.set_icon(pygame.image.load(resource_path("assets/lastkeep.png")))
    try:
        badge = pygame.transform.smoothscale(
            pygame.image.load(resource_path("assets/lastkeep.png")), (90, 90))
    except pygame.error:
        badge = None
    clock = pygame.time.Clock()
    root = install_root()
    lang = "fr"
    scroll = 0
    notice = ""
    notice_time = 0.0
    update_state = "idle"
    update_info: dict | None = None
    update_installer: Path | None = None
    update_results: Queue = Queue()
    running = True

    rng = __import__("random").Random(1907)
    stars = [(rng.randrange(WIDTH), rng.randrange(HEIGHT), rng.choice((1, 1, 2)),
              rng.random() * 6.28) for _ in range(90)]
    hero = pygame.Rect(38, 112, 592, 438)
    news = pygame.Rect(654, 112, 308, 438)
    news_view = pygame.Rect(news.left + 22, news.top + 176, news.width - 44, 174)
    update_rect = pygame.Rect(news.left + 22, news.top + 360, news.width - 44, 38)
    quit_rect = pygame.Rect(40, 594, 164, 58)
    logs_rect = pygame.Rect(216, 594, 190, 58)
    play_rect = pygame.Rect(654, 594, 308, 58)

    while running:
        dt = min(clock.tick(FPS) / 1000.0, 0.05)
        mouse = pygame.mouse.get_pos()
        strings = copy_for(lang)
        content = release_notes(lang)
        max_scroll = max(0, len(content) * 42 - news_view.height + 16)
        scroll = max(0, min(max_scroll, scroll))
        cmd, _ = game_command(root)

        try:
            result_state, result = update_results.get_nowait()
            if result_state == "status":
                update_state = str(result)
            elif result_state == "current":
                update_state = "current"
                notice, notice_time = strings["up_to_date"], 4.0
            elif result_state == "ready":
                update_info, update_installer = result
                update_state = "ready"
                notice = (f"Version {update_info['version']} téléchargée et vérifiée (SHA-256)."
                          if lang == "fr" else
                          f"Version {update_info['version']} downloaded and verified (SHA-256).")
                notice_time = 5.0
            else:
                update_state = "error"
                notice, notice_time = str(result), 6.0
        except Empty:
            pass

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.MOUSEWHEEL and news_view.collidepoint(mouse):
                scroll = max(0, min(max_scroll, scroll - event.y * 28))
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    running = False
                elif event.key in (pygame.K_UP, pygame.K_DOWN) and news_view.collidepoint(mouse):
                    scroll = max(0, min(max_scroll,
                                        scroll + (24 if event.key == pygame.K_DOWN else -24)))
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                if quit_rect.collidepoint(event.pos):
                    running = False
                elif update_rect.collidepoint(event.pos):
                    if update_state == "ready" and update_installer is not None:
                        try:
                            subprocess.Popen([str(update_installer)], close_fds=True)
                            running = False
                        except OSError as exc:
                            notice, notice_time = str(exc), 5.0
                    elif update_state in ("idle", "current", "error"):
                        update_state = "checking"

                        def fetch_update() -> None:
                            try:
                                info = launcher_updates.check_for_update(config.GAME_VERSION)
                                if not info["available"]:
                                    update_results.put(("current", None))
                                    return
                                update_results.put(("status", "downloading"))
                                installer = launcher_updates.download_verified_update(info)
                                update_results.put(("ready", (info, installer)))
                            except Exception as exc:
                                update_results.put(("error", str(exc)))

                        threading.Thread(target=fetch_update, daemon=True).start()
                elif play_rect.collidepoint(event.pos):
                    if cmd is None:
                        notice, notice_time = strings["missing"], 5.0
                    else:
                        try:
                            subprocess.Popen(cmd, cwd=str(root), close_fds=True)
                            running = False
                        except OSError as exc:
                            notice, notice_time = str(exc), 5.0
                elif logs_rect.collidepoint(event.pos):
                    try:
                        open_path(Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local"))
                                  / "LASTKEEP" / "logs")
                    except OSError as exc:
                        notice, notice_time = str(exc), 5.0
                elif pygame.Rect(820, 28, 140, 42).collidepoint(event.pos):
                    lang = "en" if lang == "fr" else "fr"
                elif pygame.Rect(428, 594, 205, 58).collidepoint(event.pos):
                    try:
                        open_path(root)
                    except OSError as exc:
                        notice, notice_time = str(exc), 5.0

        notice_time = max(0.0, notice_time - dt)
        screen.fill(BG)

        # Fine star field and sparse gold sparks, matching the game's night-sky menu.
        for x, y, radius, phase in stars:
            shimmer = 0.72 + 0.28 * (0.5 + 0.5 * math.sin(phase + pygame.time.get_ticks() / 3600))
            col = tuple(int(c * shimmer) for c in (GOLD if radius == 2 else (149, 164, 192)))
            pygame.draw.circle(screen, col, (x, y), radius)

        # Header
        pygame.draw.line(screen, EDGE, (30, 91), (970, 91), 1)
        mark = logo.logo_surface(4)
        screen.blit(mark, (38, 22))
        label(screen, strings["tagline"], (350, 46), 12, DIM, True, "midleft")
        label(screen, strings["language"], (744, 49), 12, MUTE, False, "midright")
        panel(screen, pygame.Rect(820, 28, 140, 42), PANEL_ALT, EDGE, 10)
        label(screen, "FRANÇAIS  ▾" if lang == "fr" else "ENGLISH  ▾", (890, 49), 13, TEXT, False, "center")

        # Welcome card
        panel(screen, hero, PANEL, EDGE, 18, 2)
        pygame.draw.rect(screen, GOLD, (hero.left + 1, hero.top + 26, 4, 76), border_radius=2)
        pygame.draw.circle(screen, (45, 50, 66), (hero.left + 105, hero.top + 94), 58)
        if badge is not None:
            screen.blit(badge, badge.get_rect(center=(hero.left + 105, hero.top + 94)))
        else:
            logo.paint_logo(screen, hero.left + 55, hero.top + 60, 2)
        label(screen, strings["ready"], (hero.left + 190, hero.top + 66), 12, GREEN, True)
        label(screen, strings["version"], (hero.left + 190, hero.top + 92), 13, DIM)
        label(screen, strings["welcome"], (hero.left + 30, hero.top + 185), 27, TEXT, True)
        lines = wrap_text(strings["body"], font(15), hero.width - 62)
        for i, line in enumerate(lines[:2]):
            label(screen, line, (hero.left + 31, hero.top + 232 + i * 26), 15, DIM)
        pygame.draw.line(screen, (57, 67, 91), (hero.left + 30, hero.top + 300),
                         (hero.right - 30, hero.top + 300), 1)
        features = [
            ("01", "STRATÉGIE", "Dix cartes et des tours à maîtriser"),
            ("02", "COOP", "Jouez ensemble ou entraînez-vous seul"),
            ("03", "SAISONS", "Des événements et récompenses à découvrir"),
        ]
        if lang == "en":
            features = [
                ("01", "STRATEGY", "Ten maps and towers to master"),
                ("02", "CO-OP", "Play together or train on your own"),
                ("03", "SEASONS", "Events and rewards to discover"),
            ]
        for i, (num, title, desc) in enumerate(features):
            yy = hero.top + 320 + i * 33
            label(screen, num, (hero.left + 32, yy), 12, GOLD, True)
            label(screen, title, (hero.left + 70, yy), 12, TEXT, True)
            label(screen, desc, (hero.left + 185, yy), 12, DIM)

        # Scrollable news / release notes card
        panel(screen, news, PANEL, EDGE, 18, 2)
        label(screen, strings["news"], (news.left + 22, news.top + 22), 12, GOLD, True)
        label(screen, strings["notes"], (news.left + 22, news.top + 48), 20, TEXT, True)
        pygame.draw.line(screen, (57, 67, 91), (news.left + 22, news.top + 83),
                         (news.right - 22, news.top + 83), 1)
        panel(screen, pygame.Rect(news.left + 22, news.top + 96, news.width - 44, 68), PANEL_ALT,
              (88, 98, 125), 10)
        label(screen, f"LASTKEEP  ·  v{config.GAME_VERSION}", (news.left + 35, news.top + 112),
              13, GOLD_HI, True)
        label(screen, strings["installed"], (news.left + 35, news.top + 137), 11, DIM)

        screen.set_clip(news_view)
        yy = news_view.top + 6 - scroll
        for i, line in enumerate(content):
            pygame.draw.circle(screen, GOLD if i == 0 else (120, 139, 173),
                               (news_view.left + 5, yy + 9), 3)
            label(screen, line, (news_view.left + 16, yy), 12, TEXT if i == 0 else DIM)
            yy += 42
        screen.set_clip(None)
        label(screen, strings["scroll"], (news.left + 22, news.bottom - 30), 10, MUTE)
        track_y, track_h, thumb_h = news.top + 176, news_view.height, 58
        pygame.draw.rect(screen, (48, 57, 77), pygame.Rect(news.right - 17, track_y, 4, track_h),
                         border_radius=2)
        thumb_y = track_y + int((track_h - thumb_h) * scroll / max(1, max_scroll))
        pygame.draw.rect(screen, EDGE, pygame.Rect(news.right - 18, thumb_y, 6, thumb_h), border_radius=3)
        if update_state == "checking":
            update_text = strings["checking"]
        elif update_state == "downloading":
            update_text = strings["downloading"]
        elif update_state == "ready" and update_info:
            update_text = strings["install_update"].format(version=update_info["version"])
        elif update_state == "current":
            update_text = strings["up_to_date"]
        elif update_state == "error":
            update_text = strings["update_error"]
        else:
            update_text = strings["update"]
        button(screen, update_rect, update_text, mouse,
               primary=update_state == "ready",
               disabled=update_state in ("checking", "downloading"))

        # Footer actions
        button(screen, quit_rect, strings["quit"], mouse)
        button(screen, logs_rect, strings["logs"], mouse)
        folder_text = "Dossier du jeu" if lang == "fr" else "Game folder"
        folder_rect = pygame.Rect(428, 594, 205, 58)
        button(screen, folder_rect, folder_text, mouse)
        button(screen, play_rect, strings["play"], mouse, primary=True, disabled=cmd is None)
        if notice_time > 0:
            panel(screen, pygame.Rect(230, 658, 540, 30), PANEL_ALT, RED, 8)
            label(screen, notice, (500, 673), 12, TEXT, False, "center")

        pygame.display.flip()

    pygame.quit()
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
