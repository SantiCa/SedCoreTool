"""Engine method ``plot.fits/1``: plot summary statistics, Pearson r, and curve fits."""

from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np

from ..kernels.fits import FIT_KIND_CODES, FIT_KINDS, MAX_MOVAVG_ROWS, MAX_SERIES, fit_curve, series_statistics
from .errors import Cancelled
from .validation import MAX_TABLE_DATA_BYTES, boolean, fail, integer, record, table

NAME = "plot.fits/1"
INPUT_NAMES = ("settings",)

_SERIES_INPUT_RE = re.compile(r"^series(0|[1-9][0-9]{0,2})(|_values|_valid)$")

_STATS_COLUMNS = ("n", "mean", "sd", "min", "median", "max", "r")
_FITS_COLUMNS = (
    "ok",
    "kind_code",
    "n",
    "r2",
    "n_coef",
    "domain0",
    "domain1",
    "c0",
    "c1",
    "c2",
    "c3",
    "c4",
    "c5",
    "c6",
    "s0",
    "s1",
    "s2",
    "s3",
    "s4",
    "s5",
    "s6",
)
_MOVAVG_COLUMNS = ("series_idx", "x", "y")


@dataclass(frozen=True)
class SeriesSpec:
    table: int | None
    fit: str
    deg: int
    window: int
    compute_r: bool


@dataclass(frozen=True)
class Snapshot:
    series_specs: tuple[SeriesSpec, ...]
    tables: tuple[tuple[np.ndarray, np.ndarray], ...]


@dataclass
class Result:
    dimensions: dict
    columns: dict
    tables: dict
    summary: dict


def _check_series_inputs(inputs: dict) -> int:
    if not isinstance(inputs, dict) or inputs.get("settings") is None:
        fail("INVALID_REQUEST", "inputs")

    suffixes: dict[int, set[str]] = {}
    for key, val in inputs.items():
        if key in INPUT_NAMES:
            continue
        match = _SERIES_INPUT_RE.fullmatch(key)
        if not match or val is None:
            fail("INVALID_REQUEST", "inputs")
        idx = int(match.group(1))
        if idx >= MAX_SERIES:
            fail("INVALID_REQUEST", "inputs")
        suffixes.setdefault(idx, set()).add(match.group(2))

    k_count = len(suffixes)
    if set(suffixes) != set(range(k_count)) or any(s != {"", "_values", "_valid"} for s in suffixes.values()):
        fail("INVALID_REQUEST", "inputs")
    return k_count


def _table_meta(rows: int, col_names: tuple[str, ...]) -> dict:
    return {"version": 1, "rows": int(rows), "columns": [{"name": name, "unit": ""} for name in col_names]}


def parse(inputs: dict, *, hashes: dict | None = None, memo: dict | None = None, derived: dict | None = None) -> Snapshot:
    """Validate ``inputs`` for ``plot.fits/1`` and return a ``Snapshot``."""
    k_count = _check_series_inputs(inputs)
    raw = inputs["settings"]
    record(raw, ("version", "series"), "settings")
    if type(raw["version"]) is not int or raw["version"] != 1:
        fail("UNSUPPORTED_INPUT", "settings")

    raw_series = raw["series"]
    if not isinstance(raw_series, list):
        fail("INVALID_REQUEST", "settings.series")
    if len(raw_series) > MAX_SERIES:
        fail("LIMIT_EXCEEDED", "settings.series")

    specs: list[SeriesSpec] = []
    for entry in raw_series:
        item = record(entry, ("table", "fit", "deg", "window", "compute_r"), "settings.series")
        raw_table = item["table"]
        if raw_table is None:
            table_idx = None
        else:
            if k_count == 0:
                fail("INVALID_REQUEST", "settings.series.table")
            table_idx = integer(raw_table, "settings.series.table", 0, k_count - 1)

        fit = item["fit"]
        if not isinstance(fit, str) or fit not in FIT_KINDS:
            fail("INVALID_REQUEST", "settings.series.fit")
        deg = integer(item["deg"], "settings.series.deg", 1, 6)
        window = integer(item["window"], "settings.series.window", 2, 9999)
        compute_r = boolean(item["compute_r"], "settings.series.compute_r")
        specs.append(SeriesSpec(table=table_idx, fit=fit, deg=deg, window=window, compute_r=compute_r))

    tables: list[tuple[np.ndarray, np.ndarray]] = []
    for k in range(k_count):
        cols = table(inputs, f"series{k}", ("x", "y"), required=("x", "y"))
        x_arr = np.where(cols["x"].valid, cols["x"].values, np.nan)
        y_arr = np.where(cols["y"].valid, cols["y"].values, np.nan)
        tables.append((x_arr, y_arr))

    return Snapshot(series_specs=tuple(specs), tables=tuple(tables))


