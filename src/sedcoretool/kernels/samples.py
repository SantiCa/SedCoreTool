"""Kernels for multiproxy sample building, resampling, depth-age conversion, and interval/rule labelling.

Implements the scientific calculations for ``multiproxy.samples/1`` and ``multiproxy.labels/1`` (decisions W1-W4, W6, W11-W17).
"""

from __future__ import annotations

import hashlib
import math
import struct
from collections import OrderedDict
from collections.abc import Callable, Sequence
from dataclasses import dataclass

import numpy as np

from .formula import fold_sum, to_fixed_vector

MAX_GRID_POINTS = 1_000_000
MAX_FEATURES = 64
MAX_RATIOS = 64
MAX_LAYERS = 128
MAX_CATEGORIES = 128
MAX_RULES = 256
MAX_RULE_CONDS = 16
MAX_NAME_BYTES = 256

MAX_CACHE_ENTRIES = 4
MAX_CACHE_BYTES = 16 * 1024 * 1024

RESAMPLE_MODES = ("interpolate", "interval_mean", "auto")
SCALING_MODES = ("global", "core", "none")
MISSING_MODES = ("drop", "mean")
AXES = ("depth", "age")
RULE_OPS = ("z>", "z<", ">", "<")

_GRID_EPS = 1e-9

# Bounded LRU cache shared across multiproxy methods in one worker process (decision W4).
_SAMPLES_CACHE: OrderedDict[tuple, tuple[int, SamplesResult]] = OrderedDict()
_SAMPLES_CACHE_BYTES = 0


@dataclass(frozen=True)
class CoreInput:
    """One core's axis and proxy series; non-finite or invalid entries are treated as missing."""

    depth: tuple[np.ndarray, np.ndarray] | None
    age: tuple[np.ndarray, np.ndarray] | None
    proxies: dict[str, tuple[np.ndarray, np.ndarray]]


@dataclass(frozen=True)
class RatioSpec:
    """Ratio feature ``a / b``."""

    a: str
    b: str


@dataclass(frozen=True)
class IntervalSpec:
    """One described interval for a core, layer, category, and axis."""

    core: int
    layer: int
    cat: int
    axis: int  # 0 = 'depth', 1 = 'age'
    start: float
    end: float


@dataclass(frozen=True)
class RuleCond:
    """One condition of a labelling rule."""

    feature: str
    op: str
    value: float


@dataclass(frozen=True)
class RuleSpec:
    """One labelling rule targeting a layer and category."""

    layer: int
    cat: int
    enabled: bool
    conds: tuple[RuleCond, ...]


@dataclass(frozen=True)
class SamplesResult:
    """Resampled sample matrix and per-core / global statistics (all arrays read-only when cached)."""

    n_samples: int
    grid_points: int
    interval_mean_series: int
    core_idx: np.ndarray       # f64 [N]
    x: np.ndarray              # f64 [N]
    depth: np.ndarray          # f64 [N]
    depth_valid: np.ndarray    # bool [N]
    age: np.ndarray            # f64 [N]
    age_valid: np.ndarray      # bool [N]
    raw: np.ndarray            # f64 [F, N]
    raw_valid: np.ndarray      # bool [F, N]
    t: np.ndarray              # f64 [F, N]
    t_valid: np.ndarray        # bool [F, N]
    zc: np.ndarray             # f64 [F, N]
    f: np.ndarray              # f64 [F, N]
    cats: np.ndarray           # f64 [C, N]
    mu: np.ndarray             # f64 [K + 1, F] (last row is global)
    sd: np.ndarray             # f64 [K + 1, F] (last row is global)

    def nbytes(self) -> int:
        return (
            self.core_idx.nbytes
            + self.x.nbytes
            + self.depth.nbytes
            + self.depth_valid.nbytes
            + self.age.nbytes
            + self.age_valid.nbytes
            + self.raw.nbytes
            + self.raw_valid.nbytes
            + self.t.nbytes
            + self.t_valid.nbytes
            + self.zc.nbytes
            + self.f.nbytes
            + self.cats.nbytes
            + self.mu.nbytes
            + self.sd.nbytes
        )

    def freeze(self) -> SamplesResult:
        for arr in (
            self.core_idx,
            self.x,
            self.depth,
            self.depth_valid,
            self.age,
            self.age_valid,
            self.raw,
            self.raw_valid,
            self.t,
            self.t_valid,
            self.zc,
            self.f,
            self.cats,
            self.mu,
            self.sd,
        ):
            arr.setflags(write=False)
        return self


def clear_samples_cache() -> None:
    """Clear the bounded in-process samples cache."""
    global _SAMPLES_CACHE_BYTES
    _SAMPLES_CACHE.clear()
    _SAMPLES_CACHE_BYTES = 0


def is_cached(key: tuple) -> bool:
    """Return whether ``key`` is currently resident in the samples cache."""
    return key in _SAMPLES_CACHE


def _cache_get(key: tuple) -> SamplesResult | None:
    entry = _SAMPLES_CACHE.get(key)
    if entry is None:
        return None
    _SAMPLES_CACHE.move_to_end(key)
    return entry[1]


