"""Harnais sans fenêtre : instancie le VRAI `game.Game` avec une interface factice.

Sert aux tests de déterminisme / réseau du multijoueur (`python tools/mp_harness.py`).
Fonctionne avec pygame réel (SDL « dummy ») ou avec le substitut de test.
"""
from __future__ import annotations

import os
import sys
import tempfile
from unittest.mock import MagicMock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))


def _patch_pygame_for_shim() -> None:
    import pygame
    if hasattr(pygame, "K_ESCAPE"):
        return
    for i, n in enumerate(["K_ESCAPE", "K_SPACE", "K_RETURN", "QUIT", "KEYDOWN", "MOUSEBUTTONDOWN",
                           "MOUSEBUTTONUP", "MOUSEWHEEL", "MOUSEMOTION", "VIDEORESIZE", "TEXTINPUT",
                           "KMOD_CTRL", "K_BACKSPACE"], start=100):
        setattr(pygame, n, i)
    for c in "abcdefghijklmnopqrstuvwxyz0123456789":
        setattr(pygame, f"K_{c}", ord(c))
    for n in ("TAB", "DELETE", "LEFT", "RIGHT", "UP", "DOWN", "LSHIFT", "RSHIFT", "F1", "F2", "F3",
              "F5", "F11", "PLUS", "MINUS", "EQUALS", "KP_PLUS", "KP_MINUS", "COMMA", "PERIOD"):
        setattr(pygame, f"K_{n}", abs(hash(n)) % 5000 + 1000)
    pygame.error = type("error", (Exception,), {})


class FakeUI(MagicMock):
    """Interface factice : accepte tous les appels, ne dessine rien."""


def make_game(seed: int = 1, save_dir: str | None = None):
    """Game réel + SaveManager réel (dossier temporaire) + audio / UI factices."""
    _patch_pygame_for_shim()
    import pathlib
    folder = pathlib.Path(save_dir or tempfile.mkdtemp(prefix="lk_mp_"))   # un dossier par instance
    import game as G
    from save import SaveManager
    G.UI = lambda *a, **k: FakeUI()
    sm = SaveManager(folder)
    sm.load()
    audio = MagicMock()
    return G.Game(sm, audio, seed=seed)


if __name__ == "__main__":
    g = make_game()
    import config as cfg
    g.start_run(1, cfg.Difficulty.NORMAL, False, seed=42)
    for _ in range(600):
        g._step(cfg.FIXED_DT)
    print("ok tick=600 money", g.money, "lives", g.lives, "wave", g.waves.wave)
