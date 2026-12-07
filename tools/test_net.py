"""Tests réseau réels (sockets locales) : lobby, invitations, relais, reconnexion.
Usage : python tools/test_net.py   (aucune dépendance, ~20 s)"""
import asyncio, os, sys, threading, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import netcore, netsession as NS, relayserver as R
from mpdata import MPData

OK, BAD = [], []
def check(name, cond, extra=""):
    (OK if cond else BAD).append(name)
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra else ""), flush=True)

def mk(nick):
    mp = MPData(); mp.ensure_profile("t"); mp.set_nick(nick); mp.port = 0; mp.online = False
    n = NS.NetManager(mp); return n

def pump(nets, cond=lambda: False, timeout=6.0):
    end = time.time() + timeout; evs = {id(n): [] for n in nets}
    while time.time() < end:
        for n in nets: evs[id(n)] += n.update()
        if cond(): break
        time.sleep(0.02)
    return evs

# ---- serveur local de présence / relais ----
loop = asyncio.new_event_loop(); fut = loop.create_future()
threading.Thread(target=lambda: (asyncio.set_event_loop(loop), loop.run_until_complete(R.serve("127.0.0.1", 0, False, fut))), daemon=True).start()
while not fut.done(): time.sleep(0.05)
SRV = f"127.0.0.1:{fut.result()}"

# ===== 1. LAN / code direct, sans serveur =====
H, C = mk("HostAlice"), mk("GuestBob")
check("hôte ouvre un lobby (port libre auto)", H.host_create(4) and H._port > 0 and H.codes["lan"].startswith("LK-"), H.codes.get("lan"))
check("code invalide refusé", not C.join("nonsense") and C.error == "Invalid code")
H.codes["lan"] = netcore.encode_direct("127.0.0.1", H._port)             # (le bac à sable n'a pas de vrai LAN)
check("join par code direct", C.join(H.codes["lan"]))
pump([H, C], lambda: C.phase == "lobby" and len(H.members) == 2)
check("client dans le lobby, 2 membres des deux côtés", C.phase == "lobby" and len(H.members) == 2 and len(C.members) == 2, f"{[m.name for m in C.members.values()]}")
check("hôte ne peut pas démarrer (client pas prêt)", not H.can_start()[0], H.can_start()[1])
C.set_ready(True); pump([H, C], lambda: H.members[C.mp.pid].ready and C.members.get(C.mp.pid) and C.members[C.mp.pid].ready)
check("prêt synchronisé", H.members[C.mp.pid].ready and C.members[C.mp.pid].ready)
check("hôte peut démarrer", H.can_start()[0])
# lobby plein / version / doublon d'ID
H.max_players = 2
D = mk("Third"); D.join(H.codes["lan"]); pump([H, D], lambda: D.phase == "closed", 4)
check("lobby plein refusé", D.phase == "closed" and "full" in D.error.lower(), D.error)
H.max_players = 4
E = mk("Clone"); E.mp.pid = C.mp.pid; E.join(H.codes["lan"]); pump([H, E], lambda: E.phase == "closed", 4)
check("même Player ID refusé", E.phase == "closed" and "already" in E.error.lower(), E.error)
F = mk("OldVer"); F.protocol = 99; F.join(H.codes["lan"]); pump([H, F], lambda: F.phase == "closed", 4)
check("version différente refusée", F.phase == "closed" and "version" in F.error.lower(), F.error)
# kick
G = mk("Kickme"); G.join(H.codes["lan"]); pump([H, G], lambda: G.phase == "lobby" and len(H.members) == 3)
check("3e joueur accepté", len(H.members) == 3)
H.kick(G.mp.pid); pump([H, G], lambda: G.phase == "closed", 4)
check("expulsion : joueur éjecté + retiré du lobby", G.phase == "closed" and len(H.members) == 2 and "removed" in G.error.lower(), G.error)
# départ du client avant le lancement
C.leave(); pump([H], lambda: len(H.members) == 1, 4)
check("client qui quitte avant le lancement retiré", len(H.members) == 1 and C.phase == "idle")
H.leave(); check("hôte ferme le lobby", H.phase == "idle")
for n in (H, C, D, E, F, G): n.shutdown()

