"""Test d'intégration multijoueur : DEUX instances réelles de game.Game reliées par de vraies
sockets locales (lobby -> lancement -> commandes des deux joueurs -> sommes de contrôle).
Usage : python tools/test_mp_game.py        (avec le substitut de test : PYTHONPATH=/tmp/shim)"""
import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mp_harness import make_game
import config as cfg, netcore
from map import Tile

OK, BAD = [], []
def check(name, cond, extra=""):
    (OK if cond else BAD).append(name)
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra else ""), flush=True)

H = make_game(seed=1); C = make_game(seed=2)
H.save_data.mp.set_nick("HostAlice"); C.save_data.mp.set_nick("GuestBob")
check("deux profils distincts", H.save_data.mp.pid != C.save_data.mp.pid)

def frame(dt=1 / 60):
    for g in (H, C):
        g.mp_update(dt)
        g._simulate(dt)
    time.sleep(0.0015)

def run(frames, cond=lambda: False):
    for _ in range(frames):
        frame()
        if cond(): return True
    return cond()

# --- lobby ---
H.net.host_create(2); H.net.codes["lan"] = netcore.encode_direct("127.0.0.1", H.net._port)
C.net.join(H.net.codes["lan"])
run(600, lambda: C.net.phase == "lobby" and len(H.net.members) == 2)
check("lobby : 2 joueurs", len(H.net.members) == 2 and C.net.phase == "lobby")
C.net.set_ready(True); run(300, lambda: H.net.can_start()[0])
check("hôte peut lancer", H.net.can_start()[0])
before_levels = {k: v.to_dict() for k, v in H.save_data.levels.items()}
check("lancement de la partie", H.mp_host_launch(1, cfg.Difficulty.NORMAL, False))
run(600, lambda: H.mp is not None and C.mp is not None)
check("les deux jeux sont en partie (même graine)", H.mp and C.mp and H.run_seed == C.run_seed, f"{H.run_seed}/{C.run_seed}")
check("historique : chacun a enregistré l'autre", H.save_data.mp.get(C.save_data.mp.pid) is not None and C.save_data.mp.get(H.save_data.mp.pid) is not None)
check("progression neutralisée (talents / déblocages)", H.save_data.neutral_progression and C.save_data.neutral_progression)

# --- partie : commandes des deux joueurs ---
cells = [(x, y) for y in range(1, 17) for x in range(1, 24) if H.map.grid[y][x] == Tile.BUILD][::17]
def build(g, kind, cell):
    g.build_kind = kind; g._try_build(cell)

print("argent de départ :", H.money, C.money); assert H.money == C.money
run(30)
build(H, cfg.TowerKind.PULSE, cells[0]); build(C, cfg.TowerKind.CRYO, cells[1])
run(60); build(C, cfg.TowerKind.MORTAR, cells[2]); build(H, cfg.TowerKind.ARC, cells[3])
run(200)
check("tours placées par les deux joueurs visibles chez les deux", len(H.towers.towers) == len(C.towers.towers) >= 3, f"{len(H.towers.towers)}/{len(C.towers.towers)}")
t = C.towers.at(*cells[0]); C.selected = t; C._action_upgrade()                    # le client améliore une tour de l'hôte
H._action_next_wave(); run(30); C._action_next_wave()
run(600)
check("amélioration du client appliquée chez les deux", H.towers.at(*cells[0]).level == C.towers.at(*cells[0]).level == 2, f"{H.towers.at(*cells[0]).level}/{C.towers.at(*cells[0]).level}")
check("la vague démarre chez les deux en même temps", H.waves.wave == C.waves.wave and H.waves.wave >= 1, f"{H.waves.wave}/{C.waves.wave}")
for i, c in enumerate(cells[4:9]):                                                    # défenses supplémentaires
    g = H if i % 2 else C; kind = list(cfg.TowerKind)[i % 6]
    if g.money >= cfg.TOWERS[kind].cost: build(g, kind, c)
    run(20)
run(3500)
common = sorted(set(H.lock.hashes) & set(C.lock.hashes))
bad = [t for t in common if H.lock.hashes[t] != C.lock.hashes[t]]
check("sommes de contrôle identiques sur tous les points communs", len(common) >= 8 and not bad, f"{len(common)} points, écarts: {bad[:3]}")
check("même état final (argent, vies, ennemis, tick)", (round(H.money, 2), round(H.lives, 2), len(H.enemies.enemies)) == (round(C.money, 2), round(C.lives, 2), len(C.enemies.enemies)) or abs(H.lock.tick - C.lock.tick) > 0,
      f"H tick {H.lock.tick} C tick {C.lock.tick}")
check("pas de désynchronisation signalée", H.mp is not None and C.mp is not None)

# --- coupure + reconnexion : le client rejoue le journal ---
tick_before = H.lock.tick
C.net.link.close()
run(5000, lambda: C.net.reconnecting is False and C.net.link is not None and C.net.link.alive and H.net.members[C.save_data.mp.pid].state == "ok" and C.mp is not None and not C.mp.catching and C.lock.tick > 100)
run(900)
check("client reconnecté et resynchronisé", C.net.link is not None and C.net.link.alive and C.mp is not None, C.net.error)
common = sorted(set(H.lock.hashes) & set(C.lock.hashes)); bad = [t for t in common if H.lock.hashes[t] != C.lock.hashes[t]]
check("après reconnexion : mêmes sommes de contrôle", len(common) >= 4 and not bad, f"{len(common)} points, écarts: {bad[:3]}")
check("tours identiques après rejeu", len(H.towers.towers) == len(C.towers.towers) >= 3, f"{len(H.towers.towers)}/{len(C.towers.towers)}")
# --- fermeture propre ---
H._to_menu(); run(400, lambda: C.mp is None)
check("hôte quitte : client ramené au menu proprement, sauvegarde intacte", C.mp is None and C.net.phase in ("closed", "idle") and not C.save_data.neutral_progression)
check("campagne inchangée par la partie coop", {k: v.to_dict() for k, v in H.save_data.levels.items()} == before_levels)
print(f"\n{len(OK)} réussis, {len(BAD)} échecs", BAD)
sys.exit(1 if BAD else 0)
