"""Scientific kernels for plot summary statistics, Pearson r, and curve fitting.

Replaces the curve-fitting and statistics logic in ``app/js/plot.js``.
Polynomial fits use ``numpy.polynomial.Polynomial.fit`` on the scaled ``[-1, 1]``
domain to avoid Vandermonde ill-conditioning (e.g. years ``1950..2020``).
``scipy`` is imported lazily inside functions so the method registry stays
importable with NumPy alone.
"""

from __future__ import annotations

import math

import numpy as np

FIT_KINDS = ("none", "linear", "poly", "exp", "power", "log", "movavg")
FIT_KIND_CODES = {kind: idx for idx, kind in enumerate(FIT_KINDS)}

MAX_SERIES = 128
MAX_MOVAVG_ROWS = 300_000


def series_statistics(y, x=None, *, compute_r: bool = False) -> dict:
    """Compute univariate statistics on finite ``y`` and optional Pearson ``r`` against ``x``."""
    y_arr = np.asarray(y, dtype=np.float64)
    yf = y_arr[np.isfinite(y_arr)]
    if yf.size == 0:
        return {"n": 0, "mean": None, "sd": None, "min": None, "median": None, "max": None, "r": None}

    n = int(yf.size)
    mean = float(np.mean(yf))
    sd = float(np.std(yf, ddof=1)) if n > 1 else 0.0
    vmin = float(np.min(yf))
    median = float(np.median(yf))
    vmax = float(np.max(yf))

    r_val = None
    if compute_r and x is not None:
        from scipy.stats import pearsonr

        x_arr = np.asarray(x, dtype=np.float64)
        m = min(int(x_arr.size), int(y_arr.size))
        xm = x_arr[:m]
        ym = y_arr[:m]
        ok = np.isfinite(xm) & np.isfinite(ym)
        px = xm[ok]
        py = ym[ok]
        if px.size >= 3 and np.ptp(px) > 0.0 and np.ptp(py) > 0.0:
            res = float(pearsonr(px, py).statistic)
            if math.isfinite(res):
                r_val = res

    return {"n": n, "mean": mean, "sd": sd, "min": vmin, "median": median, "max": vmax, "r": r_val}


def _r2(y_obs: np.ndarray, y_hat: np.ndarray) -> float | None:
    y_mean = float(np.mean(y_obs))
    ss_tot = float(np.sum((y_obs - y_mean) ** 2))
    ss_res = float(np.sum((y_obs - y_hat) ** 2))
    if ss_tot > 0.0 and math.isfinite(ss_tot) and math.isfinite(ss_res):
        val = 1.0 - ss_res / ss_tot
        if math.isfinite(val):
            return float(val)
    return None


