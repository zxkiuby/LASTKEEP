"""mp_game.py - Greffon multijoueur de `game.Game` : commandes réseau, simulation « lockstep ».

Le reste du jeu n'est pas modifié : en multijoueur, les actions de jeu (construire, améliorer,
vendre, pouvoirs, vague suivante...) ne s'exécutent plus directement mais deviennent des
commandes numérotées par l'hôte (voir lockstep.py) puis exécutées chez TOUS les joueurs au même
tick, par les mêmes gestionnaires que le mode solo.

Règles de partie coopérative : base, vies et argent communs ; aucun talent ni déblocage (état
identique pour tous) ; pas de pause qui arrête le monde ; la vitesse est choisie par l'hôte.
"""
from __future__ import annotations

import random
import time
from dataclasses import dataclass, field
from typing import Any

import config as cfg
import diagnostics
import events
import gameclock
import lockstep
import mpdata
import netcore
from netsession import NetManager

_TOWER_VALUES = {k.value for k in cfg.TowerKind}
_POWER_VALUES = {p.value for p in cfg.PowerKind}


@dataclass(slots=True)
class MPRun:
    cfg: dict
    my_pid: str
    is_host: bool
    acc: float = 0.0
    catching: bool = False
    last_hz: float = 0.0
    sent_hz: int = -1
    desync: str = ""
    status: str = ""
    names: dict[str, str] = field(default_factory=dict)
    damage: dict[str, float] = field(default_factory=dict)
    kills: dict[str, int] = field(default_factory=dict)
    pending_catchup: dict | None = None


