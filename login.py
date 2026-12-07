"""login.py - Récompense quotidienne (Daily Login) : série, calendrier de 30 jours, anti-triche.

Règles
------
- Une récompense par jour calendaire LOCAL (date du PC), jamais deux fois le même jour :
  la date de la dernière récompense est enregistrée à l'instant de la récupération.
- Série (streak) : réclamer le lendemain de la dernière récupération la prolonge ; manquer au
  moins un jour la remet à 1. Le calendrier compte 30 jours puis recommence (la série, elle,
  continue de croître).
- Les comparaisons se font sur des DATES (pas sur des durées de 24 h) : changements d'heure
  d'été/hiver sans effet. Si l'horloge du PC recule avant la dernière récupération, rien n'est
  récupérable tant que la vraie date n'a pas rattrapé celle de la dernière récupération.
- Jours spéciaux 7, 14, 21 et 30 : grosse récompense et ticket de caisse supérieur.

Module pur (sans pygame) : testable seul.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

import gameclock

CYCLE = 30
SPECIAL_DAYS = (7, 14, 21, 30)


@dataclass(frozen=True, slots=True)
class LoginReward:
    day: int                  # 1..30
    crowns: int
    xp: int = 0
    ticket: str = ""          # id de caisse offerte ("" = aucun)
    special: bool = False


def _build() -> tuple[LoginReward, ...]:
    out: list[LoginReward] = []
    for d in range(1, CYCLE + 1):
        crowns = 15 + 5 * d                          # 20 au jour 1, 160 au jour 29
        xp = 20 + 4 * d if d % 3 == 0 else 0
        ticket = {5: "oak", 10: "iron", 15: "oak", 25: "iron", 7: "royal", 14: "elemental",
                  21: "arcane", 30: "prism"}.get(d, "")
        if d in SPECIAL_DAYS:
            crowns += {7: 150, 14: 300, 21: 450, 30: 800}[d]
            xp += 100 + 10 * d
        out.append(LoginReward(d, crowns, xp, ticket, d in SPECIAL_DAYS))
    return tuple(out)


REWARDS: tuple[LoginReward, ...] = _build()


def reward_for_day(day: int) -> LoginReward:
    return REWARDS[(day - 1) % CYCLE]


def cycle_day(streak: int) -> int:
    """Jour du calendrier (1..30) correspondant à une série donnée."""
    return (max(1, streak) - 1) % CYCLE + 1


@dataclass(slots=True)
class LoginState:
    last_claim: str = ""          # date ISO locale de la dernière récupération
    streak: int = 0               # série en cours (après la dernière récupération)
    best_streak: int = 0
    total_claims: int = 0

    # ---- lecture ---------------------------------------------------------------------
    def _last(self) -> date | None:
        try:
            return date.fromisoformat(self.last_claim) if self.last_claim else None
        except ValueError:
            return None

    def clock_moved_back(self, today: date) -> bool:
        last = self._last()
        return last is not None and today < last

    def can_claim(self, today: date) -> bool:
        last = self._last()
        return last is None or today > last

    def streak_alive(self, today: date) -> bool:
        """La série survit-elle si l'on récupère aujourd'hui ? (hier ou jamais récupéré)."""
        last = self._last()
        return last is None or (today - last).days <= 1

    def next_streak(self, today: date) -> int:
        """Valeur de la série après une récupération aujourd'hui."""
        return self.streak + 1 if (self.streak > 0 and self.streak_alive(today)) else 1

    def next_day(self, today: date) -> int:
        return cycle_day(self.next_streak(today))

    def claimed_days(self, today: date) -> int:
        """Cases du calendrier déjà récupérées (affichage). 0 si la série est perdue ou le cycle fini."""
        if self.streak <= 0:
            return 0
        if self.can_claim(today) and (not self.streak_alive(today) or self.streak % CYCLE == 0):
            return 0
        return cycle_day(self.streak)

    def seconds_until_next(self, now: datetime | None = None) -> int:
        """Secondes avant minuit local (prochaine récompense)."""
        now = now or gameclock.now()
        midnight = datetime.combine(now.date() + timedelta(days=1), datetime.min.time())
        return max(0, int((midnight - now).total_seconds()))

    # ---- action ----------------------------------------------------------------------------
    def claim(self, today: date) -> LoginReward | None:
        """Récupère la récompense du jour ; None si déjà prise ou horloge incohérente."""
        if not self.can_claim(today):
            return None
        self.streak = self.next_streak(today)
        self.best_streak = max(self.best_streak, self.streak)
        self.total_claims += 1
        self.last_claim = today.isoformat()
        return reward_for_day(self.streak)

    # ---- sauvegarde ------------------------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return {"last_claim": self.last_claim, "streak": self.streak,
                "best_streak": self.best_streak, "total_claims": self.total_claims}

    @classmethod
    def from_dict(cls, raw: Any) -> "LoginState":
        if not isinstance(raw, dict):
            return cls()

        def as_int(v: Any) -> int:
            try:
                return max(0, min(10**6, int(v)))
            except (TypeError, ValueError):
                return 0

        st = cls(last_claim=str(raw.get("last_claim", ""))[:10], streak=as_int(raw.get("streak")),
                 best_streak=as_int(raw.get("best_streak")),
                 total_claims=as_int(raw.get("total_claims")))
        if st._last() is None:
            st.last_claim = ""
        st.best_streak = max(st.best_streak, st.streak)
        return st
