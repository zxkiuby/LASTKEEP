"""audio.py - Sons et musique 100 % synthétisés (numpy), aucun fichier audio.

Architecture :
- Synth        : boîte à outils de synthèse (oscillateurs, enveloppes, filtres), pur numpy.
- _SFX         : un « builder » par effet sonore ; les effets fréquents ont 3 variantes de hauteur.
- build_music  : musique procédurale bouclable (menu / combat / boss), générée à la demande.
- AudioManager : initialise le mixer, joue les sons (cooldown anti-spam, panoramique, priorité),
                 gère les deux canaux de musique (fondu enchaîné) et le « ducking » en pause.

Robustesse : si numpy est absent, si aucun périphérique audio n'existe ou si le format du mixer
n'est pas du 16 bits signé, le jeu continue en silence (enabled == False, tous les appels sont
des no-ops). Pour une latence faible, main.py peut appeler avant pygame.init() :
    pygame.mixer.pre_init(44100, -16, 2, 512)
"""
from __future__ import annotations

import math
import random
import time
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Callable, Sequence

import pygame

import config as cfg
import diagnostics
from config import TowerKind

try:                                   # numpy est autorisé, mais le jeu ne doit pas planter sans lui
    import numpy as np
except ImportError:                    # pragma: no cover
    np = None                          # type: ignore[assignment]

TAU = math.tau

# =============================================================================
# Identifiants
# =============================================================================


class SoundId(StrEnum):
    SHOT_PULSE = "shot_pulse"
    SHOT_RAIL = "shot_rail"
    SHOT_MORTAR = "shot_mortar"
    EXPLOSION = "explosion"
    FROST = "frost"
    ARC = "arc"
    FLAME = "flame"
    TOXIN = "toxin"
    BUILD = "build"
    UPGRADE = "upgrade"
    SELL = "sell"
    HIT = "hit"
    DEATH = "death"
    BOSS_DEATH = "boss_death"
    LEAK = "leak"
    WAVE_START = "wave_start"
    WAVE_CLEAR = "wave_clear"
    BOSS_WARNING = "boss_warning"
    POWER_AIRSTRIKE = "power_airstrike"
    POWER_FREEZE = "power_freeze"
    POWER_CASH = "power_cash"
    UI_CLICK = "ui_click"
    UI_HOVER = "ui_hover"
    ERROR = "error"
    VICTORY = "victory"
    DEFEAT = "defeat"
    ACHIEVEMENT = "achievement"
    PAUSE = "pause"
    RESUME = "resume"
    HEAL = "heal"
    BLINK = "blink"
    SHIELD_UP = "shield_up"
    ELITE = "elite"
    WAVE_TICK = "wave_tick"
    CRATE_OPEN = "crate_open"
    REVEAL_RARE = "reveal_rare"
    REVEAL_TOP = "reveal_top"


class MusicTrack(StrEnum):
    MENU = "menu"
    BATTLE = "battle"
    BOSS = "boss"
    # Musiques d'événements saisonniers : synthétisées à la demande, jamais préchargées.
    EVENT_HALLOWEEN = "event_halloween"
    EVENT_CHRISTMAS = "event_christmas"
    EVENT_SUMMER = "event_summer"


EVENT_TRACKS: tuple[MusicTrack, ...] = (MusicTrack.EVENT_HALLOWEEN, MusicTrack.EVENT_CHRISTMAS,
                                        MusicTrack.EVENT_SUMMER)
BASE_TRACKS: tuple[MusicTrack, ...] = (MusicTrack.MENU, MusicTrack.BATTLE, MusicTrack.BOSS)


TOWER_SHOT_SOUND: dict[TowerKind, SoundId | None] = {
    TowerKind.PULSE: SoundId.SHOT_PULSE,
    TowerKind.RAIL: SoundId.SHOT_RAIL,
    TowerKind.MORTAR: SoundId.SHOT_MORTAR,
    TowerKind.CRYO: SoundId.FROST,
    TowerKind.ARC: SoundId.ARC,
    TowerKind.INFERNO: SoundId.FLAME,
    TowerKind.NEXUS: None,
    TowerKind.TOXIN: SoundId.TOXIN,
    TowerKind.MISSILE: SoundId.SHOT_MORTAR,
    TowerKind.BEACON: SoundId.SHOT_RAIL,
    TowerKind.VORTEX: SoundId.FROST,
    TowerKind.SEISMIC: SoundId.SHOT_MORTAR,
}

# Intervalle minimal entre deux lectures du même son (anti-saturation avec 200 ennemis).
_COOLDOWN: dict[SoundId, float] = {
    SoundId.HEAL: 0.12, SoundId.BLINK: 0.08, SoundId.SHIELD_UP: 0.15, SoundId.ELITE: 0.20,
    SoundId.SHOT_PULSE: 0.040, SoundId.SHOT_RAIL: 0.050, SoundId.SHOT_MORTAR: 0.050,
    SoundId.EXPLOSION: 0.060, SoundId.FROST: 0.050, SoundId.ARC: 0.050, SoundId.FLAME: 0.120,
    SoundId.TOXIN: 0.060, SoundId.HIT: 0.030, SoundId.DEATH: 0.035, SoundId.UI_HOVER: 0.050,
}
# Niveau relatif de chaque son (les buffers sont normalisés à pic constant).
_GAIN: dict[SoundId, float] = {
    SoundId.ACHIEVEMENT: 0.7, SoundId.PAUSE: 0.5, SoundId.RESUME: 0.5, SoundId.HEAL: 0.35,
    SoundId.BLINK: 0.4, SoundId.SHIELD_UP: 0.5, SoundId.ELITE: 0.7, SoundId.WAVE_TICK: 0.45,
    SoundId.CRATE_OPEN: 0.6, SoundId.REVEAL_RARE: 0.7, SoundId.REVEAL_TOP: 0.8,
    SoundId.SHOT_PULSE: 0.45, SoundId.SHOT_RAIL: 0.8, SoundId.SHOT_MORTAR: 0.8,
    SoundId.EXPLOSION: 0.85, SoundId.FROST: 0.5, SoundId.ARC: 0.55, SoundId.FLAME: 0.35,
    SoundId.TOXIN: 0.5, SoundId.HIT: 0.3, SoundId.DEATH: 0.5, SoundId.BOSS_DEATH: 1.0,
    SoundId.LEAK: 0.9, SoundId.UI_HOVER: 0.3, SoundId.UI_CLICK: 0.5, SoundId.BUILD: 0.7,
    SoundId.UPGRADE: 0.7, SoundId.SELL: 0.6,
}
# Sons qui ne doivent jamais être perdus faute de canal libre.
_IMPORTANT = frozenset({
    SoundId.BOSS_WARNING, SoundId.LEAK, SoundId.WAVE_START, SoundId.WAVE_CLEAR,
    SoundId.VICTORY, SoundId.DEFEAT, SoundId.BOSS_DEATH, SoundId.ACHIEVEMENT,
    SoundId.REVEAL_RARE, SoundId.REVEAL_TOP,
})

_PITCHES = (1.0, 0.92, 1.09)           # variantes de hauteur pour limiter la répétition
_PAN_LIMIT = 0.6
_NUM_CHANNELS = 32
_RESERVED_CHANNELS = 2                 # canaux 0 et 1 : musique (fondu enchaîné)


# =============================================================================
# Boîte à outils de synthèse
# =============================================================================