def fit_curve(x, y, kind: str, *, deg: int = 2, window: int = 5) -> dict | None:
    """Fit ``linear``, ``poly``, ``exp``, ``power``, ``log``, or ``movavg`` to finite ``(x, y)`` pairs."""
    if kind not in FIT_KINDS:
        raise ValueError(f"unknown fit kind: {kind}")
    if kind == "none":
        return None

    x_arr = np.asarray(x, dtype=np.float64)
    y_arr = np.asarray(y, dtype=np.float64)
    m = min(int(x_arr.size), int(y_arr.size))
    xm = x_arr[:m]
    ym = y_arr[:m]
    ok = np.isfinite(xm) & np.isfinite(ym)
    px = xm[ok]
    py = ym[ok]
    if px.size < 3:
        return None

    order = np.argsort(px, kind="mergesort")
    px = px[order]
    py = py[order]

    if kind in ("linear", "poly"):
        d = 1 if kind == "linear" else max(2, min(6, int(deg)))
        if int(np.unique(px).size) < d + 1:
            return None
        poly = np.polynomial.Polynomial.fit(px, py, deg=d)
        yhat = poly(px)
        if not (np.isfinite(yhat).all() and np.isfinite(poly.coef).all()):
            return None
        scaled_coef = [float(c) for c in poly.coef]
        domain = [float(poly.domain[0]), float(poly.domain[1])]
        unscaled = poly.convert().coef
        coef = [float(c) if math.isfinite(float(c)) else 0.0 for c in unscaled]
        return {
            "kind": kind,
            "n": int(px.size),
            "r2": _r2(py, yhat),
            "coef": coef,
            "scaled_coef": scaled_coef,
            "domain": domain,
            "window": None,
            "pts_x": None,
            "pts_y": None,
        }

    if kind == "exp":
        from scipy.optimize import curve_fit

        mask = py > 0.0
        qx = px[mask]
        qy = py[mask]
        if qx.size < 2 or np.ptp(qx) <= 0.0:
            return None
        x_mean = float(np.mean(qx))
        xs = qx - x_mean
        init_poly = np.polynomial.Polynomial.fit(xs, np.log(qy), 1).convert().coef
        c0 = float(init_poly[0])
        b0 = float(init_poly[1]) if init_poly.size > 1 else 0.0
        if not (math.isfinite(c0) and math.isfinite(b0)):
            return None
        a_s0 = math.exp(max(-700.0, min(700.0, c0)))
        y_guess = a_s0 * np.exp(np.clip(b0 * xs, -700.0, 700.0))
        ss_best = float(np.sum((qy - y_guess) ** 2)) if np.isfinite(y_guess).all() else math.inf
        a_s_best, b_best = a_s0, b0

        try:
            popt, _ = curve_fit(
                lambda t, a_s, b: a_s * np.exp(np.clip(b * t, -700.0, 700.0)),
                xs,
                qy,
                p0=[a_s0, b0],
                maxfev=4000,
            )
            a_s_cand = float(popt[0])
            b_cand = float(popt[1])
            if math.isfinite(a_s_cand) and math.isfinite(b_cand) and a_s_cand > 0.0:
                y_cand = a_s_cand * np.exp(np.clip(b_cand * xs, -700.0, 700.0))
                if np.isfinite(y_cand).all():
                    ss_cand = float(np.sum((qy - y_cand) ** 2))
                    if math.isfinite(ss_cand) and ss_cand < ss_best:
                        a_s_best, b_best = a_s_cand, b_cand
        except Exception:
            pass

        shift_exp = -b_best * x_mean
        if not math.isfinite(shift_exp) or shift_exp < -700.0 or shift_exp > 700.0:
            return None
        a = a_s_best * math.exp(shift_exp)
        if not (math.isfinite(a) and a > 0.0):
            return None
        yhat = a * np.exp(np.clip(b_best * qx, -700.0, 700.0))
        if not np.isfinite(yhat).all():
            return None
        return {
            "kind": "exp",
            "n": int(qx.size),
            "r2": _r2(qy, yhat),
            "coef": [float(a), float(b_best)],
            "scaled_coef": [],
            "domain": [0.0, 1.0],
            "window": None,
            "pts_x": None,
            "pts_y": None,
        }

    if kind == "power":
        from scipy.optimize import curve_fit

        mask = (px > 0.0) & (py > 0.0)
        qx = px[mask]
        qy = py[mask]
        if qx.size < 2 or np.ptp(qx) <= 0.0:
            return None
        log_qx = np.log(qx)
        init_poly = np.polynomial.Polynomial.fit(log_qx, np.log(qy), 1).convert().coef
        c0 = float(init_poly[0])
        b0 = float(init_poly[1]) if init_poly.size > 1 else 0.0
        if not (math.isfinite(c0) and math.isfinite(b0)):
            return None
        a0 = math.exp(max(-700.0, min(700.0, c0)))
        y_guess = a0 * np.exp(np.clip(b0 * log_qx, -700.0, 700.0))
        ss_best = float(np.sum((qy - y_guess) ** 2)) if np.isfinite(y_guess).all() else math.inf
        a_best, b_best = a0, b0

        try:
            popt, _ = curve_fit(
                lambda t, a, b: a * np.exp(np.clip(b * np.log(t), -700.0, 700.0)),
                qx,
                qy,
                p0=[a0, b0],
                maxfev=4000,
            )
            a_cand = float(popt[0])
            b_cand = float(popt[1])
            if math.isfinite(a_cand) and math.isfinite(b_cand) and a_cand > 0.0:
                y_cand = a_cand * np.exp(np.clip(b_cand * log_qx, -700.0, 700.0))
                if np.isfinite(y_cand).all():
                    ss_cand = float(np.sum((qy - y_cand) ** 2))
                    if math.isfinite(ss_cand) and ss_cand < ss_best:
                        a_best, b_best = a_cand, b_cand
        except Exception:
            pass

        yhat = a_best * np.exp(np.clip(b_best * log_qx, -700.0, 700.0))
        if not np.isfinite(yhat).all():
            return None
        return {
            "kind": "power",
            "n": int(qx.size),
            "r2": _r2(qy, yhat),
            "coef": [float(a_best), float(b_best)],
            "scaled_coef": [],
            "domain": [0.0, 1.0],
            "window": None,
            "pts_x": None,
            "pts_y": None,
        }

    if kind == "log":
        mask = px > 0.0
        qx = px[mask]
        qy = py[mask]
        if qx.size < 2 or np.ptp(qx) <= 0.0:
            return None
        log_qx = np.log(qx)
        poly = np.polynomial.Polynomial.fit(log_qx, qy, 1)
        c = poly.convert().coef
        yhat = poly(log_qx)
        if not (np.isfinite(c).all() and np.isfinite(yhat).all()):
            return None
        c0 = float(c[0])
        c1 = float(c[1]) if c.size > 1 else 0.0
        return {
            "kind": "log",
            "n": int(qx.size),
            "r2": _r2(qy, yhat),
            "coef": [c0, c1],
            "scaled_coef": [],
            "domain": [0.0, 1.0],
            "window": None,
            "pts_x": None,
            "pts_y": None,
        }

    # movavg
    h = max(2, int(window)) // 2
    n = int(px.size)
    cs = np.concatenate(([0.0], np.cumsum(py, dtype=np.float64)))
    idx = np.arange(n)
    lo = np.maximum(0, idx - h)
    hi = np.minimum(n, idx + h + 1)
    pts_y = (cs[hi] - cs[lo]) / (hi - lo)
    return {
        "kind": "movavg",
        "n": n,
        "r2": None,
        "coef": [],
        "scaled_coef": [],
        "domain": [0.0, 1.0],
        "window": int(2 * h + 1),
        "pts_x": px,
        "pts_y": pts_y,
    }
