"""Scientific kernels for spatial map interpolation on LAEA coordinates (km).

Replaces the JavaScript interpolation and variogram logic in ``app/js/interp.js``
and ``app/js/geo.js`` using vectorized NumPy and SciPy routines. ``scipy`` is
imported lazily inside functions so the method registry stays importable with
NumPy alone.
"""

from __future__ import annotations

import math

import numpy as np

INTERP_METHODS = ("idw", "nearest", "tin", "mincurv", "rbf", "kriging", "movavg")
RBF_KINDS = ("multiquadric", "gaussian", "tps")
VARIOGRAM_MODELS = ("spherical", "exponential", "gaussian", "linear")

EARTH_RADIUS_KM = 6371.0
MERGE_KM = 0.01
MAX_NX = 1000
MAX_NY = 1000
MAX_CELLS = 500_000
MAX_POINTS = 50_000
MAX_GLOBAL_SOLVE_POINTS = 2000

_IDW_CHUNK = 2048
_EVAL_CHUNK = 8192


class MapLimitError(ValueError):
    """Raised when an input exceeds a map interpolation size or solver limit."""


def laea_forward(lon, lat, bbox) -> tuple[np.ndarray, np.ndarray]:
    """Lambert azimuthal equal-area projection centred on ``bbox = (x0, y0, x1, y1)`` in km.

    Matches ``app/js/geo.js::makeProjection('laea', bbox) * 6371``. Returns ``NaN``
    where inputs are non-finite or ``1 + sin(p0)*sin(p) + cos(p0)*cos(p)*cos(l) <= 1e-12``.
    """
    x0, y0, x1, y1 = (float(b) for b in bbox)
    rad = math.pi / 180.0
    l0 = ((x0 + x1) * 0.5) * rad
    p0 = ((y0 + y1) * 0.5) * rad
    sin_p0 = math.sin(p0)
    cos_p0 = math.cos(p0)

    lon_arr = np.asarray(lon, dtype=np.float64)
    lat_arr = np.asarray(lat, dtype=np.float64)
    dl = lon_arr * rad - l0
    p = lat_arr * rad

    sin_p = np.sin(p)
    cos_p = np.cos(p)
    cos_l = np.cos(dl)
    sin_l = np.sin(dl)

    denom = 1.0 + sin_p0 * sin_p + cos_p0 * cos_p * cos_l
    valid = np.isfinite(lon_arr) & np.isfinite(lat_arr) & np.isfinite(denom) & (denom > 1e-12)

    x = np.full(lon_arr.shape, np.nan, dtype=np.float64)
    y = np.full(lat_arr.shape, np.nan, dtype=np.float64)
    if np.any(valid):
        k = np.sqrt(2.0 / denom[valid]) * EARTH_RADIUS_KM
        x[valid] = k * cos_p[valid] * sin_l[valid]
        y[valid] = k * (cos_p0 * sin_p[valid] - sin_p0 * cos_p[valid] * cos_l[valid])
    return x, y


def _merge_colocated(px: np.ndarray, py: np.ndarray, pv: np.ndarray) -> tuple[np.ndarray, np.ndarray, int]:
    """Greedy 10 m (``< MERGE_KM``) merge preserving insertion order.

    Uses spatial grid buckets of side ``MERGE_KM`` so each point checks only the
    3x3 neighbouring cells while selecting the lowest-index matching cluster,
    giving exact equivalence to sequential ``find`` in O(n) time.
    """
    n_raw = int(px.size)
    if n_raw == 0:
        return np.empty((0, 2), dtype=np.float64), np.empty(0, dtype=np.float64), 0

    inv_h = 1.0 / MERGE_KM
    buckets: dict[tuple[int, int], list[int]] = {}
    clusters_x: list[float] = []
    clusters_y: list[float] = []
    sums: list[float] = []
    counts: list[int] = []
    threshold_sq = MERGE_KM * MERGE_KM

    for i in range(n_raw):
        xi = float(px[i])
        yi = float(py[i])
        vi = float(pv[i])
        gx = math.floor(xi * inv_h)
        gy = math.floor(yi * inv_h)
        best_idx = -1
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                cell = buckets.get((gx + dx, gy + dy))
                if cell is None:
                    continue
                for c_idx in cell:
                    if best_idx != -1 and c_idx >= best_idx:
                        break
                    ddx = clusters_x[c_idx] - xi
                    ddy = clusters_y[c_idx] - yi
                    if ddx * ddx + ddy * ddy < threshold_sq:
                        best_idx = c_idx
        if best_idx >= 0:
            sums[best_idx] += vi
            counts[best_idx] += 1
        else:
            c_idx = len(clusters_x)
            clusters_x.append(xi)
            clusters_y.append(yi)
            sums.append(vi)
            counts.append(1)
            buckets.setdefault((gx, gy), []).append(c_idx)

    xy = np.column_stack((np.asarray(clusters_x, dtype=np.float64), np.asarray(clusters_y, dtype=np.float64)))
    v = np.asarray([s / c for s, c in zip(sums, counts)], dtype=np.float64)
    return xy, v, n_raw - int(v.size)


