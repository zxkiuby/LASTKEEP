"""netsession.py - Session multijoueur : profil réseau, lobby, invitations, présence, reconnexion.

`NetManager` est l'unique point d'entrée côté jeu (UI, game.py). Il n'est jamais bloquant :
les connexions se font dans des threads de fond qui déposent leurs résultats dans une file ;
`update()` (appelé chaque image) traite les messages et renvoie les événements de partie.

Topologie : hôte (autorité sur la session) + clients, en étoile. Chemin de connexion d'un client :
  1. adresses LAN de l'hôte (même réseau),  2. adresse publique + port (redirection de port),
  3. relais par le serveur (relayserver.py) si la connexion directe échoue.
Les invitations et la présence passent par ce même serveur (facultatif : sans lui, on joue en LAN
ou par code direct « LK-... » / IP publique avec port ouvert).
"""
from __future__ import annotations

import ipaddress
import queue
import secrets
import socket
import threading
import time
from dataclasses import dataclass, field
from typing import Any

import config as cfg
import netcore
import portmap
from mpdata import MPData, sanitize_nick

RECONNECT_WINDOW = 60.0        # un client coupé en pleine partie a ce délai pour revenir
AWAY_GRACE = 90.0              # l'hôte garde la place d'un joueur absent ce temps-là
HELLO_TIMEOUT = 6.0
INVITE_COOLDOWN = 30.0         # une invitation par joueur toutes les 30 s (en plus du serveur)
MAX_INVITES_IN = 10


@dataclass(slots=True)
class Member:
    pid: str
    name: str
    host: bool = False
    ready: bool = False
    state: str = "ok"                 # ok | away
    link: netcore.Link | None = None
    token: str = ""
    lost_at: float = 0.0
    syncing: bool = False             # reconnexion en cours : rien ne lui est diffusé avant le rattrapage
    sync_at: float = 0.0

    def public(self) -> dict:
        return {"pid": self.pid, "name": self.name, "host": self.host, "ready": self.ready or self.host,
                "state": self.state, "rtt": int((self.link.rtt if self.link else 0.0) * 1000)}


@dataclass(slots=True)
class Invite:
    id: str
    pid: str
    name: str
    code: str
    exp: float                        # horloge locale (monotonic)
    status: str = "pending"           # pending | accepted | declined | expired


