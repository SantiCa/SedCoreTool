"""Engine method ``multiproxy.map_grid/1``: spatial gridding on LAEA coordinates."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..kernels.maps import (
    INTERP_METHODS,
    MAX_CELLS,
    MAX_NX,
    MAX_NY,
    MAX_POINTS,
    RBF_KINDS,
    VARIOGRAM_MODELS,
    MapLimitError,
    interpolate_grid,
)
from .errors import Cancelled
from .validation import boolean, fail, integer, number, record, table

NAME = "multiproxy.map_grid/1"
INPUT_NAMES = ("settings", "points", "points_values", "points_valid")

_SETTINGS_FIELDS = (
    "version",
    "bbox",
    "nx",
    "ny",
    "method",
    "power",
    "radius",
    "neighbours",
    "rbf",
    "shape",
    "smooth",
    "variogram",
    "auto_vario",
    "nugget",
    "sill",
    "range",
    "hull",
)


@dataclass(frozen=True)
class Snapshot:
    lat: np.ndarray
    lon: np.ndarray
    value: np.ndarray
    bbox: tuple[float, float, float, float]
    nx: int
    ny: int
    method: str
    power: float
    radius: float
    neighbours: int
    rbf: str
    shape: float
    smooth: float
    variogram: str
    auto_vario: bool
    nugget: float
    sill: float
    range_: float
    hull: bool


@dataclass
class Result:
    dimensions: dict
    columns: dict
    tables: dict
    summary: dict


def parse(inputs: dict, *, hashes: dict | None = None, memo: dict | None = None, derived: dict | None = None) -> Snapshot:
    """Validate ``inputs`` for ``multiproxy.map_grid/1`` and return a ``Snapshot``."""
    if not isinstance(inputs, dict) or set(inputs) != set(INPUT_NAMES):
        fail("INVALID_REQUEST", "inputs")

    raw = inputs["settings"]
    record(raw, _SETTINGS_FIELDS, "settings")
    if type(raw["version"]) is not int or raw["version"] != 1:
        fail("UNSUPPORTED_INPUT", "settings")

    raw_bbox = raw["bbox"]
    if not isinstance(raw_bbox, list) or len(raw_bbox) != 4:
        fail("INVALID_REQUEST", "settings.bbox")
    x0 = float(number(raw_bbox[0], "settings.bbox", -360.0, 360.0))
    y0 = float(number(raw_bbox[1], "settings.bbox", -90.0, 90.0))
    x1 = float(number(raw_bbox[2], "settings.bbox", -360.0, 360.0))
    y1 = float(number(raw_bbox[3], "settings.bbox", -90.0, 90.0))
    if not (x1 > x0 and y1 > y0):
        fail("INVALID_REQUEST", "settings.bbox")

    nx = integer(raw["nx"], "settings.nx", 1)
    if nx > MAX_NX:
        fail("LIMIT_EXCEEDED", "settings.nx")
    ny = integer(raw["ny"], "settings.ny", 1)
    if ny > MAX_NY:
        fail("LIMIT_EXCEEDED", "settings.ny")
    if nx * ny > MAX_CELLS:
        fail("LIMIT_EXCEEDED", "settings.nx")

    method = raw["method"]
    if not isinstance(method, str) or method not in INTERP_METHODS:
        fail("INVALID_REQUEST", "settings.method")

    power = float(number(raw["power"], "settings.power", 0.0, strict_low=True))
    radius = float(number(raw["radius"], "settings.radius", 0.0))
    neighbours = integer(raw["neighbours"], "settings.neighbours", 0)

    rbf = raw["rbf"]
    if not isinstance(rbf, str) or rbf not in RBF_KINDS:
        fail("INVALID_REQUEST", "settings.rbf")

    shape = float(number(raw["shape"], "settings.shape", 0.0, strict_low=True))
    smooth = float(number(raw["smooth"], "settings.smooth", 0.0))

    variogram = raw["variogram"]
    if not isinstance(variogram, str) or variogram not in VARIOGRAM_MODELS:
        fail("INVALID_REQUEST", "settings.variogram")

    auto_vario = boolean(raw["auto_vario"], "settings.auto_vario")
    nugget = float(number(raw["nugget"], "settings.nugget", 0.0))
    sill = float(number(raw["sill"], "settings.sill", 0.0))
    range_ = float(number(raw["range"], "settings.range", 0.0, strict_low=True))
    hull = boolean(raw["hull"], "settings.hull")

    cols = table(inputs, "points", ("lat", "lon", "value"), required=("lat", "lon", "value"))
    rows = int(cols["lat"].values.shape[0])
    if rows > MAX_POINTS:
        fail("LIMIT_EXCEEDED", "points.rows")

    lat = np.where(cols["lat"].valid, cols["lat"].values, np.nan)
    lon = np.where(cols["lon"].valid, cols["lon"].values, np.nan)
    val = np.where(cols["value"].valid, cols["value"].values, np.nan)

    return Snapshot(
        lat=lat,
        lon=lon,
        value=val,
        bbox=(x0, y0, x1, y1),
        nx=nx,
        ny=ny,
        method=method,
        power=power,
        radius=radius,
        neighbours=neighbours,
        rbf=rbf,
        shape=shape,
        smooth=smooth,
        variogram=variogram,
        auto_vario=auto_vario,
        nugget=nugget,
        sill=sill,
        range_=range_,
        hull=hull,
    )


def run(snapshot: Snapshot, report=lambda stage, completed, total: None, cancelled=lambda: False, *, memo: dict | None = None) -> Result:
    """Grid the scattered points and pack the ``grid`` output table."""
    s = snapshot
    if cancelled():
        raise Cancelled()

    try:
        values_1d, valid_1d, info = interpolate_grid(
            s.lat,
            s.lon,
            s.value,
            s.bbox,
            s.nx,
            s.ny,
            method=s.method,
            power=s.power,
            radius=s.radius,
            neighbours=s.neighbours,
            rbf=s.rbf,
            shape=s.shape,
            smooth=s.smooth,
            variogram_model=s.variogram,
            auto_vario=s.auto_vario,
            nugget=s.nugget,
            sill=s.sill,
            range_=s.range_,
            hull=s.hull,
        )
    except MapLimitError as exc:
        fail("LIMIT_EXCEEDED", str(exc))

    n_merged = int(info.pop("points", 0))
    n_cells = s.nx * s.ny
    grid_values = np.ascontiguousarray(values_1d.reshape(1, n_cells), dtype="<f8")
    grid_valid = np.ascontiguousarray(valid_1d.reshape(1, n_cells), dtype="u1")

    report("gridding", 1, 1)
    tables = {"grid": {"version": 1, "rows": n_cells, "columns": [{"name": "value", "unit": ""}]}}
    dimensions = {"cells": n_cells, "points": n_merged}
    summary = {
        "nx": s.nx,
        "ny": s.ny,
        "merged": info["merged"],
        "fallback": info.get("fallback"),
        "few": bool(info.get("few", False)),
        "variogram": info.get("variogram"),
    }
    return Result(
        dimensions=dimensions,
        columns={"grid_values": grid_values, "grid_valid": grid_valid},
        tables=tables,
        summary=summary,
    )
