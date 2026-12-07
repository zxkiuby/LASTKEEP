"""boss_intro.py - Séquence d'apparition d'un boss : « ce boss arrive » + ses pouvoirs.

Déclenchée par game._on_boss_wave (début de chaque vague de boss, boss d'événement compris).
La simulation est gelée pendant la séquence (≈ 5 s, passable au clic / Espace après 0,7 s) ;
les pouvoirs affichés sont déduits de l'`EnemyDef` du boss : rien à maintenir à la main quand
on ajoute un boss.

Chronologie : voile + flash rouge + bandes de cinéma (0 - 0,5 s), le boss grossit (0,2 - 0,9 s),
son nom frappe (0,7 s), puis un pouvoir toutes les 0,5 s à partir de 1,3 s.
"""
from __future__ import annotations

import math

import pygame

import config as cfg
import sprites

DURATION = 5.4
SKIPPABLE_AFTER = 0.7


def _u():
    import ui                    # import tardif : ui importe ce module
    return ui


def boss_powers(edef: cfg.EnemyDef) -> list[tuple[str, str, str]]:
    """[(icône, titre, détail)] déduits de la fiche du boss."""
    out: list[tuple[str, str, str]] = [
        ("heart", f"{edef.hp:,} HP".replace(",", " "), f"Armor {edef.armor}  -  speed {edef.speed:g}")]
    if edef.flying:
        out.append(("chevrons", "Flying", "Only anti-air towers can hit it."))
    if edef.invisible:
        out.append(("moon", "Invisible", "Only detecting towers can target it."))
    if edef.blink_interval > 0:
        out.append(("bolt", "Teleports", f"Jumps {edef.blink_distance:g} px ahead every "
                    f"{edef.blink_interval:g}s and is untargetable for {edef.blink_invuln:g}s."))
    if edef.summon_kind is not None:
        out.append(("skull", f"Summons {cfg.ENEMIES[edef.summon_kind].name}",
                    f"{edef.summon_count} every {edef.summon_interval:g}s."))
    if edef.shield_interval > 0:
        out.append(("shield", "Shield", f"Invulnerable for {edef.shield_duration:g}s every "
                    f"{edef.shield_interval:g}s."))
    if edef.heal_radius > 0:
        out.append(("star", "Heals allies", f"{edef.heal_amount:g} HP every {edef.heal_interval:g}s."))
    if edef.protect_radius > 0:
        out.append(("shield", "Protects allies", f"Allies nearby take {edef.protect_dr * 100:.0f}% less damage."))
    if edef.haste_radius > 0:
        out.append(("flame", "Command aura", f"Allies nearby move {(edef.haste_mult - 1) * 100:.0f}% faster."))
    if edef.enrage_below > 0:
        out.append(("flame", "Enrage", f"Below {edef.enrage_below * 100:.0f}% HP: "
                    f"+{(edef.enrage_speed_mult - 1) * 100:.0f}% speed."))
    for ph in edef.phases:
        bits = [ph.label] if ph.label else []
        if ph.spawn_kind is not None:
            bits.append(f"{ph.spawn_count} {cfg.ENEMIES[ph.spawn_kind].name}")
        out.append(("star", f"Phase at {ph.hp_below * 100:.0f}% HP", "  -  ".join(bits) or "It changes."))
    if edef.cc_resist >= 0.4:
        out.append(("lock", "Hard to control", f"Slows and freezes are {edef.cc_resist * 100:.0f}% weaker."))
    strong = [d.value for d, m in edef.resist.items() if m <= 0.85]
    weak = [d.value for d, m in edef.resist.items() if m >= 1.15]
    if strong or weak:
        txt = (f"Resists {', '.join(strong)}. " if strong else "") + \
              (f"Weak to {', '.join(weak)}." if weak else "")
        out.append(("tower", "Damage types", txt.strip()))
    return out