def variogram(model: str, h, nugget: float, sill: float, range_: float):
    """Semivariogram model gamma(h) for scalar or array ``h``."""
    if model not in VARIOGRAM_MODELS:
        raise ValueError(f"unknown variogram model: {model}")
    h_arr = np.asarray(h, dtype=np.float64)
    nug = float(nugget)
    sill_f = float(sill)
    ps = max(sill_f - nug, 0.0)
    a = max(float(range_), 1e-9)

    if model == "linear":
        val = nug + ps * np.minimum(h_arr / a, 1.0)
    elif model == "exponential":
        val = nug + ps * (1.0 - np.exp(-3.0 * h_arr / a))
    elif model == "gaussian":
        u = h_arr / a
        val = nug + ps * (1.0 - np.exp(-3.0 * (u * u)))
    else:  # spherical
        u = h_arr / a
        val = u * (1.5 - 0.5 * (u * u))
        val *= ps
        val += nug
        if val.ndim == 0:
            if h_arr >= a:
                val = np.asarray(sill_f, dtype=np.float64)
        else:
            val[h_arr >= a] = sill_f

    if np.ndim(h) == 0:
        return 0.0 if float(h_arr) <= 0.0 else float(val)
    val[h_arr <= 0.0] = 0.0
    return val


def fit_variogram(xy: np.ndarray, v: np.ndarray, model: str = "spherical") -> dict[str, float]:
    """Fit nugget and range of a semivariogram using weighted least squares (Pebesma 2004, gstat ``fit.method=7``)."""
    from scipy.optimize import minimize
    from scipy.spatial.distance import pdist

    if model not in VARIOGRAM_MODELS:
        raise ValueError(f"unknown variogram model: {model}")

    n = int(v.size)
    sill = float(np.var(v, ddof=1)) if n > 1 else 1.0
    if not math.isfinite(sill) or sill <= 0.0:
        sill = 1.0

    if n < 3:
        return {"nugget": 0.0, "sill": float(sill), "range": 1.0}

    dists = pdist(xy)
    i_idx, j_idx = np.triu_indices(n, k=1)
    gammas = 0.5 * (v[i_idx] - v[j_idx]) ** 2

    max_dist = float(np.max(dists)) if dists.size > 0 else 0.0
    hmax = max_dist / 2.0 if max_dist > 0.0 else 1.0

    nb = 8
    h_means: list[float] = []
    g_means: list[float] = []
    counts: list[int] = []
    for k in range(nb):
        a = (k * hmax) / nb
        b = ((k + 1) * hmax) / nb
        sel = (dists > a) & (dists <= b)
        cnt = int(np.count_nonzero(sel))
        if cnt > 0:
            h_means.append(float(np.mean(dists[sel])))
            g_means.append(float(np.mean(gammas[sel])))
            counts.append(cnt)

    if not h_means:
        return {"nugget": 0.0, "sill": float(sill), "range": float(hmax)}

    h_arr = np.asarray(h_means, dtype=np.float64)
    g_arr = np.asarray(g_means, dtype=np.float64)
    w_arr = np.asarray(counts, dtype=np.float64) / (h_arr ** 2)

    def objective(params) -> float:
        nug, rng = float(params[0]), float(params[1])
        pred = variogram(model, h_arr, nug, sill, rng)
        return float(np.sum(w_arr * (pred - g_arr) ** 2))

    best_err = math.inf
    best_nug = 0.0
    best_rng = hmax
    for r in range(1, 31):
        rng = (hmax * 2.0 * r) / 30.0
        for q in range(6):
            nug = (sill * q) / 10.0
            err = objective((nug, rng))
            if math.isfinite(err) and err < best_err:
                best_err = err
                best_nug = nug
                best_rng = rng

    bounds = [
        (0.0, 0.5 * sill),
        (max((hmax * 2.0) / 300.0, 1e-6), max(hmax * 4.0, 1e-3)),
    ]
    try:
        res = minimize(objective, x0=[best_nug, best_rng], method="L-BFGS-B", bounds=bounds)
        cand_nug = float(res.x[0])
        cand_rng = float(res.x[1])
        if math.isfinite(cand_nug) and math.isfinite(cand_rng):
            cand_err = objective((cand_nug, cand_rng))
            if math.isfinite(cand_err) and cand_err < best_err:
                best_nug = cand_nug
                best_rng = cand_rng
    except Exception:
        pass

    return {"nugget": float(best_nug), "sill": float(sill), "range": float(best_rng)}


