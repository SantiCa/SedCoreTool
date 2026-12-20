"""Spatial map interpolation on Lambert azimuthal equal-area (LAEA) coordinates.

Public function of slice (d). Wraps ``kernels/maps.py::interpolate_grid`` for DataFrame, mapping, or tuple point inputs.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from numbers import Real

import numpy as np
import pandas as pd

from .kernels.maps import (
    INTERP_METHODS,
    MAX_CELLS,
    MAX_NX,
    MAX_NY,
    RBF_KINDS,
    VARIOGRAM_MODELS,
)
from .kernels.maps import (
    interpolate_grid as _kernel_interpolate_grid,
)


def _choice(value, name: str, choices: Sequence[str]) -> str:
    if not isinstance(value, str):
        raise TypeError(f"{name} must be a str, not {type(value).__name__}")
    if value not in choices:
        raise ValueError(f"unknown {name} {value!r}; expected one of {', '.join(repr(c) for c in choices)}")
    return value


def _real_number(value, name: str, *, allow_nan: bool = False) -> float:
    if isinstance(value, (bool, np.bool_)) or not isinstance(value, Real):
        raise TypeError(f"{name} must be a real number, not {type(value).__name__}")
    try:
        out = float(value)
    except OverflowError:
        raise ValueError(f"{name} overflows float64") from None
    if not allow_nan and not math.isfinite(out):
        raise ValueError(f"{name} must be finite")
    return out


def _int_value(value, name: str) -> int:
    if type(value) is not int:
        raise TypeError(f"{name} must be an int, not {type(value).__name__}")
    return value


def _bool_value(value, name: str) -> bool:
    if type(value) is not bool:
        raise TypeError(f"{name} must be True or False, not {type(value).__name__}")
    return value


def _df_float_column(series: pd.Series, name: str) -> np.ndarray:
    dtype = series.dtype
    if pd.api.types.is_bool_dtype(dtype) or pd.api.types.is_complex_dtype(dtype):
        raise TypeError(f"points[{name!r}] must be real numeric, not {dtype}")
    if pd.api.types.is_numeric_dtype(dtype):
        return series.to_numpy(dtype="float64", na_value=np.nan, copy=True)
    out = np.empty(len(series), dtype=np.float64)
    for i, cell in enumerate(series):
        if cell is None or (isinstance(cell, float) and math.isnan(cell)) or pd.isna(cell):
            out[i] = math.nan
        else:
            out[i] = _real_number(cell, f"points[{name!r}]", allow_nan=True)
    return out


def _parse_points(points) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    if isinstance(points, pd.DataFrame):
        for col in ("lat", "lon", "value"):
            if col not in points.columns:
                raise ValueError(f"points DataFrame is missing required column {col!r}")
        return (
            _df_float_column(points["lat"], "lat"),
            _df_float_column(points["lon"], "lon"),
            _df_float_column(points["value"], "value"),
        )

    if isinstance(points, (str, bytes, Mapping)) or not isinstance(points, Sequence):
        raise TypeError(f"points must be a DataFrame or sequence of points, not {type(points).__name__}")

    n = len(points)
    lat = np.empty(n, dtype=np.float64)
    lon = np.empty(n, dtype=np.float64)
    val = np.empty(n, dtype=np.float64)
    for i, item in enumerate(points):
        if isinstance(item, Mapping):
            for key in ("lat", "lon", "value"):
                if key not in item:
                    raise ValueError(f"each point mapping must contain {key!r}")
            raw_lat, raw_lon, raw_val = item["lat"], item["lon"], item["value"]
        elif isinstance(item, Sequence) and not isinstance(item, (str, bytes)):
            if len(item) != 3:
                raise ValueError("each point sequence must have length 3: (lat, lon, value)")
            raw_lat, raw_lon, raw_val = item[0], item[1], item[2]
        else:
            raise TypeError(f"each point must be a mapping or (lat, lon, value) sequence, not {type(item).__name__}")

        for idx_arr, raw_v, field_name in ((lat, raw_lat, "lat"), (lon, raw_lon, "lon"), (val, raw_val, "value")):
            if raw_v is None or (isinstance(raw_v, float) and math.isnan(raw_v)):
                idx_arr[i] = math.nan
            else:
                idx_arr[i] = _real_number(raw_v, f"point.{field_name}", allow_nan=True)
    return lat, lon, val


def interpolate_grid(
    points,
    bbox,
    nx: int,
    ny: int,
    *,
    method: str = "idw",
    power: float = 2.0,
    radius: float = 0.0,
    neighbours: int = 0,
    rbf: str = "multiquadric",
    shape: float = 200.0,
    smooth: float = 0.0,
    variogram: str = "spherical",
    auto_vario: bool = True,
    nugget: float = 0.0,
    sill: float = 1.0,
    range: float = 500.0,
    hull: bool = True,
) -> tuple[np.ndarray, dict]:
    """Interpolate scattered ``(lat, lon, value)`` points onto an ``(ny, nx)`` grid over ``bbox = (x0, y0, x1, y1)``.

    Returns ``(grid_2d, info)`` where ``grid_2d`` has shape ``(ny, nx)`` and dtype ``float64`` with ``NaN`` outside the
    valid domain or convex hull.
    """
    lat, lon, val = _parse_points(points)

    if isinstance(bbox, (str, bytes, Mapping)) or not isinstance(bbox, Sequence):
        raise TypeError(f"bbox must be a sequence of 4 numbers, not {type(bbox).__name__}")
    if len(bbox) != 4:
        raise ValueError("bbox must have length 4: (x0, y0, x1, y1)")
    x0 = _real_number(bbox[0], "bbox[0]")
    y0 = _real_number(bbox[1], "bbox[1]")
    x1 = _real_number(bbox[2], "bbox[2]")
    y1 = _real_number(bbox[3], "bbox[3]")
    if x0 < -360.0 or x1 > 360.0:
        raise ValueError("bbox longitudes must be in [-360, 360]")
    if y0 < -90.0 or y1 > 90.0:
        raise ValueError("bbox latitudes must be in [-90, 90]")
    if x1 <= x0 or y1 <= y0:
        raise ValueError("bbox must satisfy x1 > x0 and y1 > y0")

    nx_i = _int_value(nx, "nx")
    ny_i = _int_value(ny, "ny")
    if nx_i < 1 or nx_i > MAX_NX:
        raise ValueError(f"nx must be between 1 and {MAX_NX}")
    if ny_i < 1 or ny_i > MAX_NY:
        raise ValueError(f"ny must be between 1 and {MAX_NY}")
    if nx_i * ny_i > MAX_CELLS:
        raise ValueError(f"nx * ny must be <= {MAX_CELLS}")

    method = _choice(method, "method", INTERP_METHODS)
    rbf = _choice(rbf, "rbf", RBF_KINDS)
    variogram = _choice(variogram, "variogram", VARIOGRAM_MODELS)

    power_f = _real_number(power, "power")
    if power_f <= 0.0:
        raise ValueError("power must be > 0")
    radius_f = _real_number(radius, "radius")
    if radius_f < 0.0:
        raise ValueError("radius must be >= 0")
    neighbours_i = _int_value(neighbours, "neighbours")
    if neighbours_i < 0:
        raise ValueError("neighbours must be >= 0")
    shape_f = _real_number(shape, "shape")
    if shape_f <= 0.0:
        raise ValueError("shape must be > 0")
    smooth_f = _real_number(smooth, "smooth")
    if smooth_f < 0.0:
        raise ValueError("smooth must be >= 0")
    auto_vario_b = _bool_value(auto_vario, "auto_vario")
    nugget_f = _real_number(nugget, "nugget")
    if nugget_f < 0.0:
        raise ValueError("nugget must be >= 0")
    sill_f = _real_number(sill, "sill")
    if sill_f < 0.0:
        raise ValueError("sill must be >= 0")
    range_f = _real_number(range, "range")
    if range_f <= 0.0:
        raise ValueError("range must be > 0")
    hull_b = _bool_value(hull, "hull")

    values_1d, valid_1d, info = _kernel_interpolate_grid(
        lat,
        lon,
        val,
        (x0, y0, x1, y1),
        nx_i,
        ny_i,
        method=method,
        power=power_f,
        radius=radius_f,
        neighbours=neighbours_i,
        rbf=rbf,
        shape=shape_f,
        smooth=smooth_f,
        variogram_model=variogram,
        auto_vario=auto_vario_b,
        nugget=nugget_f,
        sill=sill_f,
        range_=range_f,
        hull=hull_b,
    )
    grid_2d = np.where(valid_1d == 1, values_1d, np.nan).astype(np.float64, copy=False).reshape((ny_i, nx_i))
    return grid_2d, info