def _cache_put(key: tuple, result: SamplesResult) -> None:
    global _SAMPLES_CACHE_BYTES
    nbytes = result.nbytes()
    if nbytes > MAX_CACHE_BYTES:
        return
    result.freeze()
    if key in _SAMPLES_CACHE:
        old_bytes, _ = _SAMPLES_CACHE.pop(key)
        _SAMPLES_CACHE_BYTES -= old_bytes
    while _SAMPLES_CACHE and (_SAMPLES_CACHE_BYTES + nbytes > MAX_CACHE_BYTES or len(_SAMPLES_CACHE) >= MAX_CACHE_ENTRIES):
        _, (evicted_bytes, _) = _SAMPLES_CACHE.popitem(last=False)
        _SAMPLES_CACHE_BYTES -= evicted_bytes
    _SAMPLES_CACHE[key] = (nbytes, result)
    _SAMPLES_CACHE_BYTES += nbytes


def feature_intervals_fingerprint(
    intervals: Sequence[IntervalSpec],
    feature_layer_map: dict[int, int],
) -> str:
    """Stable SHA-256 fingerprint of intervals belonging to feature layers only.

    Target-only interval edits do not alter this fingerprint, so cached samples remain valid (W4).
    """
    if not intervals or not feature_layer_map:
        return ""
    digest = hashlib.sha256()
    any_added = False
    for iv in intervals:
        feat_pos = feature_layer_map.get(iv.layer)
        if feat_pos is None:
            continue
        digest.update(struct.pack("<4i2d", iv.core, feat_pos, iv.cat, iv.axis, iv.start, iv.end))
        any_added = True
    return digest.hexdigest() if any_added else ""


def _finite_1d(xs, valid=None) -> np.ndarray:
    arr = np.asarray(xs, dtype=np.float64)
    mask = np.isfinite(arr)
    if valid is not None:
        mask = mask & np.asarray(valid, dtype=bool)
    return arr[mask]


def _grid_count_for_range(mn: float, hi: float, step: float, limit: int | None) -> tuple[int, int]:
    """Return ``(k0, count)`` for points ``(k0 + i) * step <= hi + 1e-9``.

    When ``limit is not None`` and ``count > limit``, returns early with ``count = limit + 1``.
    """
    if not (math.isfinite(mn) and math.isfinite(hi) and math.isfinite(step) and step > 0.0):
        return 0, (limit + 1) if limit is not None else 0
    hi_limit = hi + _GRID_EPS
    if not math.isfinite(hi_limit):
        return 0, (limit + 1) if limit is not None else MAX_GRID_POINTS + 1
    try:
        ratio = mn / step
    except OverflowError:
        ratio = math.copysign(math.inf, mn)
    if not math.isfinite(ratio):
        if ratio < 0:
            return 0, (limit + 1) if limit is not None else MAX_GRID_POINTS + 1
        return 0, 0
    k0 = math.ceil(ratio)
    try:
        lo_val = float(k0) * step
    except OverflowError:
        lo_val = math.copysign(math.inf, k0)
    if not math.isfinite(lo_val):
        if lo_val < 0:
            return k0, (limit + 1) if limit is not None else MAX_GRID_POINTS + 1
        return k0, 0
    if lo_val > hi_limit:
        return k0, 0

    def exceeds(idx: int) -> bool:
        try:
            v = float(k0 + idx) * step
        except OverflowError:
            return True
        return (not math.isfinite(v)) or v > hi_limit

    if limit is not None and not exceeds(limit):
        return k0, limit + 1

    # Binary search on monotonic non-decreasing f(i) = float(k0 + i) * step.
    if limit is not None:
        lo_i, hi_i = 1, limit + 1
    else:
        lo_i, hi_i = 1, 1
        while not exceeds(hi_i):
            if hi_i > MAX_GRID_POINTS:
                return k0, MAX_GRID_POINTS + 1
            lo_i = hi_i
            hi_i *= 2
    while lo_i < hi_i:
        mid = (lo_i + hi_i) // 2
        if exceeds(mid):
            hi_i = mid
        else:
            lo_i = mid + 1
    return k0, lo_i


def count_grid_points(cores_axes: Sequence[np.ndarray | tuple[np.ndarray, np.ndarray] | None], step: float) -> int:
    """Count total sample grid points across cores without allocating grids (decision W11, W13).

    Returns early (> MAX_GRID_POINTS) if exceeded or overflowing.
    """
    if isinstance(step, bool) or not isinstance(step, (int, float)) or not math.isfinite(step) or step <= 0.0:
        return 0
    step_f = float(step)
    total = 0
    for item in cores_axes:
        if item is None:
            continue
        if isinstance(item, tuple):
            xs, x_valid = item
            valid = _finite_1d(xs, x_valid)
        else:
            valid = _finite_1d(item)
        if valid.size < 2:
            continue
        mn = float(valid.min())
        hi = float(valid.max())
        rem = MAX_GRID_POINTS - total
        _, count = _grid_count_for_range(mn, hi, step_f, rem)
        total += count
        if total > MAX_GRID_POINTS:
            return total
    return total


