"""gameclock.py - Horloge unique du jeu : date locale du PC + garde-fou contre les retours en arrière.

Toute la logique datée (événements saisonniers, récompense quotidienne, défi du jour) passe
par ce module, jamais par `datetime.now()` directement.

Anti-triche (sans serveur, donc volontairement simple)
-----------------------------------------------------
Le jeu mémorise la date la plus avancée jamais observée (`high_water`, dans la sauvegarde).
- Avancer l'horloge est accepté (impossible à distinguer d'une longue absence), mais la date
  mémorisée n'avance qu'au rythme de MAX_ADVANCE_DAYS par session : un saut d'un an ne
  verrouille donc le joueur que quelques semaines s'il corrige ensuite son horloge.
- Reculer l'horloge de plus de TOLERANCE_DAYS (fuseaux horaires, changement d'heure) place le
  jeu en état « horloge incohérente » : événements et récompense quotidienne sont suspendus
  jusqu'à ce que la vraie date rattrape la date mémorisée. Aucune progression n'est perdue.
- Les récompenses d'événement sont de toute façon à usage unique par (événement, année).

Outil de test : la variable d'environnement LASTKEEP_FAKE_NOW (ISO, ex. 2026-10-15T12:00)
remplace l'heure réelle. Elle n'altère pas les garde-fous ci-dessus.
"""
from __future__ import annotations

import os
from datetime import date, datetime, timedelta

TOLERANCE_DAYS = 1
MAX_ADVANCE_DAYS = 45


class GameClock:
    def __init__(self) -> None:
        self.high_water: date | None = None

    # ---- lecture -----------------------------------------------------------------------
    def now(self) -> datetime:
        fake = os.environ.get("LASTKEEP_FAKE_NOW", "").strip()
        if fake:
            try:
                return datetime.fromisoformat(fake)
            except ValueError:
                pass
        return datetime.now()

    def today(self) -> date:
        return self.now().date()

    # ---- garde-fou ------------------------------------------------------------------------
    def load(self, iso: str) -> None:
        try:
            self.high_water = date.fromisoformat(iso) if iso else None
        except ValueError:
            self.high_water = None

    def sync(self) -> str:
        """Met à jour la date mémorisée ; renvoie la valeur à sauvegarder."""
        today = self.today()
        hw = self.high_water
        if hw is None or today > hw:
            self.high_water = today if hw is None else min(today, hw + timedelta(days=MAX_ADVANCE_DAYS))
        return self.high_water.isoformat() if self.high_water else ""

    def is_trusted(self) -> bool:
        """Faux si l'horloge a été reculée au-delà de la tolérance."""
        hw = self.high_water
        return hw is None or self.today() >= hw - timedelta(days=TOLERANCE_DAYS)

    def resumes_on(self) -> date | None:
        """Date à partir de laquelle le jeu refait confiance à l'horloge (None si fiable)."""
        if self.is_trusted() or self.high_water is None:
            return None
        return self.high_water - timedelta(days=TOLERANCE_DAYS)


CLOCK = GameClock()


def now() -> datetime:
    return CLOCK.now()


def today() -> date:
    return CLOCK.today()