def _eval_idw(
    xy: np.ndarray,
    v: np.ndarray,
    eval_xy: np.ndarray,
    power: float,
    radius: float,
    neighbours: int,
) -> np.ndarray:
    """Evaluate inverse-distance weighting on ``eval_xy``."""
    from scipy.spatial import cKDTree
    from scipy.spatial.distance import cdist

    m = int(eval_xy.shape[0])
    n = int(xy.shape[0])
    out = np.full(m, np.nan, dtype=np.float64)
    if m == 0 or n == 0:
        return out

    if neighbours > 0:
        k = min(int(neighbours), n)
        tree = cKDTree(xy)
        dists, idxs = tree.query(eval_xy, k=k)
        if k == 1:
            dists = dists[:, None]
            idxs = idxs[:, None]
        mask = dists <= radius if radius > 0.0 else np.ones(dists.shape, dtype=bool)
        exact = mask & (dists < 1e-9)
        has_exact = np.any(exact, axis=1)
        if np.any(has_exact):
            first_col = np.argmax(exact[has_exact], axis=1)
            out[has_exact] = v[idxs[has_exact, first_col]]
        need = np.any(mask, axis=1) & ~has_exact
        if np.any(need):
            d_sub = dists[need]
            m_sub = mask[need]
            w = np.where(m_sub, 1.0 / (np.maximum(d_sub, 1e-30) ** power), 0.0)
            v_sub = v[idxs[need]]
            out[need] = np.sum(w * v_sub, axis=1) / np.sum(w, axis=1)
        return out

    for start in range(0, m, _IDW_CHUNK):
        end = min(m, start + _IDW_CHUNK)
        dists = cdist(eval_xy[start:end], xy)
        mask = dists <= radius if radius > 0.0 else np.ones(dists.shape, dtype=bool)
        exact = mask & (dists < 1e-9)
        has_exact = np.any(exact, axis=1)
        chunk_out = np.full(end - start, np.nan, dtype=np.float64)
        if np.any(has_exact):
            first_col = np.argmax(exact[has_exact], axis=1)
            chunk_out[has_exact] = v[first_col]
        need = np.any(mask, axis=1) & ~has_exact
        if np.any(need):
            d_sub = dists[need]
            m_sub = mask[need]
            w = np.where(m_sub, 1.0 / (np.maximum(d_sub, 1e-30) ** power), 0.0)
            chunk_out[need] = (w @ v) / np.sum(w, axis=1)
        out[start:end] = chunk_out
    return out


def _eval_movavg(
    xy: np.ndarray,
    v: np.ndarray,
    eval_xy: np.ndarray,
    radius: float,
) -> np.ndarray:
    """Evaluate moving average within ``radius`` on ``eval_xy``."""
    from scipy.spatial import cKDTree
    from scipy.spatial.distance import cdist

    m = int(eval_xy.shape[0])
    n = int(xy.shape[0])
    out = np.full(m, np.nan, dtype=np.float64)
    if m == 0 or n == 0:
        return out

    if n <= MAX_GLOBAL_SOLVE_POINTS:
        for start in range(0, m, _EVAL_CHUNK):
            end = min(m, start + _EVAL_CHUNK)
            mask = cdist(eval_xy[start:end], xy) <= radius
            counts = mask.sum(axis=1)
            sums = mask.astype(np.float64) @ v
            out[start:end] = np.where(counts > 0, sums / np.maximum(counts, 1), np.nan)
        return out

    tree = cKDTree(xy)
    lists = tree.query_ball_point(eval_xy, r=radius)
    for idx_row, nbrs in enumerate(lists):
        if nbrs:
            out[idx_row] = float(np.mean(v[nbrs]))
    return out