class MPGameMixin:
    # ---- initialisation --------------------------------------------------------------------
    def _mp_init(self) -> None:
        self.mp: MPRun | None = None
        self.lock: lockstep.Lockstep | None = None
        self._mp_executing = False
        self._mp_actor = ""
        self.net = NetManager(self.save_data.mp)
        self.ui.net = self.net                       # l'interface lit les invitations pour le menu
        if self.save_data.mp.server or cfg.DEFAULT_SERVER:
            self.net.start()

    def mp_in_game(self) -> bool:
        return self.mp is not None

    def _intro_blocks(self) -> bool:
        """Vrai si la séquence d'apparition d'un boss gèle le jeu (jamais en multijoueur)."""
        return self.boss_intro is not None and not self.boss_intro.get("nofreeze")

    # ---- lobby -> partie ----------------------------------------------------------------------
    def mp_host_launch(self, level_id: int, difficulty: cfg.Difficulty, infinite: bool,
                       event_id: str = "") -> bool:
        """L'hôte lance la partie : tout le monde reçoit la même configuration et la même graine."""
        conf = {"level": int(level_id), "difficulty": difficulty.value, "infinite": bool(infinite),
                "seed": random.SystemRandom().randrange(1, 2**31), "event": event_id,
                "v": netcore.PROTOCOL_VERSION}
        return self.net.start_game(conf)

    def _mp_begin(self, conf: dict, replay: dict | None = None) -> None:
        """Démarre la simulation partagée (hôte, clients, et reconnexion avec rejeu)."""
        players = conf.get("players", [])
        self.save_data.neutral_progression = True
        diff = cfg.Difficulty(conf.get("difficulty", cfg.Difficulty.NORMAL.value))
        level = max(1, min(cfg.TOTAL_LEVELS, int(conf.get("level", 1))))
        self.start_run(level, diff, bool(conf.get("infinite")), seed=int(conf["seed"]),
                       event_id=str(conf.get("event", "")), allow_event_preview=True)
        if self.state != cfg.GameState.PLAYING:                       # lancement refusé (événement...)
            self.save_data.neutral_progression = False
            self.net.end_session("failed")
            return
        self.tutorial_active = False
        self.mp = MPRun(conf, self.net.mp.pid, self.net.role == "host", 0.0)
        self.mp.names = {p["pid"]: p["name"] for p in players if isinstance(p, dict)}
        self.mp.damage = {pid: 0.0 for pid in self.mp.names}
        self.mp.kills = {pid: 0 for pid in self.mp.names}
        self.lock = lockstep.Lockstep(self.mp.is_host)
        self.speed_index = 0
        if replay is not None:
            self.lock.load_catchup(replay)
        self.save_data.mp.meet([(p["pid"], p["name"]) for p in players if isinstance(p, dict)],
                               gameclock.now().isoformat(timespec="seconds"))
        self.save_manager.save()
        self.ui.push_toast("Co-op: " + ", ".join(self.mp.names.values()), cfg.COL["accent"], 4.0)

    def _mp_leave(self, reason: str = "") -> None:
        if self.net.role == "host" and getattr(self, "_debug_clients", None):
            self._debug_stop_clients()
        if self.mp is not None:
            self.save_data.neutral_progression = False
            self.mp = self.lock = None
        if self.net.phase in ("lobby", "playing", "joining"):
            self.net.end_session(reason)

    # ---- actions des écrans multijoueur ("mp:...") -------------------------------------------------
    def _action_mp(self, action: str) -> None:
        from multiplayer_screen import copy_text, open_download_page, paste_text
        ui, net, prof = self.ui, self.net, self.save_data.mp
        parts = action.split(":", 2)
        cmd, arg = parts[1], (parts[2] if len(parts) > 2 else "")
        diffs = list(cfg.Difficulty)
        if cmd == "submit":
            cmd = {"join": "join", "nick": "nick_save", "server": "server_save"}.get(arg, "")
        if cmd == "screen":
            ui.mp_screen, ui.tf_key = arg, None
            if net.phase == "closed":                     # échec précédent : on repart d'un état propre
                net.phase, net.error = "idle", ""
            if arg == "profile":
                ui.tf["nick"], ui.tf_key = prof.nick, "nick"      # prêt à taper un nouveau nom
        elif cmd == "back":
            if net.phase == "closed":
                net.phase, net.error = "idle", ""
            if ui.mp_screen == "playersheet":
                ui.mp_screen = "history"
            elif ui.mp_screen == "hub":
                ui.mp_screen = "lobby" if net.phase in ("lobby", "joining") else "hub"
            else:
                ui.mp_screen = "hub"
            ui.tf_key = None
        elif cmd == "focus":
            ui.tf_key = arg
        elif cmd == "paste":
            ui.tf["join"] = paste_text()[:24].upper()
        elif cmd == "max":
            ui.mp_max = max(2, min(4, int(arg)))
        elif cmd in ("level", "diff"):
            if cmd == "level":
                ui.mp_level = (ui.mp_level - 1 + int(arg)) % cfg.TOTAL_LEVELS + 1
                net.set_pref(level=ui.mp_level)
            else:
                ui.mp_diff = (ui.mp_diff + int(arg)) % len(diffs)
                net.set_pref(difficulty=diffs[ui.mp_diff].value)
        elif cmd == "mode":
            modes = ("campaign", "infinite", "event")
            idx = modes.index(ui.mp_mode) if ui.mp_mode in modes else 0
            ui.mp_mode = modes[(idx + int(arg)) % len(modes)]
        elif cmd == "event":
            ui.mp_event_idx = (ui.mp_event_idx + int(arg)) % len(events.EVENTS)
        elif cmd == "online":
            prof.online = not prof.online
            self.save_manager.save()
        elif cmd == "create":
            prof.max_players = ui.mp_max
            if net.host_create(ui.mp_max):
                selected_event = events.EVENTS[ui.mp_event_idx]
                net.set_pref(level=ui.mp_level, difficulty=diffs[ui.mp_diff].value,
                             mode=ui.mp_mode, event=selected_event.id)
                ui.mp_screen = "lobby"
            else:
                ui.mp_notice(net.error or "Cannot open the lobby", cfg.COL["bad"])
        elif cmd == "join":
            code = ui.tf.get("join", "").strip()
            if not net.join(code):
                ui.mp_notice(net.error or "Cannot join", cfg.COL["bad"])
        elif cmd == "cancel":
            net.leave()
        elif cmd == "ready":
            me = net.members.get(prof.pid)
            net.set_ready(not (me and me.ready))
        elif cmd == "start":
            lvl = net.pref.get("level", ui.mp_level)
            diff = next((d for d in diffs if d.value == net.pref.get("difficulty")), cfg.Difficulty.NORMAL)
            mode = net.pref.get("mode", "campaign")
            event_id = str(net.pref.get("event", "")) if mode == "event" else ""
            if not self.mp_host_launch(lvl, diff, mode == "infinite", event_id):
                ui.mp_notice(net.error or "Cannot start", cfg.COL["bad"])
        elif cmd == "kick":
            net.kick(arg)
        elif cmd == "leave":
            net.leave()
            ui.mp_screen = "hub"
        elif cmd == "copy":
            ui.mp_notice("Code copied" if copy_text(net.codes.get(arg, "")) else "Copy failed - select it manually",
                         cfg.COL["good"])
        elif cmd == "copyid":
            ui.mp_notice("Player ID copied" if copy_text(arg) else "Copy failed", cfg.COL["good"])
        elif cmd == "debug":
            self._toggle_debug_mode()
        elif cmd == "debug_spawn":
            if not self.debug_mode:
                self._toggle_debug_mode()
            self._debug_spawn_clients()
        elif cmd == "debug_stop":
            self._debug_stop_clients()
        elif cmd == "debug_script":
            self.debug_script_enabled = not self.debug_script_enabled
            ui.debug_script_enabled = self.debug_script_enabled
            ui.mp_notice("Automatic test actions " + ("enabled" if self.debug_script_enabled else "disabled"),
                         cfg.COL["gold"])
        elif cmd == "download":
            ok = open_download_page(arg)
            label = "Tailscale" if arg == "tailscale" else "Radmin VPN"
            ui.mp_notice(f"Opened the official {label} page" if ok else "Could not open the browser",
                         cfg.COL["good"] if ok else cfg.COL["bad"])
        elif cmd == "invpanel":
            ui.mp_invite_panel = not ui.mp_invite_panel
        elif cmd == "invite":
            err = net.invite(arg)
            ui.mp_notice(err or "Invitation sent", cfg.COL["bad"] if err else cfg.COL["good"])
        elif cmd in ("inv_accept", "inv_decline"):
            err = net.answer_invite(arg, cmd == "inv_accept")
            if err:
                ui.mp_notice(err, cfg.COL["bad"])
            elif cmd == "inv_accept":
                ui.mp_screen = "lobby"
        elif cmd == "remove":
            prof.remove(arg)
            self.save_manager.save()
            if ui.mp_screen == "playersheet":
                ui.mp_screen = "history"
        elif cmd == "view":
            ui.mp_view_pid, ui.mp_screen = arg, "playersheet"
        elif cmd == "nick_save":
            ok = prof.set_nick(ui.tf.get("nick", ""))
            ui.tf["nick"] = prof.nick
            ui.tf_key = None
            if ok:
                self.save_manager.save()
            ui.mp_notice("Nickname saved" if ok else "Invalid nickname (3-16 characters)",
                         cfg.COL["good"] if ok else cfg.COL["bad"])
        elif cmd == "nick_random":
            prof.nick = mpdata.random_nickname()
            ui.tf["nick"] = prof.nick
            self.save_manager.save()
        elif cmd == "server_save":
            net.configure_server(ui.tf.get("server", ""))
            ui.tf_key = None
            self.save_manager.save()
            ui.mp_notice("Server saved", cfg.COL["good"])

    # ---- événements réseau (une fois par image) ------------------------------------------------------
    def mp_update(self, dt: float) -> None:
        if self.ui.tf_submit:                                      # Entrée dans un champ de texte
            key, self.ui.tf_submit = self.ui.tf_submit, None
            self._action_mp(f"mp:submit:{key}")
        if self.net.phase == "idle" and self.net.server_state == "off" and not self.net.invites_in:
            return
        for ev in self.net.update():
            try:
                self._mp_event(ev)
            except Exception:                                     # noqa: BLE001 - jamais silencieux
                diagnostics.log.exception("multijoueur : événement %s", ev[0])
                self.ui.push_toast("Multiplayer error (see logs)", cfg.COL["bad"], 4.0)

    def _mp_event(self, ev: tuple) -> None:
        kind = ev[0]
        net, lock = self.net, self.lock
        if kind == "start":
            self._mp_begin(ev[1])
        elif kind == "host_cmd" and lock is not None and self.mp and self.mp.is_host:
            pid, c = ev[1], ev[2]
            if lockstep.validate_cmd(c, _TOWER_VALUES, _POWER_VALUES) and (
                    c["k"] != "speed" or pid == self.mp.my_pid):
                self._mp_assign(pid, c)
        elif kind == "cmd" and lock is not None:
            m = ev[1]
            if isinstance(m.get("c"), dict):
                lock.add(int(m.get("tick", 0)), m["c"])
        elif kind == "hz" and lock is not None:
            lock.set_horizon(int(ev[1].get("h", 0)))
        elif kind == "sum" and lock is not None and self.mp and self.mp.is_host:
            ok = lock.compare(ev[2], ev[1], ev[3])
            if ok is False:
                self._mp_desync(ev[2], ev[1])
        elif kind == "desync":
            self._mp_desync_notice(ev[1])
        elif kind == "rejoin_request" and lock is not None and self.mp and self.mp.is_host:
            net.send_to(ev[1], {"t": "catchup", "cfg": self.mp.cfg, "data": lock.catchup_payload()})
            net.finish_sync(ev[1])
            self.ui.push_toast(f"{self.mp.names.get(ev[1], 'Player')} is back", cfg.COL["good"], 3.0)
        elif kind == "catchup" and self.mp is not None:
            self._mp_resync(ev[1])
        elif kind == "away":
            self.ui.push_toast(f"{self._mp_name(ev[1])} lost connection - waiting", cfg.COL["bad"], 4.0)
        elif kind == "left":
            self.ui.push_toast(f"{ev[2]} left" if ev[3] != "kicked" else f"{ev[2]} was removed",
                               cfg.COL["text_dim"], 3.0)
        elif kind == "joined":
            self.ui.push_toast(f"{ev[2]} joined the lobby", cfg.COL["good"], 3.0)
        elif kind == "invite":
            self.ui.push_toast(f"Invitation from {ev[2]} (Multiplayer > Invitations)",
                               cfg.COL["gold"], 6.0)
        elif kind == "invite_result":
            self.ui.push_toast(f"{ev[2] or 'Player'} {'accepted' if ev[3] else 'declined'} your invitation",
                               cfg.COL["accent" if ev[3] else "text_dim"], 4.0)
        elif kind == "lost":
            self.ui.push_toast("Connection lost - reconnecting...", cfg.COL["bad"], 5.0)
        elif kind == "reconnected":
            self.ui.push_toast("Reconnected - resynchronizing...", cfg.COL["good"], 4.0)
        elif kind == "closed":
            self._mp_closed(str(ev[1]))

    def _mp_name(self, pid: str) -> str:
        return (self.mp.names.get(pid) if self.mp else None) or self.net.members.get(pid, None) and \
            self.net.members[pid].name or "Player"

    def _mp_closed(self, reason: str) -> None:
        was_playing = self.mp is not None
        self.ui.mp_screen = "hub"
        self._mp_leave()
        if was_playing and self.state in (cfg.GameState.PLAYING, cfg.GameState.PAUSED):
            self._to_menu()
        self.ui.push_toast(reason or "Session closed", cfg.COL["bad"], 6.0)

    # ---- commandes ---------------------------------------------------------------------------------
    def _mp_route(self, cmd: dict | None) -> bool:
        """Intercepte une action de jeu : vrai = traitée par le réseau (ne pas exécuter en local)."""
        if self.mp is None or self._mp_executing:
            return False
        if cmd is None or not lockstep.validate_cmd(cmd, _TOWER_VALUES, _POWER_VALUES):
            return True
        if self.mp.is_host:
            self._mp_assign(self.mp.my_pid, cmd)
        elif cmd["k"] != "speed":                       # la vitesse est décidée par l'hôte seul
            self.net.send_cmd(cmd)
        return True

    def _mp_assign(self, pid: str, cmd: dict) -> None:
        tick, c = self.lock.host_assign(pid, cmd)
        self.net.broadcast({"t": "cmd", "tick": tick, "c": c})

    def _mp_cmd_sel(self, kind: str, **extra) -> dict | None:
        t = self.selected
        if t is None:
            return None
        return {"k": kind, "x": t.cx, "y": t.cy, **extra}

    def _mp_cmd_build(self, cell: tuple[int, int]) -> dict | None:
        if self.build_kind is None:
            return None
        return {"k": "build", "t": self.build_kind.value, "x": int(cell[0]), "y": int(cell[1])}

    def _mp_exec(self, cmd: dict) -> None:
        """Exécute une commande décidée, chez tous, avec les gestionnaires du solo."""
        saved = (self.selected, self.build_kind, self.pending_power)
        previous_actor = self._mp_actor
        self._mp_actor = str(cmd.get("p", ""))
        mine = cmd.get("p") == (self.mp.my_pid if self.mp else "")
        self._mp_executing, self.ui.mute_toasts = True, not mine
        try:
            k = cmd["k"]
            if k == "build":
                self.build_kind = cfg.TowerKind(cmd["t"])
                self._try_build((cmd["x"], cmd["y"]))
            elif k in ("upgrade", "sell", "target", "spec"):
                tower = self.towers.at(cmd["x"], cmd["y"])
                if tower is not None:
                    self.selected = tower
                    if k == "upgrade":
                        self._action_upgrade()
                    elif k == "sell":
                        self._action_sell()
                    elif k == "target":
                        self._action_target()
                    else:
                        self._action_spec(cmd["i"])
            elif k == "wave":
                self._action_next_wave()
            elif k == "power":
                self._activate_power(cfg.PowerKind(cmd["p"]))
            elif k == "strike":
                self._do_airstrike(float(cmd["x"]), float(cmd["y"]))
            elif k == "speed":
                self.speed_index = max(0, min(len(cfg.GAME_SPEEDS) - 1, cmd["i"]))
        except (KeyError, ValueError, TypeError):
            diagnostics.log.warning("commande rejetée : %r", cmd)
        finally:
            self._mp_executing, self.ui.mute_toasts = False, False
            self._mp_actor = previous_actor
            sel, bk, pp = saved
            self.selected = sel if (sel is None or sel in self.towers.towers) else None
            self.build_kind, self.pending_power = bk, pp

    # ---- simulation partagée ---------------------------------------------------------------------------
    def _simulate_mp(self, dt: float) -> None:
        mp, lock = self.mp, self.lock
        if self.boss_intro is not None:                          # séquence : simple habillage
            self.boss_intro["t"] += min(dt, 0.1)
            if self.boss_intro["t"] >= 0.7 and not self.boss_intro["sfx"]:
                self.boss_intro["sfx"] = True
                self.audio.play(cfg_sound_elite())
            if self.boss_intro["t"] >= 5.4:
                self.boss_intro = None
        if self.state not in (cfg.GameState.PLAYING, cfg.GameState.PAUSED):
            return
        dt = min(dt, cfg.MAX_FRAME_TIME)
        speed = cfg.GAME_SPEEDS[min(self.speed_index, len(cfg.GAME_SPEEDS) - 1)]
        mp.acc += dt * speed
        if mp.is_host:
            n = min(int(mp.acc / cfg.FIXED_DT), cfg.MAX_TICKS_PER_FRAME)
            mp.acc = min(mp.acc - n * cfg.FIXED_DT, cfg.FIXED_DT)
            lock.host_advance(n)
            self._mp_send_hz()
            ticks, mp.catching = lock.runnable(), False
        else:
            avail = lock.runnable()
            mp.catching = avail > 25
            if mp.catching:
                ticks = avail
            else:
                ticks = min(int(mp.acc / cfg.FIXED_DT), avail)
                mp.acc = min(mp.acc - ticks * cfg.FIXED_DT, cfg.FIXED_DT) if avail else 0.0
        t0 = time.perf_counter()
        for _ in range(ticks):
            for c in lock.next_cmds():
                self._mp_exec(c)
            # Le solo ne relâche la « pause de virage » des ennemis qu'une fois par IMAGE (begin_frame) :
            # dépendant du rendu, donc non déterministe. En coopératif on la relâche à chaque TICK.
            self.enemies.begin_frame()
            self._step(cfg.FIXED_DT)
            lock.advanced()
            if lock.due_check():
                self._mp_checksum()
            if self.state not in (cfg.GameState.PLAYING, cfg.GameState.PAUSED):
                break
            if mp.catching and time.perf_counter() - t0 > 0.012:
                break
        if self.state in (cfg.GameState.VICTORY, cfg.GameState.DEFEAT):
            self.effects.update(dt)

    def _mp_send_hz(self) -> None:
        mp, lock = self.mp, self.lock
        now = time.perf_counter()
        if lock.horizon != mp.sent_hz and (now - mp.last_hz > 0.04):
            mp.last_hz, mp.sent_hz = now, lock.horizon
            self.net.broadcast({"t": "hz", "h": lock.horizon})

    # ---- cohérence ------------------------------------------------------------------------------------------
    def mp_state_hash(self) -> int:
        en = self.enemies.enemies
        return lockstep.hash_state((
            self.lock.tick, round(self.money, 3), round(self.lives, 3), self.waves.wave,
            str(self.waves.phase), len(en),
            tuple((e.edef.kind.value, round(e.x, 2), round(e.y, 2), round(e.hp, 2)) for e in en),
            tuple((t.cx, t.cy, t.kind.value, t.level, t.spec_index) for t in self.towers.towers),
            lockstep.hash_state(self.rng.getstate())))

    def _mp_checksum(self) -> None:
        h = self.mp_state_hash()
        self.lock.record_hash(h)
        if self.mp.is_host:
            for tick, pid, rh in self.lock.pending_compare():
                if rh != self.lock.hashes.get(tick):
                    self._mp_desync(tick, pid)
        else:
            self.net.send_sum(self.lock.tick, h)

    def _mp_desync(self, tick: int, pid: str) -> None:
        msg = f"Desync with {self._mp_name(pid)} at tick {tick}"
        diagnostics.log.error("MULTIJOUEUR : %s", msg)
        self.save_data.mp.stats.desyncs += 1
        self.net.broadcast({"t": "desync", "tick": tick, "who": pid})
        self._mp_desync_notice({"tick": tick, "who": pid})

    def _mp_desync_notice(self, info: dict) -> None:
        if self.mp is None:
            return
        self.save_data.mp.stats.desyncs += 0
        self.ui.push_toast("Game out of sync - session ended to protect your save", cfg.COL["bad"], 8.0)
        self._mp_closed("Out of sync (tick %s)" % info.get("tick"))

    def _mp_resync(self, m: dict) -> None:
        """Reconnexion : on repart de la graine et on rejoue tout le journal des commandes."""
        conf = m.get("cfg", {})
        self._mp_begin(conf, replay=m.get("data", {}))
        if self.mp is not None:
            self.mp.status = "Resynchronizing..."


def cfg_sound_elite():
    from audio import SoundId
    return SoundId.ELITE
