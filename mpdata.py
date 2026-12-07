"""mpdata.py - Profil multijoueur, historique des joueurs rencontrés, statistiques.

Tout est stocké dans la sauvegarde existante (SaveData.mp) : même fichier, même sauvegarde
atomique, même gestion des fichiers corrompus. Aucun compte, aucune adresse e-mail.

- Player ID  : uuid4 (122 bits aléatoires), généré une seule fois, jamais modifié (collisions
               pratiquement impossibles ; l'hôte refuse en plus deux joueurs de même ID).
- Pseudonyme : généré au premier lancement (ex. « SwiftFalcon27 »), modifiable à tout moment.
- Historique : joueurs rencontrés en multijoueur, dédoublonnés par ID, 100 maximum
               (les plus anciens sont oubliés), supprimables un par un.
"""
from __future__ import annotations

import random
import re
import uuid
from dataclasses import dataclass, field
from typing import Any

HISTORY_MAX = 100
NICK_MIN, NICK_MAX = 3, 16

_ADJ = ("Swift", "Brave", "Silent", "Crimson", "Iron", "Golden", "Frosty", "Wild", "Lucky", "Grim",
        "Bold", "Calm", "Fierce", "Noble", "Shady", "Stormy", "Sunny", "Mighty", "Clever", "Rusty",
        "Ashen", "Radiant", "Hollow", "Ancient", "Gentle", "Sly", "Thunder", "Velvet", "Wicked",
        "Steady")
_NOUN = ("Falcon", "Knight", "Wolf", "Archer", "Golem", "Raven", "Warden", "Fox", "Titan", "Mage",
         "Sentinel", "Drake", "Rook", "Bishop", "Lancer", "Ranger", "Smith", "Owl", "Viking",
         "Baron", "Phantom", "Guard", "Pilgrim", "Hawk", "Bear", "Gargoyle", "Marshal", "Pike",
         "Hound", "Squire")
_HEX = re.compile(r"^[0-9a-f]{8,64}$")
_BAD = re.compile(r"[\x00-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2066-\u2069#]")   # « # » réservé au tag


def random_nickname(rng: random.Random | None = None) -> str:
    r = rng or random.Random()
    while True:
        nick = f"{r.choice(_ADJ)}{r.choice(_NOUN)}{r.randint(10, 99)}"
        if len(nick) <= NICK_MAX:
            return nick


def sanitize_nick(raw: Any) -> str:
    """Pseudo valide (3-16 caractères imprimables) ou chaîne vide. Sert aussi pour les pseudos
    reçus du réseau (jamais de confiance dans ce que envoie un pair)."""
    if not isinstance(raw, str):
        return ""
    s = _BAD.sub("", raw)
    s = re.sub(r"\s+", " ", s).strip()[:NICK_MAX].strip()
    return s if len(s) >= NICK_MIN else ""


def discriminator(pid: str) -> str:
    """4 chiffres stables dérivés du Player ID (le « #4419 » de 8kali#4419) : ne change jamais,
    même si le pseudo change. L'identité réelle reste le Player ID complet."""
    try:
        return f"{int(pid[:8], 16) % 10000:04d}"
    except ValueError:
        return "0000"


def tag(pid: str, nick: str) -> str:
    return f"{nick}#{discriminator(pid)}"


def short_id(pid: str) -> str:
    return f"{pid[:4]}-{pid[-4:]}".upper() if len(pid) >= 8 else pid.upper()


@dataclass(slots=True)
class Met:
    pid: str
    nick: str
    first: str = ""         # ISO UTC de la première rencontre
    last: str = ""
    games: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {"pid": self.pid, "nick": self.nick, "first": self.first, "last": self.last,
                "games": self.games}


@dataclass(slots=True)
class MPStats:
    games: int = 0
    wins: int = 0
    losses: int = 0
    waves: int = 0
    best_wave: int = 0
    kills: int = 0
    desyncs: int = 0
    disconnects: int = 0