class NetManager:
    def __init__(self, mp: MPData) -> None:
        self.mp = mp
        self.phase = "idle"           # idle | joining | lobby | playing | closed
        self.role = ""                # host | client | ""
        self.error = ""
        self.members: dict[str, Member] = {}
        self.max_players = 4
        self.codes: dict[str, str] = {}
        self.host_pid = ""
        self.token = ""
        self.status_text = ""
        self.reconnecting = False
        self.server_state = "off"     # off | connecting | online
        self.server_ip = ""
        self.presence: dict[str, tuple[str, float]] = {}
        self.invites_in: dict[str, Invite] = {}
        self.invites_out: dict[str, dict] = {}
        self.game_events: list[tuple] = []
        self.lobby_cfg: dict = {}
        self.pref: dict = {"level": 1, "difficulty": "normal"}   # choix de l'hôte (affiché à tous)
        self.link: netcore.Link | None = None                 # client -> hôte
        self.server_link: netcore.Link | None = None
        self._listener: socket.socket | None = None
        self._port = 0
        self._pending: list[tuple[netcore.Link, float]] = []
        self._jobq: "queue.Queue[tuple]" = queue.Queue()
        self._srv_q: "queue.Queue[dict]" = queue.Queue()
        self._later: list[tuple[float, Any]] = []
        self._stop = threading.Event()
        self._server_thread: threading.Thread | None = None
        self._server_addr: tuple[str, int] | None = None
        self._target: dict | None = None
        self._lost_since = 0.0
        self._last_lobby_push = 0.0
        self._last_presence_q = 0.0
        self._join_busy = False
        self.protocol = netcore.PROTOCOL_VERSION        # version annoncée / exigée (surchargeable en test)
        self.online_state = ""            # "" | checking | ready | manual | blocked  (Internet automatique)
        self.online_msg = ""
        self._igd: portmap.IGD | None = None

    # =============================================================================
    # Démarrage / arrêt
    # =============================================================================
    def start(self) -> None:
        """Lance la liaison (facultative) avec le serveur de présence."""
        self.configure_server(self.mp.server)

    def configure_server(self, addr: str) -> None:
        self.mp.server = addr.strip()
        # Serveur choisi par le joueur, sinon celui préconfiguré dans le jeu (config.DEFAULT_SERVER).
        parsed = netcore.parse_server(self.mp.server or cfg.DEFAULT_SERVER)
        if parsed == self._server_addr and self._server_thread and self._server_thread.is_alive():
            return
        self._server_addr = parsed
        if self.server_link:
            self.server_link.close()
            self.server_link = None
        self.server_state = "connecting" if parsed else "off"
        if parsed and (self._server_thread is None or not self._server_thread.is_alive()):
            self._server_thread = threading.Thread(target=self._server_loop, daemon=True,
                                                   name="net-server")
            self._server_thread.start()

    def shutdown(self) -> None:
        self._stop.set()
        self.leave()
        if self.server_link:
            self.server_link.close()
        self.server_state = "off"

    def _server_loop(self) -> None:
        delay = 2.0
        while not self._stop.is_set():
            addr = self._server_addr
            if addr is None:
                time.sleep(1.0)
                continue
            lk = netcore.connect(addr[0], addr[1], 4.0, "server")
            if lk is None:
                time.sleep(delay)
                delay = min(30.0, delay * 1.7)
                continue
            delay = 2.0
            lk.send({"t": "srv_hello", "pid": self.mp.pid, "name": self.mp.nick})
            self._jobq.put(("srv_link", lk))
            while lk.alive and not self._stop.is_set() and self._server_addr == addr:
                time.sleep(0.5)
            lk.close()
            self._jobq.put(("srv_down", lk))
            time.sleep(1.0)

    # =============================================================================
    # Lobby : création / adhésion / sortie
    # =============================================================================
    def host_create(self, max_players: int | None = None) -> bool:
        if self.phase not in ("idle", "closed"):
            return False
        self._reset()
        self.role, self.phase = "host", "lobby"
        self.max_players = max(2, min(4, max_players or self.mp.max_players))
        self.host_pid = self.mp.pid
        self.members = {self.mp.pid: Member(self.mp.pid, self.mp.nick, host=True, ready=True)}
        try:
            self._listener, self._port = netcore.listen(self.mp.port)
        except OSError as exc:
            self.phase, self.role, self.error = "closed", "", f"Cannot open port: {exc}"
            return False
        threading.Thread(target=self._accept_loop, args=(self._listener,), daemon=True,
                         name="net-accept").start()
        lan = netcore.local_ip()
        self.codes = {"lan": netcore.encode_direct(lan, self._port)}
        self._register_lobby()
        self.online_state, self.online_msg = "", ""
        if self.mp.online:                                   # « fait tout pour toi » : UPnP + IP publique
            self.online_state, self.online_msg = "checking", "Opening your router port automatically..."
            threading.Thread(target=self._online_worker, args=(self._port,), daemon=True,
                             name="net-upnp").start()
        self.status_text = f"Lobby open on port {self._port}"
        return True

    def _online_worker(self, port: int) -> None:
        """Ouvre le port du routeur (UPnP) et déduit le code Internet. Jamais bloquant pour le jeu."""
        igd = portmap.discover()
        ext = igd.external_ip() if igd else None
        if igd and ext:
            problem = portmap.address_problem(ext)
            if problem:
                self._jobq.put(("online", "blocked", ext, f"Internet play is not possible from this "
                                f"connection: {problem}. Use a relay server (Multiplayer > Server)."))
            elif igd.add_mapping(port, port):
                self._jobq.put(("online", "ready", ext, "Internet play ready: your router port was "
                                "opened automatically.", igd))
            else:
                self._jobq.put(("online", "manual", ext, "Your router refused the automatic port "
                                f"opening. Open TCP port {port} manually, or use a relay server."))
            return
        ext = portmap.public_ip_lookup()
        if ext and not portmap.address_problem(ext):
            self._jobq.put(("online", "manual", ext, "Automatic port opening (UPnP) is off on your "
                            f"router. Enable it, or open TCP port {port}, or use a relay server."))
        else:
            self._jobq.put(("online", "blocked", ext or "", "Could not detect an Internet address "
                            "(offline, or the ISP shares your address). Use a relay server."))

    def _register_lobby(self) -> None:
        if self.role == "host" and self.server_link and self.server_link.alive:
            self.server_link.send({"t": "reg_lobby", "port": self._port,
                                   "lan": [netcore.local_ip()], "players": len(self.members),
                                   "max": self.max_players})

    def _accept_loop(self, srv: socket.socket) -> None:
        while not self._stop.is_set():
            try:
                s, _ = srv.accept()
            except OSError:
                return
            self._jobq.put(("host_link", netcore.Link(s, "client")))

    def join(self, code: str) -> bool:
        if self.phase not in ("idle", "closed") or self._join_busy:
            return False
        code = code.strip().upper()
        if not (netcore.decode_direct(code) or netcore.is_server_code(code)):
            self.error = "Invalid code"
            return False
        self._reset()
        self.role, self.phase, self.error = "client", "joining", ""
        self.status_text = "Connecting..."
        self._target = {"code": code}
        self._join_busy = True
        threading.Thread(target=self._join_worker, args=(code, ""), daemon=True,
                         name="net-join").start()
        return True

    def _join_worker(self, code: str, token: str) -> None:
        def fail(msg: str) -> None:
            self._jobq.put(("join_fail", msg))
        direct = netcore.decode_direct(code)
        targets: list[tuple[str, int]] = []
        via_relay_ok = False
        if direct:
            targets.append(direct)
        else:
            sl = self.server_link
            if sl is None or not sl.alive:
                fail("Not connected to the server (needed for short codes)")
                return
            while not self._srv_q.empty():
                self._srv_q.get_nowait()
            sl.send({"t": "find_lobby", "code": code})
            info = self._srv_wait(("lobby_info", "lobby_none"), 5.0)
            if info is None or info.get("t") == "lobby_none":
                fail("Lobby not found (code expired or wrong)")
                return
            port = int(info.get("port", 0))
            targets += [(ip, port) for ip in info.get("lan", [])]
            if info.get("ip"):
                targets.append((str(info["ip"]), port))
            via_relay_ok = True
        link = None
        for ip, port in targets:
            link = netcore.connect(ip, port, 3.0, "host")
            if link is not None:
                break
        if link is None and via_relay_ok:
            link = self._relay_connect(code)
        if link is None:
            first = targets[0][0] if targets else ""
            if direct and not code.startswith("LK-"):
                fail("Could not reach this VPN address. Check that both players are connected to the "
                     "same Tailscale or Radmin network, and verify the host's IP and lobby port. "
                     "If needed, allow LASTKEEP through Windows Firewall.")
                return
            private = False
            try:
                private = bool(first) and ipaddress.ip_address(first).is_private
            except ValueError:
                pass
            if direct and private:
                fail(f"That is a LAN code ({first}): it only works on the host's own network. "
                     "Ask the host for the INTERNET code (or short code).")
            elif direct:
                fail("Could not reach the host: its router blocks incoming connections. The host "
                     "should enable UPnP on the router, or both of you can use a relay server "
                     "(Multiplayer > Server).")
            else:
                fail("Could not reach the host directly and the relay is unavailable "
                     "(check the Server screen).")
            return
        link.send({"t": "hello", "v": self.protocol, "pid": self.mp.pid,
                   "name": self.mp.nick, "token": token})
        end = time.monotonic() + HELLO_TIMEOUT
        while time.monotonic() < end and link.alive:
            try:
                m = link.inbox.get(timeout=0.05)          # un message à la fois : le reste est conservé
            except queue.Empty:
                continue
            if m.get("t") == "welcome":
                self._jobq.put(("joined", link, m))
                return
            if m.get("t") == "reject":
                link.close()
                fail(_REJECT.get(str(m.get("why")), f"Refused ({m.get('why')})"))
                return
        link.close()
        fail("The host did not answer")

    def _relay_connect(self, code: str) -> netcore.Link | None:
        addr = self._server_addr
        if addr is None:
            return None
        try:
            s = socket.create_connection(addr, timeout=4.0)
            s.sendall(netcore.encode_frame({"t": "relay_join", "code": code, "pid": self.mp.pid}))
            s.settimeout(14.0)
            msg = netcore.read_frame(s)
            if not msg or msg.get("t") != "relay_ready":
                s.close()
                return None
            return netcore.Link(s, "relay-client")
        except (OSError, ValueError):
            return None

    def _relay_host_worker(self, rid: str) -> None:
        addr = self._server_addr
        if addr is None:
            return
        try:
            s = socket.create_connection(addr, timeout=4.0)
            s.sendall(netcore.encode_frame({"t": "relay_accept", "rid": rid}))
            s.settimeout(10.0)
            msg = netcore.read_frame(s)
            if msg and msg.get("t") == "relay_ready":
                self._jobq.put(("host_link", netcore.Link(s, "relay-host")))
            else:
                s.close()
        except (OSError, ValueError):
            pass

    def _srv_wait(self, types: tuple[str, ...], timeout: float) -> dict | None:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            try:
                m = self._srv_q.get(timeout=0.1)
            except queue.Empty:
                continue
            if m.get("t") in types:
                return m
        return None

    def leave(self) -> None:
        if self.role == "host":
            self._broadcast({"t": "closed", "why": "host_left"})
            self._later.append((time.monotonic() + 0.4, self._close_all_links))
            self._unregister()
            self._release_port()
        elif self.role == "client" and self.link:
            self.link.send({"t": "leave"})
            lk = self.link
            self._later.append((time.monotonic() + 0.3, lk.close))
        self._teardown_listener()
        self.role, self.phase = "", "idle"
        self.members = {}
        self.codes = {}
        self.reconnecting = False
        self.link = None

    def _release_port(self) -> None:
        igd, self._igd = self._igd, None
        if igd is not None and self._port:
            threading.Thread(target=igd.delete_mapping, args=(self._port,), daemon=True).start()

    def _unregister(self) -> None:
        if self.server_link and self.server_link.alive and "server" in self.codes:
            self.server_link.send({"t": "unreg_lobby", "code": self.codes["server"]})

    def _teardown_listener(self) -> None:
        if self._listener:
            try:
                self._listener.close()
            except OSError:
                pass
            self._listener = None

    def _close_all_links(self) -> None:
        for m in list(self.members.values()):
            if m.link:
                m.link.close()
        for lk, _ in self._pending:
            lk.close()
        self._pending.clear()

    def _reset(self) -> None:
        self.error, self.members, self.codes = "", {}, {}
        self.game_events.clear()
        self.lobby_cfg = {}
        self.token = ""
        self.reconnecting = False
        self._lost_since = 0.0

    # =============================================================================
    # Actions de lobby
    # =============================================================================
    def set_ready(self, ready: bool) -> None:
        if self.role == "client" and self.link and self.phase == "lobby":
            self.link.send({"t": "ready", "v": bool(ready)})

    def kick(self, pid: str) -> bool:
        m = self.members.get(pid)
        if self.role != "host" or m is None or m.host:
            return False
        if m.link:
            m.link.send({"t": "kick", "why": "kicked"})
            self._later.append((time.monotonic() + 0.3, m.link.close))
        self._remove(pid, "kicked")
        return True

    def set_pref(self, **kw) -> None:
        if self.role == "host":
            self.pref.update(kw)
            self._push_lobby()

    def can_start(self) -> tuple[bool, str]:
        if self.role != "host" or self.phase != "lobby":
            return False, "Only the host can start"
        others = [m for m in self.members.values() if not m.host]
        if not others:
            return False, "Waiting for at least one more player"
        if any(not m.ready for m in others):
            return False, "Some players are not ready"
        return True, ""

    def start_game(self, cfg: dict) -> bool:
        ok, why = self.can_start()
        if not ok:
            self.error = why
            return False
        cfg = dict(cfg)
        cfg["players"] = [{"pid": m.pid, "name": m.name} for m in self.members.values()]
        self.phase = "playing"
        self.lobby_cfg = cfg
        self._broadcast({"t": "start", "cfg": cfg})
        self.game_events.append(("start", cfg))
        # Le lobby reste enregistré auprès du serveur : une reconnexion (direct ou relais) en a besoin.
        self._push_lobby()
        return True

    def end_session(self, reason: str = "") -> None:
        """Fin de partie normale ou arrêt : ferme proprement (la sauvegarde n'est pas touchée)."""
        if self.role == "host":
            self._broadcast({"t": "closed", "why": reason or "ended"})
        self.leave()
        self.phase = "idle"

    # =============================================================================
    # Invitations / présence (via le serveur)
    # =============================================================================
    def invite(self, pid: str) -> str:
        """Invite un joueur de l'historique. Renvoie '' si envoyée, sinon la raison du refus."""
        if self.role != "host" or self.phase != "lobby":
            return "Create a lobby first"
        if len(self.members) >= self.max_players:
            return "Lobby is full"
        if pid in self.members:
            return "Already in the lobby"
        if not (self.server_link and self.server_link.alive):
            return "No server: share the lobby code instead"
        code = self.codes.get("server")
        if not code:
            return "Lobby not registered yet, try again"
        prev = self.invites_out.get(pid)
        now = time.monotonic()
        if prev and now - prev.get("sent", 0) < INVITE_COOLDOWN and prev.get("status") != "expired":
            return "Invitation already sent recently"
        self.invites_out[pid] = {"status": "sending", "sent": now, "exp": now + 120}
        self.server_link.send({"t": "invite_send", "to": pid, "code": code, "ttl": 120})
        return ""

    def answer_invite(self, invite_id: str, accept: bool) -> str:
        inv = self.invites_in.get(invite_id)
        if inv is not None and (inv.status == "expired" or (inv.status == "pending"
                                                             and time.monotonic() > inv.exp)):
            inv.status = "expired"
            return "Invitation expired"
        if inv is None or inv.status != "pending":
            return "Invitation unavailable"
        if self.server_link and self.server_link.alive:
            self.server_link.send({"t": "invite_reply", "id": invite_id, "accept": accept})
        inv.status = "accepted" if accept else "declined"
        if accept:
            if self.phase not in ("idle", "closed"):
                return "Leave your current lobby first"
            if not self.join(inv.code):
                return self.error or "Cannot join"
        return ""

    def query_presence(self, pids: list[str]) -> None:
        now = time.monotonic()
        if self.server_link and self.server_link.alive and now - self._last_presence_q > 3.0:
            self._last_presence_q = now
            self.server_link.send({"t": "presence_q", "pids": pids[:100]})

    def availability(self, pid: str) -> str:
        """online | offline | unknown (sans serveur ou information encore inconnue)."""
        if self.server_state != "online":
            return "unknown"
        return self.presence.get(pid, ("unknown", 0.0))[0]

    # =============================================================================
    # Boucle
    # =============================================================================
    def update(self) -> list[tuple]:
        """À appeler à chaque image. Renvoie (et vide) les événements de partie."""
        self._drain_jobs()
        self._poll_server()
        now = time.monotonic()
        self._later = [(t, f) for t, f in self._later if not (t <= now and (f() or True))]
        if self.role == "host":
            self._update_host(now)
        elif self.role == "client":
            self._update_client(now)
        for inv in self.invites_in.values():
            if inv.status == "pending" and now > inv.exp:
                inv.status = "expired"
        for pid, o in self.invites_out.items():
            if o["status"] in ("delivered", "queued", "accepted") and now > o["exp"]:
                o["status"] = "expired"
        ev, self.game_events = self.game_events, []
        return ev

    def _drain_jobs(self) -> None:
        while True:
            try:
                job = self._jobq.get_nowait()
            except queue.Empty:
                return
            kind = job[0]
            if kind == "srv_link":
                self.server_link = job[1]
                self.server_state = "online"
                self._register_lobby()
            elif kind == "srv_down":
                if self.server_link is job[1]:
                    self.server_link, self.server_state = None, ("connecting" if self._server_addr else "off")
                    self.codes.pop("server", None)
            elif kind == "host_link":
                self._pending.append((job[1], time.monotonic()))
            elif kind == "online":
                if self.role != "host":                      # lobby déjà fermé : on défait la redirection
                    if len(job) > 4 and job[4]:
                        threading.Thread(target=job[4].delete_mapping, args=(self._port or 0,),
                                         daemon=True).start()
                    continue
                self.online_state, self.online_msg = job[1], job[3]
                if job[1] in ("ready", "manual") and job[2] and self._port:
                    self.codes["public"] = netcore.encode_direct(job[2], self._port)
                if len(job) > 4:
                    self._igd = job[4]
            elif kind == "joined":
                self._on_joined(job[1], job[2])
            elif kind == "join_fail":
                self._join_busy = False
                if self.reconnecting:
                    return
                self.phase, self.role, self.error = "closed", "", job[1]

    def _poll_server(self) -> None:
        lk = self.server_link
        if lk is None:
            return
        for m in lk.poll():
            t = m.get("t")
            if t == "srv_ok":
                self.server_ip = str(m.get("ip", ""))
            elif t == "reg_ok":
                self.codes["server"] = str(m.get("code", ""))
                if m.get("ip") and self._port:
                    self.codes["public"] = netcore.encode_direct(str(m["ip"]), self._port)
            elif t in ("lobby_info", "lobby_none"):
                self._srv_q.put(m)
            elif t == "presence":
                now = time.time()
                for pid in m.get("online", []):
                    self.presence[pid] = ("online", now)
                for pid, seen in dict(m.get("seen", {})).items():
                    self.presence[pid] = ("offline", float(seen))
            elif t == "invite":
                self._on_invite(m)
            elif t == "invite_ack":
                o = self.invites_out.get(str(m.get("to")))
                if o is not None:
                    st = str(m.get("status"))
                    o["status"] = st if st in ("delivered", "queued") else "failed"
                    o["why"] = st
                    o["id"] = m.get("id")
            elif t == "invite_result":
                pid = str(m.get("to"))
                o = self.invites_out.setdefault(pid, {"sent": time.monotonic(), "exp": time.monotonic() + 60})
                o["status"] = "accepted" if m.get("accept") else "declined"
                self.game_events.append(("invite_result", pid, str(m.get("name", "")), bool(m.get("accept"))))
            elif t == "relay_request" and self.role == "host":
                threading.Thread(target=self._relay_host_worker, args=(str(m.get("rid")),),
                                 daemon=True, name="net-relay").start()

    def _on_invite(self, m: dict) -> None:
        pid, code = str(m.get("from", "")), str(m.get("code", ""))
        if not code or pid == self.mp.pid:
            return
        for iid, inv in list(self.invites_in.items()):        # une seule invitation active par joueur
            if inv.pid == pid and inv.status == "pending":
                del self.invites_in[iid]
        if len(self.invites_in) >= MAX_INVITES_IN:
            oldest = min(self.invites_in.values(), key=lambda i: i.exp)
            self.invites_in.pop(oldest.id, None)
        remaining = max(0.0, float(m.get("exp", 0)) - time.time())
        inv = Invite(str(m.get("id")), pid, sanitize_nick(m.get("name")) or "Player", code,
                     time.monotonic() + min(600.0, remaining))
        self.invites_in[inv.id] = inv
        self.game_events.append(("invite", inv.id, inv.name))

    # ---- hôte ---------------------------------------------------------------------------------
    def _update_host(self, now: float) -> None:
        for lk, born in list(self._pending):
            for m in lk.poll():
                if m.get("t") == "hello":
                    self._pending = [(l, b) for l, b in self._pending if l is not lk]
                    self._on_hello(lk, m)
                    break
            else:
                if not lk.alive or now - born > 8.0:
                    lk.close()
                    self._pending = [(l, b) for l, b in self._pending if l is not lk]
        for pid, m in list(self.members.items()):
            if m.host or m.link is None:
                if m.state == "away" and now - m.lost_at > AWAY_GRACE:
                    self._remove(pid, "dropped")
                continue
            if m.syncing and now - m.sync_at > 15.0:      # filet de sécurité : jamais muet à vie
                m.syncing = False
            for msg in m.link.poll():
                self._on_member_msg(m, msg)
            if not m.link.alive:
                if self.phase == "playing":
                    m.state, m.lost_at, m.link = "away", now, None
                    self.game_events.append(("away", pid))
                    self._push_lobby()
                else:
                    self._remove(pid, "left")
        if now - self._last_lobby_push > 5.0 and self.phase == "lobby":
            self._last_lobby_push = now
            if self.server_link and "server" in self.codes:
                self.server_link.send({"t": "lobby_update", "code": self.codes["server"],
                                       "players": len(self.members), "max": self.max_players})

    def _on_hello(self, lk: netcore.Link, m: dict) -> None:
        pid = str(m.get("pid", ""))
        name = sanitize_nick(m.get("name"))
        why = ""
        if m.get("v") != self.protocol:
            why = "version"
        elif not (8 <= len(pid) <= 64) or not name or pid == self.mp.pid:
            why = "bad_profile" if pid != self.mp.pid else "duplicate_id"
        existing = self.members.get(pid)
        if not why:
            if self.phase == "playing":
                if existing is None or existing.state != "away" or existing.token != str(m.get("token", "")):
                    why = "in_progress"
            elif existing is not None and existing.link is not None and existing.link.alive:
                why = "duplicate_id"
            elif len(self.members) >= self.max_players and existing is None:
                why = "full"
        if why:
            lk.send({"t": "reject", "why": why})
            self._later.append((time.monotonic() + 0.3, lk.close))
            return
        if existing is None:
            mem = Member(pid, name, token=secrets.token_hex(8), link=lk)
            self.members[pid] = mem
        else:                                                    # reconnexion en cours de partie
            mem = existing
            mem.link, mem.state, mem.name, mem.syncing = lk, "ok", name, True
            mem.sync_at = time.monotonic()
        lk.send({"t": "welcome", "pid": self.mp.pid, "token": mem.token, "max": self.max_players,
                 "rejoin": self.phase == "playing"})
        self._push_lobby()
        if self.phase == "playing":
            self.game_events.append(("rejoin_request", pid))
        else:
            self.game_events.append(("joined", pid, name))
            if self.server_link and "server" in self.codes:
                self.server_link.send({"t": "lobby_update", "code": self.codes["server"],
                                       "players": len(self.members), "max": self.max_players})
        if pid in self.invites_out:
            self.invites_out[pid]["status"] = "joined"

    def _on_member_msg(self, mem: Member, msg: dict) -> None:
        t = msg.get("t")
        if t == "ready" and self.phase == "lobby":
            mem.ready = bool(msg.get("v"))
            self._push_lobby()
        elif t == "leave":
            self._remove(mem.pid, "left")
        elif t == "cmd" and self.phase == "playing" and isinstance(msg.get("c"), dict):
            self.game_events.append(("host_cmd", mem.pid, msg["c"]))
        elif t == "sum" and self.phase == "playing":
            self.game_events.append(("sum", mem.pid, int(msg.get("tick", 0)), int(msg.get("h", 0))))

    def _remove(self, pid: str, why: str) -> None:
        mem = self.members.pop(pid, None)
        if mem is None:
            return
        if mem.link and why in ("dropped", "left"):
            self._later.append((time.monotonic() + 0.2, mem.link.close))
        self.game_events.append(("left", pid, mem.name, why))
        self._push_lobby()
        if self.phase == "lobby" and self.server_link and "server" in self.codes:
            self.server_link.send({"t": "lobby_update", "code": self.codes["server"],
                                   "players": len(self.members), "max": self.max_players})

    def _push_lobby(self) -> None:
        self._broadcast({"t": "lobby", "players": [m.public() for m in self.members.values()],
                         "max": self.max_players, "status": self.phase, "host": self.host_pid,
                         "pref": self.pref})

    def _broadcast(self, msg: dict) -> None:
        for m in self.members.values():
            if not m.host and m.link and m.link.alive and not m.syncing:
                m.link.send(msg)

    def finish_sync(self, pid: str) -> None:
        m = self.members.get(pid)
        if m is not None:
            m.syncing = False

    def send_to(self, pid: str, msg: dict) -> bool:
        m = self.members.get(pid)
        return bool(m and m.link and m.link.send(msg))

    def broadcast(self, msg: dict) -> None:
        self._broadcast(msg)

    # ---- client ---------------------------------------------------------------------------------
    def _on_joined(self, lk: netcore.Link, welcome: dict) -> None:
        self._join_busy = False
        self.link = lk
        self.token = str(welcome.get("token", ""))
        self.host_pid = str(welcome.get("pid", ""))
        self.max_players = int(welcome.get("max", 4))
        if self.reconnecting:
            self.reconnecting, self._lost_since = False, 0.0
            self.game_events.append(("reconnected",))
            return
        self.phase = "lobby"
        self.status_text = "Connected to the lobby"

    def _update_client(self, now: float) -> None:
        lk = self.link
        if lk is None:
            if self.reconnecting and not self._join_busy and self._target:
                if now - self._lost_since > RECONNECT_WINDOW:
                    self._closed("Host unreachable")
                elif now - getattr(self, "_last_try", 0.0) > 3.0:
                    self._last_try = now
                    self._join_busy = True
                    threading.Thread(target=self._join_worker, args=(self._target["code"], self.token),
                                     daemon=True, name="net-rejoin").start()
            return
        for m in lk.poll():
            self._on_host_msg(m)
        if not lk.alive:
            self.link = None
            if self.phase == "playing" and self._target:
                self.reconnecting, self._lost_since = True, now
                self.game_events.append(("lost",))
            elif self.phase in ("lobby", "joining"):
                self._closed("Connection lost")

    def _on_host_msg(self, m: dict) -> None:
        t = m.get("t")
        if t == "lobby":
            self.members = {str(p.get("pid")): Member(str(p.get("pid")), sanitize_nick(p.get("name")) or "?",
                            host=bool(p.get("host")), ready=bool(p.get("ready")),
                            state=str(p.get("state", "ok"))) for p in m.get("players", [])
                            if isinstance(p, dict)}
            self.max_players = int(m.get("max", self.max_players))
            if isinstance(m.get("pref"), dict):
                raw_pref = m["pref"]
                self.pref = {"level": int(raw_pref.get("level", 1)),
                             "difficulty": str(raw_pref.get("difficulty", "normal"))[:16],
                             "mode": str(raw_pref.get("mode", "campaign"))[:16],
                             "event": str(raw_pref.get("event", ""))[:32]}
            self.game_events.append(("members",))
        elif t == "start":
            self.phase = "playing"
            self.lobby_cfg = m.get("cfg", {})
            self.game_events.append(("start", self.lobby_cfg))
        elif t in ("kick", "closed"):
            self._closed({"kicked": "You were removed from the lobby", "host_left": "The host left",
                          "ended": "Session ended"}.get(str(m.get("why")), "Session closed"))
        elif t in ("cmd", "hz", "desync", "catchup"):
            self.game_events.append((t, m))

    def _closed(self, reason: str) -> None:
        if self.link:
            self.link.close()
        self.link, self.phase, self.role = None, "closed", ""
        self.members, self.reconnecting = {}, False
        self.error = reason
        self.game_events.append(("closed", reason))

    def send_cmd(self, cmd: dict) -> bool:
        if self.role == "client" and self.link:
            return self.link.send({"t": "cmd", "c": cmd})
        return False

    def send_sum(self, tick: int, h: int) -> None:
        if self.role == "client" and self.link:
            self.link.send({"t": "sum", "tick": tick, "h": h})

    # ---- affichage ---------------------------------------------------------------------------------
    def roster(self) -> list[dict]:
        return [m.public() for m in self.members.values()]

    def best_code(self) -> str:
        return self.codes.get("server") or self.codes.get("lan", "")


_REJECT = {"version": "Different game version", "full": "The lobby is full",
           "in_progress": "The game already started", "duplicate_id": "This profile is already in the lobby",
           "bad_profile": "Invalid profile"}