# ===== 2. avec serveur : codes courts, invitations, présence =====
A, B = mk("Alice"), mk("Bobby")
for n in (A, B): n.configure_server(SRV)
pump([A, B], lambda: A.server_state == "online" and B.server_state == "online", 5)
check("liaison serveur établie", A.server_state == "online" and B.server_state == "online")
A.host_create(3); pump([A], lambda: "server" in A.codes, 3)
check("code court de lobby reçu du serveur", len(A.codes.get("server", "")) == 6, A.codes.get("server"))
A.query_presence([B.mp.pid, "f" * 32]); pump([A, B], lambda: B.mp.pid in A.presence, 3)
check("présence : Bob en ligne, inconnu non", A.availability(B.mp.pid) == "online" and A.availability("f" * 32) != "online")
check("invitation envoyée", A.invite(B.mp.pid) == "")
ev = pump([A, B], lambda: bool(B.invites_in), 3)
inv = next(iter(B.invites_in.values())) if B.invites_in else None
check("Bob reçoit la notification", inv is not None and inv.name == "Alice", [e for e in ev[id(B)] if e[0] == "invite"])
check("invitation répétée bloquée", "already" in A.invite(B.mp.pid).lower())
check("invitation pas 'acceptée' avant réponse", A.invites_out[B.mp.pid]["status"] in ("sending", "delivered"), A.invites_out[B.mp.pid]["status"])
check("Bob accepte -> rejoint", B.answer_invite(inv.id, True) == "")
pump([A, B], lambda: B.phase == "lobby" and len(A.members) == 2, 6)
check("Bob rejoint automatiquement via le code court", B.phase == "lobby" and len(A.members) == 2)
check("statut d'invitation = rejoint (confirmation réelle)", A.invites_out[B.mp.pid]["status"] == "joined", A.invites_out[B.mp.pid]["status"])
# refus + expiration
B.leave(); pump([A, B], lambda: len(A.members) == 1, 3); A.invites_out.clear()
C2 = mk("Cleo"); C2.configure_server(SRV); pump([A, C2], lambda: C2.server_state == "online", 4)
A.invite(C2.mp.pid); pump([A, C2], lambda: bool(C2.invites_in), 3); iv = next(iter(C2.invites_in.values()))
C2.answer_invite(iv.id, False); pump([A, C2], lambda: A.invites_out[C2.mp.pid]["status"] == "declined", 3)
check("invitation refusée remontée à l'hôte", A.invites_out[C2.mp.pid]["status"] == "declined")
iv2 = NS.Invite("zz", A.mp.pid, "Alice", A.codes["server"], time.monotonic() - 1); C2.invites_in["zz"] = iv2; C2.update()
check("invitation expirée détectée et refusée", iv2.status == "expired" and "expired" in C2.answer_invite("zz", True).lower())
A2 = mk("NoSrv"); A2.host_create(2)
check("invitation impossible sans serveur", "no server" in A2.invite("a" * 32).lower()); A2.shutdown()
# joueur hors ligne : file d'attente puis livraison
OFF = mk("Offline"); A.invites_out.clear(); A.max_players = 4
A.invite(OFF.mp.pid); pump([A], lambda: A.invites_out[OFF.mp.pid]["status"] in ("queued", "delivered"), 3)
check("joueur hors ligne : invitation mise en attente", A.invites_out[OFF.mp.pid]["status"] == "queued", A.invites_out[OFF.mp.pid]["status"])
OFF.configure_server(SRV); pump([A, OFF], lambda: bool(OFF.invites_in), 5)
check("livrée à sa prochaine connexion", bool(OFF.invites_in))
# lobby plein : pas d'invitation
A.max_players = 1; check("lobby plein : invitation refusée", "full" in A.invite("e" * 32).lower()); A.max_players = 3

# ===== 3. relais (connexion directe impossible) =====
A.leave(); pump([A], lambda: A.phase == "idle", 2)
R_H, R_C = mk("RelayHost"), mk("RelayGuest")
for n in (R_H, R_C): n.configure_server(SRV)
pump([R_H, R_C], lambda: R_H.server_state == R_C.server_state == "online", 4)
R_H.host_create(2); orig = R_H._port; R_H._port = 9           # annonce un port fermé au serveur -> direct impossible
R_H.server_link.send({"t": "reg_lobby", "port": 9, "lan": ["127.0.0.1"], "players": 1, "max": 2})
pump([R_H], lambda: "server" in R_H.codes, 3); R_H._port = orig
check("(prépa) lobby annoncé avec port inaccessible", "server" in R_H.codes)
R_C.join(R_H.codes["server"]); pump([R_H, R_C], lambda: R_C.phase == "lobby", 12)
check("connexion par RELAIS quand le direct échoue", R_C.phase == "lobby" and len(R_H.members) == 2, R_C.error)