def build_grid(xs_valid: np.ndarray, step: float) -> np.ndarray:
    """Build the sample grid on one core's axis (decision W11): ``to_fixed_number((k0 + i) * step, 10)``."""
    arr = _finite_1d(xs_valid)
    if arr.size < 2 or not (math.isfinite(step) and step > 0.0):
        return np.empty(0, dtype=np.float64)
    mn = float(arr.min())
    hi = float(arr.max())
    k0, count = _grid_count_for_range(mn, hi, float(step), MAX_GRID_POINTS)
    if count > MAX_GRID_POINTS:
        raise ValueError("too_many_samples")
    if count == 0:
        return np.empty(0, dtype=np.float64)
    if abs(k0) + count <= 2**53:
        raw = (float(k0) + np.arange(count, dtype=np.float64)) * float(step)
    else:
        raw = np.array([float(k0 + i) * float(step) for i in range(count)], dtype=np.float64)
    return to_fixed_vector(raw, 10)


def _sorted_pairs(
    xs: np.ndarray,
    ys: np.ndarray,
    x_valid: np.ndarray | None = None,
    y_valid: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    x_arr = np.asarray(xs, dtype=np.float64)
    y_arr = np.asarray(ys, dtype=np.float64)
    mask = np.isfinite(x_arr) & np.isfinite(y_arr)
    if x_valid is not None:
        mask = mask & np.asarray(x_valid, dtype=bool)
    if y_valid is not None:
        mask = mask & np.asarray(y_valid, dtype=bool)
    xf = x_arr[mask]
    yf = y_arr[mask]
    if xf.size == 0:
        return xf, yf
    order = np.argsort(xf, kind="stable")
    return xf[order], yf[order]


def _median_spacing_from_sorted(x_sorted: np.ndarray) -> float | None:
    if x_sorted.size < 2:
        return None
    diffs = np.diff(x_sorted)
    pos = np.sort(diffs[diffs > 0.0])
    if pos.size == 0:
        return None
    return float(pos[pos.size >> 1])


def series_median_spacing(
    xs: np.ndarray,
    ys: np.ndarray,
    x_valid: np.ndarray | None = None,
    y_valid: np.ndarray | None = None,
) -> float | None:
    """Median positive spacing of finite ``(x, y)`` pairs, matching ``core.js::seriesGap``."""
    x_sorted, _ = _sorted_pairs(xs, ys, x_valid, y_valid)
    return _median_spacing_from_sorted(x_sorted)


def auto_gap(
    xs: np.ndarray,
    ys: np.ndarray,
    x_valid: np.ndarray | None = None,
    y_valid: np.ndarray | None = None,
) -> float:
    """Default maximum gap bridged by interpolation: ``3 * median_spacing`` or ``math.inf``."""
    med = series_median_spacing(xs, ys, x_valid, y_valid)
    return 3.0 * med if med is not None else math.inf


def _linear_resample_sorted(x_sorted: np.ndarray, y_sorted: np.ndarray, grid: np.ndarray, max_gap: float) -> tuple[np.ndarray, np.ndarray]:
    n = grid.size
    values = np.zeros(n, dtype=np.float64)
    valid = np.zeros(n, dtype=bool)
    m = x_sorted.size
    if m == 0 or n == 0:
        return values, valid
    if m == 1:
        hit = grid == x_sorted[0]
        values[hit] = y_sorted[0]
        valid[hit] = True
        return values, valid

    inside = (grid >= x_sorted[0]) & (grid <= x_sorted[-1])
    if not np.any(inside):
        return values, valid

    g = grid[inside]
    lo = np.clip(np.searchsorted(x_sorted, g, side="right") - 1, 0, m - 2)
    hi = lo + 1
    x_lo = x_sorted[lo]
    x_hi = x_sorted[hi]
    y_lo = y_sorted[lo]
    y_hi = y_sorted[hi]

    exact_lo = x_lo == g
    exact_hi = (~exact_lo) & (x_hi == g)
    span = x_hi - x_lo
    gap_ok = span <= max_gap

    need_interp = (~exact_lo) & (~exact_hi) & gap_ok
    interp = np.zeros_like(g)
    if np.any(need_interp):
        s_need = span[need_interp]
        safe_span = np.where(s_need != 0.0, s_need, 1.0)
        with np.errstate(all="ignore"):
            frac = (g[need_interp] - x_lo[need_interp]) / safe_span
            moved = frac * (y_hi[need_interp] - y_lo[need_interp])
            interp_vals = np.where(s_need != 0.0, y_lo[need_interp] + moved, y_lo[need_interp])
        interp[need_interp] = interp_vals

    res = np.where(exact_lo, y_lo, np.where(exact_hi, y_hi, interp))
    ok = exact_lo | exact_hi | (gap_ok & np.isfinite(res))
    res = np.where(ok, res, 0.0)
    values[inside] = res
    valid[inside] = ok
    return values, valid


def _sequential_window_sum(y_sorted: np.ndarray, left: int, right: int) -> float:
    count = right - left
    if count == 1:
        return float(y_sorted[left])
    if count == 2:
        return float(y_sorted[left]) + float(y_sorted[left + 1])
    if count <= 64:
        acc = 0.0
        for val in y_sorted[left:right].tolist():
            acc += val
        return acc
    return fold_sum(y_sorted[left:right])


def resample_series(
    xs: np.ndarray,
    ys: np.ndarray,
    grid: np.ndarray,
    *,
    step: float,
    mode: str = "interpolate",
    max_gap: float | None = None,
    x_valid: np.ndarray | None = None,
    y_valid: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray, bool]:
    """Resample ``(xs, ys)`` onto ``grid`` using ``'interpolate'``, ``'interval_mean'``, or ``'auto'`` (W16).

    Returns ``(values, valid, used_interval_mean)``.
    """
    if mode not in RESAMPLE_MODES:
        raise ValueError(f"Unsupported resample mode: {mode!r}")
    x_sorted, y_sorted = _sorted_pairs(xs, ys, x_valid, y_valid)
    n = grid.size
    if x_sorted.size == 0 or n == 0:
        return np.zeros(n, dtype=np.float64), np.zeros(n, dtype=bool), False

    med = _median_spacing_from_sorted(x_sorted)
    if mode == "auto":
        use_mean = med is not None and step > med
    else:
        use_mean = mode == "interval_mean"

    effective_gap = (3.0 * med if med is not None else math.inf) if max_gap is None else float(max_gap)

    if not use_mean:
        values, valid = _linear_resample_sorted(x_sorted, y_sorted, grid, effective_gap)
        return values, valid, False

    half = float(step) / 2.0
    lefts = np.searchsorted(x_sorted, grid - half, side="left")
    rights = np.searchsorted(x_sorted, grid + half, side="left")

    values = np.zeros(n, dtype=np.float64)
    valid = np.zeros(n, dtype=bool)
    empty_indices = []
    for i in range(n):
        left = int(lefts[i])
        right = int(rights[i])
        count = right - left
        if count > 0:
            mean_val = _sequential_window_sum(y_sorted, left, right) / count
            if math.isfinite(mean_val):
                values[i] = mean_val
                valid[i] = True
        else:
            empty_indices.append(i)

    if empty_indices:
        idx_arr = np.asarray(empty_indices, dtype=np.intp)
        fb_vals, fb_valid = _linear_resample_sorted(x_sorted, y_sorted, grid[idx_arr], effective_gap)
        values[idx_arr] = fb_vals
        valid[idx_arr] = fb_valid

    return values, valid, True


def convert_axis(
    core: CoreInput,
    values: np.ndarray,
    valid: np.ndarray | None = None,
    *,
    from_axis: str,
    to_axis: str,
    clamp: bool = False,
) -> tuple[np.ndarray, np.ndarray]:
    """Convert values between ``'depth'`` and ``'age'`` using ``core``'s row relation (``geo.js::coreConverter``)."""
    vals = np.asarray(values, dtype=np.float64)
    mask = np.isfinite(vals)
    if valid is not None:
        mask = mask & np.asarray(valid, dtype=bool)
    if from_axis == to_axis:
        return np.where(mask, vals, 0.0), mask.copy()

    n = vals.size
    if core.depth is None or core.age is None or n == 0:
        return np.zeros(n, dtype=np.float64), np.zeros(n, dtype=bool)

    d_vals, d_valid = core.depth
    a_vals, a_valid = core.age
    if from_axis == "depth":
        src_raw, dst_raw = d_vals, a_vals
        src_v, dst_v = d_valid, a_valid
    else:
        src_raw, dst_raw = a_vals, d_vals
        src_v, dst_v = a_valid, d_valid

    x_sorted, y_sorted = _sorted_pairs(src_raw, dst_raw, src_v, dst_v)
    m = x_sorted.size
    if m == 0:
        return np.zeros(n, dtype=np.float64), np.zeros(n, dtype=bool)

    out_vals = np.zeros(n, dtype=np.float64)
    out_valid = np.zeros(n, dtype=bool)
    if not np.any(mask):
        return out_vals, out_valid

    q = vals[mask]
    if clamp:
        q = np.clip(q, x_sorted[0], x_sorted[-1])
        inside = np.ones(q.size, dtype=bool)
    else:
        inside = (q >= x_sorted[0]) & (q <= x_sorted[-1])

    if not np.any(inside):
        return out_vals, out_valid

    q_in = q[inside]
    if m == 1:
        res = np.full(q_in.size, y_sorted[0], dtype=np.float64)
        ok = np.isfinite(res)
    else:
        lo = np.clip(np.searchsorted(x_sorted, q_in, side="right") - 1, 0, m - 2)
        hi = lo + 1
        x_lo = x_sorted[lo]
        y_lo = y_sorted[lo]
        span = x_sorted[hi] - x_lo
        safe_span = np.where(span != 0.0, span, 1.0)
        with np.errstate(all="ignore"):
            fraction = (q_in - x_lo) / safe_span
            moved = fraction * (y_sorted[hi] - y_lo)
            res = np.where(span != 0.0, y_lo + moved, y_lo)
        ok = np.isfinite(res)
        res = np.where(ok, res, 0.0)

    mask_indices = np.flatnonzero(mask)[inside]
    out_vals[mask_indices[ok]] = res[ok]
    out_valid[mask_indices[ok]] = True
    return out_vals, out_valid


def _feature_series(core: CoreInput, name: str, ratios: Sequence[RatioSpec]) -> tuple[np.ndarray, np.ndarray] | None:
    if name in core.proxies:
        vals, valid = core.proxies[name]
        v_arr = np.asarray(vals, dtype=np.float64)
        m_arr = np.asarray(valid, dtype=bool) & np.isfinite(v_arr)
        return np.where(m_arr, v_arr, 0.0), m_arr
    for ratio in ratios:
        if f"{ratio.a}/{ratio.b}" == name:
            if ratio.a not in core.proxies or ratio.b not in core.proxies:
                return None
            a_vals, a_valid = core.proxies[ratio.a]
            b_vals, b_valid = core.proxies[ratio.b]
            a_arr = np.asarray(a_vals, dtype=np.float64)
            b_arr = np.asarray(b_vals, dtype=np.float64)
            ok = (
                np.asarray(a_valid, dtype=bool)
                & np.asarray(b_valid, dtype=bool)
                & np.isfinite(a_arr)
                & np.isfinite(b_arr)
                & (b_arr != 0.0)
            )
            with np.errstate(all="ignore"):
                quotient = np.where(ok, a_arr / np.where(ok, b_arr, 1.0), 0.0)
            ok = ok & np.isfinite(quotient)
            return np.where(ok, quotient, 0.0), ok
    return None


def _col_stats(vals: np.ndarray) -> tuple[float, float]:
    """Population mean and standard deviation in row order; empty -> (0.0, 1.0), sd == 0 -> 1.0."""
    n = vals.size
    if n == 0:
        return 0.0, 1.0
    m = fold_sum(vals) / n
    if not math.isfinite(m):
        raise ValueError("non_finite_stats")
    with np.errstate(all="ignore"):
        d = vals - m
        sq_sum = fold_sum(d * d)
    if not math.isfinite(sq_sum):
        raise ValueError("non_finite_stats")
    sd = math.sqrt(sq_sum / n)
    if not math.isfinite(sd):
        raise ValueError("non_finite_stats")
    return m, (sd if sd != 0.0 else 1.0)


def _convert_intervals(
    intervals: Sequence[IntervalSpec],
    core: CoreInput | None,
    target_axis: str,
) -> list[tuple[int, int, float, float]]:
    """Convert intervals for one core onto ``target_axis`` with clamping; returns ``(layer, cat, start, end)``."""
    if not intervals:
        return []
    target_code = 1 if target_axis == "age" else 0
    need_from_axis: dict[int, list[int]] = {}
    for idx, iv in enumerate(intervals):
        if iv.axis != target_code:
            need_from_axis.setdefault(iv.axis, []).append(idx)

    converted_bounds: dict[int, tuple[float, float] | None] = {}
    if need_from_axis and core is not None:
        for src_code, indices in need_from_axis.items():
            src_axis = "age" if src_code == 1 else "depth"
            starts = np.array([intervals[i].start for i in indices], dtype=np.float64)
            ends = np.array([intervals[i].end for i in indices], dtype=np.float64)
            s_conv, s_ok = convert_axis(core, starts, np.ones(len(indices), dtype=bool), from_axis=src_axis, to_axis=target_axis, clamp=True)
            e_conv, e_ok = convert_axis(core, ends, np.ones(len(indices), dtype=bool), from_axis=src_axis, to_axis=target_axis, clamp=True)
            for k, orig_idx in enumerate(indices):
                if not (s_ok[k] and e_ok[k]):
                    converted_bounds[orig_idx] = None
                else:
                    a, b = float(s_conv[k]), float(e_conv[k])
                    if a == b:
                        converted_bounds[orig_idx] = None
                    else:
                        converted_bounds[orig_idx] = (min(a, b), max(a, b))

    out: list[tuple[int, int, float, float]] = []
    for idx, iv in enumerate(intervals):
        if iv.axis == target_code:
            out.append((iv.layer, iv.cat, iv.start, iv.end))
        elif core is not None:
            pair = converted_bounds.get(idx)
            if pair is not None:
                out.append((iv.layer, iv.cat, pair[0], pair[1]))
    return out


def _interval_membership_mask(grid_x: np.ndarray, bounds: Sequence[tuple[float, float]]) -> np.ndarray:
    """Return 0.0/1.0 float64 array where ``grid_x`` falls in any half-open ``[start, end)`` interval."""
    n = grid_x.size
    out = np.zeros(n, dtype=np.float64)
    if n == 0 or not bounds:
        return out
    for start, end in bounds:
        hit = (grid_x >= start) & (grid_x < end)
        if np.any(hit):
            out[hit] = 1.0
    return out


def build_samples(
    cores: Sequence[CoreInput],
    *,
    axis: str,
    step: float,
    features: Sequence[str],
    ratios: Sequence[RatioSpec] = (),
    logs: Sequence[str] = (),
    scaling: str = "global",
    missing: str = "drop",
    resample: str = "interpolate",
    max_gap: float | None = None,
    feature_layer_cats: Sequence[int] = (),
    feature_layer_map: dict[int, int] | None = None,
    intervals: Sequence[IntervalSpec] = (),
    cache_key: tuple | None = None,
    check_cancel: Callable[[], None] | None = None,
) -> SamplesResult:
    """Build resampled samples across all cores (decisions W11-W16)."""
    if cache_key is not None:
        cached = _cache_get(cache_key)
        if cached is not None:
            return cached

    if check_cancel is not None:
        check_cancel()

    core_axes = [(c.age if axis == "age" else c.depth) for c in cores]
    grid_points = count_grid_points(core_axes, step)
    if grid_points > MAX_GRID_POINTS:
        raise ValueError("too_many_samples")

    f_count = len(features)
    k_count = len(cores)
    c_count = sum(feature_layer_cats)
    logs_set = set(logs)
    is_logged = [name in logs_set for name in features]

    if feature_layer_map is None:
        feature_layer_map = {i: i for i in range(len(feature_layer_cats))}

    layer_cat_offsets: list[int] = []
    running_offset = 0
    for n_cats in feature_layer_cats:
        layer_cat_offsets.append(running_offset)
        running_offset += n_cats

    iv_by_core: dict[int, list[IntervalSpec]] = {}
    if intervals and feature_layer_map:
        for iv in intervals:
            if iv.layer in feature_layer_map:
                iv_by_core.setdefault(iv.core, []).append(iv)

    mu = np.zeros((k_count + 1, f_count), dtype=np.float64)
    sd = np.ones((k_count + 1, f_count), dtype=np.float64)

    chunks_core: list[np.ndarray] = []
    chunks_x: list[np.ndarray] = []
    chunks_depth: list[np.ndarray] = []
    chunks_depth_valid: list[np.ndarray] = []
    chunks_age: list[np.ndarray] = []
    chunks_age_valid: list[np.ndarray] = []
    chunks_raw: list[np.ndarray] = []
    chunks_raw_valid: list[np.ndarray] = []
    chunks_t: list[np.ndarray] = []
    chunks_t_valid: list[np.ndarray] = []
    chunks_zc: list[np.ndarray] = []
    chunks_cats: list[np.ndarray] = []

    interval_mean_series = 0

    for k, core in enumerate(cores):
        if check_cancel is not None:
            check_cancel()
        axis_pair = core.age if axis == "age" else core.depth
        if axis_pair is None:
            continue
        xs_raw, xs_valid_mask = axis_pair
        xs_valid = _finite_1d(xs_raw, xs_valid_mask)
        if xs_valid.size < 2:
            continue
        grid = build_grid(xs_valid, step)
        if grid.size == 0:
            continue

        grid_len = grid.size
        all_grid_valid = np.ones(grid_len, dtype=bool)
        if axis == "depth":
            d_vals, d_ok = grid.copy(), all_grid_valid
            a_vals, a_ok = convert_axis(core, grid, all_grid_valid, from_axis="depth", to_axis="age", clamp=False)
        else:
            a_vals, a_ok = grid.copy(), all_grid_valid
            d_vals, d_ok = convert_axis(core, grid, all_grid_valid, from_axis="age", to_axis="depth", clamp=False)

        raw_cols = np.zeros((f_count, grid_len), dtype=np.float64)
        raw_ok = np.zeros((f_count, grid_len), dtype=bool)
        t_cols = np.zeros((f_count, grid_len), dtype=np.float64)
        t_ok = np.zeros((f_count, grid_len), dtype=bool)

        for j, feat_name in enumerate(features):
            series = _feature_series(core, feat_name, ratios)
            if series is None:
                continue
            s_vals, s_valid = series
            r_vals, r_ok, used_mean = resample_series(
                xs_raw,
                s_vals,
                grid,
                step=step,
                mode=resample,
                max_gap=max_gap,
                x_valid=xs_valid_mask,
                y_valid=s_valid,
            )
            if used_mean:
                interval_mean_series += 1
            raw_cols[j] = r_vals
            raw_ok[j] = r_ok
            if is_logged[j]:
                pos = r_ok & (r_vals > 0.0)
                with np.errstate(all="ignore"):
                    logged = np.where(pos, np.log10(np.where(pos, r_vals, 1.0)), 0.0)
                pos = pos & np.isfinite(logged)
                t_cols[j] = np.where(pos, logged, 0.0)
                t_ok[j] = pos
            else:
                t_cols[j] = r_vals
                t_ok[j] = r_ok

        if f_count == 0:
            keep = np.ones(grid_len, dtype=bool)
        elif missing == "mean":
            keep = np.any(t_ok, axis=0)
        else:
            keep = np.all(t_ok, axis=0)

        n_kept = int(np.count_nonzero(keep))
        if n_kept == 0:
            continue

        x_kept = grid[keep]
        t_kept = t_cols[:, keep]
        t_ok_kept = t_ok[:, keep]
        zc_kept = np.zeros((f_count, n_kept), dtype=np.float64)
        for j in range(f_count):
            present_j = t_ok_kept[j]
            m_j, sd_j = _col_stats(t_kept[j, present_j])
            mu[k, j] = m_j
            sd[k, j] = sd_j
            if np.any(present_j):
                with np.errstate(all="ignore"):
                    z_vals = (t_kept[j, present_j] - m_j) / sd_j
                if not np.all(np.isfinite(z_vals)):
                    raise ValueError("non_finite_stats")
                zc_kept[j, present_j] = z_vals

        cats_kept = np.zeros((c_count, n_kept), dtype=np.float64)
        if c_count > 0:
            core_ivs = _convert_intervals(iv_by_core.get(k, ()), core, axis)
            groups: dict[tuple[int, int], list[tuple[float, float]]] = {}
            for orig_layer, cat, start, end in core_ivs:
                feat_pos = feature_layer_map.get(orig_layer)
                if feat_pos is not None and 0 <= cat < feature_layer_cats[feat_pos]:
                    groups.setdefault((feat_pos, cat), []).append((start, end))
            for (feat_pos, cat), bounds in groups.items():
                col_idx = layer_cat_offsets[feat_pos] + cat
                cats_kept[col_idx] = _interval_membership_mask(x_kept, bounds)

        chunks_core.append(np.full(n_kept, float(k), dtype=np.float64))
        chunks_x.append(x_kept)
        chunks_depth.append(d_vals[keep])
        chunks_depth_valid.append(d_ok[keep])
        chunks_age.append(a_vals[keep])
        chunks_age_valid.append(a_ok[keep])
        chunks_raw.append(raw_cols[:, keep])
        chunks_raw_valid.append(raw_ok[:, keep])
        chunks_t.append(t_kept)
        chunks_t_valid.append(t_ok_kept)
        chunks_zc.append(zc_kept)
        chunks_cats.append(cats_kept)

    n_samples = sum(chunk.size for chunk in chunks_x)
    if n_samples == 0:
        out_res = SamplesResult(
            n_samples=0,
            grid_points=grid_points,
            interval_mean_series=interval_mean_series,
            core_idx=np.empty(0, dtype=np.float64),
            x=np.empty(0, dtype=np.float64),
            depth=np.empty(0, dtype=np.float64),
            depth_valid=np.empty(0, dtype=bool),
            age=np.empty(0, dtype=np.float64),
            age_valid=np.empty(0, dtype=bool),
            raw=np.empty((f_count, 0), dtype=np.float64),
            raw_valid=np.empty((f_count, 0), dtype=bool),
            t=np.empty((f_count, 0), dtype=np.float64),
            t_valid=np.empty((f_count, 0), dtype=bool),
            zc=np.empty((f_count, 0), dtype=np.float64),
            f=np.empty((f_count, 0), dtype=np.float64),
            cats=np.empty((c_count, 0), dtype=np.float64),
            mu=mu,
            sd=sd,
        )
        if cache_key is not None:
            _cache_put(cache_key, out_res)
        return out_res

    core_idx = np.concatenate(chunks_core)
    x_all = np.concatenate(chunks_x)
    depth_all = np.concatenate(chunks_depth)
    depth_ok_all = np.concatenate(chunks_depth_valid)
    age_all = np.concatenate(chunks_age)
    age_ok_all = np.concatenate(chunks_age_valid)
    raw_all = np.concatenate(chunks_raw, axis=1) if f_count else np.empty((0, n_samples), dtype=np.float64)
    raw_ok_all = np.concatenate(chunks_raw_valid, axis=1) if f_count else np.empty((0, n_samples), dtype=bool)
    t_all = np.concatenate(chunks_t, axis=1) if f_count else np.empty((0, n_samples), dtype=np.float64)
    t_ok_all = np.concatenate(chunks_t_valid, axis=1) if f_count else np.empty((0, n_samples), dtype=bool)
    zc_all = np.concatenate(chunks_zc, axis=1) if f_count else np.empty((0, n_samples), dtype=np.float64)
    cats_all = np.concatenate(chunks_cats, axis=1) if c_count else np.empty((0, n_samples), dtype=np.float64)

    for j in range(f_count):
        present_j = t_ok_all[j]
        m_g, sd_g = _col_stats(t_all[j, present_j])
        mu[k_count, j] = m_g
        sd[k_count, j] = sd_g

    if scaling == "core":
        f_all = zc_all.copy()
    else:
        f_all = np.zeros((f_count, n_samples), dtype=np.float64)
        for j in range(f_count):
            present_j = t_ok_all[j]
            m_g = mu[k_count, j]
            sd_g = sd[k_count, j]
            if scaling == "none":
                f_all[j] = np.where(present_j, t_all[j], m_g)
            else:
                if np.any(present_j):
                    with np.errstate(all="ignore"):
                        scaled = (t_all[j, present_j] - m_g) / sd_g
                    if not np.all(np.isfinite(scaled)):
                        raise ValueError("non_finite_stats")
                    f_all[j, present_j] = scaled

    out_res = SamplesResult(
        n_samples=n_samples,
        grid_points=grid_points,
        interval_mean_series=interval_mean_series,
        core_idx=core_idx,
        x=x_all,
        depth=depth_all,
        depth_valid=depth_ok_all,
        age=age_all,
        age_valid=age_ok_all,
        raw=raw_all,
        raw_valid=raw_ok_all,
        t=t_all,
        t_valid=t_ok_all,
        zc=zc_all,
        f=f_all,
        cats=cats_all,
        mu=mu,
        sd=sd,
    )
    if cache_key is not None:
        _cache_put(cache_key, out_res)
    return out_res


def _first_interval_match(xs: np.ndarray, intervals: Sequence[tuple[int, float, float]]) -> tuple[np.ndarray, np.ndarray]:
    """First half-open interval ``[start, end)`` in original order for each ``x`` in ``xs``."""
    n = xs.size
    cats = np.zeros(n, dtype=np.float64)
    matched = np.zeros(n, dtype=bool)
    if n == 0 or not intervals:
        return cats, matched

    # Fast path when intervals are non-overlapping and sorted by start; otherwise preserve exact original order.
    sorted_ivs = sorted(intervals, key=lambda item: item[1])
    non_overlapping = all(sorted_ivs[i - 1][2] <= sorted_ivs[i][1] for i in range(1, len(sorted_ivs)))
    if non_overlapping:
        starts = np.array([item[1] for item in sorted_ivs], dtype=np.float64)
        ends = np.array([item[2] for item in sorted_ivs], dtype=np.float64)
        cat_ids = np.array([float(item[0]) for item in sorted_ivs], dtype=np.float64)
        idx = np.searchsorted(starts, xs, side="right") - 1
        in_bounds = idx >= 0
        if np.any(in_bounds):
            cand = idx[in_bounds]
            hit = xs[in_bounds] < ends[cand]
            hit_pos = np.flatnonzero(in_bounds)[hit]
            cats[hit_pos] = cat_ids[cand[hit]]
            matched[hit_pos] = True
        return cats, matched

    remaining = np.ones(n, dtype=bool)
    for cat, start, end in intervals:
        if not np.any(remaining):
            break
        hit = remaining & (xs >= start) & (xs < end)
        if np.any(hit):
            cats[hit] = float(cat)
            matched[hit] = True
            remaining[hit] = False
    return cats, matched


def label_samples(
    samples: SamplesResult,
    *,
    cores: Sequence[CoreInput],
    axis: str,
    target_layers: Sequence[int],
    feature_names: Sequence[str],
    intervals: Sequence[IntervalSpec] = (),
    rules: Sequence[RuleSpec] = (),
    check_cancel: Callable[[], None] | None = None,
) -> tuple[np.ndarray, np.ndarray, list[int]]:
    """Evaluate interval labels and rule labels for every target layer (W17).

    Returns ``(values, valid, missing_var_counts)`` where ``values`` and ``valid`` have shape ``(2 * TL, N)``
    with columns ``iv0, rule0, ..., iv<TL-1>, rule<TL-1>``, and ``missing_var_counts`` has length ``len(rules)``.
    """
    n = samples.n_samples
    tl = len(target_layers)
    values = np.zeros((2 * tl, n), dtype=np.float64)
    valid = np.zeros((2 * tl, n), dtype=bool)

    # First occurrence wins, matching JavaScript Array.prototype.indexOf.
    feature_index: dict[str, int] = {}
    for idx, name in enumerate(feature_names):
        if name not in feature_index:
            feature_index[name] = idx

    missing_var_counts = [sum(1 for cond in rule.conds if cond.feature not in feature_index) for rule in rules]

    if n == 0 or tl == 0:
        return values, valid, missing_var_counts

    f_count = samples.raw.shape[0]
    target_pos = {layer_idx: pos for pos, layer_idx in enumerate(target_layers)}

    # Interval labels per (core, target_layer) in original interval order.
    iv_by_core: dict[int, list[IntervalSpec]] = {}
    for iv in intervals:
        if iv.layer in target_pos:
            iv_by_core.setdefault(iv.core, []).append(iv)

    core_row_indices: dict[int, np.ndarray] = {}
    for k in range(len(cores)):
        idx = np.flatnonzero(samples.core_idx == float(k))
        if idx.size:
            core_row_indices[k] = idx

    for k, row_idx in core_row_indices.items():
        if check_cancel is not None:
            check_cancel()
        core_ivs = iv_by_core.get(k)
        if not core_ivs:
            continue
        converted = _convert_intervals(core_ivs, cores[k], axis)
        by_target: dict[int, list[tuple[int, float, float]]] = {}
        for layer_idx, cat, start, end in converted:
            t_idx = target_pos.get(layer_idx)
            if t_idx is not None:
                by_target.setdefault(t_idx, []).append((cat, start, end))
        x_core = samples.x[row_idx]
        for t_idx, iv_list in by_target.items():
            iv_cats, iv_matched = _first_interval_match(x_core, iv_list)
            col = 2 * t_idx
            values[col, row_idx[iv_matched]] = iv_cats[iv_matched]
            valid[col, row_idx[iv_matched]] = True

    # Enabled rules per target layer in rule order.
    rules_by_target: dict[int, list[RuleSpec]] = {}
    for rule_idx, rule in enumerate(rules):
        if not rule.enabled or not rule.conds or missing_var_counts[rule_idx] > 0:
            continue
        t_idx = target_pos.get(rule.layer)
        if t_idx is not None:
            rules_by_target.setdefault(t_idx, []).append(rule)

    for t_idx, layer_rules in rules_by_target.items():
        if check_cancel is not None:
            check_cancel()
        col = 2 * t_idx + 1
        remaining = np.ones(n, dtype=bool)
        for rule in layer_rules:
            if not np.any(remaining):
                break
            match = remaining.copy()
            for cond in rule.conds:
                j = feature_index[cond.feature]
                if j < f_count:
                    # `z>` / `z<` uses per-core zc when raw is valid (geo.js::ruleMatches).
                    vals = samples.zc[j] if cond.op.startswith("z") else samples.raw[j]
                    match = match & samples.raw_valid[j]
                else:
                    # 0/1 category feature columns compare 0 or 1 directly for both `z` and raw ops (W17).
                    vals = samples.cats[j - f_count]
                if cond.op.endswith(">"):
                    match = match & (vals > cond.value)
                else:
                    match = match & (vals < cond.value)
                if not np.any(match):
                    break
            if np.any(match):
                values[col, match] = float(rule.cat)
                valid[col, match] = True
                remaining[match] = False

    return values, valid, missing_var_counts