def run(snapshot: Snapshot, report=lambda stage, completed, total: None, cancelled=lambda: False, *, memo: dict | None = None) -> Result:
    """Compute statistics, Pearson r, and curve fits for all requested series."""
    s = snapshot
    if cancelled():
        raise Cancelled()

    n_series = len(s.series_specs)
    stats_values = np.zeros((len(_STATS_COLUMNS), n_series), dtype="<f8")
    stats_valid = np.zeros((len(_STATS_COLUMNS), n_series), dtype="u1")

    fits_values = np.zeros((len(_FITS_COLUMNS), n_series), dtype="<f8")
    fits_valid = np.zeros((len(_FITS_COLUMNS), n_series), dtype="u1")

    movavg_chunks: list[tuple[int, np.ndarray, np.ndarray]] = []
    total_movavg = 0
    count_ok = 0

    for idx, spec in enumerate(s.series_specs):
        if cancelled():
            raise Cancelled()

        if spec.table is None:
            st = {"n": 0, "mean": None, "sd": None, "min": None, "median": None, "max": None, "r": None}
            fit = None
        else:
            x_arr, y_arr = s.tables[spec.table]
            st = series_statistics(y_arr, x_arr, compute_r=spec.compute_r)
            fit = fit_curve(x_arr, y_arr, spec.fit, deg=spec.deg, window=spec.window)

        stats_values[0, idx] = float(st["n"])
        stats_valid[0, idx] = 1
        for col_i, key in enumerate(("mean", "sd", "min", "median", "max", "r"), start=1):
            val = st[key]
            if val is not None:
                stats_values[col_i, idx] = float(val)
                stats_valid[col_i, idx] = 1

        fits_values[1, idx] = float(FIT_KIND_CODES[spec.fit])
        fits_valid[1, idx] = 1
        fits_valid[0, idx] = 1
        fits_valid[2, idx] = 1
        fits_valid[4, idx] = 1

        if fit is None:
            fits_values[0, idx] = 0.0
            fits_values[2, idx] = 0.0
            fits_values[4, idx] = 0.0
        else:
            count_ok += 1
            fits_values[0, idx] = 1.0
            fits_values[2, idx] = float(fit["n"])
            if fit["r2"] is not None:
                fits_values[3, idx] = float(fit["r2"])
                fits_valid[3, idx] = 1

            if fit["kind"] == "movavg":
                fits_values[4, idx] = 0.0
                fits_values[7, idx] = float(fit["window"])
                fits_valid[7, idx] = 1
                pts_x = fit["pts_x"]
                pts_y = fit["pts_y"]
                if total_movavg + int(pts_x.size) > MAX_MOVAVG_ROWS:
                    fail("LIMIT_EXCEEDED", "movavg")
                total_movavg += int(pts_x.size)
                movavg_chunks.append((idx, pts_x, pts_y))
            else:
                coef = fit["coef"]
                scaled = fit["scaled_coef"]
                domain = fit["domain"]
                fits_values[4, idx] = float(len(coef))
                fits_values[5, idx] = float(domain[0])
                fits_valid[5, idx] = 1
                fits_values[6, idx] = float(domain[1])
                fits_valid[6, idx] = 1
                for j, c_val in enumerate(coef[:7]):
                    fits_values[7 + j, idx] = float(c_val)
                    fits_valid[7 + j, idx] = 1
                for j, s_val in enumerate(scaled[:7]):
                    fits_values[14 + j, idx] = float(s_val)
                    fits_valid[14 + j, idx] = 1

    if len(_MOVAVG_COLUMNS) * total_movavg * 9 > MAX_TABLE_DATA_BYTES:
        fail("LIMIT_EXCEEDED", "movavg")

    movavg_values = np.zeros((len(_MOVAVG_COLUMNS), total_movavg), dtype="<f8")
    movavg_valid = np.ones((len(_MOVAVG_COLUMNS), total_movavg), dtype="u1")
    pos = 0
    for idx, pts_x, pts_y in movavg_chunks:
        m = int(pts_x.size)
        if m > 0:
            movavg_values[0, pos : pos + m] = float(idx)
            movavg_values[1, pos : pos + m] = pts_x
            movavg_values[2, pos : pos + m] = pts_y
            pos += m

    report("fits", 1, 1)
    tables = {
        "stats": _table_meta(n_series, _STATS_COLUMNS),
        "fits": _table_meta(n_series, _FITS_COLUMNS),
        "movavg": _table_meta(total_movavg, _MOVAVG_COLUMNS),
    }
    dimensions = {"series": n_series, "movavg_points": total_movavg}
    summary = {"series": n_series, "fits": count_ok, "movavg_points": total_movavg}
    return Result(
        dimensions=dimensions,
        columns={
            "stats_values": stats_values,
            "stats_valid": stats_valid,
            "fits_values": fits_values,
            "fits_valid": fits_valid,
            "movavg_values": movavg_values,
            "movavg_valid": movavg_valid,
        },
        tables=tables,
        summary=summary,
    )
