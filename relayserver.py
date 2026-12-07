#!/usr/bin/env python3
"""relayserver.py - Serveur léger de PRÉSENCE, INVITATIONS et RELAIS pour le multijoueur LASTKEEP.

Il ne fait PAS tourner le jeu : le gameplay est synchronisé entre les joueurs (hôte + clients).
Ce serveur ne sert qu'à ce que le P2P soit possible derrière un NAT / pare-feu :

  - présence      : qui est connecté (pour griser le bouton « Inviter »)
  - lobbies       : code court -> adresse de l'hôte (découverte, sans taper d'IP)
  - invitations   : boîte aux lettres avec expiration, accepter / refuser
  - relais        : si la connexion directe est impossible, il fait passer le flux octet par
                    octet entre hôte et client (aucun état de jeu n'y est lu ni conservé)

Dépendances : aucune (Python 3.10+, stdlib asyncio). Auto-hébergeable sur n'importe quelle
machine ou VPS gratuit / bon marché :   python relayserver.py --port 7777
Mémoire et CPU minimes ; les joueurs configurent « host:7777 » dans Multijoueur > Serveur.
Pensez à ouvrir le port TCP choisi sur le pare-feu / le routeur du serveur.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import random
import secrets
import struct
import time

MAX_FRAME = 256 * 1024
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
INVITE_TTL_MAX = 600
PRESENCE_TTL = 60.0
RELAY_WAIT = 12.0


def frame(msg: dict) -> bytes:
    raw = json.dumps(msg, separators=(",", ":")).encode()
    return struct.pack(">I", len(raw)) + raw


async def read_frame(reader: asyncio.StreamReader) -> dict | None:
    try:
        head = await reader.readexactly(4)
        (n,) = struct.unpack(">I", head)
        if n > MAX_FRAME:
            return None
        body = await reader.readexactly(n)
        msg = json.loads(body.decode())
        return msg if isinstance(msg, dict) else None
    except (asyncio.IncompleteReadError, ConnectionError, ValueError, UnicodeDecodeError):
        return None


class Peer:
    def __init__(self, reader, writer, ip: str) -> None:
        self.reader, self.writer, self.ip = reader, writer, ip
        self.pid = ""
        self.name = ""
        self.last = time.monotonic()
        self.stamps: list[float] = []

    async def send(self, msg: dict) -> None:
        try:
            self.writer.write(frame(msg))
            await self.writer.drain()
        except (ConnectionError, OSError):
            pass

    def rate_ok(self, limit: int = 40, per: float = 5.0) -> bool:
        now = time.monotonic()
        self.stamps = [t for t in self.stamps if now - t < per] + [now]
        return len(self.stamps) <= limit


class Server:
    def __init__(self, verbose: bool = False) -> None:
        self.peers: dict[str, Peer] = {}                  # pid -> pair connecté
        self.last_seen: dict[str, float] = {}             # pid -> dernier contact (epoch)
        self.lobbies: dict[str, dict] = {}                # code -> infos hôte
        self.mail: dict[str, list[dict]] = {}             # pid -> invitations en attente
        self.invites: dict[str, dict] = {}                # id -> invitation
        self.invite_stamps: dict[tuple[str, str], float] = {}
        self.relays: dict[str, dict] = {}                 # rid -> {client:(r,w), event}
        self.verbose = verbose

    def log(self, *a) -> None:
        if self.verbose:
            print("[relay]", *a, flush=True)

    # ---- connexion ----------------------------------------------------------------------
    async def handle(self, reader, writer) -> None:
        ip = (writer.get_extra_info("peername") or ("?", 0))[0]
        peer = Peer(reader, writer, ip)
        try:
            first = await asyncio.wait_for(read_frame(reader), timeout=10)
            if first is None:
                return
            t = first.get("t")
            if t == "relay_accept":                      # côté hôte d'un relais : on devient un tuyau
                await self.relay_host_side(first, reader, writer)
                return
            if t == "relay_join":                        # côté client d'un relais
                await self.relay_client_side(first, peer)
                return
            if t != "srv_hello":
                return
            await self.on_message(peer, first)
            while True:
                msg = await read_frame(reader)
                if msg is None:
                    break
                peer.last = time.monotonic()
                if not peer.rate_ok():
                    await peer.send({"t": "error", "why": "rate_limited"})
                    continue
                await self.on_message(peer, msg)
        except (asyncio.TimeoutError, ConnectionError):
            pass
        finally:
            self.drop(peer)
            try:
                writer.close()
            except OSError:
                pass

    def drop(self, peer: Peer) -> None:
        if peer.pid and self.peers.get(peer.pid) is peer:
            del self.peers[peer.pid]
            self.last_seen[peer.pid] = time.time()
        for code in [c for c, l in self.lobbies.items() if l["peer"] is peer]:
            del self.lobbies[code]

    # ---- messages ---------------------------------------------------------------------------
    async def on_message(self, peer: Peer, m: dict) -> None:
        t = m.get("t")
        if t == "srv_hello":
            pid = str(m.get("pid", ""))[:64]
            if len(pid) < 8:
                await peer.send({"t": "error", "why": "bad_pid"})
                return
            peer.pid, peer.name = pid, str(m.get("name", ""))[:24]
            old = self.peers.get(pid)
            if old is not None and old is not peer:
                try:
                    old.writer.close()
                except OSError:
                    pass
            self.peers[pid] = peer
            self.last_seen[pid] = time.time()
            await peer.send({"t": "srv_ok", "ip": peer.ip, "now": time.time()})
            now = time.time()
            for inv in self.mail.pop(pid, []):
                if inv["exp"] > now:
                    await peer.send({"t": "invite", **{k: inv[k] for k in
                                                       ("id", "from", "name", "code", "exp")}})
        elif not peer.pid:
            return
        elif t == "reg_lobby":
            code = self.new_code()
            self.lobbies[code] = {"peer": peer, "pid": peer.pid, "name": peer.name,
                                  "port": int(m.get("port", 0)), "lan": list(m.get("lan", []))[:4],
                                  "players": int(m.get("players", 1)), "max": int(m.get("max", 4))}
            await peer.send({"t": "reg_ok", "code": code, "ip": peer.ip})
        elif t == "lobby_update":
            code = str(m.get("code", "")).upper()
            lob = self.lobbies.get(code)
            if lob and lob["peer"] is peer:
                lob["players"], lob["max"] = int(m.get("players", 1)), int(m.get("max", 4))
        elif t == "unreg_lobby":
            code = str(m.get("code", "")).upper()
            lob = self.lobbies.get(code)
            if lob and lob["peer"] is peer:
                del self.lobbies[code]
        elif t == "find_lobby":
            code = str(m.get("code", "")).upper()
            lob = self.lobbies.get(code)
            if lob is None:
                await peer.send({"t": "lobby_none", "code": code})
            else:
                await peer.send({"t": "lobby_info", "code": code, "host": lob["pid"],
                                 "name": lob["name"], "ip": lob["peer"].ip, "port": lob["port"],
                                 "lan": lob["lan"], "players": lob["players"], "max": lob["max"]})
        elif t == "presence_q":
            pids = [str(p) for p in m.get("pids", [])][:100]
            now = time.time()
            await peer.send({"t": "presence",
                             "online": [p for p in pids if p in self.peers],
                             "seen": {p: self.last_seen[p] for p in pids
                                      if p in self.last_seen and p not in self.peers
                                      and now - self.last_seen[p] < 86400 * 30}})
        elif t == "invite_send":
            await self.on_invite(peer, m)
        elif t == "invite_reply":
            inv = self.invites.get(str(m.get("id", "")))
            if inv and inv["to"] == peer.pid and not inv["answered"]:
                inv["answered"] = True
                src = self.peers.get(inv["from"])
                if src:
                    await src.send({"t": "invite_result", "id": inv["id"], "to": peer.pid,
                                    "name": peer.name, "accept": bool(m.get("accept"))})
        elif t == "bye":
            peer.writer.close()

    async def on_invite(self, peer: Peer, m: dict) -> None:
        to = str(m.get("to", ""))
        code = str(m.get("code", ""))[:32]
        if to == peer.pid or not to or not code:
            await peer.send({"t": "invite_ack", "to": to, "status": "invalid"})
            return
        key = (peer.pid, to)
        now = time.time()
        if now - self.invite_stamps.get(key, 0) < 10:       # anti-spam : 1 invitation / 10 s / cible
            await peer.send({"t": "invite_ack", "to": to, "status": "rate_limited"})
            return
        self.invite_stamps[key] = now
        ttl = max(15, min(INVITE_TTL_MAX, int(m.get("ttl", 120))))
        inv = {"id": secrets.token_hex(6), "from": peer.pid, "name": peer.name, "to": to,
               "code": code, "exp": now + ttl, "answered": False}
        self.invites[inv["id"]] = inv
        target = self.peers.get(to)
        if target is not None:
            await target.send({"t": "invite", **{k: inv[k] for k in ("id", "from", "name", "code", "exp")}})
            await peer.send({"t": "invite_ack", "to": to, "status": "delivered", "id": inv["id"],
                             "exp": inv["exp"]})
        else:
            self.mail.setdefault(to, []).append(inv)
            await peer.send({"t": "invite_ack", "to": to, "status": "queued", "id": inv["id"],
                             "exp": inv["exp"]})

    def new_code(self) -> str:
        for _ in range(100):
            code = "".join(random.choice(ALPHABET) for _ in range(6))
            if code not in self.lobbies:
                return code
        raise RuntimeError("no free lobby code")

    # ---- relais --------------------------------------------------------------------------------
    async def relay_client_side(self, m: dict, peer: Peer) -> None:
        code = str(m.get("code", "")).upper()
        lob = self.lobbies.get(code)
        if lob is None:
            await peer.send({"t": "relay_fail", "why": "no_lobby"})
            return
        rid = secrets.token_hex(8)
        ev = asyncio.Event()
        rel = {"client": (peer.reader, peer.writer), "event": ev}
        self.relays[rid] = rel
        await lob["peer"].send({"t": "relay_request", "rid": rid, "pid": str(m.get("pid", ""))[:64]})
        try:
            await asyncio.wait_for(ev.wait(), timeout=RELAY_WAIT)
        except asyncio.TimeoutError:
            self.relays.pop(rid, None)
            await peer.send({"t": "relay_fail", "why": "host_timeout"})
            return
        # le tuyau est géré par le côté hôte ; cette tâche reste en vie (sinon la socket du client
        # serait fermée) jusqu'à la fin du relais
        done = rel.get("done")
        if done is not None:
            await done.wait()

    async def relay_host_side(self, m: dict, hreader, hwriter) -> None:
        rid = str(m.get("rid", ""))
        rel = self.relays.get(rid)
        if rel is None:
            return
        creader, cwriter = rel["client"]
        rel["done"] = asyncio.Event()
        rel["event"].set()
        for w in (hwriter, cwriter):
            w.write(frame({"t": "relay_ready"}))
        await asyncio.gather(hwriter.drain(), cwriter.drain(), return_exceptions=True)

        async def pipe(r, w):
            try:
                while True:
                    data = await r.read(65536)
                    if not data:
                        break
                    w.write(data)
                    await w.drain()
            except (ConnectionError, OSError):
                pass
            finally:
                try:
                    w.close()
                except OSError:
                    pass

        await asyncio.gather(pipe(hreader, cwriter), pipe(creader, hwriter))
        rel["done"].set()
        self.relays.pop(rid, None)

    async def janitor(self) -> None:
        while True:
            await asyncio.sleep(30)
            now = time.time()
            self.invites = {k: v for k, v in self.invites.items() if v["exp"] > now - 60}
            for pid in list(self.mail):
                self.mail[pid] = [i for i in self.mail[pid] if i["exp"] > now]
                if not self.mail[pid]:
                    del self.mail[pid]
            self.invite_stamps = {k: v for k, v in self.invite_stamps.items() if now - v < 60}


async def serve(host: str, port: int, verbose: bool = False,
                started: "asyncio.Future | None" = None) -> None:
    srv = Server(verbose)
    server = await asyncio.start_server(srv.handle, host, port)
    real_port = server.sockets[0].getsockname()[1]
    if started is not None and not started.done():
        started.set_result(real_port)
    print(f"LASTKEEP relay listening on {host}:{real_port}", flush=True) if verbose or started is None else None
    asyncio.create_task(srv.janitor())
    async with server:
        await server.serve_forever()


def main() -> None:
    ap = argparse.ArgumentParser(description="LASTKEEP presence / invitations / relay server")
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=7777)
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()
    try:
        asyncio.run(serve(args.host, args.port, args.verbose))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
