"""Road paths for the map: split into tiles, with less detail the farther the map is zoomed out.

The whole network (~200 000 vertices) takes ~0.4 s to draw. Drawn as tiles, only the ones in view
are painted, and each level of detail drops the bends smaller than about half a pixel. Only the
drawing is simplified: distances and routes use the full network (``geo.roads``).
"""
from __future__ import annotations

from typing import NamedTuple

import numpy as np
from PySide6.QtCore import QByteArray, QDataStream
from PySide6.QtGui import QPainterPath


class Detail(NamedTuple):
    max_scale: float  # used below this scale (scene px per metre)
    snap_m: float     # vertices are moved to a grid of this size; 0 keeps them as they are
    tile_m: float


DETAILS = (Detail(0.0015, 300, 1e9), Detail(0.004, 125, 100_000), Detail(0.012, 40, 50_000),
           Detail(0.04, 12, 50_000), Detail(float("inf"), 0, 25_000))


def detail_for(scale: float) -> int:
    """Index in DETAILS of the level to show at this scale."""
    return next(i for i, d in enumerate(DETAILS) if scale < d.max_scale)


def to_path(move: np.ndarray, x: np.ndarray, y: np.ndarray) -> QPainterPath:
    """Path through the points; ``move`` marks those that start a new line.

    Read from Qt's own stream format, ~50 times faster than one lineTo() call per point.
    """
    points = np.empty(len(x), dtype=[("type", ">i4"), ("x", ">f8"), ("y", ">f8")])
    points["type"] = np.where(move, 0, 1)  # QPainterPath.MoveToElement / LineToElement
    points["x"], points["y"] = x, y
    count = np.array([len(x)], ">i4")
    last_start_and_fill = np.array([np.flatnonzero(move)[-1], 0], ">i4")
    path = QPainterPath()
    QDataStream(QByteArray(count.tobytes() + points.tobytes() + last_start_and_fill.tobytes())) >> path
    return path


def tiles(x: np.ndarray, y: np.ndarray, edge_start: np.ndarray, edge_class: np.ndarray,
          detail: Detail) -> list[tuple[int, QPainterPath]]:
    """(road class, path) per tile and class. A road belongs to the tile its first point is in.

    Snapping, instead of leaving out short roads, keeps the lines joined at the junctions.
    """
    start = np.asarray(edge_start)
    edge = np.repeat(np.arange(len(start)), np.diff(np.append(start, len(x))))
    first = np.zeros(len(x), bool)
    first[start] = True
    tile_x = np.floor(x[start] / detail.tile_m).astype(int)[edge]
    tile_y = np.floor(y[start] / detail.tile_m).astype(int)[edge]
    road_class = np.asarray(edge_class)[edge]
    if detail.snap_m:
        x, y = np.round(x / detail.snap_m) * detail.snap_m, np.round(y / detail.snap_m) * detail.snap_m

    order = np.lexsort((tile_y, tile_x, road_class))  # stable: the points of a road stay in order
    x, y, first, tile_x, tile_y, road_class = (a[order] for a in (x, y, first, tile_x, tile_y, road_class))
    new_tile = np.ones(len(x), bool)
    new_tile[1:] = (np.diff(road_class) != 0) | (np.diff(tile_x) != 0) | (np.diff(tile_y) != 0)
    repeated = np.zeros(len(x), bool)
    repeated[1:] = (np.diff(x) == 0) & (np.diff(y) == 0)
    move = new_tile | (first & ~repeated)  # a road starting where the last one ended continues its line
    keep = new_tile | ~repeated
    x, y, move, new_tile, road_class = (a[keep] for a in (x, y, move, new_tile, road_class))

    bounds = np.append(np.flatnonzero(new_tile), len(x))
    built = []
    for a, b in zip(bounds[:-1], bounds[1:], strict=True):
        # A road shrunk to one point starts a line that has no second point. Such starts must go:
        # Qt never makes them itself and its line drawing reads outside the path (it crashed).
        used = ~move[a:b]
        used[:-1] |= ~move[a + 1:b]
        if used.any():
            built.append((int(road_class[a]), to_path(move[a:b][used], x[a:b][used], y[a:b][used])))
    return built