class Synth:
    """Primitives de synthèse. Tout est en float32 mono, amplitude nominale 1."""

    def __init__(self, sample_rate: int = 44100, seed: int = 7) -> None:
        self.sr = int(sample_rate)
        self._rng = np.random.default_rng(seed)

    # ---- bases -------------------------------------------------------------
    def n(self, dur: float) -> int:
        return max(1, int(round(dur * self.sr)))

    def _wave(self, kind: str, phase: "np.ndarray") -> "np.ndarray":
        if kind == "sine":
            w = np.sin(phase)
        elif kind == "square":
            w = np.where(np.sin(phase) >= 0.0, 1.0, -1.0)
        elif kind == "saw":
            w = 2.0 * ((phase / TAU) % 1.0) - 1.0
        elif kind == "tri":
            w = 4.0 * np.abs(((phase / TAU) % 1.0) - 0.5) - 1.0
        else:
            raise ValueError(f"unknown waveform: {kind}")
        return w.astype(np.float32)

    def osc(self, kind: str, freq: float, dur: float) -> "np.ndarray":
        phase = TAU * freq * np.arange(self.n(dur), dtype=np.float64) / self.sr
        return self._wave(kind, phase)

    def sweep(self, kind: str, f0: float, f1: float, dur: float) -> "np.ndarray":
        """Glissando exponentiel de f0 à f1."""
        n = self.n(dur)
        t = np.arange(n, dtype=np.float64) / n
        freq = f0 * (f1 / f0) ** t
        phase = TAU * np.cumsum(freq) / self.sr
        return self._wave(kind, phase)

    def noise(self, dur: float) -> "np.ndarray":
        return self._rng.uniform(-1.0, 1.0, self.n(dur)).astype(np.float32)

    # ---- enveloppes --------------------------------------------------------
    def env(self, dur: float, attack: float = 0.003, decay: float = 6.0) -> "np.ndarray":
        """Attaque linéaire puis décroissance exponentielle ; fondu final anti-clic."""
        n = self.n(dur)
        e = np.exp(-decay * np.arange(n, dtype=np.float64) / n)
        na = min(n, int(attack * self.sr))
        if na > 0:
            e[:na] *= np.linspace(0.0, 1.0, na, endpoint=False)
        nf = min(n // 4, int(0.004 * self.sr))
        if nf > 0:
            e[-nf:] *= np.linspace(1.0, 0.0, nf)
        return e.astype(np.float32)

    def swell(self, dur: float) -> "np.ndarray":
        """Enveloppe en cloche (0 aux deux bouts) : parfaite pour les nappes bouclables."""
        n = self.n(dur)
        return (np.sin(math.pi * np.arange(n, dtype=np.float64) / n) ** 2).astype(np.float32)

    # ---- filtres -----------------------------------------------------------
    def lowpass(self, x: "np.ndarray", k: int) -> "np.ndarray":
        """Passe-bas par moyenne glissante de k échantillons (O(n), via somme cumulée)."""
        n = len(x)
        k = max(1, min(int(k), n))
        if k == 1:
            return x
        c = np.cumsum(np.concatenate(([0.0], x.astype(np.float64))))
        y = (c[k:] - c[:-k]) / k                      # taille n - k + 1
        out = np.empty(n, dtype=np.float32)
        out[k - 1:] = y
        out[:k - 1] = y[0]
        return out

    def highpass(self, x: "np.ndarray", k: int) -> "np.ndarray":
        return x - self.lowpass(x, k)

    # ---- assemblage --------------------------------------------------------
    def mix(self, *arrays: "np.ndarray") -> "np.ndarray":
        length = max(len(a) for a in arrays)
        out = np.zeros(length, dtype=np.float32)
        for a in arrays:
            out[:len(a)] += a
        return out

    def cat(self, *arrays: "np.ndarray") -> "np.ndarray":
        return np.concatenate(arrays).astype(np.float32)

    def silence(self, dur: float) -> "np.ndarray":
        return np.zeros(self.n(dur), dtype=np.float32)

    def delay(self, x: "np.ndarray", sec: float) -> "np.ndarray":
        return np.concatenate((self.silence(sec), x))

    def echo(self, x: "np.ndarray", delay: float, feedback: float, taps: int) -> "np.ndarray":
        d = self.n(delay)
        out = np.zeros(len(x) + d * taps, dtype=np.float32)
        for i in range(taps + 1):
            out[i * d:i * d + len(x)] += x * (feedback ** i)
        return out

    def seq(self, notes: Sequence[tuple[float, float]], kind: str = "sine",
            decay: float = 4.0, gap: float = 0.0) -> "np.ndarray":
        """Suite de notes (fréquence, durée), chacune avec sa propre enveloppe."""
        parts: list[np.ndarray] = []
        for freq, dur in notes:
            parts.append(self.osc(kind, freq, dur) * self.env(dur, 0.004, decay))
            if gap > 0.0:
                parts.append(self.silence(gap))
        return self.cat(*parts)

    def chord(self, freqs: Sequence[float], dur: float, kind: str = "sine",
              decay: float = 3.0) -> "np.ndarray":
        total = np.zeros(self.n(dur), dtype=np.float32)
        for f in freqs:
            total += self.osc(kind, f, dur)
        return total / len(freqs) * self.env(dur, 0.01, decay)

    def place(self, buf: "np.ndarray", note: "np.ndarray", start_sec: float) -> None:
        """Ajoute `note` dans `buf` à start_sec ; tronque au lieu de déborder."""
        i = int(round(start_sec * self.sr))
        if i < 0 or i >= len(buf):
            return
        seg = note[:len(buf) - i]
        buf[i:i + len(seg)] += seg

    # ---- sortie ------------------------------------------------------------
    @staticmethod
    def normalize(x: "np.ndarray", peak: float = 0.8) -> "np.ndarray":
        m = float(np.max(np.abs(x))) if len(x) else 0.0
        return x if m < 1e-9 else (x * (peak / m)).astype(np.float32)

    @staticmethod
    def fade_edges(x: "np.ndarray", sr: int, ms: float = 4.0) -> "np.ndarray":
        n = min(len(x) // 2, int(sr * ms / 1000.0))
        if n > 0:
            x = x.copy()
            x[:n] *= np.linspace(0.0, 1.0, n)
            x[-n:] *= np.linspace(1.0, 0.0, n)
        return x

    @staticmethod
    def to_pcm(left: "np.ndarray", right: "np.ndarray | None", channels: int) -> bytes:
        """Entrelace en int16 natif (format -16 du mixer)."""
        if right is None:
            right = left
        l16 = (np.clip(left, -1.0, 1.0) * 32767.0).astype(np.int16)
        r16 = (np.clip(right, -1.0, 1.0) * 32767.0).astype(np.int16)
        if channels == 1:
            return ((l16.astype(np.int32) + r16.astype(np.int32)) // 2).astype(np.int16).tobytes()
        if channels > 2:                      # carte son surround (6/8 canaux) : avant G/D seulement
            silent = np.zeros_like(l16)
            return np.column_stack((l16, r16) + (silent,) * (channels - 2)).tobytes()
        return np.column_stack((l16, r16)).tobytes()


# =============================================================================
# Effets sonores : un builder(synth, pitch) -> array par son
# =============================================================================


def _shot_pulse(s: Synth, p: float):
    return s.sweep("square", 900 * p, 320 * p, 0.07) * s.env(0.07, 0.001, 7.0)


def _shot_rail(s: Synth, p: float):
    body = s.sweep("sine", 2000 * p, 160 * p, 0.38) * s.env(0.38, 0.001, 5.0)
    crack = s.highpass(s.noise(0.06), 6) * s.env(0.06, 0.0005, 8.0)
    return s.mix(body * 0.6, crack * 0.8)


def _shot_mortar(s: Synth, p: float):
    thump = s.sweep("sine", 180 * p, 45 * p, 0.28) * s.env(0.28, 0.002, 6.0)
    puff = s.lowpass(s.noise(0.2), 24) * s.env(0.2, 0.002, 8.0)
    return s.mix(thump, puff * 1.2)


def _explosion(s: Synth, p: float, dur: float = 0.6, power: float = 1.0):
    rumble = s.lowpass(s.noise(dur), 30) * s.env(dur, 0.002, 5.0)
    boom = s.sweep("sine", 95 * p, 28 * p, dur) * s.env(dur, 0.002, 4.0)
    crack = s.highpass(s.noise(0.08), 4) * s.env(0.08, 0.0005, 7.0)
    return s.mix(rumble * 1.6 * power, boom * 0.9, crack * 0.4)


def _frost(s: Synth, p: float):
    dur = 0.35
    t = np.arange(s.n(dur), dtype=np.float64) / s.sr
    chime = (s.osc("sine", 2093 * p, dur) + 0.6 * s.osc("sine", 3136 * p, dur)
             + 0.4 * s.osc("sine", 4186 * p, dur))
    shimmer = (0.75 + 0.25 * np.sin(TAU * 18.0 * t)).astype(np.float32)
    return chime * shimmer * s.env(dur, 0.002, 5.0)


def _arc(s: Synth, p: float):
    dur = 0.2
    t = np.arange(s.n(dur), dtype=np.float64) / s.sr
    buzz = (np.sign(np.sin(TAU * 60.0 * t)) * 0.3 + 0.7).astype(np.float32)
    saw = s.sweep("saw", 1600 * p, 380 * p, dur)
    hiss = s.highpass(s.noise(dur), 5)
    return (saw * 0.5 + hiss * 0.6) * buzz * s.env(dur, 0.001, 6.0)


def _flame(s: Synth, p: float):
    return s.lowpass(s.noise(0.13), int(12 / p)) * s.env(0.13, 0.012, 4.0)


def _toxin(s: Synth, p: float):
    b1 = s.sweep("sine", 280 * p, 760 * p, 0.09) * s.env(0.09, 0.003, 4.0)
    b2 = s.sweep("sine", 360 * p, 920 * p, 0.07) * s.env(0.07, 0.003, 4.0)
    return s.mix(b1, s.delay(b2 * 0.7, 0.07))


def _build(s: Synth, p: float):
    notes = s.seq([(330 * p, 0.06), (495 * p, 0.10)], "square", 4.0)
    click = s.highpass(s.noise(0.015), 3) * s.env(0.015, 0.0005, 6.0)
    return s.mix(s.lowpass(notes, 3), click * 0.5)


def _upgrade(s: Synth, p: float):
    arp = s.seq([(523.25, 0.07), (659.25, 0.07), (783.99, 0.07), (1046.5, 0.22)], "tri", 3.0)
    return s.echo(arp, 0.09, 0.35, 2)


def _sell(s: Synth, p: float):
    return s.seq([(1200 * p, 0.05), (1800 * p, 0.12)], "sine", 4.0)


def _hit(s: Synth, p: float):
    return s.highpass(s.noise(0.02), int(4 * p) + 1) * s.env(0.02, 0.0005, 6.0)


def _death(s: Synth, p: float):
    body = s.sweep("saw", 520 * p, 90 * p, 0.2) * s.env(0.2, 0.001, 5.0)
    puff = s.lowpass(s.noise(0.15), 10) * s.env(0.15, 0.001, 7.0)
    return s.mix(s.lowpass(body, 3) * 0.7, puff * 0.6)


def _boss_death(s: Synth, p: float):
    big = _explosion(s, p, 1.4, 1.2)
    fall = s.sweep("saw", 400, 40, 1.2) * s.env(1.2, 0.002, 3.0)
    return s.mix(big, s.lowpass(fall, 6) * 0.5, s.delay(_explosion(s, 0.8, 0.9), 0.35) * 0.7)


def _leak(s: Synth, p: float):
    dur = 0.4
    t = np.arange(s.n(dur), dtype=np.float64) / s.sr
    trem = (0.6 + 0.4 * np.sign(np.sin(TAU * 25.0 * t))).astype(np.float32)
    return s.sweep("square", 220, 110, dur) * trem * s.env(dur, 0.002, 2.5)


def _wave_start(s: Synth, p: float):
    return s.lowpass(s.seq([(196, 0.14), (262, 0.14), (330, 0.30)], "saw", 2.0), 5)


def _wave_clear(s: Synth, p: float):
    return s.echo(s.seq([(523.25, 0.1), (659.25, 0.1), (783.99, 0.1), (1046.5, 0.3)],
                        "tri", 2.5), 0.12, 0.3, 2)


def _boss_warning(s: Synth, p: float):
    alarm = s.lowpass(s.seq([(440, 0.18), (330, 0.18)] * 3, "square", 1.5), 4)
    rumble = s.osc("sine", 55, len(alarm) / s.sr) * (0.6 + 0.4 * np.sign(
        np.sin(TAU * 4.0 * np.arange(len(alarm)) / s.sr))).astype(np.float32)
    return s.mix(alarm, rumble * 0.8)


def _power_airstrike(s: Synth, p: float):
    whistle = s.sweep("sine", 2200, 250, 0.7) * s.env(0.7, 0.02, 1.5)
    return s.cat(whistle * 0.5, _explosion(s, 1.0, 0.9, 1.3))


def _power_freeze(s: Synth, p: float):
    rise = s.sweep("sine", 300, 2400, 0.5) * s.swell(0.5)
    return s.cat(rise * 0.6, s.chord([1568, 2093, 3136], 0.6, "sine", 3.0))


def _power_cash(s: Synth, p: float):
    coins = s.seq([(1318.5, 0.05), (1760, 0.05), (2093, 0.14)], "tri", 3.0)
    return s.echo(coins, 0.07, 0.4, 2)


def _ui_click(s: Synth, p: float):
    return s.osc("sine", 800, 0.04) * s.env(0.04, 0.001, 6.0)


def _ui_hover(s: Synth, p: float):
    return s.osc("sine", 1200, 0.02) * s.env(0.02, 0.001, 5.0)


def _error(s: Synth, p: float):
    pulse = s.osc("square", 160, 0.07) * s.env(0.07, 0.002, 3.0)
    return s.lowpass(s.cat(pulse, s.silence(0.03), pulse), 4)


def _victory(s: Synth, p: float):
    run = s.seq([(523.25, 0.13), (659.25, 0.13), (783.99, 0.13), (1046.5, 0.13)], "tri", 2.0)
    held = s.chord([523.25, 659.25, 783.99, 1046.5], 0.9, "tri", 2.0)
    return s.echo(s.cat(run, held), 0.15, 0.3, 2)


def _defeat(s: Synth, p: float):
    notes = s.seq([(330, 0.28), (311, 0.28), (294, 0.28), (220, 0.8)], "saw", 1.4)
    return s.lowpass(notes, 6)


def _achievement(s: Synth, p: float):
    arp = s.seq([(659.25, 0.07), (880.0, 0.07), (1318.5, 0.30)], "tri", 3.0)
    shimmer = s.highpass(s.noise(0.4), 3) * s.env(0.4, 0.05, 5.0) * 0.12
    return s.mix(s.echo(arp, 0.11, 0.4, 2), shimmer)


def _pause(s: Synth, p: float):
    return s.lowpass(s.seq([(440, 0.06), (330, 0.09)], "sine", 4.0), 2)


def _resume(s: Synth, p: float):
    return s.lowpass(s.seq([(330, 0.06), (440, 0.09)], "sine", 4.0), 2)


def _heal(s: Synth, p: float):
    tone = s.sweep("sine", 520, 940, 0.24) * s.env(0.24, 0.02, 3.5)
    over = s.sweep("tri", 1040, 1880, 0.24) * s.env(0.24, 0.02, 5.0) * 0.3
    return s.mix(tone, over)


def _blink(s: Synth, p: float):
    whoosh = s.sweep("sine", 1900, 260, 0.08) * s.env(0.08, 0.001, 5.0)
    pop = s.highpass(s.noise(0.03), 3) * s.env(0.03, 0.0005, 7.0) * 0.5
    return s.mix(whoosh, s.delay(pop, 0.05))


def _shield_up(s: Synth, p: float):
    rise = s.sweep("sine", 320, 1250, 0.18) * s.env(0.18, 0.005, 2.5)
    ring = s.seq([(1480, 0.14)], "square", 5.0)
    return s.echo(s.mix(rise, s.delay(s.lowpass(ring, 3), 0.1) * 0.35), 0.08, 0.35, 2)


def _elite(s: Synth, p: float):
    growl = s.lowpass(s.sweep("saw", 170, 78, 0.36), 6) * s.env(0.36, 0.01, 2.8)
    grit = s.lowpass(s.noise(0.36), 24) * s.env(0.36, 0.01, 4.0) * 0.7
    return s.mix(growl, grit)


def _crate_open(s: Synth, p: float):
    creak = s.lowpass(s.sweep("saw", 140, 260, 0.22), 8) * s.env(0.22, 0.02, 3.0) * 0.6
    thud = np.tanh(2.0 * (s.sweep("sine", 150, 60, 0.12) * s.env(0.12, 0.001, 8.0)))
    sparkle = s.highpass(s.noise(0.25), 3) * s.env(0.25, 0.04, 4.0) * 0.18
    return s.mix(s.delay(creak, 0.0), s.delay(thud, 0.2), s.delay(sparkle, 0.24))


def _reveal_rare(s: Synth, p: float):
    arp = s.seq([(523.25, 0.06), (659.25, 0.06), (783.99, 0.06), (1046.5, 0.30)], "tri", 3.0)
    return s.echo(arp, 0.12, 0.4, 2)


def _reveal_top(s: Synth, p: float):
    notes = [(392.0, 0.07), (523.25, 0.07), (659.25, 0.07), (783.99, 0.07), (1046.5, 0.07),
             (1318.5, 0.45)]
    lead = s.seq(notes, "tri", 2.5)
    chord = s.mix(*[s.osc("sine", f, 0.9) * s.env(0.9, 0.02, 2.2) * 0.25
                    for f in (523.25, 659.25, 783.99, 1046.5)])
    shimmer = s.highpass(s.noise(0.8), 3) * s.env(0.8, 0.1, 3.0) * 0.12
    return s.mix(s.echo(lead, 0.14, 0.45, 3), s.delay(chord, 0.42), s.delay(shimmer, 0.4))


def _wave_tick(s: Synth, p: float):
    return s.osc("sine", 1000, 0.04) * s.env(0.04, 0.001, 6.0)


# id -> (builder, nombre de variantes de hauteur)
_SFX: dict[SoundId, tuple[Callable, int]] = {
    SoundId.SHOT_PULSE: (_shot_pulse, 3), SoundId.SHOT_RAIL: (_shot_rail, 2),
    SoundId.SHOT_MORTAR: (_shot_mortar, 2), SoundId.EXPLOSION: (_explosion, 3),
    SoundId.FROST: (_frost, 3), SoundId.ARC: (_arc, 3), SoundId.FLAME: (_flame, 3),
    SoundId.TOXIN: (_toxin, 3), SoundId.BUILD: (_build, 1), SoundId.UPGRADE: (_upgrade, 1),
    SoundId.SELL: (_sell, 1), SoundId.HIT: (_hit, 3), SoundId.DEATH: (_death, 3),
    SoundId.BOSS_DEATH: (_boss_death, 1), SoundId.LEAK: (_leak, 1),
    SoundId.WAVE_START: (_wave_start, 1), SoundId.WAVE_CLEAR: (_wave_clear, 1),
    SoundId.BOSS_WARNING: (_boss_warning, 1), SoundId.POWER_AIRSTRIKE: (_power_airstrike, 1),
    SoundId.POWER_FREEZE: (_power_freeze, 1), SoundId.POWER_CASH: (_power_cash, 1),
    SoundId.UI_CLICK: (_ui_click, 1), SoundId.UI_HOVER: (_ui_hover, 1), SoundId.ERROR: (_error, 1),
    SoundId.VICTORY: (_victory, 1), SoundId.DEFEAT: (_defeat, 1),
    SoundId.ACHIEVEMENT: (_achievement, 1), SoundId.PAUSE: (_pause, 1),
    SoundId.RESUME: (_resume, 1), SoundId.HEAL: (_heal, 2), SoundId.BLINK: (_blink, 2),
    SoundId.SHIELD_UP: (_shield_up, 1), SoundId.ELITE: (_elite, 1),
    SoundId.WAVE_TICK: (_wave_tick, 1), SoundId.CRATE_OPEN: (_crate_open, 1),
    SoundId.REVEAL_RARE: (_reveal_rare, 1), SoundId.REVEAL_TOP: (_reveal_top, 1),
}


def synthesize_sfx(synth: Synth, sound: SoundId, variant: int = 0) -> "np.ndarray":
    """Génère un effet (float32 normalisé). Exposé pour les tests."""
    builder, variants = _SFX[sound]
    pitch = _PITCHES[variant % len(_PITCHES)] if variants > 1 else 1.0
    return Synth.fade_edges(Synth.normalize(builder(synth, pitch), 0.8), synth.sr, 3.0)


# =============================================================================
# Musique procédurale bouclable
# =============================================================================


@dataclass(frozen=True, slots=True)
class _MusicSpec:
    bpm: float
    roots: tuple[int, ...]             # notes MIDI de la fondamentale de chaque accord
    minor: tuple[bool, ...]
    bars_per_chord: int
    pad_gain: float
    bass_gain: float
    arp_gain: float
    arp_div: int                       # notes d'arpège par temps
    arp_kind: str
    kick: bool
    hats: bool
    snare: bool
    bass_walk: bool


_MUSIC_SPECS: dict[MusicTrack, _MusicSpec] = {
    # Menu : nappes lentes et arpège doux, pas de percussions.
    MusicTrack.MENU: _MusicSpec(76, (57, 53, 48, 55), (True, False, False, False), 2,
                                0.9, 0.35, 0.35, 1, "tri", False, False, False, False),
    # Combat : pulsation régulière, arpège en croches.
    MusicTrack.BATTLE: _MusicSpec(104, (57, 53, 48, 55), (True, False, False, False), 2,
                                  0.6, 0.55, 0.30, 2, "square", True, True, False, False),
    # Boss : plus rapide, plus grave, caisse claire et basse marchante.
    MusicTrack.BOSS: _MusicSpec(132, (50, 46, 53, 48), (True, False, False, False), 2,
                                0.55, 0.7, 0.33, 2, "square", True, True, True, True),
}


def _mtof(midi: float) -> float:
    return 440.0 * 2.0 ** ((midi - 69.0) / 12.0)


def build_music(s: Synth, track: MusicTrack) -> tuple["np.ndarray", "np.ndarray"]:
    """Retourne (gauche, droite) float32 ; la durée est un nombre entier de mesures."""
    spec = _MUSIC_SPECS[track]
    beat = 60.0 / spec.bpm
    bars = spec.bars_per_chord
    chord_len = bars * 4 * beat
    buf = np.zeros(s.n(chord_len * len(spec.roots)), dtype=np.float32)
    notes: dict[tuple, "np.ndarray"] = {}          # cache des notes identiques

    def tone(kind: str, midi: float, dur: float, decay: float, lp: int) -> "np.ndarray":
        key = (kind, midi, round(dur, 4), decay, lp)
        arr = notes.get(key)
        if arr is None:
            arr = s.lowpass(s.osc(kind, _mtof(midi), dur), lp) * s.env(dur, 0.004, decay)
            notes[key] = arr
        return arr

    kick = s.sweep("sine", 130, 42, 0.2) * s.env(0.2, 0.001, 8.0)
    hat = s.highpass(s.noise(0.05), 3) * s.env(0.05, 0.0005, 7.0)
    snare = s.mix(s.highpass(s.noise(0.14), 3) * s.env(0.14, 0.001, 7.0) * 0.6,
                  s.osc("sine", 190, 0.1) * s.env(0.1, 0.001, 6.0) * 0.5)

    for ci, (root, minor) in enumerate(zip(spec.roots, spec.minor)):
        start = ci * chord_len
        iv = (0, 3, 7) if minor else (0, 4, 7)

        # Nappe : scies légèrement désaccordées, enveloppe en cloche (0 aux bords = boucle propre).
        pad = np.zeros(s.n(chord_len), dtype=np.float32)
        for k in iv:
            f = _mtof(root + k)
            pad += s.osc("saw", f * 0.997, chord_len) + s.osc("saw", f * 1.003, chord_len)
        pad = s.lowpass(pad, 36) * s.swell(chord_len) * (spec.pad_gain / 6.0)
        s.place(buf, pad, start)

        # Basse : une note par temps, quinte sur le 3e temps en mode « marchant ».
        for b in range(bars * 4):
            midi = root - 24 + (7 if spec.bass_walk and b % 4 == 2 else 0)
            s.place(buf, tone("saw", midi, beat * 0.95, 3.0, 14) * (spec.bass_gain * 0.5),
                    start + b * beat)

        # Arpège : fondamentale, tierce, quinte, octave.
        pattern = (root + 12 + iv[0], root + 12 + iv[1], root + 12 + iv[2], root + 24)
        step = beat / spec.arp_div
        lp = 6 if spec.arp_kind == "square" else 3
        for j in range(bars * 4 * spec.arp_div):
            midi = pattern[j % 4]
            s.place(buf, tone(spec.arp_kind, midi, step * 0.9, 7.0, lp) * (spec.arp_gain * 0.4),
                    start + j * step)

    total_beats = int(round(len(spec.roots) * bars * 4))
    for b in range(total_beats):
        t0 = b * beat
        if spec.kick:
            s.place(buf, kick * 0.8, t0)
        if spec.hats:
            s.place(buf, hat * 0.18, t0 + beat * 0.5)
        if spec.snare and b % 4 in (1, 3):
            s.place(buf, snare * 0.35, t0)

    buf = Synth.normalize(buf, 0.8)
    d = s.n(0.011)                                  # léger élargissement stéréo (effet Haas)
    left = buf * 0.9 + np.roll(buf, d) * 0.2
    right = buf * 0.9 + np.roll(buf, -d) * 0.2
    return (Synth.fade_edges(left, s.sr, 5.0), Synth.fade_edges(right, s.sr, 5.0))


# =============================================================================
# Musique « breakcore » procédurale (style par défaut)
# =============================================================================


@dataclass(frozen=True, slots=True)
class _BreakSpec:
    bpm: float
    roots: tuple[int, ...]        # fondamentale (MIDI) de chaque phrase de 4 mesures
    minor: tuple[bool, ...]
    density: float                # 0..1 : densité des coups de batterie et de l'arpège
    pad: float                    # niveau de la nappe
    bass: float                   # niveau de la basse « reese »
    lead: float                   # niveau de l'arpège
    rolls: bool                   # roulements de caisse claire en fin de phrase
    drive: float                  # saturation douce finale
    seed: int
    bell: bool = False            # arpège en clochettes (Noël) au lieu des scies


_BREAK_SPECS: dict[MusicTrack, _BreakSpec] = {
    # Événements : même moteur, autre tempo / gamme / timbre.
    MusicTrack.EVENT_HALLOWEEN: _BreakSpec(148, (45, 44, 41, 40), (True, True, True, True),
                                           0.50, 0.60, 0.50, 0.55, False, 1.8, 51),
    MusicTrack.EVENT_CHRISTMAS: _BreakSpec(132, (48, 45, 41, 43), (False, False, False, False),
                                           0.45, 0.55, 0.40, 0.65, False, 1.3, 61, True),
    MusicTrack.EVENT_SUMMER: _BreakSpec(124, (45, 41, 48, 43), (False, False, False, False),
                                        0.70, 0.35, 0.60, 0.55, False, 1.6, 71),
    # Menu : tempo plus posé, batterie clairsemée, nappe présente.
    MusicTrack.MENU: _BreakSpec(160, (45, 41, 48, 43), (True, False, False, False),
                                0.55, 0.55, 0.45, 0.50, False, 1.6, 11),
    # Combat : amen-break haché, basse saturée, arpège nerveux.
    MusicTrack.BATTLE: _BreakSpec(178, (45, 41, 48, 43), (True, False, False, False),
                                  0.85, 0.20, 0.70, 0.45, True, 2.3, 23),
    # Boss : encore plus rapide, plus sombre, roulements et saturation maximale.
    MusicTrack.BOSS: _BreakSpec(196, (40, 36, 43, 38), (True, False, False, False),
                                1.00, 0.0, 0.85, 0.40, True, 3.2, 37),
}


def _wrap_tail(x: "np.ndarray", total: int) -> "np.ndarray":
    """Replie la queue (écho, résonance) au début : la boucle reste continue."""
    out = x[:total].copy()
    tail = x[total:]
    if len(tail):
        out[:len(tail)] += tail[:total]
    return out


def build_breakcore(s: Synth, track: MusicTrack) -> tuple["np.ndarray", "np.ndarray"]:
    """16 mesures bouclables (4 phrases de 4 mesures), entièrement synthétisées.

    Batterie type amen-break (kick/caisse claire/charley + notes fantômes), roulements
    accélérés en fin de phrase, basse « reese » saturée, arpège avec écho pointé,
    montée de bruit et bégaiement (glitch) sur les fins de phrase.
    """
    sp = _BREAK_SPECS[track]
    rng = random.Random(sp.seed)
    beat = 60.0 / sp.bpm
    step = beat / 4.0
    bar = beat * 4.0
    bars = 16
    total = s.n(bar * bars)
    notes: dict[tuple, "np.ndarray"] = {}

    def cached(key: tuple, make: Callable[[], "np.ndarray"]) -> "np.ndarray":
        arr = notes.get(key)
        if arr is None:
            arr = make()
            notes[key] = arr
        return arr

    # ---- sons de batterie (rendus une fois) ---------------------------------
    kick = np.tanh(2.2 * (s.sweep("sine", 170, 44, 0.17) * s.env(0.17, 0.0005, 9.0)))
    kick = s.mix(kick, s.highpass(s.noise(0.006), 2) * 0.3)
    snare = s.mix(s.highpass(s.noise(0.15), 2) * s.env(0.15, 0.0008, 6.5) * 0.85,
                  s.sweep("sine", 250, 170, 0.09) * s.env(0.09, 0.0005, 6.0) * 0.6)
    snare = np.tanh(1.8 * snare)
    ghost = snare[:s.n(0.07)] * 0.28
    roll_hit = snare[:s.n(0.05)] * 0.55
    hat = s.highpass(s.noise(0.04), 3) * s.env(0.04, 0.0004, 8.0)
    open_hat = s.highpass(s.noise(0.15), 3) * s.env(0.15, 0.001, 4.0)

    drums = np.zeros(total, dtype=np.float32)
    bass = np.zeros(total, dtype=np.float32)
    lead = np.zeros(total, dtype=np.float32)
    pad = np.zeros(total, dtype=np.float32)

    dens = sp.density
    for bi in range(bars):
        t0 = bi * bar
        chord = bi // 4
        root = sp.roots[chord]
        iv = (0, 3, 7) if sp.minor[chord] else (0, 4, 7)
        fill_bar = (bi % 4) == 3

        # Kick : base 0 et 10, variantes selon la densité.
        kicks = {0, 10}
        if rng.random() < dens * 0.7:
            kicks.add(rng.choice((3, 6, 7, 14)))
        if rng.random() < dens * 0.35:
            kicks.add(rng.choice((2, 13, 15)))
        # Caisse claire : temps 2 et 4, notes fantômes entre les deux.
        snares = {4, 12}
        ghosts = [g for g in (7, 9, 11, 14, 15) if rng.random() < 0.45 * dens]
        if fill_bar and sp.rolls:
            kicks -= {12, 13, 14, 15}
            snares = {4}
            ghosts = []
        for k in kicks:
            s.place(drums, kick * 0.95, t0 + k * step)
        for k in snares:
            s.place(drums, snare * 0.9, t0 + k * step)
        for g in ghosts:
            s.place(drums, ghost, t0 + g * step)
        for k in range(16):
            if k % 2 == 0:
                s.place(drums, hat * 0.30, t0 + k * step)
            elif rng.random() < 0.55 * dens:
                s.place(drums, hat * 0.16, t0 + k * step)
        if rng.random() < 0.35 * dens:
            s.place(drums, open_hat * 0.22, t0 + 14 * step)
        # Roulement accéléré sur les deux derniers temps de la phrase.
        if fill_bar and sp.rolls:
            t = t0 + 2 * beat
            n_hits = 24
            for i in range(n_hits):
                gap = beat / (8.0 if i < 8 else 16.0)
                s.place(drums, roll_hit * (0.35 + 0.65 * i / n_hits), t)
                t += gap

        # Basse « reese » : deux scies désaccordées, saturées, gate rythmique.
        gate = rng.choice(((0, 3, 6, 8, 11), (0, 2, 4, 6, 8, 10, 12, 14), (0, 6, 10, 12),
                           (0, 3, 6, 10, 13)))
        for k in gate:
            off = rng.choice((0, 0, 0, 7, 12, -12 + 12))
            midi = root - 12 + off
            dur = step * 2.0 * 0.92
            tone = cached(("bass", midi, round(dur, 4)), lambda m=midi, d=dur: np.tanh(
                2.6 * s.lowpass(s.osc("saw", _mtof(m) * 0.994, d) + s.osc("saw", _mtof(m) * 1.006, d)
                                + 0.7 * s.osc("sine", _mtof(m) / 2.0, d), 7)) * s.env(d, 0.003, 2.4))
            s.place(bass, tone, t0 + k * step)

        # Arpège (corps de la mélodie) : une note par double-croche, tirage selon la densité.
        pattern = (root + 24 + iv[0], root + 24 + iv[1], root + 24 + iv[2], root + 36,
                   root + 31 + iv[1] - 3, root + 24 + iv[2])
        for k in range(16):
            if rng.random() > 0.35 + 0.5 * dens:
                continue
            midi = pattern[(k + bi) % len(pattern)]
            dur = step * 0.85
            if sp.bell:                                         # clochettes
                tone = cached(("bell", midi, round(dur, 4)), lambda m=midi, d=dur: (
                    s.osc("sine", _mtof(m), d) + 0.5 * s.osc("sine", _mtof(m) * 2.0, d)
                    + 0.25 * s.osc("sine", _mtof(m) * 3.01, d)) * s.env(d, 0.001, 9.0))
            else:
                tone = cached(("lead", midi, round(dur, 4)), lambda m=midi, d=dur: s.lowpass(
                    s.osc("saw", _mtof(m), d) + s.osc("square", _mtof(m) * 1.004, d) * 0.6, 4)
                    * s.env(d, 0.002, 6.0))
            s.place(lead, tone, t0 + k * step)

        # Nappe (menu surtout) : accord tenu, enveloppe en cloche.
        if sp.pad > 0.0 and bi % 4 == 0:
            dur = bar * 4.0
            acc = np.zeros(s.n(dur), dtype=np.float32)
            for k in iv:
                f = _mtof(root + 12 + k)
                acc += s.osc("saw", f * 0.997, dur) + s.osc("saw", f * 1.003, dur)
            s.place(pad, s.lowpass(acc, 30) * s.swell(dur) * (sp.pad / 6.0), t0)

    lead = _wrap_tail(s.echo(lead, step * 3.0, 0.42, 2), total)

    # Montée de bruit sur la dernière mesure de chaque demi-boucle.
    riser = s.highpass(s.noise(bar), 3) * np.linspace(0.0, 1.0, s.n(bar), dtype=np.float32) ** 2
    for bi in (7, 15):
        s.place(drums, riser * 0.22, bi * bar)

    mix = drums * 0.95 + bass * (0.55 * sp.bass) + lead * (0.32 * sp.lead) + pad
    mix = Synth.normalize(mix, 1.0)
    mix = (np.tanh(mix * sp.drive) / math.tanh(sp.drive)).astype(np.float32)

    # Bégaiement : la dernière croche de certaines phrases est répétée en tranches fines.
    for bi in (3, 7, 11, 15):
        if rng.random() < 0.8 * dens + 0.1:
            a = int((bi * bar + 3 * beat) * s.sr)
            sl = mix[a:a + s.n(step)].copy()
            if len(sl):
                reps = int(beat * s.sr // len(sl))
                seg = np.tile(sl, reps)[:s.n(beat)]
                mix[a:a + len(seg)] = seg

    mix = Synth.normalize(mix, 0.8)
    d = s.n(0.009)                                  # élargissement stéréo (effet Haas)
    left = mix * 0.9 + np.roll(lead, d) * 0.12
    right = mix * 0.9 + np.roll(lead, -d) * 0.12
    left = Synth.normalize(left, 0.8)
    right = Synth.normalize(right, 0.8)
    return (Synth.fade_edges(left, s.sr, 5.0), Synth.fade_edges(right, s.sr, 5.0))


def render_music(sample_rate: int, track: MusicTrack, style: str) -> tuple["np.ndarray", "np.ndarray"]:
    """Rend une piste complète (thread de fond ou test) avec sa propre instance de Synth."""
    synth = Synth(sample_rate, seed=7)
    if style == "classic" and track in BASE_TRACKS:
        return build_music(synth, track)
    return build_breakcore(synth, track)


# =============================================================================
# Gestionnaire
# =============================================================================


def _mixer_init(frequency: int = 44100, channels: int = 2, buffer: int = 512) -> None:
    """Ouvre le mixer en 16 bits : `allowedchanges=0` interdit au pilote de changer le format
    (sinon certaines cartes son ouvrent 8 canaux et le son est coupé)."""
    try:
        pygame.mixer.init(frequency=frequency, size=-16, channels=channels, buffer=buffer,
                          allowedchanges=0)
    except TypeError:                                          # pygame très ancien
        pygame.mixer.init(frequency=frequency, size=-16, channels=channels, buffer=buffer)


def _clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else hi if v > hi else v


# =============================================================================
# Musiques du joueur (dossier Music/) : lecture en flux, ordre aléatoire
# =============================================================================

_AUDIO_EXT = (".ogg", ".mp3", ".wav", ".flac")
# Sous-dossiers reconnus pour chaque usage. Les fichiers posés à la racine de Music/ servent
# pour le menu ET le combat ; le boss se rabat sur le combat s'il n'a pas de dossier propre.
_MUSIC_FOLDERS: dict[MusicTrack, tuple[str, ...]] = {
    MusicTrack.MENU: ("menu",),
    MusicTrack.BATTLE: ("battle", "game", "ingame", "combat"),
    MusicTrack.BOSS: ("boss",),
}


class MusicLibrary:
    """Recense les fichiers audio du joueur et fournit un ordre de lecture aléatoire."""

    def __init__(self, dirs: Sequence[Path | str] = (), rng: random.Random | None = None) -> None:
        self.dirs = [Path(d) for d in dirs]
        self._rng = rng if rng is not None else random.Random()
        self._files: dict[MusicTrack, list[Path]] = {t: [] for t in MusicTrack}
        self._bag: dict[MusicTrack, list[Path]] = {t: [] for t in MusicTrack}
        self.rescan()

    @staticmethod
    def _audio_files(folder: Path) -> list[Path]:
        try:
            return sorted(f for f in folder.iterdir()
                          if f.is_file() and f.suffix.lower() in _AUDIO_EXT)
        except OSError:
            return []

    def rescan(self) -> None:
        loose: list[Path] = []
        per: dict[MusicTrack, list[Path]] = {t: [] for t in MusicTrack}
        for root in self.dirs:
            loose += self._audio_files(root)
            for track, names in _MUSIC_FOLDERS.items():
                for name in names:
                    per[track] += self._audio_files(root / name)
        self._files[MusicTrack.MENU] = per[MusicTrack.MENU] + loose
        self._files[MusicTrack.BATTLE] = per[MusicTrack.BATTLE] + loose
        self._files[MusicTrack.BOSS] = per[MusicTrack.BOSS] or list(self._files[MusicTrack.BATTLE])
        self._bag = {t: [] for t in MusicTrack}

    def has(self, track: MusicTrack) -> bool:
        return bool(self._files[track])

    def count(self, track: MusicTrack) -> int:
        return len(self._files[track])

    def drop(self, path: Path) -> None:
        """Retire un fichier illisible de toutes les listes."""
        for t in MusicTrack:
            self._files[t] = [f for f in self._files[t] if f != path]
            self._bag[t] = [f for f in self._bag[t] if f != path]

    def next(self, track: MusicTrack, avoid: Path | None = None) -> Path | None:
        """Prochain fichier : tirage sans remise, jamais deux fois de suite le même."""
        files = self._files[track]
        if not files:
            return None
        bag = self._bag[track]
        if not bag:
            bag = list(files)
            self._rng.shuffle(bag)
            if len(bag) > 1 and bag[-1] == avoid:
                bag[0], bag[-1] = bag[-1], bag[0]
            self._bag[track] = bag
        return bag.pop()


class AudioManager:
    """API utilisée par game.py / towers.py / ui.py. Silencieux et sûr si l'audio est indisponible."""

    def __init__(self, master: float = cfg.AUDIO["master"], sfx: float = cfg.AUDIO["sfx"],
                 music: float = cfg.AUDIO["music"], seed: int | None = None) -> None:
        self.enabled = False
        self.error: str | None = None
        self.master = _clamp(master, 0.0, 1.0)
        self.sfx = _clamp(sfx, 0.0, 1.0)
        self.music = _clamp(music, 0.0, 1.0)
        self._rng = random.Random(seed)
        self._synth: Synth | None = None
        self._channels = 2
        self._sounds: dict[SoundId, list[pygame.mixer.Sound]] = {}
        self._music_cache: dict[tuple[str, MusicTrack], pygame.mixer.Sound] = {}
        # Style des musiques synthétisées : "breakcore" (défaut) ou "classic" (ancien style).
        self.music_style = "breakcore"
        self.failed_sounds: list[str] = []           # effets dont la synthèse a échoué (journalisés)
        self.library = MusicLibrary()                # musiques du joueur (voir set_music_dirs)
        self._ext_active = False                     # une musique du joueur joue (flux)
        self._ext_leaving = False                    # fondu sortant en cours
        self._ext_mul = 1.0
        self._ext_fade = 1.0
        self._ext_path: Path | None = None
        self._music_channels: list[pygame.mixer.Channel] = []
        self._music_idx = 0
        self._track: MusicTrack | None = None
        self._last_play: dict[SoundId, float] = {}
        self._duck = 1.0
        self._duck_target = 1.0

    # ---- initialisation ----------------------------------------------------
    def init(self) -> bool:
        """Initialise le mixer et génère tous les effets. Retourne enabled."""
        if np is None:
            self.error = "numpy not found: audio disabled."
            return False
        try:
            info = pygame.mixer.get_init()
            if info is None or info[1] != -16 or info[2] not in (1, 2):
                # Pilote qui impose 6/8 canaux ou un autre format : on force le stéréo 16 bits
                # (SDL convertit vers la sortie réelle grâce à allowedchanges=0).
                if info is not None:
                    diagnostics.log.warning("audio : format du pilote %s -> réouverture en stéréo", info)
                    pygame.mixer.quit()
                _mixer_init(44100, 2, 512)
            info = pygame.mixer.get_init()
        except pygame.error as exc:
            self.error = f"Audio unavailable: {exc}"
            return False
        if info is None:
            self.error = "Mixer not initialized."
            return False
        freq, fmt, channels = info
        if fmt != -16:
            self.error = f"Unsupported audio format (format={fmt}, channels={channels})."
            return False
        try:
            self._synth = Synth(freq)
            self._channels = channels
            pygame.mixer.set_num_channels(_NUM_CHANNELS)
            pygame.mixer.set_reserved(_RESERVED_CHANNELS)
            self._music_channels = [pygame.mixer.Channel(i) for i in range(_RESERVED_CHANNELS)]
            self._build_sfx()
        except Exception as exc:                                # noqa: BLE001 - jamais silencieux
            diagnostics.log.exception("audio : initialisation impossible")
            self.error = f"Audio initialization failed: {type(exc).__name__}: {exc}"
            self._sounds.clear()
            return False
        if not self._sounds:
            self.error = "Audio initialization failed: no sound effect could be built."
            return False
        self.enabled = True
        diagnostics.log.info("audio : %d Hz, %d canaux, %d effets (numpy %s)%s", freq, channels,
                             len(self._sounds), np.__version__,
                             f", ECHECS : {', '.join(self.failed_sounds)}" if self.failed_sounds else "")
        return True

    def _make_sound(self, left: "np.ndarray", right: "np.ndarray | None" = None) -> pygame.mixer.Sound:
        return pygame.mixer.Sound(buffer=Synth.to_pcm(left, right, self._channels))

    def _build_sfx(self) -> None:
        assert self._synth is not None
        for sound, (_, variants) in _SFX.items():
            try:
                self._sounds[sound] = [
                    self._make_sound(synthesize_sfx(self._synth, sound, v)) for v in range(variants)]
            except Exception:                                   # noqa: BLE001 - un effet ne coupe pas tout
                diagnostics.log.exception("effet sonore %s : synthèse impossible", sound.value)
                self.failed_sounds.append(sound.value)

    def preload_music(self, tracks: Sequence[MusicTrack] = BASE_TRACKS) -> None:
        """À appeler pendant un écran de chargement : évite un à-coup au premier changement."""
        if self.enabled:
            for track in tracks:
                if not self.library.has(track):
                    self._get_music(track)

    def _get_music(self, track: MusicTrack) -> pygame.mixer.Sound:
        """Piste synthétisée (≈ 0,2 s de calcul). Repli sur l'ancien style en cas d'échec."""
        style = self.music_style
        sound = self._music_cache.get((style, track))
        if sound is None:
            assert self._synth is not None
            try:
                left, right = render_music(self._synth.sr, track, style)
            except Exception:                                   # noqa: BLE001 - consigné
                diagnostics.log.exception("musique %s/%s : synthèse impossible", style, track)
                if style == "classic":
                    raise
                self.music_style = style = "classic"
                left, right = render_music(self._synth.sr, track, style)
            sound = self._make_sound(left, right)
            self._music_cache[(style, track)] = sound
        return sound

    # ---- musiques du joueur ------------------------------------------------
    def set_music_dirs(self, dirs: Sequence[Path | str]) -> None:
        """Dossiers `Music/` à explorer ; recense les fichiers et le consigne dans le journal."""
        self.library = MusicLibrary(dirs, random.Random(self._rng.random()))
        diagnostics.log.info(
            "musiques du joueur : menu=%d combat=%d boss=%d (dossiers : %s)",
            self.library.count(MusicTrack.MENU), self.library.count(MusicTrack.BATTLE),
            self.library.count(MusicTrack.BOSS), ", ".join(str(d) for d in self.library.dirs))

    def _play_external(self, track: MusicTrack, fade_ms: int) -> bool:
        """Lance le prochain fichier du joueur ; False si aucun n'est lisible."""
        while self.library.has(track):
            path = self.library.next(track, self._ext_path)
            if path is None:
                break
            try:
                pygame.mixer.music.load(str(path))
                self._ext_mul = 1.0
                pygame.mixer.music.set_volume(self.master * self.music * self._duck)
                pygame.mixer.music.play(fade_ms=max(0, fade_ms))
            except pygame.error as exc:
                diagnostics.log.error("musique illisible, ignorée : %s (%s)", path, exc)
                self.library.drop(path)
                continue
            self._ext_path = path
            self._ext_active = True
            self._ext_leaving = False
            diagnostics.log.info("musique : %s", path.name)
            return True
        return False

    def _leave_external(self, fade_ms: int) -> None:
        """Fondu sortant de la musique du joueur (sans bloquer : rampe pilotée par update())."""
        if self._ext_active:
            self._ext_active = False
            self._ext_leaving = True
            self._ext_fade = max(0.05, fade_ms / 1000.0)

    # ---- volumes -----------------------------------------------------------
    def set_volumes(self, master: float | None = None, sfx: float | None = None,
                    music: float | None = None) -> None:
        if master is not None:
            self.master = _clamp(master, 0.0, 1.0)
        if sfx is not None:
            self.sfx = _clamp(sfx, 0.0, 1.0)
        if music is not None:
            self.music = _clamp(music, 0.0, 1.0)
        self._apply_music_volume()

    def apply_settings(self, settings: object) -> None:
        """Accepte un save.Settings (master_volume, sfx_volume, music_volume)."""
        self.set_volumes(getattr(settings, "master_volume", None),
                         getattr(settings, "sfx_volume", None),
                         getattr(settings, "music_volume", None))

    def _apply_music_volume(self) -> None:
        if self.enabled and self._music_channels:
            vol = self.master * self.music * self._duck
            for ch in self._music_channels:
                ch.set_volume(vol)
            if self._ext_active or self._ext_leaving:
                pygame.mixer.music.set_volume(vol * self._ext_mul)

    def duck_music(self, amount: float) -> None:
        """Baisse la musique (1 = normal, 0.35 = en pause) ; la transition est lissée par update()."""
        self._duck_target = _clamp(amount, 0.0, 1.0)

    def update(self, dt: float) -> None:
        if not self.enabled:
            return
        if self._ext_leaving:                                   # fondu sortant du flux du joueur
            self._ext_mul -= dt / self._ext_fade
            if self._ext_mul <= 0.0:
                pygame.mixer.music.stop()
                self._ext_leaving = False
                self._ext_mul = 1.0
            else:
                self._apply_music_volume()
        elif self._ext_active and self._track is not None and not pygame.mixer.music.get_busy():
            if not self._play_external(self._track, 800):       # fin du morceau : suivant
                self._ext_active = False                        # plus aucun fichier lisible
                self._start_synth(self._track, 800)
        if self._duck == self._duck_target:
            return
        step = 4.0 * dt
        if abs(self._duck_target - self._duck) <= step:
            self._duck = self._duck_target
        else:
            self._duck += step if self._duck_target > self._duck else -step
        self._apply_music_volume()

    # ---- effets sonores ----------------------------------------------------
    @staticmethod
    def pan_from_x(x: float) -> float:
        """x logique (0..MAP_W) -> panoramique -0.6..0.6."""
        half = cfg.MAP_W / 2.0
        return _clamp((x - half) / half, -1.0, 1.0) * _PAN_LIMIT

    def play(self, sound: SoundId, volume: float = 1.0, x: float | None = None) -> None:
        if not self.enabled:
            return
        variants = self._sounds.get(sound)
        if not variants:
            return
        now = time.perf_counter()
        if now - self._last_play.get(sound, -1e9) < _COOLDOWN.get(sound, 0.0):
            return
        snd = variants[0] if len(variants) == 1 else variants[self._rng.randrange(len(variants))]
        if sound in _IMPORTANT:
            ch = pygame.mixer.find_channel(True)
            if ch is not None:
                ch.play(snd)
        else:
            ch = snd.play()
        if ch is None:                              # polyphonie saturée : on abandonne ce son
            return
        self._last_play[sound] = now
        vol = _clamp(volume, 0.0, 1.0) * self.master * self.sfx * _GAIN.get(sound, 0.7)
        left = right = vol
        if x is not None:
            pan = self.pan_from_x(x)
            left, right = vol * min(1.0, 1.0 - pan), vol * min(1.0, 1.0 + pan)
        ch.set_volume(left, right)

    def play_tower_shot(self, kind: TowerKind, x: float | None = None) -> None:
        sound = TOWER_SHOT_SOUND.get(kind)
        if sound is not None:
            self.play(sound, 1.0, x)

    # ---- musique -----------------------------------------------------------
    @property
    def current_track(self) -> MusicTrack | None:
        return self._track

    def play_music(self, track: MusicTrack | None, fade_ms: int = 1200) -> None:
        """Fondu enchaîné vers `track` (None = fondu vers le silence). Sans effet si déjà en cours."""
        if not self.enabled or track == self._track:
            return
        self._music_channels[self._music_idx].fadeout(fade_ms)
        self._track = track
        if track is None:
            self._leave_external(fade_ms)
            return
        if self._play_external(track, fade_ms):                 # les fichiers du joueur d'abord
            return
        self._leave_external(fade_ms)
        self._start_synth(track, fade_ms)

    def _start_synth(self, track: MusicTrack, fade_ms: int) -> None:
        try:
            sound = self._get_music(track)
        except Exception:                                       # noqa: BLE001 - consigné, jeu continue
            diagnostics.log.exception("musique %s : impossible de la générer", track)
            return
        self._music_idx = 1 - self._music_idx
        new = self._music_channels[self._music_idx]
        new.set_volume(self.master * self.music * self._duck)
        new.play(sound, loops=-1, fade_ms=fade_ms)

    def stop_all(self) -> None:
        if self.enabled:
            pygame.mixer.stop()
            pygame.mixer.music.stop()
            self._ext_active = self._ext_leaving = False
            self._track = None

    def shutdown(self) -> None:
        self.stop_all()
        self.enabled = False
