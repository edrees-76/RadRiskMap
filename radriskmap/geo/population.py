"""Population estimates around a point, from WorldPop 2025 (100 m, constrained).

The bundled ``libya_pop_2025.npz`` (built by ``data/build_population.py``) keeps only the populated cells of the
WorldPop raster (row, column, people per cell) and its georeference: cell
(r, c) spans lon x0 + c*res .. x0 + (c+1)*res and lat y0 - (r+1)*res .. y0 - r*res.

Source: WorldPop (www.worldpop.org), Global2 release R2025A, Libya 2025 constrained
population at 100 m, CC BY 4.0.
"""

from __future__ import annotations

import math
from functools import lru_cache
from pathlib import Path

import numpy as np

DATA = Path(__file__).with_name("data") / "libya_pop_2025.npz"
M_PER_DEG = 111_320.0
SUB = 5  # sub-samples per cell side for partial overlap with the circle


class PopulationGrid:
    def __init__(self, path: Path = DATA):
        d = np.load(path)
        self.rows, self.cols, self.vals = d["rows"], d["cols"], d["vals"].astype(np.float64)
        self.x0, self.y0, self.res = float(d["x0"]), float(d["y0"]), float(d["res"])
        self.total = float(self.vals.sum())
        # rows come out of np.nonzero sorted, which the range search relies on
        assert np.all(np.diff(self.rows) >= 0)

    def within(self, lat: float, lon: float, radius_m: float) -> float:
        """Estimated number of people within ``radius_m`` of the point."""
        if radius_m <= 0:
            return 0.0
        dlat = radius_m / M_PER_DEG
        dlon = radius_m / (M_PER_DEG * max(math.cos(math.radians(lat)), 1e-6))
        r_lo = int(math.floor((self.y0 - (lat + dlat)) / self.res))
        r_hi = int(math.floor((self.y0 - (lat - dlat)) / self.res))
        c_lo = int(math.floor((lon - dlon - self.x0) / self.res))
        c_hi = int(math.floor((lon + dlon - self.x0) / self.res))
        # searched in the array's own type: a plain Python list would make numpy convert all
        # 2.6 million rows on every call (12 ms instead of 0.02 ms)
        lim = np.iinfo(self.rows.dtype)
        bounds = np.clip([r_lo, r_hi + 1], lim.min, lim.max).astype(self.rows.dtype)
        i0, i1 = np.searchsorted(self.rows, bounds)
        rows, cols, vals = self.rows[i0:i1], self.cols[i0:i1], self.vals[i0:i1]
        sel = (cols >= c_lo) & (cols <= c_hi)
        if not sel.any():
            return 0.0
        rows, cols, vals = rows[sel], cols[sel], vals[sel]
        # fraction of each cell inside the circle, from SUB x SUB sample points
        off = (np.arange(SUB) + 0.5) / SUB
        cell_lat = self.y0 - (rows[:, None, None] + off[None, :, None]) * self.res
        cell_lon = self.x0 + (cols[:, None, None] + off[None, None, :]) * self.res
        dy = (cell_lat - lat) * M_PER_DEG
        dx = (cell_lon - lon) * M_PER_DEG * math.cos(math.radians(lat))
        frac = ((dx * dx + dy * dy) <= radius_m * radius_m).mean(axis=(1, 2))
        return float((vals * frac).sum())

    def density_grid(self, block: int) -> tuple[np.ndarray, float, float, float]:
        """People per (block x block) cells as a dense array, plus its georeference."""
        nr = int(self.rows.max()) // block + 1
        nc = int(self.cols.max()) // block + 1
        grid = np.zeros((nr, nc))
        np.add.at(grid, (self.rows // block, self.cols // block), self.vals)
        return grid, self.x0, self.y0, self.res * block


@lru_cache(maxsize=1)
def grid() -> PopulationGrid:
    return PopulationGrid()


def population_within(lat: float, lon: float, radius_m: float) -> float:
    return grid().within(lat, lon, radius_m)


SETTING_THRESHOLDS = ((5000, "urban"), (1000, "suburban"), (50, "rural"))


def suggested_setting(lat: float, lon: float) -> tuple[str, float]:
    """Surroundings class suggested from the population within 1 km."""
    pop = population_within(lat, lon, 1000)
    for lower, name in SETTING_THRESHOLDS:
        if pop >= lower:
            return name, pop
    return "remote", pop
