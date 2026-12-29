"""Build libya_pop_<year>.npz from a WorldPop constrained 100 m GeoTIFF.

    python radriskmap/geo/data/build_population.py WORLDPOP_TIF YEAR

WORLDPOP_TIF: e.g. lby_pop_2025_CN_100m_R2025A_v1.tif (WorldPop Global2 R2025A, CC BY 4.0),
https://data.worldpop.org/GIS/Population/Global_2015_2030/R2025A/2025/LBY/v1/100m/constrained/

Only the populated cells are kept (row, column, people) with the georeference of the upper-left
corner (x0, y0) and the cell size (res); see geo/population.py.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import tifffile


def build(tif: Path) -> dict:
    with tifffile.TiffFile(tif) as t:
        page = t.pages[0]
        a = page.asarray()
        scale = page.tags["ModelPixelScaleTag"].value
        tie = page.tags["ModelTiepointTag"].value
        nodata = page.tags.get("GDAL_NODATA")
    assert abs(scale[0] - scale[1]) < 1e-12, scale
    a = a.astype(np.float32)
    bad = ~np.isfinite(a) | (a < 0)
    if nodata is not None:
        bad |= a == float(nodata.value.strip("\x00"))
    a[bad] = 0
    rows, cols = np.nonzero(a > 0)
    return {
        "rows": rows.astype(np.int32),
        "cols": cols.astype(np.int32),
        "vals": a[rows, cols],
        "x0": np.float64(tie[3] - tie[0] * scale[0]),
        "y0": np.float64(tie[4] + tie[1] * scale[1]),
        "res": np.float64(scale[0]),
        "shape": np.array(a.shape, np.int64),
    }


if __name__ == "__main__":
    data = build(Path(sys.argv[1]))
    out = Path(__file__).with_name(f"libya_pop_{sys.argv[2]}.npz")
    np.savez_compressed(out, **data)
    print(
        f"{len(data['vals'])} populated cells, total {data['vals'].sum():,.0f} people, "
        f"x0={data['x0']} y0={data['y0']} res={data['res']} -> {out} ({out.stat().st_size // 1024} KB)"
    )
