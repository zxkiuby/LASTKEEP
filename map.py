"""map.py - Grille, géométrie des 10 niveaux, cheminement et flow field.

Rôle : transformer les définitions d'équilibrage (config.LEVEL_MODS) en une grille
jouable (25 x 18 tuiles de 40 px) et fournir tout ce dont les ennemis, les tours
et l'interface ont besoin :

    - placement / retrait de tours (avec règle anti-blocage du niveau Labyrinth),
    - itinéraires explicites (chemins prédéfinis, embranchements, entrées multiples),
    - flow field (BFS) pour le niveau « maze building » où le joueur crée le chemin,
    - rendu : couche statique pré-rendue (une seule Surface) + marqueurs dynamiques.

Aucune dépendance à game.py : ce module est testable seul.
"""
from __future__ import annotations

import math
import random
from collections import deque
from dataclasses import dataclass
from enum import IntEnum
from typing import Iterable, Iterator, Sequence

import pygame

import config as cfg
import scenery
from particles import mix_color

# =============================================================================
# Constantes de grille
# =============================================================================

COLS: int = cfg.GRID_COLS
ROWS: int = cfg.GRID_ROWS
TILE: int = cfg.TILE
MAP_W: int = cfg.MAP_W
MAP_H: int = cfg.MAP_H

Cell = tuple[int, int]
Point = tuple[float, float]


class Tile(IntEnum):
    """Nature d'une case. `WALKABLE` = les unités terrestres peuvent y passer."""
    GROUND = 0     # sol décoratif, jamais constructible ni franchissable
    WALL = 1       # décor bloquant
    BUILD = 2      # emplacement libre : accueille une tour
    PATH = 3       # chemin : interdit aux tours
    SPAWN = 4      # point d'entrée des ennemis
    BASE = 5       # objectif à défendre


WALKABLE: frozenset[Tile] = frozenset({Tile.BUILD, Tile.PATH, Tile.SPAWN, Tile.BASE})
_CELL_NEIGHBORS4: tuple[tuple[int, int], ...] = ((1, 0), (-1, 0), (0, 1), (0, -1))


def cell_index(cx: int, cy: int) -> int:
    return cy * COLS + cx


def in_bounds(cx: int, cy: int) -> bool:
    return 0 <= cx < COLS and 0 <= cy < ROWS


def cell_center(cx: int, cy: int) -> Point:
    return (cx * TILE + TILE * 0.5, cy * TILE + TILE * 0.5)


