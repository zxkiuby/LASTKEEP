"""multiplayer_screen.py - Écrans multijoueur : hub, créer, rejoindre, lobby, historique, profil,
invitations, serveur. Greffé à `ui.UI` (comme armory_screen.py) : mêmes helpers, mêmes panneaux.

Chaque bouton produit une action « mp:... » traitée par mp_game.MPGameMixin._action_mp ; les champs
de texte reçoivent le clavier via `text_key()` (appelé par Game quand un champ a le focus).
"""
from __future__ import annotations

import subprocess
import sys
import time
import webbrowser

import pygame

import config as cfg
import events
import gameclock
import icons
import mpdata
from particles import mix_color


def _u():
    import ui                    # import tardif : ui importe ce module
    return ui


def copy_text(text: str) -> bool:
    """Copie dans le presse-papiers (pygame.scrap, sinon outil système)."""
    try:
        pygame.scrap.init()
        pygame.scrap.put(pygame.SCRAP_TEXT, text.encode("utf-8"))
        return True
    except Exception:                                           # noqa: BLE001
        pass
    try:
        cmd = ["clip"] if sys.platform == "win32" else ["pbcopy"] if sys.platform == "darwin" \
            else ["xclip", "-selection", "clipboard"]
        subprocess.run(cmd, input=text.encode("utf-16le" if sys.platform == "win32" else "utf-8"),
                       timeout=2, check=True)
        return True
    except Exception:                                           # noqa: BLE001
        return False


def paste_text() -> str:
    try:
        pygame.scrap.init()
        raw = pygame.scrap.get(pygame.SCRAP_TEXT)
        return raw.decode("utf-8", "ignore").strip("\x00\r\n ") if raw else ""
    except Exception:                                           # noqa: BLE001
        return ""


def open_download_page(provider: str) -> bool:
    """Ouvre le site officiel du VPN choisi (aucune installation automatique)."""
    urls = {
        "tailscale": "https://tailscale.com/download/windows",
        "radmin": "https://www.radmin-vpn.com/",
    }
    url = urls.get(provider)
    if not url:
        return False
    try:
        return bool(webbrowser.open(url, new=2))
    except Exception:                                           # noqa: BLE001 - ouverture système
        return False


def fmt_date(iso: str) -> str:
    return iso[:10] if iso else "-"