# ===== 4. phase de jeu : messages, déconnexion, reconnexion =====
R_C.set_ready(True); pump([R_H, R_C], lambda: R_H.can_start()[0], 3)
check("démarrage de la partie", R_H.start_game({"level": 1, "seed": 7}))
ev = pump([R_H, R_C], lambda: any(e[0] == "start" for e in ()), 1.0)
check("le client reçoit start + config", R_C.phase == "playing" and R_C.lobby_cfg.get("seed") == 7 and len(R_C.lobby_cfg["players"]) == 2)
R_C.send_cmd({"k": "build", "x": 3}); ev = pump([R_H, R_C], lambda: False, 0.6)
check("commande client -> hôte", any(e[0] == "host_cmd" and e[2].get("x") == 3 for e in ev[id(R_H)]))
R_H.broadcast({"t": "hz", "h": 120}); ev = pump([R_H, R_C], lambda: False, 0.6)
check("diffusion hôte -> client", any(e[0] == "hz" and e[1]["h"] == 120 for e in ev[id(R_C)]))
tok = R_C.token; R_C.link.close()                              # coupure brutale
ev = pump([R_H, R_C], lambda: R_H.members[R_C.mp.pid].state == "away", 5)
check("hôte : joueur marqué absent (place gardée)", R_H.members[R_C.mp.pid].state == "away" and R_C.reconnecting)
ev = pump([R_H, R_C], lambda: not R_C.reconnecting and R_C.link is not None, 14)
check("reconnexion automatique avec le jeton", R_C.link is not None and not R_C.reconnecting and R_H.members[R_C.mp.pid].state == "ok", R_C.error)
check("hôte averti pour renvoyer l'état (catch-up)", any(e[0] == "rejoin_request" for e in ev[id(R_H)]))
R_H.finish_sync(R_C.mp.pid)                                    # (le jeu envoie d'abord le rattrapage, puis libère)
# départ de l'hôte -> clients fermés proprement
R_H.end_session("ended"); ev = pump([R_C], lambda: R_C.phase == "closed", 4)
check("hôte part : client fermé proprement avec message", R_C.phase == "closed" and "ended" in R_C.error.lower() or "closed" in R_C.error.lower() or "left" in R_C.error.lower(), R_C.error)
for n in (A, B, C2, A2, OFF, R_H, R_C): n.shutdown()
# ===== 5. Internet automatique (UPnP simulé) + messages d'erreur utiles =====
import portmap
class FakeIGD:
    deleted = []
    ip = "93.184.216.34"
    def external_ip(self): return self.ip
    def add_mapping(self, e, i, *a, **k): self.added = (e, i); return True
    def delete_mapping(self, p): FakeIGD.deleted.append(p)
orig_disc = portmap.discover
portmap.discover = lambda *a, **k: FakeIGD()
U = mk("Upnp"); U.mp.online = True; U.host_create(2); pump([U], lambda: "public" in U.codes, 4)
check("UPnP : code Internet généré automatiquement", netcore.decode_direct(U.codes.get("public", "")) == ("93.184.216.34", U._port) and U.online_state == "ready", U.online_msg)
port_used = U._port; U.leave(); time.sleep(0.4)
check("UPnP : redirection supprimée à la fermeture du lobby", FakeIGD.deleted == [port_used], FakeIGD.deleted)
FakeIGD.ip = "100.64.1.2"
V = mk("Cgnat"); V.mp.online = True; V.host_create(2); pump([V], lambda: V.online_state in ("blocked", "ready"), 4)
check("CGNAT détecté : pas de faux code Internet, message explicite", V.online_state == "blocked" and "public" not in V.codes and "relay" in V.online_msg.lower(), V.online_msg)
portmap.discover = orig_disc; U.shutdown(); V.shutdown()
J = mk("LanOnly"); J.join(netcore.encode_direct("192.168.77.7", 47800)); pump([J], lambda: J.phase == "closed", 8)
check("code LAN utilisé hors du réseau : message qui explique quoi faire", "LAN code" in J.error and "INTERNET code" in J.error, J.error)
K = mk("Blocked"); K.join(netcore.encode_direct("127.0.0.1", 9)); pump([K], lambda: K.phase == "closed", 8)
check("hôte injoignable : message explicite (UPnP / relais)", "UPnP" in K.error or "LAN code" in K.error or "router" in K.error, K.error)
check("Retour au repos possible après un échec (bouton Back)", J.phase == "closed" and J.join("LK-AAAAAAAAAA") in (True, False))
J.shutdown(); K.shutdown()
print(f"\n{len(OK)} réussis, {len(BAD)} échecs", BAD)
sys.exit(1 if BAD else 0)