@dataclass(slots=True)
class MPData:
    pid: str = ""
    nick: str = ""
    created: str = ""
    history: list[Met] = field(default_factory=list)
    stats: MPStats = field(default_factory=MPStats)
    server: str = ""                  # « hote:port » du serveur de présence (vide = LAN / direct)
    port: int = 47800                 # port d'écoute de l'hôte
    max_players: int = 4
    online: bool = True               # ouverture automatique du port (UPnP) + code « Internet »

    # ---- profil -------------------------------------------------------------------------
    def ensure_profile(self, now_iso: str = "") -> bool:
        """Crée l'identité au premier lancement. Renvoie vrai si quelque chose a changé."""
        changed = False
        if not _HEX.match(self.pid):
            self.pid, self.created, changed = uuid.uuid4().hex, now_iso, True
        if not sanitize_nick(self.nick):
            self.nick, changed = random_nickname(), True
        return changed

    def set_nick(self, new: str) -> bool:
        clean = sanitize_nick(new)
        if not clean:
            return False
        self.nick = clean
        return True

    # ---- historique -----------------------------------------------------------------------
    def get(self, pid: str) -> Met | None:
        return next((m for m in self.history if m.pid == pid), None)

    def meet(self, players: list[tuple[str, str]], now_iso: str) -> int:
        """Enregistre les joueurs d'une partie (soi-même exclu). Renvoie le nombre de nouveaux."""
        new = 0
        for pid, nick in players:
            nick = sanitize_nick(nick)
            if pid == self.pid or not _HEX.match(pid) or not nick:
                continue
            m = self.get(pid)
            if m is None:
                self.history.append(Met(pid, nick, now_iso, now_iso, 1))
                new += 1
            else:
                m.nick, m.last, m.games = nick, now_iso, m.games + 1
        self.history.sort(key=lambda m: m.last, reverse=True)
        del self.history[HISTORY_MAX:]
        return new

    def remove(self, pid: str) -> bool:
        n = len(self.history)
        self.history = [m for m in self.history if m.pid != pid]
        return len(self.history) != n

    def record_result(self, victory: bool, waves: int, kills: int) -> None:
        s = self.stats
        s.games += 1
        s.wins += 1 if victory else 0
        s.losses += 0 if victory else 1
        s.waves += max(0, waves)
        s.best_wave = max(s.best_wave, waves)
        s.kills += max(0, kills)

    # ---- (dé)sérialisation tolérante -------------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return {"pid": self.pid, "nick": self.nick, "created": self.created,
                "history": [m.to_dict() for m in self.history],
                "stats": {k: getattr(self.stats, k) for k in MPStats.__slots__},
                "server": self.server, "port": self.port, "max_players": self.max_players,
                "online": self.online}

    @classmethod
    def from_dict(cls, raw: Any) -> "MPData":
        d = cls()
        if not isinstance(raw, dict):
            return d

        def as_int(v: Any, lo: int, hi: int, default: int = 0) -> int:
            try:
                return max(lo, min(hi, int(v)))
            except (TypeError, ValueError):
                return default

        pid = raw.get("pid", "")
        d.pid = pid if isinstance(pid, str) and _HEX.match(pid) else ""
        d.nick = sanitize_nick(raw.get("nick"))
        d.created = str(raw.get("created", ""))[:32]
        seen: set[str] = set()
        for h in raw.get("history", []) if isinstance(raw.get("history"), list) else []:
            if not isinstance(h, dict):
                continue
            hp, hn = h.get("pid"), sanitize_nick(h.get("nick"))
            if not isinstance(hp, str) or not _HEX.match(hp) or hp in seen or not hn:
                continue
            seen.add(hp)
            d.history.append(Met(hp, hn, str(h.get("first", ""))[:32], str(h.get("last", ""))[:32],
                                 as_int(h.get("games"), 0, 10**6, 1)))
        d.history.sort(key=lambda m: m.last, reverse=True)
        del d.history[HISTORY_MAX:]
        st = raw.get("stats", {})
        if isinstance(st, dict):
            for k in MPStats.__slots__:
                setattr(d.stats, k, as_int(st.get(k), 0, 10**9))
        d.server = str(raw.get("server", ""))[:120]
        d.port = as_int(raw.get("port"), 1024, 65535, 47800)
        d.max_players = as_int(raw.get("max_players"), 2, 4, 4)
        d.online = bool(raw.get("online", True))
        return d
