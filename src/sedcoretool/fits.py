"""Curve fitting and univariate/bivariate series summary statistics.

Public functions of slice (d). They wrap ``kernels/fits.py::fit_curve`` and ``kernels/fits.py::series_statistics``.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from numbers import Real

import numpy as np
import pandas as pd

from .kernels.fits import FIT_KINDS
from .kernels.fits import fit_curve as _kernel_fit_curve
from .kernels.fits import series_statistics as _kernel_series_statistics


def _to_1d_real(values, name: str) -> np.ndarray:
    if isinstance(values, (str, bytes, Mapping)):
        raise TypeError(f"{name} must be a 1-D sequence of real numbers, not {type(values).__name__}")
    if isinstance(values, pd.Series):
        dtype = values.dtype
        if pd.api.types.is_bool_dtype(dtype) or pd.api.types.is_complex_dtype(dtype):
            raise TypeError(f"{name} must contain real numbers, not {dtype}")
        if pd.api.types.is_numeric_dtype(dtype):
            return values.to_numpy(dtype="float64", na_value=np.nan, copy=True)
        raw = values.to_numpy(dtype=object)
    else:
        raw = np.asarray(values)
    if raw.ndim != 1:
        raise ValueError(f"{name} must be 1-dimensional, got {raw.ndim} dimensions")
    if raw.dtype == bool or np.issubdtype(raw.dtype, np.complexfloating):
        raise TypeError(f"{name} must contain real numbers, not {raw.dtype}")
    if raw.dtype == object:
        out = np.empty(raw.size, dtype=np.float64)
        for i, cell in enumerate(raw):
            if isinstance(cell, (bool, np.bool_)):
                raise TypeError(f"{name} must contain real numbers, not {type(cell).__name__}")
            if cell is None or (isinstance(cell, float) and math.isnan(cell)) or pd.isna(cell):
                out[i] = math.nan
            elif isinstance(cell, Real):
                out[i] = float(cell)
            else:
                raise TypeError(f"{name} must contain real numbers, not {type(cell).__name__}")
        return out
    try:
        return np.asarray(raw, dtype=np.float64)
    except (TypeError, ValueError):
        raise TypeError(f"{name} must be a 1-D sequence of real numbers") from None


def _make_predictor(result: dict):
    kind = result["kind"]
    if kind in ("linear", "poly"):
        scaled_coef = tuple(float(c) for c in result["scaled_coef"])
        d0, d1 = float(result["domain"][0]), float(result["domain"][1])
        span = d1 - d0
        mid = 0.5 * (d0 + d1)
        half = 0.5 * span

        def _predict_poly(t):
            scalar = np.ndim(t) == 0
            arr = np.asarray(t, dtype=np.float64)
            u = (arr - mid) / half if half != 0.0 else np.zeros_like(arr)
            acc = np.zeros_like(u, dtype=np.float64)
            for c in reversed(scaled_coef):
                acc = acc * u + c
            return float(acc) if scalar else acc

        return _predict_poly

    if kind == "exp":
        a, b = float(result["coef"][0]), float(result["coef"][1])

        def _predict_exp(t):
            scalar = np.ndim(t) == 0
            arr = np.asarray(t, dtype=np.float64)
            out = a * np.exp(b * arr)
            return float(out) if scalar else out

        return _predict_exp

    if kind == "power":
        a, b = float(result["coef"][0]), float(result["coef"][1])

        def _predict_power(t):
            scalar = np.ndim(t) == 0
            arr = np.asarray(t, dtype=np.float64)
            out = a * np.power(arr, b)
            return float(out) if scalar else out

        return _predict_power

    if kind == "log":
        c0, c1 = float(result["coef"][0]), float(result["coef"][1])

        def _predict_log(t):
            scalar = np.ndim(t) == 0
            arr = np.asarray(t, dtype=np.float64)
            out = c0 + c1 * np.log(arr)
            return float(out) if scalar else out

        return _predict_log

    return None


def fit_curve(x, y, kind: str, *, degree: int = 2, window: int = 5) -> dict | None:
    """Fit a regression or smoothing curve (``linear``, ``poly``, ``exp``, ``power``, ``log``, ``movavg``) to ``(x, y)``.

    Returns ``None`` when ``kind == 'none'`` or the data cannot support the fit; otherwise returns a dictionary with keys
    ``kind``, ``n``, ``r2``, ``coef``, ``scaled_coef``, ``domain``, ``window``, ``pts``, and ``predict``.
    """
    x_arr = _to_1d_real(x, "x")
    y_arr = _to_1d_real(y, "y")
    if x_arr.shape != y_arr.shape:
        raise ValueError("x and y must have the same length")
    if not isinstance(kind, str):
        raise TypeError(f"kind must be a str, not {type(kind).__name__}")
    if kind not in FIT_KINDS:
        raise ValueError(f"unknown fit kind {kind!r}; expected one of {', '.join(repr(k) for k in FIT_KINDS)}")
    if type(degree) is not int:
        raise TypeError(f"degree must be an int, not {type(degree).__name__}")
    if degree < 1 or degree > 6:
        raise ValueError("degree must be between 1 and 6")
    if type(window) is not int:
        raise TypeError(f"window must be an int, not {type(window).__name__}")
    if window < 2:
        raise ValueError("window must be >= 2")

    res = _kernel_fit_curve(x_arr, y_arr, kind, deg=degree, window=window)
    if res is None:
        return None

    pts = None
    if res["kind"] == "movavg":
        pts = np.column_stack((res["pts_x"], res["pts_y"])).astype(np.float64, copy=False)

    return {
        "kind": res["kind"],
        "n": res["n"],
        "r2": res["r2"],
        "coef": res["coef"],
        "scaled_coef": res["scaled_coef"],
        "domain": res["domain"],
        "window": res["window"],
        "pts": pts,
        "predict": _make_predictor(res),
    }


def series_statistics(y, x=None) -> dict:
    """Compute summary statistics (``n``, ``mean``, ``sd``, ``min``, ``median``, ``max``) and optional Pearson ``r``."""
    y_arr = _to_1d_real(y, "y")
    x_arr = None
    if x is not None:
        x_arr = _to_1d_real(x, "x")
        if x_arr.shape != y_arr.shape:
            raise ValueError("x and y must have the same length")
    return _kernel_series_statistics(y_arr, x_arr, compute_r=(x_arr is not None))
