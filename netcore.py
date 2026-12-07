"""netcore.py - Transport réseau du multijoueur : trames JSON, liaisons TCP à threads, codes.

Aucune dépendance (stdlib). Une `Link` enveloppe une socket TCP : un thread lit, un thread écrit,
la boucle du jeu appelle `poll()` sans jamais bloquer. Le même format de trames sert pour :
  - la connexion directe joueur <-> hôte (LAN, redirection de port),
  - le même flux relayé par le serveur (relayserver.py) quand la connexion directe est impossible,
  - la liaison avec le serveur de présence / signalisation.

Trame : 4 octets (longueur, big-endian) + JSON UTF-8. Taille max MAX_FRAME (rejet + fermeture).
"""
from __future__ import annotations

import base64
import json
import queue
import socket
import struct
import threading
import time
from typing import Any

PROTOCOL_VERSION = 1
MAX_FRAME = 256 * 1024
DEFAULT_PORT = 47800
PING_EVERY = 2.0
DEAD_AFTER = 12.0


def encode_frame(msg: dict) -> bytes:
    raw = json.dumps(msg, separators=(",", ":")).encode("utf-8")
    if len(raw) > MAX_FRAME:
        raise ValueError("frame too large")
    return struct.pack(">I", len(raw)) + raw


def read_frame(sock: socket.socket) -> dict | None:
    """Lit une trame (bloquant). None = connexion fermée proprement."""
    head = _recv_exact(sock, 4)
    if head is None:
        return None
    (n,) = struct.unpack(">I", head)
    if n > MAX_FRAME:
        raise ValueError("frame too large")
    body = _recv_exact(sock, n)
    if body is None:
        return None
    msg = json.loads(body.decode("utf-8"))
    if not isinstance(msg, dict):
        raise ValueError("frame is not an object")
    return msg


def _recv_exact(sock: socket.socket, n: int) -> bytes | None:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            return None
        buf += chunk
    return bytes(buf)


class Link:
    """Liaison non bloquante : `send()` / `poll()` depuis le thread du jeu."""

    def __init__(self, sock: socket.socket, label: str = "") -> None:
        self.sock = sock
        self.label = label
        self.inbox: "queue.Queue[dict]" = queue.Queue()
        self._out: "queue.Queue[bytes | None]" = queue.Queue()
        self.alive = True
        self.error = ""
        self.last_rx = time.monotonic()
        self.rtt = 0.0
        self._ping_sent = 0.0
        self._closing = False
        try:
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        except OSError:
            pass
        sock.settimeout(None)
        threading.Thread(target=self._reader, daemon=True, name=f"net-rx-{label}").start()
        threading.Thread(target=self._writer, daemon=True, name=f"net-tx-{label}").start()

    # ---- threads -------------------------------------------------------------------------
    def _reader(self) -> None:
        try:
            while self.alive:
                msg = read_frame(self.sock)
                if msg is None:
                    self.error = self.error or "closed by peer"
                    break
                self.last_rx = time.monotonic()
                t = msg.get("t")
                if t == "ping":
                    self.send({"t": "pong", "ts": msg.get("ts", 0)})
                elif t == "pong":
                    self.rtt = max(0.0, time.monotonic() - float(msg.get("ts", 0)))
                else:
                    self.inbox.put(msg)
        except (OSError, ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            if not self._closing:
                self.error = self.error or f"{type(exc).__name__}: {exc}"
        finally:
            self.alive = False
            self._out.put(None)

    def _writer(self) -> None:
        try:
            while True:
                data = self._out.get()
                if data is None:
                    break
                self.sock.sendall(data)
        except OSError as exc:
            if not self._closing:
                self.error = self.error or f"{type(exc).__name__}: {exc}"
        finally:
            self.alive = False
            try:
                self.sock.close()
            except OSError:
                pass

    # ---- API -------------------------------------------------------------------------------
    def send(self, msg: dict) -> bool:
        if not self.alive:
            return False
        try:
            self._out.put(encode_frame(msg))
            return True
        except ValueError:
            return False

    def poll(self, limit: int = 256) -> list[dict]:
        """Messages reçus depuis le dernier appel (gère aussi ping / détection de coupure)."""
        now = time.monotonic()
        if self.alive and now - self._ping_sent >= PING_EVERY:
            self._ping_sent = now
            self.send({"t": "ping", "ts": now})
        if self.alive and now - self.last_rx > DEAD_AFTER:
            self.error = "timeout"
            self.close()
        out: list[dict] = []
        try:
            while len(out) < limit:
                out.append(self.inbox.get_nowait())
        except queue.Empty:
            pass
        return out

    def close(self) -> None:
        self._closing = True
        self.alive = False
        self._out.put(None)
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            self.sock.close()
        except OSError:
            pass


def connect(host: str, port: int, timeout: float = 4.0, label: str = "") -> Link | None:
    """Connexion TCP sortante (bloquante, à appeler depuis un thread de fond)."""
    try:
        s = socket.create_connection((host, port), timeout=timeout)
    except OSError:
        return None
    return Link(s, label)


# =============================================================================
# Adresses et codes
# =============================================================================


def local_ip() -> str:
    """Adresse IPv4 locale (celle de la route par défaut ; 127.0.0.1 si inconnue)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))        # aucun paquet n'est émis (UDP)
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def encode_direct(ip: str, port: int) -> str:
    """Code de connexion directe : LK-<base32(IPv4+port)> (ex. LK-AIQMHCAMAE)."""
    raw = socket.inet_aton(ip) + struct.pack(">H", port)
    return "LK-" + base64.b32encode(raw).decode().rstrip("=")


def decode_direct(code: str) -> tuple[str, int] | None:
    """Décode un code LK- existant ou une adresse IPv4:port (LAN/VPN)."""
    code = code.strip().upper().replace(" ", "")
    if code.startswith("LK-"):
        body = code[3:]
        try:
            raw = base64.b32decode(body + "=" * (-len(body) % 8))
            if len(raw) != 6:
                return None
            return socket.inet_ntoa(raw[:4]), struct.unpack(">H", raw[4:])[0]
        except (ValueError, OSError):
            return None

    # Tailscale et Radmin créent un réseau privé entre les PC. L'hôte partage son
    # adresse IPv4 attribuée par le VPN et le port affiché dans son lobby.
    host, sep, port_text = code.rpartition(":")
    if not sep or not host:
        return None
    try:
        import ipaddress
        ip = str(ipaddress.IPv4Address(host))
        port = int(port_text)
    except (ValueError, TypeError):
        return None
    if not 1 <= port <= 65535:
        return None
    return ip, port


SERVER_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"      # sans 0/O/1/I


def is_server_code(code: str) -> bool:
    code = code.strip().upper()
    return len(code) == 6 and all(c in SERVER_CODE_ALPHABET for c in code)


def parse_server(addr: str) -> tuple[str, int] | None:
    """« hote:port » -> (hote, port) ; None si vide ou invalide."""
    addr = addr.strip()
    if not addr:
        return None
    host, _, port = addr.rpartition(":")
    if not host:
        return addr, 7777
    try:
        return host, int(port)
    except ValueError:
        return None


def listen(port: int = DEFAULT_PORT, backlog: int = 8) -> tuple[socket.socket, int]:
    """Socket d'écoute ; si le port est pris, un port libre est choisi."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        s.bind(("0.0.0.0", port))
    except OSError:
        s.bind(("0.0.0.0", 0))
    s.listen(backlog)
    return s, s.getsockname()[1]
