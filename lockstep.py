"""lockstep.py - Synchronisation des parties multijoueur : « lockstep » piloté par l'hôte.

Principe
--------
Chaque joueur fait tourner la MÊME simulation (celle du jeu), à partir de la même graine et des
mêmes commandes. Seules les commandes (construire, améliorer, vendre...) et l'« horizon » circulent
sur le réseau : quelques dizaines d'octets par action, aucun état de jeu envoyé en continu. Comme
tout le monde exécute exactement les mêmes commandes aux mêmes ticks, l'état est identique chez
tous (ennemis, vagues, tours, ressources, dégâts, victoire / défaite).

    client --cmd--> hôte      l'hôte numérote la commande : « à exécuter au tick T »
    hôte  --cmd(T)--> tous    puis fait avancer l'horizon H : « les ticks < H sont décidés »
    chacun simule les ticks < H, en appliquant les commandes du tick avant de le simuler

Correction : l'horizon n'est jamais annoncé avant les commandes qu'il rend exécutables (flux TCP
ordonné) et T >= H au moment de l'attribution : aucun pair n'a donc simulé T avant d'avoir reçu la
commande. L'hôte n'attend personne ; un client lent rattrape son retard sans bloquer les autres.

Garde-fous : somme de contrôle de l'état toutes les CHECK_EVERY ticks (désynchronisation détectée,
jamais ignorée) ; reconnexion = rejouer le journal complet des commandes (la simulation est
déterministe) ; validation stricte de chaque commande reçue d'un client.
"""
from __future__ import annotations

import zlib
from typing import Any

CHECK_EVERY = 120
MAX_LOG = 40000
CMD_KINDS = {"build", "upgrade", "spec", "sell", "target", "wave", "power", "strike", "speed"}


def validate_cmd(c: Any, tower_values: set[str], power_values: set[str]) -> bool:
    """Commande bien formée et vraisemblable (jamais de confiance dans un pair)."""
    if not isinstance(c, dict) or len(c) > 8 or c.get("k") not in CMD_KINDS:
        return False

    def num(key: str, lo: int, hi: int) -> bool:
        v = c.get(key)
        return isinstance(v, int) and not isinstance(v, bool) and lo <= v <= hi

    k = c["k"]
    if k == "build":
        return c.get("t") in tower_values and num("x", 0, 200) and num("y", 0, 200)
    if k in ("upgrade", "sell", "target"):
        return num("x", 0, 200) and num("y", 0, 200)
    if k == "spec":
        return num("x", 0, 200) and num("y", 0, 200) and num("i", 0, 3)
    if k == "power":
        return c.get("p") in power_values
    if k == "strike":
        return num("x", -50, 3000) and num("y", -50, 3000)
    if k == "speed":
        return num("i", 0, 2)
    return k == "wave"


def hash_state(values: tuple) -> int:
    return zlib.crc32(repr(values).encode("utf-8")) & 0xFFFFFFFF


class Lockstep:
    def __init__(self, is_host: bool) -> None:
        self.is_host = is_host
        self.tick = 0                              # prochain tick à simuler
        self.horizon = 0                           # ticks < horizon : décidés, simulables
        self.sched: dict[int, list[dict]] = {}
        self.log: list[tuple[int, dict]] = []      # (tick, commande) : sert à la reconnexion
        self.hashes: dict[int, int] = {}           # somme locale par tick de contrôle
        self.remote: dict[int, dict[str, int]] = {}
        self.desync_tick = -1

    # ---- hôte -------------------------------------------------------------------------------
    def host_assign(self, pid: str, cmd: dict) -> tuple[int, dict]:
        """Numérote une commande (le champ « p » = auteur) ; à diffuser à tous."""
        t = max(self.horizon, self.tick)           # premier tick que personne n'a encore simulé
        c = dict(cmd)
        c["p"] = pid
        self.add(t, c)
        return t, c

    def host_advance(self, n: int) -> None:
        self.horizon += max(0, n)

    # ---- tous ---------------------------------------------------------------------------------
    def add(self, tick: int, cmd: dict) -> None:
        self.sched.setdefault(tick, []).append(cmd)
        if len(self.log) < MAX_LOG:
            self.log.append((tick, cmd))

    def set_horizon(self, h: int) -> None:
        self.horizon = max(self.horizon, h)

    def runnable(self) -> int:
        return self.horizon - self.tick

    def next_cmds(self) -> list[dict]:
        return self.sched.pop(self.tick, [])

    def advanced(self) -> None:
        self.tick += 1

    def due_check(self) -> bool:
        return self.tick > 0 and self.tick % CHECK_EVERY == 0

    # ---- contrôle de cohérence -------------------------------------------------------------------
    def record_hash(self, h: int) -> None:
        self.hashes[self.tick] = h
        for old in [t for t in self.hashes if t < self.tick - CHECK_EVERY * 8]:
            del self.hashes[old]

    def compare(self, tick: int, pid: str, h: int) -> bool | None:
        """Hôte : confronte la somme d'un client à la sienne. None = pas encore comparable."""
        mine = self.hashes.get(tick)
        if mine is None:
            self.remote.setdefault(tick, {})[pid] = h
            return None
        return mine == h

    def pending_compare(self) -> list[tuple[int, str, int]]:
        """Sommes clients reçues avant que l'hôte atteigne ce tick."""
        out = []
        for t in list(self.remote):
            if t in self.hashes:
                out += [(t, pid, h) for pid, h in self.remote.pop(t).items()]
            elif t < self.tick - CHECK_EVERY * 8:
                del self.remote[t]
        return out

    # ---- reconnexion --------------------------------------------------------------------------------
    def catchup_payload(self) -> dict:
        return {"log": [[t, c] for t, c in self.log], "horizon": self.horizon}

    def load_catchup(self, payload: dict) -> None:
        """Repart de zéro : on rejouera le journal complet jusqu'à l'horizon."""
        self.tick, self.sched, self.log = 0, {}, []
        for t, c in payload.get("log", []):
            self.add(int(t), c)
        self.horizon = int(payload.get("horizon", 0))
