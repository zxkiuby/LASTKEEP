"""ambient.py - Ambiance animée des événements saisonniers (par-dessus la carte ou le menu).

Trois ambiances, toutes légères (quelques dizaines de primitives par image + un blit) :
  snow       neige qui tombe en deux plans + guirlande lumineuse qui clignote (Noël)
  fireflies  lucioles de marais, brume qui dérive, chauve-souris qui traverse (Halloween)
  sun        scintillements du soleil, ombres de nuages, mouettes lointaines (Été)

Rien n'est chargé tant qu'un événement n'est pas joué : `Ambient` n'est créé que pour lui.
"""
from __future__ import annotations

import math
import random

import pygame


class Ambient:
    def __init__(self, kind: str, width: int, height: int, seed: int = 1) -> None:
        self.kind = kind
        self.w, self.h = width, height
        self.t = 0.0
        self.rng = random.Random(seed)
        self.bat_x = -60.0
        self.next_bat = 4.0
        r = self.rng
        if kind == "snow":
            # (x, y, vitesse, taille, phase) : 2 plans (loin = petit et lent)
            self.p = [[r.uniform(0, width), r.uniform(0, height), r.uniform(24, 70),
                       r.choice((1, 2, 2, 3)), r.uniform(0, 6.28)] for _ in range(80)]
        elif kind == "fireflies":
            self.p = [[r.uniform(0, width), r.uniform(0, height), r.uniform(6, 18),
                       r.uniform(0, 6.28), r.uniform(0.6, 1.6)] for _ in range(26)]
            self.fog = self._make_fog()
        else:                                                    # sun
            self.p = [[r.uniform(0, width), r.uniform(40, height - 40), r.uniform(0, 6.28),
                       r.uniform(0.8, 2.0)] for _ in range(34)]
            self.clouds = self._make_clouds()
            self.gulls = [[r.uniform(0, width), r.uniform(60, 220), r.uniform(14, 26)]
                          for _ in range(3)]

    # ---- pré-rendus (une seule fois) ------------------------------------------------------
    def _make_fog(self) -> pygame.Surface:
        s = pygame.Surface((self.w * 2, self.h), pygame.SRCALPHA)
        r = random.Random(7)
        for _ in range(9):
            x, y = r.randint(0, self.w * 2), r.randint(self.h // 3, self.h)
            pygame.draw.ellipse(s, (170, 160, 190, 20), (x - 220, y - 36, 440, 72))
            pygame.draw.ellipse(s, (170, 160, 190, 14), (x - 320, y - 22, 640, 44))
        return s

    def _make_clouds(self) -> pygame.Surface:
        s = pygame.Surface((self.w * 2, self.h), pygame.SRCALPHA)
        r = random.Random(9)
        for _ in range(5):
            x, y = r.randint(0, self.w * 2), r.randint(60, self.h - 60)
            pygame.draw.ellipse(s, (30, 40, 60, 26), (x - 150, y - 40, 300, 80))
            pygame.draw.ellipse(s, (30, 40, 60, 20), (x - 90, y - 55, 200, 70))
        return s

    # ---- mise à jour ---------------------------------------------------------------------
    def update(self, dt: float) -> None:
        self.t += dt
        if self.kind == "snow":
            for f in self.p:
                f[1] += f[2] * dt
                f[0] += math.sin(self.t * 0.9 + f[4]) * 14.0 * dt + 9.0 * dt
                if f[1] > self.h:
                    f[0], f[1] = self.rng.uniform(0, self.w), -4.0
                if f[0] > self.w:
                    f[0] -= self.w
        elif self.kind == "fireflies":
            for f in self.p:
                f[0] += math.cos(self.t * 0.5 + f[3]) * f[2] * dt
                f[1] += math.sin(self.t * 0.7 + f[3] * 2.0) * f[2] * 0.6 * dt
                f[0] %= self.w
                f[1] %= self.h
            self.next_bat -= dt
            if self.next_bat <= 0.0 and self.bat_x < -50.0:
                self.bat_x, self.next_bat = float(self.w + 40), self.rng.uniform(9.0, 15.0)
            if self.bat_x > -50.0:
                self.bat_x -= 150.0 * dt
        else:
            for g in self.gulls:
                g[0] -= g[2] * dt
                if g[0] < -30:
                    g[0], g[1] = self.w + 30.0, self.rng.uniform(60, 220)

    # ---- dessin --------------------------------------------------------------------------
    def draw(self, surface: pygame.Surface) -> None:
        if self.kind == "snow":
            self._draw_snow(surface)
        elif self.kind == "fireflies":
            self._draw_fireflies(surface)
        else:
            self._draw_sun(surface)

    def _draw_snow(self, surface: pygame.Surface) -> None:
        for x, y, _, size, _ in self.p:
            c = (250, 252, 255) if size > 1 else (200, 216, 240)
            pygame.draw.rect(surface, c, (int(x), int(y), size, size))
        # Guirlande : ampoules qui alternent le long du bord haut.
        n = 26
        for i in range(n):
            x = int((i + 0.5) * self.w / n)
            y = 6 + int(5 * math.sin(i * math.pi / 2.0)) + (3 if i % 2 else 0)
            on = int(self.t * 2.0 + i) % 4
            col = ((235, 70, 70), (250, 214, 90), (90, 210, 120), (110, 170, 245))[(i + on) % 4]
            pygame.draw.rect(surface, (20, 40, 28), (x - 1, y - 3, 3, 3))
            pygame.draw.rect(surface, col if on != 0 else (90, 90, 96), (x - 1, y, 3, 4))

    def _draw_fireflies(self, surface: pygame.Surface) -> None:
        off = int((self.t * 12.0) % self.w)
        surface.blit(self.fog, (-off, 0))
        for x, y, _, ph, spd in self.p:
            k = math.sin(self.t * spd + ph)
            if k > 0.0:
                c = (int(150 + 90 * k), int(200 + 40 * k), int(110 + 30 * k))
                pygame.draw.rect(surface, c, (int(x), int(y), 2, 2))
                if k > 0.7:
                    pygame.draw.rect(surface, (110, 150, 90), (int(x) - 1, int(y), 4, 2), 1)
        if self.bat_x > -50.0:
            bx = int(self.bat_x)
            by = int(110 + 24 * math.sin(self.t * 2.0))
            flap = int(self.t * 9.0) % 2
            ink = (22, 16, 30)
            pygame.draw.rect(surface, ink, (bx - 2, by, 5, 3))
            for sgn in (-1, 1):
                wy = by - (5 if flap else 0)
                pygame.draw.polygon(surface, ink, [(bx + sgn * 2, by + 1), (bx + sgn * 11, wy),
                                                    (bx + sgn * 8, by + 5)])

    def _draw_sun(self, surface: pygame.Surface) -> None:
        off = int((self.t * 8.0) % self.w)
        surface.blit(self.clouds, (-off, 0))
        for x, y, ph, spd in self.p:
            k = math.sin(self.t * spd + ph)
            if k > 0.82:
                c = (255, 252, 226)
                pygame.draw.rect(surface, c, (int(x), int(y) - 2, 1, 5))
                pygame.draw.rect(surface, c, (int(x) - 2, int(y), 5, 1))
        for gx, gy, _ in self.gulls:
            flap = int(self.t * 4.0 + gx * 0.02) % 2
            x, y = int(gx), int(gy)
            pygame.draw.lines(surface, (240, 240, 244), False,
                              [(x - 7, y + (2 if flap else -2)), (x, y), (x + 7, y + (2 if flap else -2))], 2)