def interpolate_grid(
    lat,
    lon,
    value,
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
    variogram_model: str = "spherical",
    auto_vario: bool = True,
    nugget: float = 0.0,
    sill: float = 1.0,
    range_: float = 500.0,
    hull: bool = True,
) -> tuple[np.ndarray, np.ndarray, dict]:
    """Grid scattered ``(lat, lon, value)`` points onto an ``nx x ny`` grid over ``bbox``.

    Returns ``(values, valid, info)`` where ``values`` is ``float64[nx * ny]``
    (0.0 where invalid) and ``valid`` is ``uint8[nx * ny]`` (1 = present, 0 = missing).
    """
    from scipy.interpolate import LinearNDInterpolator, RBFInterpolator
    from scipy.linalg import solve as sp_solve
    from scipy.spatial import ConvexHull, Delaunay, QhullError, cKDTree
    from scipy.spatial.distance import cdist

    lat_arr = np.asarray(lat, dtype=np.float64)
    lon_arr = np.asarray(lon, dtype=np.float64)
    val_arr = np.asarray(value, dtype=np.float64)
    if lat_arr.shape != lon_arr.shape or lat_arr.shape != val_arr.shape or lat_arr.ndim != 1:
        raise ValueError("lat, lon, and value must be 1-D arrays of equal length")
    if lat_arr.size > MAX_POINTS:
        raise MapLimitError("points")
    if nx < 1 or nx > MAX_NX:
        raise MapLimitError("settings.nx")
    if ny < 1 or ny > MAX_NY:
        raise MapLimitError("settings.ny")
    if nx * ny > MAX_CELLS:
        raise MapLimitError("settings.nx")
    if method not in INTERP_METHODS:
        raise ValueError(f"unknown interpolation method: {method}")
    if rbf not in RBF_KINDS:
        raise ValueError(f"unknown RBF kernel: {rbf}")
    if variogram_model not in VARIOGRAM_MODELS:
        raise ValueError(f"unknown variogram model: {variogram_model}")

    valid_row = (
        np.isfinite(val_arr)
        & np.isfinite(lat_arr)
        & (lat_arr >= -90.0)
        & (lat_arr <= 90.0)
        & np.isfinite(lon_arr)
        & (lon_arr >= -180.0)
        & (lon_arr <= 180.0)
    )
    px_raw, py_raw = laea_forward(lon_arr[valid_row], lat_arr[valid_row], bbox)
    pv_raw = val_arr[valid_row]
    proj_ok = np.isfinite(px_raw) & np.isfinite(py_raw)
    xy, v, merged = _merge_colocated(px_raw[proj_ok], py_raw[proj_ok], pv_raw[proj_ok])

    n = int(v.size)
    if method in ("rbf", "mincurv", "kriging") and n > MAX_GLOBAL_SOLVE_POINTS:
        raise MapLimitError("points")

    info: dict = {"merged": int(merged), "points": n}
    n_cells = nx * ny
    if n == 0:
        return np.zeros(n_cells, dtype="<f8"), np.zeros(n_cells, dtype="u1"), info

    # Prepare solver / model before hull clipping so fallback and variogram metadata reflect the point system.
    use_idw_fallback = False
    tin_interp = None
    rbf_interp = None
    krig_u = None
    krig_vg = None

    if method == "tin":
        if n >= 3:
            try:
                tri = Delaunay(xy)
                tin_interp = LinearNDInterpolator(tri, v, fill_value=np.nan)
            except QhullError:
                tin_interp = None
    elif method in ("mincurv", "rbf"):
        if n < 3:
            use_idw_fallback = True
            info["fallback"] = "idw"
        else:
            kind = "tps" if method == "mincurv" else rbf
            kernel = "thin_plate_spline" if kind == "tps" else kind
            epsilon = None if kind == "tps" else 1.0 / (shape if shape else 1.0)
            try:
                rbf_interp = RBFInterpolator(xy, v, kernel=kernel, epsilon=epsilon, degree=1, smoothing=smooth)
            except (np.linalg.LinAlgError, ValueError):
                use_idw_fallback = True
                info["fallback"] = "idw"
    elif method == "kriging":
        krig_vg = (
            fit_variogram(xy, v, variogram_model)
            if auto_vario
            else {"nugget": float(nugget), "sill": float(sill), "range": float(range_)}
        )
        info["variogram"] = {"model": variogram_model, **krig_vg}
        info["few"] = bool(n < 15)
        dists = cdist(xy, xy)
        a_mat = np.empty((n + 1, n + 1), dtype=np.float64)
        a_mat[:n, :n] = variogram(variogram_model, dists, krig_vg["nugget"], krig_vg["sill"], krig_vg["range"])
        a_mat[:n, n] = 1.0
        a_mat[n, :n] = 1.0
        a_mat[n, n] = 0.0
        b_vec = np.append(v, 0.0)
        try:
            if not np.isfinite(a_mat).all() or np.linalg.cond(a_mat) > 1e12:
                raise np.linalg.LinAlgError("ill-conditioned kriging matrix")
            u = sp_solve(a_mat, b_vec, assume_a="sym")
            if not np.isfinite(u).all():
                raise np.linalg.LinAlgError("non-finite kriging weights")
            krig_u = u
        except (np.linalg.LinAlgError, ValueError):
            use_idw_fallback = True
            info["fallback"] = "idw"

    x0, y0, x1, y1 = (float(b) for b in bbox)
    iy = np.arange(ny, dtype=np.float64)
    ix = np.arange(nx, dtype=np.float64)
    lat_c = y1 - ((iy + 0.5) / ny) * (y1 - y0)
    lon_c = x0 + ((ix + 0.5) / nx) * (x1 - x0)
    lon_grid, lat_grid = np.meshgrid(lon_c, lat_c)
    gx, gy = laea_forward(lon_grid.ravel(), lat_grid.ravel(), bbox)
    grid_xy = np.column_stack((gx, gy))
    active = np.isfinite(gx) & np.isfinite(gy)

    if hull and n >= 3 and np.any(active):
        try:
            hull_obj = ConvexHull(xy)
            eq = hull_obj.equations
            active_idx = np.flatnonzero(active)
            pts = grid_xy[active_idx]
            inside = np.all(pts @ eq[:, :2].T + eq[:, 2] <= 1e-9, axis=1)
            active[active_idx[~inside]] = False
        except QhullError:
            active[:] = False

    out = np.full(n_cells, np.nan, dtype=np.float64)
    if np.any(active):
        eval_xy = grid_xy[active]
        m = int(eval_xy.shape[0])
        if use_idw_fallback or method == "idw":
            eval_vals = _eval_idw(xy, v, eval_xy, power, radius, neighbours)
        elif method == "nearest":
            dists, idxs = cKDTree(xy).query(eval_xy, k=1)
            eval_vals = v[idxs].astype(np.float64, copy=True)
            if radius > 0.0:
                eval_vals[dists > radius] = np.nan
        elif method == "movavg":
            r = radius if radius > 0.0 else 500.0
            eval_vals = _eval_movavg(xy, v, eval_xy, r)
        elif method == "tin":
            if tin_interp is None:
                eval_vals = np.full(m, np.nan, dtype=np.float64)
            else:
                eval_vals = np.asarray(tin_interp(eval_xy), dtype=np.float64)
        elif method in ("mincurv", "rbf"):
            eval_vals = np.empty(m, dtype=np.float64)
            try:
                for start in range(0, m, _EVAL_CHUNK):
                    end = min(m, start + _EVAL_CHUNK)
                    eval_vals[start:end] = rbf_interp(eval_xy[start:end])
                if not np.isfinite(eval_vals).all():
                    raise ValueError("non-finite RBF output")
            except (np.linalg.LinAlgError, ValueError):
                info["fallback"] = "idw"
                eval_vals = _eval_idw(xy, v, eval_xy, power, radius, neighbours)
        else:  # kriging
            eval_vals = np.empty(m, dtype=np.float64)
            assert krig_u is not None and krig_vg is not None
            try:
                for start in range(0, m, _IDW_CHUNK):
                    end = min(m, start + _IDW_CHUNK)
                    g_mat = variogram(
                        variogram_model,
                        cdist(eval_xy[start:end], xy),
                        krig_vg["nugget"],
                        krig_vg["sill"],
                        krig_vg["range"],
                    )
                    eval_vals[start:end] = g_mat @ krig_u[:n] + krig_u[n]
                if not np.isfinite(eval_vals).all():
                    raise ValueError("non-finite kriging output")
            except (np.linalg.LinAlgError, ValueError):
                info["fallback"] = "idw"
                eval_vals = _eval_idw(xy, v, eval_xy, power, radius, neighbours)

        out[active] = eval_vals

    valid_mask = np.isfinite(out)
    out_values = np.where(valid_mask, out, 0.0).astype("<f8", copy=False)
    out_valid = valid_mask.astype("u1", copy=False)
    return out_values, out_valid, info
