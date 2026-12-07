"""Déterminisme : la même partie (graine + commandes fixées aux mêmes ticks) doit donner exactement
le même état quel que soit le rythme d'affichage et la graine de hachage de Python (PYTHONHASHSEED).
Usage : python tools/test_mp_determinism.py   (lance 3 processus)"""
import os, random, subprocess, sys

if len(sys.argv) > 1 and sys.argv[1] == "child":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from mp_harness import make_game
    import config as cfg
    from map import Tile
    g = make_game(seed=5)
    g.net.role = "host"
    g.net.members = {}
    conf = {"level": int(sys.argv[3]), "difficulty": "normal", "infinite": False, "seed": 777, "event": "",
            "players": [{"pid": g.net.mp.pid, "name": "Solo"}]}
    g._mp_begin(conf)
    cells = [(x, y) for y in range(1, 17) for x in range(1, 24) if g.map.grid[y][x] == Tile.BUILD][::11]
    script = {}
    kinds = [k for k in cfg.TowerKind]
    for i, c in enumerate(cells[:9]):
        script.setdefault(30 + i * 40, []).append({"k": "build", "t": kinds[i % len(kinds)].value, "x": c[0], "y": c[1], "p": "a"})
    script.setdefault(400, []).append({"k": "wave", "p": "a"})
    script.setdefault(700, []).append({"k": "upgrade", "x": cells[0][0], "y": cells[0][1], "p": "b"})
    script.setdefault(900, []).append({"k": "power", "p": cfg.PowerKind.CASH.value if hasattr(cfg.PowerKind, "CASH") else list(cfg.PowerKind)[0].value, "p2": 1, "p": "a"})
    for t in range(1500, 14000, 700):
        script.setdefault(t, []).append({"k": "wave", "p": "a"})
    script.setdefault(2500, []).append({"k": "sell", "x": cells[1][0], "y": cells[1][1], "p": "b"})
    for t, cmds in script.items():
        for c in cmds:
            g.lock.add(t, c)
    marks = {}
    orig = g._mp_checksum
    def keep():                                              # historique complet (le jeu n'en garde que 8)
        orig(); marks[g.lock.tick] = g.lock.hashes[g.lock.tick]
    g._mp_checksum = keep
    rng = random.Random(int(sys.argv[2]))                 # rythme d'affichage différent à chaque processus
    while g.lock.tick < 14000 and g.state == cfg.GameState.PLAYING:
        g._simulate_mp(rng.choice((0.004, 0.016, 0.016, 0.033, 0.09)))
    print("MARKS", ",".join(f"{t}:{h}" for t, h in sorted(marks.items())), flush=True)
    print("FINAL", g.state.name, "tick", g.lock.tick, "money", round(g.money, 2), "lives", round(g.lives, 2), "wave", g.waves.wave, "towers", len(g.towers.towers), flush=True)
    sys.exit(0)

runs = []
env0 = dict(os.environ)
for hs, pace in (("0", 1), ("12345", 2), ("987654", 3)):
    out = subprocess.run([sys.executable, __file__, "child", str(pace), "1"], env=dict(env0, PYTHONHASHSEED=hs),
                         capture_output=True, text=True, timeout=280)
    lines = out.stdout.strip().splitlines()
    marks = next((l[6:] for l in lines if l.startswith("MARKS ")), "")
    final = next((l for l in lines if l.startswith("FINAL")), "ERREUR " + out.stderr[-300:])
    d = dict(x.split(":") for x in marks.split(",") if x)
    runs.append((d, final))
    print(f"PYTHONHASHSEED={hs:>7s} rythme={pace} -> {len(d)} points de contrôle | {final}", flush=True)
common = set.intersection(*(set(d) for d, _ in runs))
bad = [t for t in common if len({d[t] for d, _ in runs}) > 1]
ok = len(common) >= 20 and not bad and all("ERREUR" not in f for _, f in runs)
print("PASS" if ok else "FAIL", f"- {len(common)} points de contrôle communs, divergences : {bad[:5]}")
sys.exit(0 if ok else 1)