class BossIntroMixin:
    def _intro_surfaces(self) -> tuple[pygame.Surface, pygame.Surface]:
        s = getattr(self, "_intro_cache", None)
        if s is None:
            veil = pygame.Surface((cfg.LOGICAL_W, cfg.LOGICAL_H), pygame.SRCALPHA)
            veil.fill((6, 6, 12, 255))
            flash = pygame.Surface((cfg.LOGICAL_W, cfg.LOGICAL_H), pygame.SRCALPHA)
            flash.fill((210, 40, 40, 255))
            s = self._intro_cache = (veil, flash)
        return s

    def draw_boss_intro(self, surface: pygame.Surface, intro: dict) -> None:
        u = _u()
        t = float(intro["t"])
        kind = intro["kind"]
        edef = cfg.ENEMIES[kind]
        w, h = cfg.LOGICAL_W, cfg.LOGICAL_H
        fade = min(1.0, t / 0.45) * (1.0 if t < DURATION - 0.4 else max(0.0, (DURATION - t) / 0.4))
        veil, flash = self._intro_surfaces()
        veil.set_alpha(int(205 * fade))
        surface.blit(veil, (0, 0))
        if t < 0.3:
            flash.set_alpha(int(150 * (1.0 - t / 0.3)))
            surface.blit(flash, (0, 0))

        bar = int(86 * fade)                                           # bandes de cinéma
        pygame.draw.rect(surface, (8, 8, 14), (0, 0, w, bar))
        pygame.draw.rect(surface, (8, 8, 14), (0, h - bar, w, bar))
        pygame.draw.rect(surface, edef.color, (0, bar - 3, w, 3))
        pygame.draw.rect(surface, edef.color, (0, h - bar, w, 3))

        # Le boss : grossit avec un léger rebond, tremble au début, anneau qui pulse.
        k = max(0.0, min(1.0, (t - 0.2) / 0.7))
        scale = 0.45 + 0.55 * (1.0 - (1.0 - k) ** 3) + 0.06 * math.sin(k * math.pi)
        cx, cy = 360, h // 2 + 6
        if t < 1.1:
            cx += int(5 * math.sin(t * 60.0) * (1.1 - t))
        pulse = 0.5 + 0.5 * math.sin(t * 5.0)
        r = int((118 + 8 * pulse) * min(1.0, 0.4 + k))
        pygame.draw.circle(surface, edef.color, (cx, cy), r, 3)
        pygame.draw.circle(surface, (40, 20, 30), (cx, cy), r - 6, 1)
        sheet = cfg.ENEMY_SHEET.get(kind, "mobs")
        spr = sprites.sprite(sheet, kind.value, sprites.fit_size(sheet, kind.value, 78 * scale, 1.0),
                             0.0, int(255 * fade), 8)
        if spr is not None:
            sprites.blit_center(surface, spr, cx, cy)

        # Texte : bandeau, nom, pouvoirs.
        x0 = 600
        label = "FINAL BOSS" if intro.get("final") else f"BOSS - WAVE {intro.get('wave', '')}"
        u.draw_text(surface, self.fonts, label, (x0, 112), u._C_BAD, "sm", "topleft")
        if t >= 0.7:
            slide = int(40 * max(0.0, 1.0 - (t - 0.7) / 0.35))
            u.draw_text(surface, self.fonts, edef.name.upper(), (x0 - slide, 136), edef.color,
                        "huge", "topleft")
        if t >= 1.0:
            u.draw_text(surface, self.fonts, edef.desc, (x0, 204), u._C_DIM, "xs", "topleft")
        y = 236
        for i, (icon, title, detail) in enumerate(boss_powers(edef)):
            appear = 1.3 + 0.5 * i
            if t < appear:
                break
            a = min(1.0, (t - appear) / 0.25)
            ox = int(30 * (1.0 - a))
            _u().icons.draw(surface, icon, x0 + 12 - ox, y + 12, 8.0, edef.color)
            u.draw_text(surface, self.fonts, title, (x0 + 36 - ox, y), u._C_TEXT, "sm", "topleft")
            u.draw_text(surface, self.fonts, detail, (x0 + 36 - ox, y + 20), u._C_DIM, "xs",
                        "topleft")
            y += 46
        if t >= SKIPPABLE_AFTER:
            u.draw_text(surface, self.fonts, "Click or press Space to skip", (w // 2, h - 28),
                        u._C_MUTE, "xs", "center")