class MultiplayerMixin:
    # ---- état ----------------------------------------------------------------------------------
    def _mp_ui_init(self) -> None:
        self.mp_screen = "hub"
        self.tf_key: str | None = None
        self.tf: dict[str, str] = {}
        self.tf_submit: str | None = None
        self.mp_view_pid = ""
        self.mp_invite_panel = False
        self.mp_max = 4
        self.mp_level = 1
        self.mp_diff = 0
        self.mp_mode = "campaign"
        self.mp_event_idx = 0
        self.debug_mode = False
        self.debug_client_count = 0
        self.debug_script_enabled = False
        self.mp_msg = ("", cfg.COL["text_dim"], 0.0)

    def mp_notice(self, text: str, color=None) -> None:
        self.mp_msg = (text, color or cfg.COL["text_dim"], time.monotonic() + 5.0)

    # ---- champ de texte ----------------------------------------------------------------------------
    def text_key(self, ev) -> None:
        """Clavier envoyé au champ qui a le focus."""
        key = self.tf_key
        if key is None:
            return
        cur = self.tf.get(key, "")
        limit = {"nick": mpdata.NICK_MAX, "join": 24, "server": 80}.get(key, 40)
        if ev.key == pygame.K_ESCAPE:
            self.tf_key = None
        elif ev.key in (pygame.K_RETURN, getattr(pygame, "K_KP_ENTER", -1)):
            self.tf_submit, self.tf_key = key, None
        elif ev.key == pygame.K_BACKSPACE:
            self.tf[key] = cur[:-1]
        elif (ev.mod & pygame.KMOD_CTRL) and ev.key == pygame.K_v:
            self.tf[key] = (cur + paste_text())[:limit]
        elif ev.unicode and ev.unicode.isprintable() and len(cur) < limit:
            self.tf[key] = cur + ev.unicode

    def _text_field(self, surface, rect, key: str, placeholder: str) -> None:
        u = _u()
        focused = self.tf_key == key
        u.draw_panel(surface, rect, u._C_PANEL_HI if focused else u._C_PANEL,
                     u._C_ACCENT if focused else u._C_EDGE, 2)
        text = self.tf.get(key, "")
        caret = "|" if focused and int(time.monotonic() * 2) % 2 == 0 else ""
        if text or focused:
            u.draw_text_mono(surface, self.fonts, text + caret, (rect.left + 12, rect.centery),
                             u._C_TEXT, "sm", "midleft")
        else:
            u.draw_text(surface, self.fonts, placeholder, (rect.left + 12, rect.centery), u._C_MUTE,
                        "sm", "midleft")
        self._button_state(rect, "", f"mp:focus:{key}", True, u._C_EDGE, "sm", None, "")

    # ---- aiguillage ----------------------------------------------------------------------------------
    def draw_multiplayer(self, surface: pygame.Surface) -> None:
        u = _u()
        net = self.net
        self._open_modal()
        self._draw_backdrop(surface)
        scr = self.mp_screen
        if net.phase in ("lobby", "joining") and scr not in (
                "history", "profile", "invites", "playersheet", "connection"):
            scr = "lobby"
        title = {"hub": "MULTIPLAYER", "create": "CREATE A GAME", "join": "JOIN WITH A CODE",
                 "lobby": "LOBBY", "history": "PLAYERS MET", "playersheet": "PLAYER",
                 "profile": "YOUR PROFILE", "invites": "INVITATIONS", "server": "SERVER",
                 "connection": "CONNECTION HELP"}[scr]
        self._screen_header(surface, title, self._mp_subtitle())
        getattr(self, f"_mp_draw_{scr}")(surface)
        text, col, until = self.mp_msg
        if text and time.monotonic() < until:
            u.draw_text(surface, self.fonts, text, (cfg.LOGICAL_W // 2, cfg.LOGICAL_H - 90), col,
                        "sm", "center")
        back = pygame.Rect(24, cfg.LOGICAL_H - 58, 160, 40)
        at_rest = net.phase in ("idle", "closed")                 # (« closed » = échec de connexion déjà lu)
        label, action = ("Back", "mp:back") if scr != "hub" or not at_rest else ("Menu", "back")
        if scr == "lobby":
            label, action = ("Leave lobby" if net.role == "client" else "Close lobby"), "mp:leave"
        self._btn(surface, back, label, action)
        self._draw_toasts(surface, in_game=False)
        self._close_modal()

    def _mp_subtitle(self) -> str:
        net, p = self.net, self.save.mp
        srv = {"online": "server online", "connecting": "server connecting...",
               "off": "no server (LAN / direct codes only)"}[net.server_state]
        return f"{mpdata.tag(p.pid, p.nick)}   -   {srv}"

    def _mp_panel(self, surface, rect=None):
        u = _u()
        rect = rect or pygame.Rect(240, 104, 800, 520)
        u.draw_panel(surface, rect, u._C_PANEL, u._C_EDGE, 2)
        return rect

    # ---- hub ----------------------------------------------------------------------------------------------
    def _mp_draw_hub(self, surface) -> None:
        u = _u()
        net = self.net
        r = self._mp_panel(surface, pygame.Rect(340, 110, 600, 540))
        inv = sum(1 for i in net.invites_in.values() if i.status == "pending")
        items = [("Create a game", "mp:screen:create", "Open a lobby (2-4 players, co-op)", u._C_ACCENT, icons_fn("play")),
                 ("Join with a code", "mp:screen:join", "Lobby code or direct code LK-...", u._C_EDGE, icons_fn("people")),
                 ("Players met", "mp:screen:history", f"{len(self.save.mp.history)} recent players", u._C_EDGE, icons_fn("people")),
                 ("Invitations", "mp:screen:invites", f"{inv} pending" if inv else "No invitation", u._C_GOLD if inv else u._C_EDGE, icons_fn("gift")),
                 ("Change name / profile", "mp:screen:profile", f"{mpdata.tag(self.save.mp.pid, self.save.mp.nick)} - {self.save.mp.stats.games} co-op games", u._C_EDGE, icons_fn("star")),
                 ("Server", "mp:screen:server", self.save.mp.server or "Not set (LAN only)", u._C_EDGE, icons_fn("lock"))]
        for i, (label, action, sub, col, ico) in enumerate(items):
            cr = pygame.Rect(r.left + 30, r.top + 28 + i * 66, r.width - 60, 60)
            self._btn(surface, cr, label, action, True, col, "md", None, sub, icon=ico, icon_color=col)
        self._btn(surface, pygame.Rect(r.left + 30, r.bottom - 104, r.width - 60, 40),
                  "Connection help: Tailscale / Radmin", "mp:screen:connection", True,
                  u._C_GOLD, "sm", sub="Private-network setup and direct-connection guide")
        self._btn(surface, pygame.Rect(r.left + 30, r.bottom - 56, r.width - 60, 40),
                  "Network debug: " + ("ON" if self.debug_mode else "OFF"),
                  "mp:debug", True, u._C_ACCENT if self.debug_mode else u._C_EDGE, "sm",
                  sub="F3 toggles the live network and lockstep overlay")

    # ---- créer --------------------------------------------------------------------------------------------
    def _mp_draw_create(self, surface) -> None:
        u = _u()
        r = self._mp_panel(surface, pygame.Rect(340, 100, 600, 520))
        y = r.top + 36
        u.draw_text(surface, self.fonts, "Players", (r.left + 40, y), u._C_TEXT, "md", "topleft")
        for n in (2, 3, 4):
            b = pygame.Rect(r.right - 40 - (4 - n + 1) * 70 + 10, y - 6, 60, 40)
            self._btn(surface, b, str(n), f"mp:max:{n}", True, u._C_ACCENT if self.mp_max == n else u._C_EDGE,
                      "md", selected=self.mp_max == n)
        y += 74
        self._mp_pref_rows(surface, r, y)
        mode_y = y + 112
        mode_name = {"campaign": "Campaign", "infinite": "Infinite", "event": "Seasonal event"}.get(
            self.mp_mode, "Campaign")
        u.draw_text(surface, self.fonts, "Game mode", (r.left + 40, mode_y + 18),
                    u._C_TEXT, "sm", "midleft")
        self._btn(surface, pygame.Rect(r.right - 300, mode_y, 42, 36), "<", "mp:mode:-1", True)
        u.draw_text(surface, self.fonts, mode_name, (r.right - 180, mode_y + 18),
                    u._C_GOLD, "sm", "center")
        self._btn(surface, pygame.Rect(r.right - 84, mode_y, 42, 36), ">", "mp:mode:1", True)
        event_y = mode_y + 42
        if self.mp_mode == "event":
            ev = events.EVENTS[self.mp_event_idx % len(events.EVENTS)]
            available = events.is_available(ev)
            self._btn(surface, pygame.Rect(r.left + 40, event_y, 42, 34), "<", "mp:event:-1", True)
            u.draw_text(surface, self.fonts, ev.name + ("  (season active)" if available else "  (preview)"),
                        (r.centerx, event_y + 17), u._C_GOLD if available else u._C_DIM, "xs", "center")
            self._btn(surface, pygame.Rect(r.right - 82, event_y, 42, 34), ">", "mp:event:1", True)
        else:
            info = "Campaign waves" if self.mp_mode == "campaign" else "Endless waves; no campaign unlock required"
            u.draw_text(surface, self.fonts, info, (r.left + 40, event_y + 17), u._C_DIM, "xs", "midleft")
        on = self.save.mp.online
        online_y = event_y + 42
        self._btn(surface, pygame.Rect(r.left + 40, online_y, r.width - 80, 36),
                  f"Internet play: {'automatic (opens your router port)' if on else 'off (same network only)'}",
                  "mp:online", True, u._C_GOOD if on else u._C_EDGE, "xs")
        u.draw_text(surface, self.fonts, "Co-op: shared base, lives and money. Talents are neutral. "
                    "Event previews outside their season do not grant event rewards.",
                    (r.left + 40, online_y + 44), u._C_MUTE, "xs", "topleft")
        go = pygame.Rect(r.left + 40, r.bottom - 76, r.width - 80, 50)
        self._btn(surface, go, "Open the lobby", "mp:create", True, u._C_ACCENT, "md", icon=u.icon_play,
                  icon_color=u._C_ACCENT)

    def _mp_pref_rows(self, surface, r, y, editable: bool = True) -> None:
        u = _u()
        lv = cfg.LEVEL_MODS[(self.mp_level - 1) % len(cfg.LEVEL_MODS)]
        diffs = list(cfg.Difficulty)
        for i, (label, value) in enumerate((("Level", f"{self.mp_level}. {lv.name}"),
                                            ("Difficulty", cfg.DIFFICULTIES[diffs[self.mp_diff]].name))):
            yy = y + i * 56
            u.draw_text(surface, self.fonts, label, (r.left + 40, yy + 8), u._C_TEXT, "md", "topleft")
            if editable:
                kind = "level" if i == 0 else "diff"
                self._btn(surface, pygame.Rect(r.right - 330, yy, 44, 40), "<", f"mp:{kind}:-1", True)
                self._btn(surface, pygame.Rect(r.right - 84, yy, 44, 40), ">", f"mp:{kind}:1", True)
            u.draw_text(surface, self.fonts, value, (r.right - 186, yy + 20), u._C_GOLD, "sm", "center")

    # ---- rejoindre ------------------------------------------------------------------------------------------
    def _mp_draw_join(self, surface) -> None:
        u = _u()
        net = self.net
        r = self._mp_panel(surface, pygame.Rect(340, 110, 600, 390))
        u.draw_text(surface, self.fonts, "Enter the code shared by the host:", (r.left + 40, r.top + 36),
                    u._C_TEXT, "sm", "topleft")
        self._text_field(surface, pygame.Rect(r.left + 40, r.top + 74, r.width - 220, 50), "join",
                         "ABC123, LK-..., or VPN IP:port")
        self._btn(surface, pygame.Rect(r.right - 160, r.top + 74, 120, 50), "Paste", "mp:paste", True)
        joining = net.phase == "joining"
        self._btn(surface, pygame.Rect(r.left + 40, r.top + 150, r.width - 80, 52),
                  "Connecting..." if joining else "Join", "mp:join", not joining, u._C_ACCENT, "md")
        if joining:
            self._btn(surface, pygame.Rect(r.left + 40, r.top + 214, r.width - 80, 40), "Cancel", "mp:cancel", True)
        msg = net.error or net.status_text
        if msg:
            u.draw_text(surface, self.fonts, msg, (r.left + 40, r.top + 272), u._C_BAD if net.error else u._C_DIM,
                        "sm", "topleft")
        if not joining:
            self._btn(surface, pygame.Rect(r.left + 40, r.bottom - 88, r.width - 80, 36),
                      "Need help? Tailscale / Radmin setup", "mp:screen:connection", True,
                      u._C_EDGE, "xs")
        u.draw_text(surface, self.fonts, "Short codes need a server. LK- codes still work on LAN or Internet.",
                    (r.left + 40, r.bottom - 40), u._C_MUTE, "xs", "topleft")

    # ---- guide des réseaux privés -----------------------------------------------------------------------------
    def _mp_draw_connection(self, surface) -> None:
        u = _u()
        cards = ((pygame.Rect(32, 108, 600, 486), "Tailscale",
                  "Install it on both PCs from the official site. Each person signs in with their own account; "
                  "the host invites their friend to the same tailnet from the Tailscale admin console. "
                  "When both PCs show connected, the host runs tailscale ip --4 in PowerShell and copies "
                  "the IPv4 address it prints.\n\n"
                  "Host: create a LASTKEEP lobby and note the port shown at the bottom.\n\n"
                  "Friend: choose Join with a code and enter the host's VPN address followed by the port, "
                  "for example 100.80.1.2:47800.", "tailscale"),
                 (pygame.Rect(648, 108, 600, 486), "Radmin VPN",
                  "Install it on both PCs. The host chooses Create network, sets a network name and password, "
                  "then shares those details privately with the friend. The friend chooses Join network and "
                  "enters the same name and password.\n\n"
                  "Once both PCs appear in the same Radmin network, the host copies the IPv4 address shown "
                  "for their PC in Radmin VPN.\n\n"
                  "Host: create a LASTKEEP lobby and note its port. Friend: choose Join with a code and enter "
                  "the host's Radmin IPv4 address and port, for example 26.1.2.3:47800.", "radmin"))
        for rect, title, body, provider in cards:
            u.draw_panel(surface, rect, u._C_PANEL, u._C_EDGE, 2)
            u.draw_text(surface, self.fonts, title, (rect.left + 24, rect.top + 20),
                        u._C_GOLD, "md", "topleft")
            self._wrap_text(surface, body, pygame.Rect(rect.left + 24, rect.top + 60,
                                                       rect.width - 48, 0), rect.top + 58,
                            u._C_TEXT, "xs", 19)
            button = pygame.Rect(rect.left + 24, rect.bottom - 58, rect.width - 48, 40)
            label = "Download Tailscale" if provider == "tailscale" else "Download Radmin VPN"
            self._btn(surface, button, label, f"mp:download:{provider}", True,
                      u._C_ACCENT, "sm")
        u.draw_text(surface, self.fonts,
                    "Both players must use the same VPN service and be connected to the same private network. "
                    "Share VPN invites/passwords only with people you trust. Existing LK- codes and the Internet/relay method remain available.",
                    (cfg.LOGICAL_W // 2, 606), u._C_DIM, "xs", "center")

    def _mp_mode_label(self, pref: dict) -> str:
        mode = pref.get("mode", "campaign")
        if mode == "infinite":
            return "Infinite"
        if mode == "event":
            ev = events.EVENT_BY_ID.get(str(pref.get("event", "")))
            if ev is not None:
                return ev.name + (" (preview)" if not events.is_available(ev) else "")
        return "Campaign"

    # ---- lobby ---------------------------------------------------------------------------------------------------
    def _mp_draw_lobby(self, surface) -> None:
        u = _u()
        net = self.net
        left = pygame.Rect(40, 104, 700, 520)
        u.draw_panel(surface, left, u._C_PANEL, u._C_EDGE, 2)
        if net.phase == "joining":
            u.draw_text(surface, self.fonts, "Connecting to the host...", left.center, u._C_DIM, "md", "center")
            return
        u.draw_text(surface, self.fonts, f"Players  {len(net.members)}/{net.max_players}",
                    (left.left + 24, left.top + 16), u._C_TEXT, "md", "topleft")
        y = left.top + 56
        for m in net.roster():
            row = pygame.Rect(left.left + 16, y, left.width - 32, 46)
            away = m["state"] == "away"
            u.draw_panel(surface, row, u._C_PANEL_HI, u._C_GOLD if m["host"] else u._C_EDGE, 2)
            if m["host"]:
                icons.draw(surface, "crown", row.left + 24, row.centery, 8.0, u._C_GOLD)
            u.draw_text(surface, self.fonts, mpdata.tag(m["pid"], m["name"]) + ("  (you)" if m["pid"] == self.save.mp.pid else ""),
                        (row.left + 48, row.centery), u._C_TEXT, "sm", "midleft")
            st, col = (("away", u._C_BAD) if away else ("host", u._C_GOLD) if m["host"] else
                       ("READY", u._C_GOOD) if m["ready"] else ("not ready", u._C_DIM))
            u.draw_text(surface, self.fonts, st, (row.right - (130 if net.role == "host" and not m["host"] else 20), row.centery),
                        col, "xs", "midright")
            u.draw_text_mono(surface, self.fonts, f"{m['rtt']} ms" if m["rtt"] else "", (row.right - 190, row.centery),
                             u._C_MUTE, "xs", "midright")
            if net.role == "host" and not m["host"]:
                self._btn(surface, pygame.Rect(row.right - 108, row.top + 6, 98, 34), "Kick", f"mp:kick:{m['pid']}",
                          True, u._C_BAD, "xs")
            y += 54
        if net.role == "host":
            st_col = {"ready": u._C_GOOD, "checking": u._C_GOLD}.get(net.online_state, u._C_BAD)
            if net.online_msg:
                self._wrap_text(surface, net.online_msg, pygame.Rect(left.left + 24, 0, left.width - 48, 0),
                                left.bottom - 190, st_col, "xs", 15)
            u.draw_text(surface, self.fonts, "Send your friend the Internet code (or the short code):",
                        (left.left + 24, left.bottom - 150), u._C_DIM, "xs", "topleft")
            cy = left.bottom - 128
            for label, key in (("Short code", "server"), ("Internet code", "public"), ("Same-network code", "lan")):
                code = net.codes.get(key)
                if code:
                    u.draw_text_mono(surface, self.fonts, f"{label}: {code}", (left.left + 24, cy + 14), u._C_GOLD,
                                     "sm", "midleft")
                    self._btn(surface, pygame.Rect(left.right - 120, cy, 96, 28), "Copy", f"mp:copy:{key}", True, u._C_EDGE, "xs")
                    cy += 34
        u.draw_text(surface, self.fonts, net.error or net.status_text, (left.left + 24, left.bottom - 22),
                    u._C_BAD if net.error else u._C_MUTE, "xs", "midleft")

        right = pygame.Rect(756, 104, 484, 520)
        u.draw_panel(surface, right, u._C_PANEL, u._C_EDGE, 2)
        diffs = list(cfg.Difficulty)
        if net.role == "host":
            self.mp_level = net.pref.get("level", self.mp_level)
            u.draw_text(surface, self.fonts, "Game settings", (right.left + 24, right.top + 16), u._C_TEXT, "md", "topleft")
            self._mp_pref_rows(surface, right.inflate(-20, 0).move(0, 0), right.top + 60, True)
            mode_label = self._mp_mode_label(net.pref)
            u.draw_text(surface, self.fonts, f"Mode: {mode_label}",
                        (right.left + 24, right.top + 164), u._C_GOLD, "xs", "topleft")
            ok, why = net.can_start()
            self._btn(surface, pygame.Rect(right.left + 24, right.top + 190, right.width - 48, 56), "Start the game",
                      "mp:start", ok, u._C_ACCENT, "md", None if ok else why, icon=u.icon_play, icon_color=u._C_ACCENT)
            if not ok:
                u.draw_text(surface, self.fonts, why, (right.centerx, right.top + 258), u._C_MUTE, "xs", "center")
            self._btn(surface, pygame.Rect(right.left + 24, right.top + 276, right.width - 48, 40),
                      f"Add local test clients ({self.debug_client_count} active)", "mp:debug_spawn", True,
                      u._C_ACCENT, "sm")
            self._btn(surface, pygame.Rect(right.left + 24, right.top + 320, right.width - 48, 36),
                      "Stop local test clients", "mp:debug_stop", self.debug_client_count > 0,
                      u._C_BAD, "xs")
            self._btn(surface, pygame.Rect(right.left + 24, right.top + 360, right.width - 48, 36),
                      "Auto test actions: " + ("ON" if self.debug_script_enabled else "OFF"),
                      "mp:debug_script", True, u._C_GOLD if self.debug_script_enabled else u._C_EDGE, "xs")
            invite_y, list_y, list_h = 404, 450, 94
            self._btn(surface, pygame.Rect(right.left + 24, right.top + invite_y, right.width - 48, 44),
                      "Invite from history" if not self.mp_invite_panel else "Hide invitations", "mp:invpanel", True,
                      u._C_EDGE, "sm", icon=icons_fn("gift"), icon_color=u._C_GOLD)
            if self.mp_invite_panel:
                self._mp_invite_list(surface, pygame.Rect(right.left + 16, right.top + list_y, right.width - 32, list_h))
        else:
            lv = cfg.LEVEL_MODS[(net.pref.get("level", 1) - 1) % len(cfg.LEVEL_MODS)]
            dn = next((cfg.DIFFICULTIES[d].name for d in diffs if d.value == net.pref.get("difficulty")), "?")
            u.draw_text(surface, self.fonts, "The host chooses", (right.left + 24, right.top + 16), u._C_TEXT, "md", "topleft")
            u.draw_text(surface, self.fonts, f"Level: {net.pref.get('level', 1)}. {lv.name}", (right.left + 24, right.top + 64), u._C_GOLD, "sm", "topleft")
            u.draw_text(surface, self.fonts, f"Difficulty: {dn}", (right.left + 24, right.top + 96), u._C_GOLD, "sm", "topleft")
            mode_label = self._mp_mode_label(net.pref)
            u.draw_text(surface, self.fonts, f"Mode: {mode_label}",
                        (right.left + 24, right.top + 128), u._C_GOLD, "sm", "topleft")
            me = net.members.get(self.save.mp.pid)
            ready = bool(me and me.ready)
            self._btn(surface, pygame.Rect(right.left + 24, right.top + 160, right.width - 48, 56),
                      "Not ready" if ready else "I'm ready", "mp:ready", True, u._C_GOOD if not ready else u._C_EDGE, "md")

    def _mp_invite_list(self, surface, rect) -> None:
        u = _u()
        net = self.net
        hist = self.save.mp.history[:30]
        net.query_presence([m.pid for m in hist])
        self.mp_scroll = self._scroll_offset("mp_inv", rect, len(hist) * 40)
        prev = surface.get_clip()
        surface.set_clip(rect)
        for i, m in enumerate(hist):
            row = pygame.Rect(rect.left, rect.top + i * 40 - self.mp_scroll, rect.width - 10, 36)
            if row.bottom < rect.top or row.top > rect.bottom:
                continue
            av = net.availability(m.pid)
            col = {"online": u._C_GOOD, "offline": u._C_MUTE}.get(av, u._C_DIM)
            pygame.draw.circle(surface, col, (row.left + 10, row.centery), 5)
            u.draw_text(surface, self.fonts, mpdata.tag(m.pid, m.nick), (row.left + 26, row.centery), u._C_TEXT, "xs", "midleft")
            st = net.invites_out.get(m.pid, {}).get("status", "")
            if st in ("delivered", "queued", "accepted", "declined", "joined", "failed"):
                u.draw_text(surface, self.fonts, st, (row.right - 100, row.centery), u._C_GOLD, "xs", "midright")
            live = rect.collidepoint(self.mouse)
            if live:
                self._btn(surface, pygame.Rect(row.right - 92, row.top + 3, 88, 30), "Invite", f"mp:invite:{m.pid}", True,
                          u._C_ACCENT, "xs")
            else:
                u.draw_panel(surface, pygame.Rect(row.right - 92, row.top + 3, 88, 30), u._C_PANEL, u._C_EDGE, 1)
        surface.set_clip(prev)
        if not hist:
            u.draw_text(surface, self.fonts, "No players met yet", rect.center, u._C_MUTE, "xs", "center")

    # ---- historique ----------------------------------------------------------------------------------------------
    def _mp_draw_history(self, surface) -> None:
        u = _u()
        net = self.net
        hist = self.save.mp.history
        r = self._mp_panel(surface, pygame.Rect(180, 104, 920, 520))
        if not hist:
            u.draw_text(surface, self.fonts, "Nobody yet. Players you play co-op with are remembered here "
                        "(100 max).", r.center, u._C_MUTE, "sm", "center")
            return
        net.query_presence([m.pid for m in hist[:100]])
        view = pygame.Rect(r.left + 10, r.top + 10, r.width - 20, r.height - 20)
        rows = (len(hist))
        self.mp_scroll = self._scroll_offset("mp_hist", view, rows * 56)
        prev = surface.get_clip()
        surface.set_clip(view)
        for i, m in enumerate(hist):
            row = pygame.Rect(view.left, view.top + i * 56 - self.mp_scroll, view.width - 14, 50)
            if row.bottom < view.top or row.top > view.bottom:
                continue
            u.draw_panel(surface, row, u._C_PANEL_HI, u._C_EDGE, 1)
            av = net.availability(m.pid)
            pygame.draw.circle(surface, {"online": u._C_GOOD, "offline": u._C_MUTE}.get(av, u._C_DIM),
                               (row.left + 16, row.centery), 6)
            u.draw_text(surface, self.fonts, mpdata.tag(m.pid, m.nick), (row.left + 34, row.top + 9), u._C_TEXT, "sm", "topleft")
            u.draw_text(surface, self.fonts, f"ID {mpdata.short_id(m.pid)}   last: {fmt_date(m.last)}   games together: {m.games}",
                        (row.left + 34, row.top + 29), u._C_MUTE, "xs", "topleft")
            live = view.collidepoint(self.mouse)
            can_inv = net.role == "host" and net.phase == "lobby"
            x = row.right - 8
            for label, action, ok, col in (("Remove", f"mp:remove:{m.pid}", True, u._C_BAD),
                                           ("Profile", f"mp:view:{m.pid}", True, u._C_EDGE),
                                           ("Invite", f"mp:invite:{m.pid}", can_inv, u._C_ACCENT)):
                b = pygame.Rect(x - 86, row.top + 8, 86, 34)
                if live:
                    self._btn(surface, b, label, action, ok, col, "xs",
                              None if ok else "Open a lobby first (Create a game)")
                else:
                    u.draw_panel(surface, b, u._C_PANEL, u._C_EDGE, 1)
                x -= 94
        surface.set_clip(prev)
        self._draw_scrollbar(surface, view, rows * 56, self.mp_scroll)

    def _mp_draw_playersheet(self, surface) -> None:
        u = _u()
        m = self.save.mp.get(self.mp_view_pid)
        r = self._mp_panel(surface, pygame.Rect(340, 110, 600, 400))
        if m is None:
            u.draw_text(surface, self.fonts, "Player no longer in your history", r.center, u._C_MUTE, "sm", "center")
            return
        u.draw_text(surface, self.fonts, mpdata.tag(m.pid, m.nick), (r.centerx, r.top + 50), u._C_TEXT, "lg", "center")
        u.draw_text_mono(surface, self.fonts, f"Player ID  {mpdata.short_id(m.pid)}", (r.centerx, r.top + 90), u._C_DIM, "sm", "center")
        lines = [("First played together", fmt_date(m.first)), ("Last game together", fmt_date(m.last)),
                 ("Games together", str(m.games)),
                 ("Availability", {"online": "online", "offline": "offline", "unknown": "unknown"}[self.net.availability(m.pid)])]
        for i, (a, b) in enumerate(lines):
            u.draw_text(surface, self.fonts, a, (r.left + 80, r.top + 140 + i * 34), u._C_MUTE, "sm", "topleft")
            u.draw_text(surface, self.fonts, b, (r.right - 80, r.top + 140 + i * 34), u._C_TEXT, "sm", "topright")
        self._btn(surface, pygame.Rect(r.left + 40, r.bottom - 70, 160, 44), "Copy ID", f"mp:copyid:{m.pid}", True)
        self._btn(surface, pygame.Rect(r.right - 200, r.bottom - 70, 160, 44), "Remove", f"mp:remove:{m.pid}", True, u._C_BAD)

    # ---- profil -----------------------------------------------------------------------------------------------------
    def _mp_draw_profile(self, surface) -> None:
        u = _u()
        p = self.save.mp
        r = self._mp_panel(surface, pygame.Rect(280, 110, 720, 480))
        u.draw_text(surface, self.fonts, f"Your tag: {mpdata.tag(p.pid, p.nick)}   -   the name is yours to change, "
                    f"the #{mpdata.discriminator(p.pid)} stays", (r.left + 40, r.top + 30), u._C_GOLD, "xs", "topleft")
        if "nick" not in self.tf:
            self.tf["nick"] = p.nick
        self._text_field(surface, pygame.Rect(r.left + 40, r.top + 54, r.width - 360, 48), "nick", "Nickname")
        self._btn(surface, pygame.Rect(r.right - 300, r.top + 54, 120, 48), "Save", "mp:nick_save", True, u._C_ACCENT)
        self._btn(surface, pygame.Rect(r.right - 168, r.top + 54, 128, 48), "Random", "mp:nick_random", True)
        u.draw_text(surface, self.fonts, "Player ID (permanent, never changes)", (r.left + 40, r.top + 128), u._C_DIM, "xs", "topleft")
        u.draw_text_mono(surface, self.fonts, p.pid, (r.left + 40, r.top + 150), u._C_GOLD, "sm", "topleft")
        self._btn(surface, pygame.Rect(r.right - 168, r.top + 140, 128, 38), "Copy ID", "mp:copyid:" + p.pid, True, u._C_EDGE, "xs")
        s = p.stats
        rows = [("Co-op games", s.games), ("Wins", s.wins), ("Defeats", s.losses), ("Waves cleared", s.waves),
                ("Best wave", s.best_wave), ("Kills", s.kills), ("Players met", len(p.history)),
                ("Disconnects", s.disconnects), ("Desyncs", s.desyncs)]
        for i, (a, b) in enumerate(rows):
            x = r.left + 40 + (i % 2) * 340
            y = r.top + 214 + (i // 2) * 40
            u.draw_text(surface, self.fonts, a, (x, y), u._C_MUTE, "sm", "topleft")
            u.draw_text_mono(surface, self.fonts, str(b), (x + 290, y), u._C_TEXT, "sm", "topright")

    # ---- invitations reçues -----------------------------------------------------------------------------------------
    def _mp_draw_invites(self, surface) -> None:
        u = _u()
        net = self.net
        r = self._mp_panel(surface, pygame.Rect(240, 104, 800, 520))
        invs = sorted(net.invites_in.values(), key=lambda i: -i.exp)
        if not invs:
            u.draw_text(surface, self.fonts, "No invitation. Invitations from other players appear here "
                        "(they expire after a few minutes).", r.center, u._C_MUTE, "sm", "center")
        now = time.monotonic()
        for i, inv in enumerate(invs[:8]):
            row = pygame.Rect(r.left + 20, r.top + 20 + i * 62, r.width - 40, 54)
            left = max(0, int(inv.exp - now))
            u.draw_panel(surface, row, u._C_PANEL_HI, u._C_GOLD if inv.status == "pending" else u._C_EDGE, 2)
            u.draw_text(surface, self.fonts, f"{inv.name} invites you", (row.left + 16, row.top + 9), u._C_TEXT, "sm", "topleft")
            state = {"pending": f"expires in {left // 60}:{left % 60:02d}", "accepted": "accepted",
                     "declined": "declined", "expired": "expired"}[inv.status]
            u.draw_text(surface, self.fonts, state, (row.left + 16, row.top + 30), u._C_MUTE, "xs", "topleft")
            if inv.status == "pending":
                idle = net.phase in ("idle", "closed")
                self._btn(surface, pygame.Rect(row.right - 230, row.top + 9, 104, 36), "Accept", f"mp:inv_accept:{inv.id}",
                          idle, u._C_GOOD, "xs", None if idle else "Leave your current lobby first")
                self._btn(surface, pygame.Rect(row.right - 118, row.top + 9, 104, 36), "Decline", f"mp:inv_decline:{inv.id}", True,
                          u._C_BAD, "xs")

    # ---- serveur ---------------------------------------------------------------------------------------------------------
    def _mp_draw_server(self, surface) -> None:
        u = _u()
        net, p = self.net, self.save.mp
        r = self._mp_panel(surface, pygame.Rect(280, 110, 720, 440))
        u.draw_text(surface, self.fonts, "Presence / invitations / relay server (self-hosted, free)", (r.left + 40, r.top + 28),
                    u._C_TEXT, "sm", "topleft")
        u.draw_text(surface, self.fonts, "Without it you can still play on a LAN or with an LK- code. With it you get short "
                    "codes, invitations, presence and a relay behind strict NATs.", (r.left + 40, r.top + 56), u._C_MUTE, "xs", "topleft")
        if "server" not in self.tf:
            self.tf["server"] = p.server
        self._text_field(surface, pygame.Rect(r.left + 40, r.top + 104, r.width - 200, 48), "server", "host:7777")
        self._btn(surface, pygame.Rect(r.right - 150, r.top + 104, 110, 48), "Save", "mp:server_save", True, u._C_ACCENT)
        col = {"online": u._C_GOOD, "connecting": u._C_GOLD, "off": u._C_MUTE}[net.server_state]
        u.draw_text(surface, self.fonts, f"Status: {net.server_state}" + (f"   (your public IP as seen: {net.server_ip})" if net.server_ip else ""),
                    (r.left + 40, r.top + 176), col, "sm", "topleft")
        u.draw_text(surface, self.fonts, f"Listening port when hosting: {p.port} (open it on your router for direct play)",
                    (r.left + 40, r.top + 214), u._C_DIM, "xs", "topleft")
        u.draw_text(surface, self.fonts, "Host your own:  python relayserver.py --port 7777   (see docs/MULTIPLAYER.txt)",
                    (r.left + 40, r.top + 250), u._C_MUTE, "xs", "topleft")

    # ---- HUD en partie ------------------------------------------------------------------------------------------------------
    def draw_mp_hud(self, surface: pygame.Surface, mp, lock, net) -> None:
        u = _u()
        n = len(net.members) or len(mp.names)
        rtt = max((m.get("rtt", 0) for m in net.roster()), default=0) if net.roster() else 0
        parts = [f"CO-OP {n}p"]
        if not mp.is_host and net.link is not None:
            parts.append(f"{int(net.link.rtt * 1000)} ms")
        if mp.is_host:
            parts.append(f"max {rtt} ms")
        if net.reconnecting:
            parts.append("RECONNECTING...")
        elif mp.catching:
            parts.append("resynchronizing...")
        elif not mp.is_host and lock.runnable() == 0 and lock.tick > 0:
            parts.append("waiting for host")
        col = u._C_BAD if net.reconnecting else u._C_GOLD if mp.catching else u._C_DIM
        u.draw_text(surface, self.fonts, "   ".join(parts), (cfg.LOGICAL_W - 296, cfg.LOGICAL_H - 14), col, "xs", "bottomright")

        names = mp.names or {net.mp.pid: net.mp.nick}
        roster = sorted(names.items(), key=lambda item: (item[0] != mp.my_pid, item[1].casefold()))
        rect = pygame.Rect(cfg.MAP_W - 292, 56, 284, 28 + len(roster) * 21)
        u.draw_panel(surface, rect, u._C_PANEL, u._C_EDGE, 2, alpha=232)
        u.draw_text(surface, self.fonts, "PLAYERS  /  DAMAGE  /  KILLS",
                    (rect.left + 10, rect.top + 6), u._C_ACCENT, "xs", "topleft")
        for i, (pid, name) in enumerate(roster[:4]):
            member = net.members.get(pid)
            away = bool(member and getattr(member, "state", "") == "away")
            is_host = pid == mp.my_pid if mp.is_host else bool(member and getattr(member, "host", False))
            status_col = u._C_BAD if away else u._C_GOOD
            y = rect.top + 27 + i * 21
            pygame.draw.circle(surface, status_col, (rect.left + 11, y + 6), 3)
            role = "HOST" if is_host else "YOU" if pid == mp.my_pid else ""
            label = (name[:12] + ("…" if len(name) > 12 else ""))
            if role:
                label += f" [{role}]"
            if away:
                label += "  reconnecting"
            u.draw_text(surface, self.fonts, label, (rect.left + 20, y),
                        u._C_BAD if away else u._C_TEXT, "xs", "topleft")
            dmg = mp.damage.get(pid, 0.0)
            kills = mp.kills.get(pid, 0)
            u.draw_text_mono(surface, self.fonts, f"{dmg:,.0f}  {kills}",
                             (rect.right - 10, y), u._C_GOLD, "xs", "topright")


def icons_fn(name: str):
    return lambda surface, cx, cy, s, color: icons.draw(surface, name, cx, cy, s, color)
