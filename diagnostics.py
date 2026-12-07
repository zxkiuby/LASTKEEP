"""diagnostics.py - Chemins des ressources, journaux et gestion des erreurs fatales.

Pourquoi ce module existe
-------------------------
Une fois le jeu empaqueté en application « fenêtrée » (sans console), `sys.stdout` et
`sys.stderr` valent None : le moindre print() ou traceback serait perdu, voire planterait.
Ce module garantit que **rien n'est perdu en silence** :

- journal tournant `lastkeep.log` (UTF-8, 3 x 512 Ko) : démarrage, avertissements, erreurs ;
- `crash.log` (faulthandler) pour les plantages natifs (SDL, pilote graphique...) ;
- toute exception non gérée (thread principal ou autre) est journalisée avec sa pile, puis
  une boîte de dialogue indique le chemin du journal au joueur ;
- stdout / stderr sont redirigés vers le journal quand ils n'existent pas.

Il fournit aussi `resource_path()` : un seul point pour retrouver les ressources, que le
jeu tourne depuis les sources ou depuis le build PyInstaller (dossier `_internal`).

Dossier des journaux
--------------------
    Windows : %LOCALAPPDATA%\\LASTKEEP\\logs
    Autres  : $XDG_STATE_HOME/LASTKEEP/logs  (défaut ~/.local/state/LASTKEEP/logs)
    Forçable avec la variable d'environnement LASTKEEP_LOG_DIR.

Les sauvegardes, elles, restent gérées par save.py (hors du dossier d'installation) : ni
la mise à jour ni la désinstallation ne les touchent.

Module volontairement sans dépendance (ni pygame ni config) : utilisable avant tout import.
"""
from __future__ import annotations

import faulthandler
import logging
import logging.handlers
import os
import sys
import threading
import traceback
from pathlib import Path
from types import TracebackType
from typing import IO

APP_NAME = "LASTKEEP"
LOG_NAME = "lastkeep.log"
CRASH_NAME = "crash.log"

log = logging.getLogger("lastkeep")
_crash_file: IO[str] | None = None          # gardé ouvert pendant toute la vie du processus
_configured = False


# =============================================================================
# Ressources
# =============================================================================


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def resource_dir() -> Path:
    """Racine des ressources : `_internal` (PyInstaller) ou dossier du code source."""
    base = getattr(sys, "_MEIPASS", None)
    return Path(base) if base else Path(__file__).resolve().parent


def resource_path(*parts: str) -> str:
    return str(resource_dir().joinpath(*parts))


# =============================================================================
# Journaux
# =============================================================================


def log_dir() -> Path:
    override = os.environ.get("LASTKEEP_LOG_DIR")
    if override:
        return Path(override)
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        return base / APP_NAME / "logs"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Logs" / APP_NAME
    state = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state")
    return state / APP_NAME / "logs"


class _StreamToLog:
    """Remplace sys.stdout / sys.stderr quand ils sont absents (mode fenêtré)."""

    def __init__(self, level: int) -> None:
        self._level = level
        self._buf = ""

    def write(self, text: str) -> int:
        self._buf += text
        while "\n" in self._buf:
            line, self._buf = self._buf.split("\n", 1)
            if line.strip():
                log.log(self._level, "[console] %s", line.rstrip())
        return len(text)

    def flush(self) -> None:
        if self._buf.strip():
            log.log(self._level, "[console] %s", self._buf.rstrip())
        self._buf = ""

    def isatty(self) -> bool:
        return False


def setup_logging(version: str = "") -> Path:
    """Configure journaux et hooks d'erreur. Idempotent. Renvoie le dossier des journaux."""
    global _configured, _crash_file
    directory = log_dir()
    if _configured:
        return directory
    _configured = True

    handlers: list[logging.Handler] = []
    try:
        directory.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.handlers.RotatingFileHandler(
            directory / LOG_NAME, maxBytes=512 * 1024, backupCount=3, encoding="utf-8"))
        _crash_file = open(directory / CRASH_NAME, "a", encoding="utf-8")
    except OSError as exc:                                  # dossier non inscriptible
        handlers.append(logging.StreamHandler(sys.stderr)) if sys.stderr else None
        print(f"[diagnostics] journal fichier indisponible : {exc}", file=sys.stderr) \
            if sys.stderr else None
    if sys.stderr is not None:
        handlers.append(logging.StreamHandler(sys.stderr))   # lancement depuis un terminal

    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(threadName)s %(message)s")
    for h in handlers:
        h.setFormatter(fmt)
    log.setLevel(logging.DEBUG)
    log.handlers.clear()
    for h in handlers:
        log.addHandler(h)
    log.propagate = False

    if sys.stdout is None:
        sys.stdout = _StreamToLog(logging.INFO)             # type: ignore[assignment]
    if sys.stderr is None:
        sys.stderr = _StreamToLog(logging.ERROR)            # type: ignore[assignment]
    logging.captureWarnings(True)
    logging.getLogger("py.warnings").addHandler(handlers[0]) if handlers else None

    if _crash_file is not None:
        try:
            faulthandler.enable(file=_crash_file, all_threads=True)
        except (RuntimeError, ValueError, OSError) as exc:
            log.warning("faulthandler indisponible : %s", exc)

    sys.excepthook = _excepthook
    threading.excepthook = _thread_excepthook

    log.info("=== %s %s démarre === frozen=%s python=%s plateforme=%s",
             APP_NAME, version, is_frozen(), sys.version.split()[0], sys.platform)
    log.info("ressources=%s journaux=%s", resource_dir(), directory)
    return directory


# =============================================================================
# Erreurs fatales
# =============================================================================


def _excepthook(exc_type: type[BaseException], exc: BaseException,
                tb: TracebackType | None) -> None:
    if issubclass(exc_type, KeyboardInterrupt):
        return
    report_fatal((exc_type, exc, tb))


def _thread_excepthook(args: threading.ExceptHookArgs) -> None:
    if args.exc_type is SystemExit or args.exc_value is None:
        return
    log.error("Exception non gérée dans le thread %s", getattr(args.thread, "name", "?"),
              exc_info=(args.exc_type, args.exc_value, args.exc_traceback))


def report_fatal(exc_info: tuple | None = None) -> None:
    """Journalise l'erreur avec sa pile complète et prévient le joueur."""
    info = exc_info or sys.exc_info()
    text = "".join(traceback.format_exception(*info)) if info and info[0] else "(aucune pile)"
    log.critical("ERREUR FATALE\n%s", text)
    for h in log.handlers:
        h.flush()
    _show_dialog(
        f"{APP_NAME} a rencontré une erreur et doit se fermer.\n\n"
        f"{info[0].__name__ if info and info[0] else 'Erreur'}: {info[1] if info else ''}\n\n"
        f"Le détail est enregistré dans :\n{log_dir() / LOG_NAME}\n"
        f"(Menu Démarrer > {APP_NAME} > Journaux)")


def _show_dialog(message: str) -> None:
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, message, f"{APP_NAME} - erreur", 0x10)
            return
        except Exception:                                   # noqa: BLE001 - dernier recours
            log.exception("Impossible d'afficher la boîte de dialogue d'erreur")
    if sys.stderr is not None:
        print(message, file=sys.stderr)