def pixel_to_cell(x: float, y: float) -> Cell:
    return (int(x // TILE), int(y // TILE))


def neighbors4(cx: int, cy: int) -> Iterator[Cell]:
    for dx, dy in _CELL_NEIGHBORS4:
        nx, ny = cx + dx, cy + dy
        if in_bounds(nx, ny):
            yield nx, ny


# =============================================================================
# Définitions de niveaux
# =============================================================================


@dataclass(frozen=True, slots=True)
class Route:
    """Un itinéraire terrestre : suite de coins (coordonnées de cases), axe-alignés."""
    entry: int
    waypoints: tuple[Cell, ...]


@dataclass(frozen=True, slots=True)
class LevelDef:
    level_id: int
    name: str
    subtitle: str
    maze: bool
    spawns: tuple[Cell, ...]
    base: Cell
    routes: tuple[Route, ...]
    slots: tuple[Cell, ...] | None = None     # None = tout le sol intérieur est constructible
    walls: tuple[Cell, ...] = ()              # décor bloquant supplémentaire


def _rt(entry: int, *wp: Cell) -> Route:
    return Route(entry, tuple(wp))


LEVEL_DEFS: tuple[LevelDef, ...] = (
    # --- 1. Genesis : un long serpentin, beaucoup de place pour apprendre. ---
    LevelDef(
        1, "Genesis", "A single path. Learn the basics.", False,
        spawns=((0, 8),), base=(24, 8),
        routes=(_rt(0, (0, 8), (5, 8), (5, 2), (12, 2), (12, 15), (19, 15), (19, 8), (24, 8)),),
    ),
    # --- 2. Fork : le chemin se divise en deux, il faut couvrir les deux branches. ---
    LevelDef(
        2, "Fork", "The path splits: do not protect just one branch.", False,
        spawns=((0, 3),), base=(24, 14),
        routes=(
            _rt(0, (0, 3), (7, 3), (7, 8), (14, 8), (14, 14), (24, 14)),
            _rt(0, (0, 3), (7, 3), (7, 12), (14, 12), (14, 14), (24, 14)),
        ),
    ),
    # --- 3. Triad : trois entrées qui convergent vers la base. ---
    LevelDef(
        3, "Triad", "Three entrances converge on the base.", False,
        spawns=((7, 0), (0, 10), (17, 0)), base=(24, 16),
        routes=(
            _rt(0, (7, 0), (7, 6), (21, 6), (21, 16), (24, 16)),
            _rt(1, (0, 10), (10, 10), (10, 16), (24, 16)),
            _rt(2, (17, 0), (17, 13), (24, 13), (24, 16)),
        ),
    ),
    # --- 4. Scarcity : long chemin, mais 14 emplacements seulement. ---
    LevelDef(
        4, "Scarcity", "Only 14 slots: every tower counts.", False,
        spawns=((0, 1),), base=(24, 16),
        routes=(_rt(0, (0, 1), (4, 1), (4, 6), (9, 6), (9, 1), (14, 1),
                      (14, 6), (20, 6), (20, 16), (24, 16)),),
        slots=((1, 2), (2, 2), (3, 2),
               (5, 2), (5, 3), (5, 4), (5, 5),
               (7, 7), (8, 7),
               (10, 2), (10, 3),
               (15, 2), (15, 3),
               (21, 7)),
    ),
    # --- 5. Labyrinth : le joueur construit le chemin, les volants l'ignorent. ---
    LevelDef(
        5, "Labyrinth", "Build your own path. Flyers ignore it.", True,
        spawns=((0, 8),), base=(24, 8),
        routes=(),
        walls=((6, 4), (6, 5), (6, 13), (6, 14),
               (12, 8), (12, 9), (12, 10),
               (18, 4), (18, 5), (18, 13), (18, 14)),
    ),
    # --- 6. Crossroads : deux routes qui s'échangent, un carrefour à tenir. ---
    LevelDef(
        6, "Crossroads", "Two roads cross: cover the intersection.", False,
        spawns=((0, 4), (0, 13)), base=(24, 8),
        routes=(
            _rt(0, (0, 4), (6, 4), (6, 13), (18, 13), (18, 8), (24, 8)),
            _rt(1, (0, 13), (6, 13), (6, 4), (18, 4), (18, 8), (24, 8)),
        ),
    ),
    # --- 7. Coil : un unique serpentin très long, le temps de trajet paie. ---
    LevelDef(
        7, "Coil", "A long winding path: travel time is your ally.", False,
        spawns=((0, 1),), base=(24, 16),
        routes=(_rt(0, (0, 1), (22, 1), (22, 4), (2, 4), (2, 7), (22, 7),
                      (22, 10), (2, 10), (2, 13), (22, 13), (22, 16), (24, 16)),),
    ),
    # --- 8. Citadel : deuxième labyrinthe, remparts dispersés. ---
    LevelDef(
        8, "Citadel", "Second maze: carve your path between the walls.", True,
        spawns=((0, 1),), base=(24, 16),
        routes=(),
        walls=((5, 3), (5, 4), (5, 5), (5, 6),
               (10, 2), (10, 3), (10, 4),
               (10, 12), (10, 13), (10, 14),
               (15, 7), (15, 8), (15, 9), (15, 10),
               (20, 3), (20, 4), (20, 5),
               (20, 12), (20, 13), (20, 14)),
    ),
    # --- 9. Meridian : quatre voies venues des quatre bords vers une base centrale. ---
    LevelDef(
        9, "Meridian", "Four entrances, one central base: hold all four lanes.", False,
        spawns=((0, 8), (24, 8), (12, 0), (12, 17)), base=(12, 8),
        routes=(
            _rt(0, (0, 8), (4, 8), (4, 12), (8, 12), (8, 8), (12, 8)),
            _rt(1, (24, 8), (20, 8), (20, 12), (16, 12), (16, 8), (12, 8)),
            _rt(2, (12, 0), (12, 3), (8, 3), (8, 6), (12, 6), (12, 8)),
            _rt(3, (12, 17), (12, 14), (16, 14), (16, 11), (12, 11), (12, 8)),
        ),
        walls=((2, 2), (3, 2), (3, 3),
               (21, 2), (22, 2), (21, 3),
               (2, 15), (3, 15), (3, 14),
               (21, 15), (22, 15), (21, 14)),
    ),
    # --- 10. Vault : serpentin serre, peu d'emplacements mais chacun couvre deux voies. ---
    LevelDef(
        10, "Vault", "Tight corridors: one good spot covers several passages.", False,
        spawns=((0, 1),), base=(24, 16),
        routes=(_rt(0, (0, 1), (22, 1), (22, 3), (2, 3), (2, 5), (22, 5), (22, 7),
                      (2, 7), (2, 9), (22, 9), (22, 11), (2, 11), (2, 13), (22, 13),
                      (22, 16), (24, 16)),),
        slots=((5, 2), (11, 2), (17, 2),
               (5, 4), (11, 4), (17, 4),
               (5, 6), (11, 6), (17, 6),
               (5, 8), (11, 8), (17, 8),
               (5, 10), (11, 10), (17, 10),
               (5, 12), (11, 12), (17, 12)),
    ),
)
LEVEL_COUNT: int = len(LEVEL_DEFS)
LEVEL_BY_ID: dict[int, LevelDef] = {d.level_id: d for d in LEVEL_DEFS}


# =============================================================================
# Construction de la grille
# =============================================================================


def _blank_grid() -> list[list[Tile]]:
    """Grille vide entourée de murs : le cadre de tous les niveaux."""
    g = [[Tile.GROUND] * COLS for _ in range(ROWS)]
    for x in range(COLS):
        g[0][x] = Tile.WALL
        g[ROWS - 1][x] = Tile.WALL
    for y in range(ROWS):
        g[y][0] = Tile.WALL
        g[y][COLS - 1] = Tile.WALL
    return g


def _fill_interior(g: list[list[Tile]], tile: Tile) -> None:
    for y in range(1, ROWS - 1):
        row = g[y]
        for x in range(1, COLS - 1):
            row[x] = tile


def _mark_segment(g: list[list[Tile]], a: Cell, b: Cell, tile: Tile) -> None:
    """Marque les cases entre deux coins axe-alignés (inclus). Un coin diagonal est
    décomposé en L, ce qui évite tout trou dans le tracé."""
    (x0, y0), (x1, y1) = a, b
    if y0 == y1:
        lo, hi = (x0, x1) if x0 <= x1 else (x1, x0)
        for x in range(lo, hi + 1):
            g[y0][x] = tile
    elif x0 == x1:
        lo, hi = (y0, y1) if y0 <= y1 else (y1, y0)
        for y in range(lo, hi + 1):
            g[y][x0] = tile
    else:
        _mark_segment(g, a, (x1, y0), tile)
        _mark_segment(g, (x1, y0), b, tile)


@dataclass(slots=True)
class LevelData:
    level_id: int
    name: str
    subtitle: str
    maze: bool
    grid: list[list[Tile]]
    routes: tuple[Route, ...]
    spawns: tuple[Cell, ...]
    base: Cell
    slots: tuple[Cell, ...]           # cases constructibles
    route_pixels: tuple[tuple[Point, ...], ...]


def build_level(level_id: int) -> LevelData:
    """Assemble la grille d'un niveau à partir de sa définition."""
    d = LEVEL_BY_ID[level_id]
    g = _blank_grid()

    if d.slots is None:
        _fill_interior(g, Tile.BUILD)          # sol libre partout (dont le Labyrinth)
    for route in d.routes:
        for a, b in zip(route.waypoints, route.waypoints[1:]):
            _mark_segment(g, a, b, Tile.PATH)
    if d.slots is not None:                    # cas « emplacements limités »
        for cx, cy in d.slots:
            if in_bounds(cx, cy):
                g[cy][cx] = Tile.BUILD
    for cx, cy in d.walls:
        if in_bounds(cx, cy):
            g[cy][cx] = Tile.WALL
    for cx, cy in d.spawns:
        g[cy][cx] = Tile.SPAWN
    g[d.base[1]][d.base[0]] = Tile.BASE

    slots = tuple((x, y) for y in range(ROWS) for x in range(COLS)
                  if g[y][x] == Tile.BUILD)
    route_pixels = tuple(
        tuple(cell_center(cx, cy) for cx, cy in route.waypoints) for route in d.routes
    )
    return LevelData(d.level_id, d.name, d.subtitle, d.maze, g, d.routes,
                     d.spawns, d.base, slots, route_pixels)


# =============================================================================
# Flow field (BFS) pour le niveau Labyrinth
# =============================================================================


def compute_dist(grid: list[list[Tile]], base: Cell, blocked: Iterable[Cell]) -> list[int]:
    """Distance en cases (parcours 4-directions) jusqu'à la base. -1 = inaccessible.
    `blocked` : cases BUILD occupées par une tour (donc infranchissables)."""
    blocked_set = set(blocked)
    dist = [-1] * (COLS * ROWS)
    bx, by = base
    dist[cell_index(bx, by)] = 0
    q: deque[Cell] = deque(((bx, by),))
    while q:
        cx, cy = q.popleft()
        d = dist[cell_index(cx, cy)]
        for nx, ny in neighbors4(cx, cy):
            i = cell_index(nx, ny)
            if dist[i] != -1:
                continue
            if grid[ny][nx] not in WALKABLE:
                continue
            if (nx, ny) in blocked_set:
                continue
            dist[i] = d + 1
            q.append((nx, ny))
    return dist


# =============================================================================
# GameMap : objet runtime
# =============================================================================


class GameMap:
    """Instance jouable d'un niveau : état des occupations + rendu."""

    __slots__ = ("data", "grid", "occupied", "_dist", "_static", "hover", "last_block_msg",
                 "biome")

    def __init__(self, level_id: int) -> None:
        self.data: LevelData = build_level(level_id)
        self.biome: cfg.BiomeDef = cfg.biome_for_level(level_id)
        self.grid: list[list[Tile]] = self.data.grid
        self.occupied: set[Cell] = set()        # tours posées (toutes cases confondues)
        self._dist: list[int] | None = None
        self._static: pygame.Surface | None = None
        self.hover: Cell | None = None
        self.last_block_msg: str = ""
        self._recompute()

    # ---- état de la grille -------------------------------------------------
    @property
    def level_id(self) -> int:
        return self.data.level_id

    @property
    def is_maze(self) -> bool:
        return self.data.maze

    @property
    def base_cell(self) -> Cell:
        return self.data.base

    @property
    def base_pixel(self) -> Point:
        return cell_center(*self.data.base)

    @property
    def spawn_pixels(self) -> tuple[Point, ...]:
        return tuple(cell_center(cx, cy) for cx, cy in self.data.spawns)

    @property
    def slots(self) -> tuple[Cell, ...]:
        return self.data.slots

    def tile(self, cx: int, cy: int) -> Tile:
        if not in_bounds(cx, cy):
            return Tile.WALL
        return self.grid[cy][cx]

    def tile_at_pixel(self, x: float, y: float) -> Tile:
        cx, cy = pixel_to_cell(x, y)
        return self.tile(cx, cy)

    def _recompute(self) -> None:
        self._dist = compute_dist(self.grid, self.data.base, self.occupied)

    # ---- placement ---------------------------------------------------------
    def is_free_slot(self, cx: int, cy: int) -> bool:
        return in_bounds(cx, cy) and self.grid[cy][cx] == Tile.BUILD \
            and (cx, cy) not in self.occupied

    def can_place(self, cx: int, cy: int) -> tuple[bool, str]:
        """Autorise le placement ? (règle du Labyrinth : ne jamais bloquer la base.)"""
        if not in_bounds(cx, cy):
            return False, "Out of bounds"
        if self.grid[cy][cx] != Tile.BUILD:
            return False, "Invalid spot"
        if (cx, cy) in self.occupied:
            return False, "Tile already occupied"
        if self.data.maze:
            trial = compute_dist(self.grid, self.data.base, self.occupied | {(cx, cy)})
            for sx, sy in self.data.spawns:
                if trial[cell_index(sx, sy)] < 0:
                    return False, "Would block the path!"
        return True, ""

    def place(self, cx: int, cy: int) -> bool:
        ok, msg = self.can_place(cx, cy)
        if not ok:
            self.last_block_msg = msg
            return False
        self.occupied.add((cx, cy))
        if self.data.maze:
            self._recompute()
        return True

    def remove(self, cx: int, cy: int) -> bool:
        if (cx, cy) in self.occupied:
            self.occupied.discard((cx, cy))
            if self.data.maze:
                self._recompute()
            return True
        return False

    # ---- cheminement -------------------------------------------------------
    def routes_for_entry(self, entry: int) -> tuple[int, ...]:
        """Indices des itinéraires partant d'une entrée donnée."""
        return tuple(i for i, r in enumerate(self.data.routes) if r.entry == entry)

    def route_pixels(self, route_index: int) -> tuple[Point, ...]:
        return self.data.route_pixels[route_index]

    def maze_route(self, entry: int = 0) -> tuple[Point, ...]:
        """Trace le chemin actuel (suivi du gradient) depuis une entrée. Utilisé pour
        l'affichage dynamique et le débogage du niveau Labyrinth."""
        if self._dist is None:
            return ()
        cx, cy = self.data.spawns[entry]
        bx, by = self.data.base
        pts: list[Point] = [cell_center(cx, cy)]
        seen: set[Cell] = {(cx, cy)}
        for _ in range(COLS * ROWS):
            if (cx, cy) == (bx, by):
                break
            nxt = self._best_neighbor(cx, cy)
            if nxt is None or nxt in seen:
                break
            seen.add(nxt)
            cx, cy = nxt
            pts.append(cell_center(cx, cy))
        return tuple(pts)

    def _best_neighbor(self, cx: int, cy: int) -> Cell | None:
        assert self._dist is not None
        current = self._dist[cell_index(cx, cy)]
        if current <= 0:
            return None
        best: Cell | None = None
        best_d = current
        for nx, ny in neighbors4(cx, cy):
            if self.grid[ny][nx] not in WALKABLE:
                continue
            d = self._dist[cell_index(nx, ny)]
            if 0 <= d < best_d:
                best_d = d
                best = (nx, ny)
        return best

    def maze_direction(self, x: float, y: float) -> Point | None:
        """Vecteur unitaire vers la base pour un ennemi terrestre en (x, y) du labyrinthe.
        None si arrivé (ou chemin indisponible)."""
        if self._dist is None:
            return None
        cx, cy = pixel_to_cell(x, y)
        if not in_bounds(cx, cy):
            return None
        if self._dist[cell_index(cx, cy)] <= 0:
            return None
        nxt = self._best_neighbor(cx, cy)
        if nxt is None:
            return None
        tx, ty = cell_center(*nxt)
        vx, vy = tx - x, ty - y
        length = math.hypot(vx, vy)
        if length < 1e-4:
            return (0.0, 0.0)
        return (vx / length, vy / length)

    # ---- rendu -------------------------------------------------------------
    def _render_static(self) -> pygame.Surface:
        """Compose le terrain du champ de bataille selon le biome du niveau.

        Rendu mat, sans halo : sol texturé, accessoires sur le cadre, remparts en pierre,
        route, puis portails d'entrée et donjon. Calculé une seule fois par partie.
        """
        surf = pygame.Surface((MAP_W, MAP_H))
        bio = self.biome
        seed = self.data.level_id

        # 1. Sol et détails propres au biome.
        scenery.paint_ground(surf, self.grid, bio, seed, TILE,
                             tint=cfg.COL["accent"] if self.data.maze else None)
        grass = bio.ground

        # 2. Remparts intérieurs (blocs de pierre).
        for y in range(1, ROWS - 1):
            row = self.grid[y]
            for x in range(1, COLS - 1):
                t = row[x]
                if t == Tile.WALL:
                    scenery.paint_wall_block(surf, x * TILE, y * TILE, TILE, bio)

        # 3. Quadrillage discret (aide au placement, sans concurrencer le décor).
        grid_col = mix_color(grass, (0, 0, 0), 0.22)
        for x in range(1, COLS):
            pygame.draw.line(surf, grid_col, (x * TILE, 0), (x * TILE, MAP_H))
        for y in range(1, ROWS):
            pygame.draw.line(surf, grid_col, (0, y * TILE), (MAP_W, y * TILE))

        # 4. Route (niveaux à tracé fixe uniquement).
        if not self.data.maze:
            lane = TILE - 10
            road, road_dark, edge = bio.road, bio.road_dark, bio.road_edge
            for pts in self.data.route_pixels:
                pts_i = [(int(p[0]), int(p[1])) for p in pts]
                pygame.draw.lines(surf, road_dark, False, pts_i, lane + 4)
                for px, py in pts_i:
                    pygame.draw.circle(surf, road_dark, (px, py), lane // 2 + 2)
                pygame.draw.lines(surf, road, False, pts_i, lane)
                for px, py in pts_i:
                    pygame.draw.circle(surf, road, (px, py), lane // 2)
            # Accotement clair des deux côtés : la route se lit d'un seul regard.
            for pts in self.data.route_pixels:
                for a, b in zip(pts, pts[1:]):
                    dx, dy = b[0] - a[0], b[1] - a[1]
                    length = math.hypot(dx, dy) or 1.0
                    nx, ny = -dy / length, dx / length
                    for s_ in (-1, 1):
                        o = (nx * lane * 0.5 * s_, ny * lane * 0.5 * s_)
                        pygame.draw.line(surf, edge,
                                         (a[0] + o[0], a[1] + o[1]),
                                         (b[0] + o[0], b[1] + o[1]), 2)

        # 5. Cadre : accessoires du biome sur les cases de bordure, puis liseré de pierre.
        scenery.paint_border(surf, self.grid, bio, seed, TILE)
        pygame.draw.rect(surf, bio.wall_shadow, (0, 0, MAP_W, MAP_H), 4)
        pygame.draw.rect(surf, bio.wall, (0, 0, MAP_W, MAP_H), 2)

        # 6. Portails d'entrée et donjon.
        self._draw_spawns(surf)
        self._draw_base(surf)
        return surf

    def _draw_spawns(self, surf: pygame.Surface) -> None:
        for cx, cy in self.data.spawns:
            px, py = cell_center(cx, cy)
            dx = 1 if cx <= 1 else (-1 if cx >= COLS - 2 else 0)
            dy = 0 if dx else (1 if cy <= 1 else (-1 if cy >= ROWS - 2 else 0))
            scenery.paint_portal(surf, int(px), int(py), dx, dy)

    def _draw_base(self, surf: pygame.Surface) -> None:
        px, py = cell_center(*self.data.base)
        scenery.paint_keep(surf, int(px), int(py))

    def static_surface(self) -> pygame.Surface:
        if self._static is None:
            self._static = self._render_static()
        return self._static

    def draw(self, surface: pygame.Surface, hover: Cell | None = None,
             build_mode: bool = False) -> None:
        """Blit la couche statique puis les marqueurs dynamiques (emplacements, survol)."""
        surface.blit(self.static_surface(), (0, 0))

        # Labyrinth : le tracé dépend des tours, on le redessine chaque frame.
        if self.data.maze:
            route = self.maze_route(0)
            if len(route) >= 2:
                self._draw_maze_route(surface, route)

        # Marqueurs des emplacements libres.
        # Marqueur lisible sur sol clair (neige) comme sur sol sombre.
        g = self.biome.ground
        slot_used = (34, 40, 56) if (0.30 * g[0] + 0.59 * g[1] + 0.11 * g[2]) > 95 \
            else cfg.COL["slot"]
        for cx, cy in self.data.slots:
            if (cx, cy) in self.occupied:
                continue
            px, py = cell_center(cx, cy)
            r = 5
            pygame.draw.polygon(surface, slot_used,
                                [(px, py - r), (px + r, py), (px, py + r), (px - r, py)], 1)

        # Surbrillance de la case survolée.
        if hover is not None and (build_mode or self.data.maze) and in_bounds(*hover):
            self._draw_hover(surface, hover, build_mode)

    def _draw_maze_route(self, surface: pygame.Surface, route: tuple[Point, ...]) -> None:
        lane = TILE - 12
        pts_i = [(int(p[0]), int(p[1])) for p in route]
        road, edge = self.biome.road, self.biome.road_edge
        overlay = pygame.Surface((MAP_W, MAP_H), pygame.SRCALPHA)
        pygame.draw.lines(overlay, (*self.biome.road_dark, 160), False, pts_i, lane + 4)
        for px, py in pts_i:
            pygame.draw.circle(overlay, (*self.biome.road_dark, 160), (px, py), lane // 2 + 2)
        pygame.draw.lines(overlay, (*road, 170), False, pts_i, lane)
        for px, py in pts_i:
            pygame.draw.circle(overlay, (*road, 170), (px, py), lane // 2)
        surface.blit(overlay, (0, 0))
        for a, b in zip(route, route[1:]):
            pygame.draw.line(surface, edge, a, b, 1)

    def _draw_hover(self, surface: pygame.Surface, cell: Cell, build_mode: bool) -> None:
        cx, cy = cell
        px, py = cell_center(cx, cy)
        ok, _ = self.can_place(cx, cy) if build_mode else (True, "")
        col = cfg.COL["good"] if ok else cfg.COL["bad"]
        pygame.draw.rect(surface, col, (cx * TILE + 2, cy * TILE + 2, TILE - 4, TILE - 4), 2)
        if not ok:
            d = 9
            pygame.draw.line(surface, cfg.COL["bad"], (px - d, py - d), (px + d, py + d), 3)
            pygame.draw.line(surface, cfg.COL["bad"], (px + d, py - d), (px - d, py + d), 3)
