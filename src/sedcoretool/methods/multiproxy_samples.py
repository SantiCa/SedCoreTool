"""Engine method ``multiproxy.samples/1``: resampled multi-core sample matrix and statistics.

Implements decisions W1-W4, W6, W11-W16.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np

from ..kernels.samples import (
    AXES,
    MAX_CATEGORIES,
    MAX_FEATURES,
    MAX_GRID_POINTS,
    MAX_LAYERS,
    MAX_NAME_BYTES,
    MAX_RATIOS,
    MISSING_MODES,
    RESAMPLE_MODES,
    SCALING_MODES,
    CoreInput,
    IntervalSpec,
    RatioSpec,
    build_samples,
    count_grid_points,
    feature_intervals_fingerprint,
)
from ..kernels.samples import (
    is_cached as _is_cached,
)
from .errors import Cancelled
from .validation import MAX_TABLE_COLUMNS, MAX_TABLE_DATA_BYTES, MAX_TABLE_ROWS, boolean, fail, integer, number, record, table

NAME = "multiproxy.samples/1"
INPUT_NAMES = ("settings", "intervals", "intervals_values", "intervals_valid")
MAX_FAMILY_CORES = 128

_CORE_INPUT_RE = re.compile(r"^core(0|[1-9][0-9]{0,2})(|_values|_valid)$")
_INTERVAL_COLUMNS = ("core", "layer", "cat", "axis", "from", "to")
_REQUIRED_SAMPLE_SETTINGS = frozenset(
    ("version", "axis", "step", "scaling", "missing", "max_gap", "features", "ratios", "logs", "layers", "cores")
)
_ALLOWED_SAMPLE_SETTINGS = _REQUIRED_SAMPLE_SETTINGS | frozenset(("resample",))


@dataclass(frozen=True)
class CoreMeta:
    table_index: int
    has_age: bool


@dataclass(frozen=True)
class Snapshot:
    axis: str
    step: float
    scaling: str
    missing: str
    resample: str
    max_gap: float | None
    features: tuple[str, ...]
    ratios: tuple[RatioSpec, ...]
    logs: tuple[str, ...]
    feature_layer_cats: tuple[int, ...]
    core_meta: tuple[CoreMeta, ...]
    cores: tuple[CoreInput, ...]
    intervals: tuple[IntervalSpec, ...]
    cache_key: tuple | None
    samples_columns: tuple[str, ...]
    stats_columns: tuple[str, ...]


@dataclass
class Result:
    dimensions: dict
    columns: dict
    tables: dict
    summary: dict


def new_memo() -> dict:
    """Worker-owned per-method statistics for ``multiproxy.samples/1``."""
    return {"hits": 0, "misses": 0}


def bounded_name(value, field: str) -> str:
    """Non-empty UTF-8 string of at most ``MAX_NAME_BYTES`` bytes."""
    if not isinstance(value, str) or not value:
        fail("INVALID_REQUEST", field)
    try:
        size = len(value.encode("utf-8"))
    except UnicodeEncodeError:
        fail("INVALID_REQUEST", field)
    if size > MAX_NAME_BYTES:
        fail("LIMIT_EXCEEDED", field)
    return value


def check_project_inputs(inputs: dict) -> tuple[bool, int]:
    """Validate fixed inputs, optional ``intervals`` all-or-none, and contiguous ``core0..core<K-1>``."""
    if not isinstance(inputs, dict) or inputs.get("settings") is None:
        fail("INVALID_REQUEST", "inputs")

    iv_names = ("intervals", "intervals_values", "intervals_valid")
    iv_present = [inputs.get(name) is not None for name in iv_names]
    if any(iv_present) and not all(iv_present):
        fail("INVALID_REQUEST", "inputs")
    has_intervals = all(iv_present)

    core_suffixes: dict[int, set[str]] = {}
    for key, val in inputs.items():
        if key in INPUT_NAMES:
            continue
        match = _CORE_INPUT_RE.fullmatch(key)
        if not match or val is None:
            fail("INVALID_REQUEST", "inputs")
        idx = int(match.group(1))
        if idx >= MAX_FAMILY_CORES:
            fail("INVALID_REQUEST", "inputs")
        core_suffixes.setdefault(idx, set()).add(match.group(2))

    k_count = len(core_suffixes)
    if set(core_suffixes) != set(range(k_count)) or any(suffixes != {"", "_values", "_valid"} for suffixes in core_suffixes.values()):
        fail("INVALID_REQUEST", "inputs")
    return has_intervals, k_count


def parse_sample_settings(raw, k_count: int, *, extra_required: frozenset[str] = frozenset(), extra_optional: frozenset[str] = frozenset()) -> dict:
    """Validate common sample settings fields strictly."""
    if not isinstance(raw, dict):
        fail("INVALID_REQUEST", "settings")
    required = _REQUIRED_SAMPLE_SETTINGS | extra_required
    allowed = _ALLOWED_SAMPLE_SETTINGS | extra_required | extra_optional
    keys = set(raw)
    if not required <= keys or not keys <= allowed:
        fail("INVALID_REQUEST", "settings")
    if type(raw["version"]) is not int or raw["version"] != 1:
        fail("UNSUPPORTED_INPUT", "settings")

    axis = raw["axis"]
    if not isinstance(axis, str) or axis not in AXES:
        fail("INVALID_REQUEST", "settings.axis")

    step = float(number(raw["step"], "settings.step", 0.0, strict_low=True))

    scaling = raw["scaling"]
    if not isinstance(scaling, str) or scaling not in SCALING_MODES:
        fail("INVALID_REQUEST", "settings.scaling")

    missing = raw["missing"]
    if not isinstance(missing, str) or missing not in MISSING_MODES:
        fail("INVALID_REQUEST", "settings.missing")

    resample = raw.get("resample", "interpolate")
    if not isinstance(resample, str) or resample not in RESAMPLE_MODES:
        fail("INVALID_REQUEST", "settings.resample")

    raw_gap = raw["max_gap"]
    max_gap = None if raw_gap is None else float(number(raw_gap, "settings.max_gap", 0.0))

    raw_features = raw["features"]
    if not isinstance(raw_features, list):
        fail("INVALID_REQUEST", "settings.features")
    if len(raw_features) > MAX_FEATURES:
        fail("LIMIT_EXCEEDED", "settings.features")
    features: list[str] = []
    seen_features: set[str] = set()
    for item in raw_features:
        name = bounded_name(item, "settings.features")
        if name in seen_features:
            fail("INVALID_REQUEST", "settings.features")
        seen_features.add(name)
        features.append(name)

    raw_ratios = raw["ratios"]
    if not isinstance(raw_ratios, list):
        fail("INVALID_REQUEST", "settings.ratios")
    if len(raw_ratios) > MAX_RATIOS:
        fail("LIMIT_EXCEEDED", "settings.ratios")
    ratios = []
    for item in raw_ratios:
        r = record(item, ("a", "b"), "settings.ratios")
        ratios.append(RatioSpec(bounded_name(r["a"], "settings.ratios"), bounded_name(r["b"], "settings.ratios")))

    raw_logs = raw["logs"]
    if not isinstance(raw_logs, list):
        fail("INVALID_REQUEST", "settings.logs")
    logs: list[str] = []
    seen_logs: set[str] = set()
    for item in raw_logs:
        if not isinstance(item, str) or item not in seen_features or item in seen_logs:
            fail("INVALID_REQUEST", "settings.logs")
        seen_logs.add(item)
        logs.append(item)

    raw_cores = raw["cores"]
    if not isinstance(raw_cores, list):
        fail("INVALID_REQUEST", "settings.cores")
    if len(raw_cores) > MAX_FAMILY_CORES:
        fail("LIMIT_EXCEEDED", "settings.cores")
    if len(raw_cores) != k_count:
        fail("INVALID_REQUEST", "settings.cores")
    core_meta: list[CoreMeta] = []
    seen_indices: set[int] = set()
    for item in raw_cores:
        c = record(item, ("table_index", "has_age"), "settings.cores")
        ti = integer(c["table_index"], "settings.cores", 0, k_count - 1 if k_count else 0)
        if ti in seen_indices:
            fail("INVALID_REQUEST", "settings.cores")
        seen_indices.add(ti)
        has_age = boolean(c["has_age"], "settings.cores")
        core_meta.append(CoreMeta(ti, has_age))

    return {
        "axis": axis,
        "step": step,
        "scaling": scaling,
        "missing": missing,
        "resample": resample,
        "max_gap": max_gap,
        "features": tuple(features),
        "ratios": tuple(ratios),
        "logs": tuple(logs),
        "core_meta": tuple(core_meta),
    }


def parse_cores(inputs: dict, core_meta: tuple[CoreMeta, ...]) -> tuple[CoreInput, ...]:
    """Decode and validate ``core0..core<K-1>`` tables."""
    cores: list[CoreInput] = []
    for meta in core_meta:
        name = f"core{meta.table_index}"
        cols = table(inputs, name)
        if meta.has_age and "age" not in cols:
            fail("INVALID_REQUEST", f"{name}.columns")
        if not meta.has_age and "age" in cols:
            fail("INVALID_REQUEST", f"{name}.columns")
        depth = (cols["depth"].values, cols["depth"].valid) if "depth" in cols else None
        age = (cols["age"].values, cols["age"].valid) if "age" in cols else None
        proxies = {col_name: (col.values, col.valid) for col_name, col in cols.items() if col_name not in ("depth", "age")}
        cores.append(CoreInput(depth=depth, age=age, proxies=proxies))
    return tuple(cores)


def parse_intervals(inputs: dict, has_intervals: bool, k_count: int, layer_cats: tuple[int, ...]) -> tuple[IntervalSpec, ...]:
    """Decode and validate the optional ``intervals`` table."""
    if not has_intervals:
        return ()
    cols = table(inputs, "intervals", _INTERVAL_COLUMNS, required=_INTERVAL_COLUMNS)
    if tuple(cols) != _INTERVAL_COLUMNS:
        fail("INVALID_REQUEST", "intervals.columns")
    for col_name, col in cols.items():
        if not col.valid.all():
            fail("INVALID_REQUEST", f"intervals.{col_name}")

    core_v = cols["core"].values
    layer_v = cols["layer"].values
    cat_v = cols["cat"].values
    axis_v = cols["axis"].values
    from_v = cols["from"].values
    to_v = cols["to"].values

    if not np.all((core_v == np.floor(core_v)) & (core_v >= 0) & (core_v < k_count)):
        fail("INVALID_REQUEST", "intervals.core")
    n_layers = len(layer_cats)
    if not np.all((layer_v == np.floor(layer_v)) & (layer_v >= 0) & (layer_v < n_layers)):
        fail("INVALID_REQUEST", "intervals.layer")
    if not np.all((axis_v == 0.0) | (axis_v == 1.0)):
        fail("INVALID_REQUEST", "intervals.axis")
    if not np.all(cat_v == np.floor(cat_v)):
        fail("INVALID_REQUEST", "intervals.cat")

    layer_cats_arr = np.asarray(layer_cats, dtype=np.int64)
    layer_int = layer_v.astype(np.int64)
    cat_int = cat_v.astype(np.int64)
    if not np.all((cat_int >= 0) & (cat_int < layer_cats_arr[layer_int])):
        fail("INVALID_REQUEST", "intervals.cat")
    if not np.all(from_v < to_v):
        fail("INVALID_REQUEST", "intervals.to")

    core_int = core_v.astype(np.int64)
    axis_int = axis_v.astype(np.int64)
    return tuple(
        IntervalSpec(int(core_int[i]), int(layer_int[i]), int(cat_int[i]), int(axis_int[i]), float(from_v[i]), float(to_v[i]))
        for i in range(core_v.size)
    )


def build_cache_key(
    hashes: dict | None,
    memo: dict | None,
    has_intervals: bool,
    parsed_settings: dict,
    feature_layer_cats: tuple[int, ...],
    feature_layer_map: dict[int, int],
    intervals: tuple[IntervalSpec, ...],
) -> tuple | None:
    """Return a cache key only when ``memo`` is active and every input buffer carries a verified SHA-256."""
    if memo is None or not hashes:
        return None
    core_hashes = []
    for meta in parsed_settings["core_meta"]:
        prefix = f"core{meta.table_index}"
        h_meta, h_val, h_ok = hashes.get(prefix), hashes.get(f"{prefix}_values"), hashes.get(f"{prefix}_valid")
        if not (isinstance(h_meta, str) and h_meta and isinstance(h_val, str) and h_val and isinstance(h_ok, str) and h_ok):
            return None
        core_hashes.append((h_meta, h_val, h_ok))
    if has_intervals:
        for name in ("intervals", "intervals_values", "intervals_valid"):
            h_iv = hashes.get(name)
            if not (isinstance(h_iv, str) and h_iv):
                return None

    iv_fp = feature_intervals_fingerprint(intervals, feature_layer_map)
    canonical = (
        parsed_settings["axis"],
        parsed_settings["step"],
        parsed_settings["scaling"],
        parsed_settings["missing"],
        parsed_settings["resample"],
        parsed_settings["max_gap"],
        parsed_settings["features"],
        tuple((r.a, r.b) for r in parsed_settings["ratios"]),
        parsed_settings["logs"],
        feature_layer_cats,
        tuple(meta.has_age for meta in parsed_settings["core_meta"]),
    )
    return (tuple(core_hashes), iv_fp, canonical)


def parse(inputs: dict, *, hashes: dict | None = None, memo: dict | None = None, derived: dict | None = None) -> Snapshot:
    """Validate ``inputs`` for ``multiproxy.samples/1`` and return a ``Snapshot``."""
    has_intervals, k_count = check_project_inputs(inputs)
    raw = inputs["settings"]
    common = parse_sample_settings(raw, k_count)

    raw_layers = raw["layers"]
    if not isinstance(raw_layers, list):
        fail("INVALID_REQUEST", "settings.layers")
    if len(raw_layers) > MAX_LAYERS:
        fail("LIMIT_EXCEEDED", "settings.layers")
    feature_layer_cats: list[int] = []
    for item in raw_layers:
        layer = record(item, ("cats",), "settings.layers")
        feature_layer_cats.append(integer(layer["cats"], "settings.layers", 0))
    total_cats = sum(feature_layer_cats)
    if total_cats > MAX_CATEGORIES:
        fail("LIMIT_EXCEEDED", "settings.layers")
    layer_cats_tuple = tuple(feature_layer_cats)

    features = common["features"]
    logs = common["logs"]
    logs_set = set(logs)
    samples_cols = (
        ["core", "x", "depth", "age"]
        + [f"raw{j}" for j in range(len(features))]
        + [f"t{j}" for j, name in enumerate(features) if name in logs_set]
        + [f"cat{m}" for m in range(total_cats)]
    )
    if len(samples_cols) > MAX_TABLE_COLUMNS:
        field = "settings.features" if 4 + len(features) + len(logs) > MAX_TABLE_COLUMNS else "settings.layers"
        fail("LIMIT_EXCEEDED", field)

    stats_cols = ["core"]
    for j in range(len(features)):
        stats_cols.append(f"mu{j}")
        stats_cols.append(f"sd{j}")

    cores = parse_cores(inputs, common["core_meta"])
    intervals = parse_intervals(inputs, has_intervals, k_count, layer_cats_tuple)

    grid_points = count_grid_points([(c.age if common["axis"] == "age" else c.depth) for c in cores], common["step"])
    if grid_points > MAX_GRID_POINTS:
        fail("LIMIT_EXCEEDED", "settings.step")

    feature_layer_map = {i: i for i in range(len(layer_cats_tuple))}
    cache_key = build_cache_key(hashes, memo, has_intervals, common, layer_cats_tuple, feature_layer_map, intervals)

    return Snapshot(
        axis=common["axis"],
        step=common["step"],
        scaling=common["scaling"],
        missing=common["missing"],
        resample=common["resample"],
        max_gap=common["max_gap"],
        features=features,
        ratios=common["ratios"],
        logs=logs,
        feature_layer_cats=layer_cats_tuple,
        core_meta=common["core_meta"],
        cores=cores,
        intervals=intervals,
        cache_key=cache_key,
        samples_columns=tuple(samples_cols),
        stats_columns=tuple(stats_cols),
    )


def run(snapshot: Snapshot, report=lambda stage, completed, total: None, cancelled=lambda: False, *, memo: dict | None = None) -> Result:
    """Build samples and statistics and pack the ``samples`` and ``stats`` output tables."""
    s = snapshot

    def check_cancel():
        if cancelled():
            raise Cancelled()

    check_cancel()
    if memo is not None and s.cache_key is not None:
        if _is_cached(s.cache_key):
            memo["hits"] = memo.get("hits", 0) + 1
        else:
            memo["misses"] = memo.get("misses", 0) + 1

    feature_layer_map = {i: i for i in range(len(s.feature_layer_cats))}
    try:
        res = build_samples(
            s.cores,
            axis=s.axis,
            step=s.step,
            features=s.features,
            ratios=s.ratios,
            logs=s.logs,
            scaling=s.scaling,
            missing=s.missing,
            resample=s.resample,
            max_gap=s.max_gap,
            feature_layer_cats=s.feature_layer_cats,
            feature_layer_map=feature_layer_map,
            intervals=s.intervals,
            cache_key=s.cache_key,
            check_cancel=check_cancel,
        )
    except ValueError as exc:
        if str(exc) == "too_many_samples":
            fail("LIMIT_EXCEEDED", "settings.step")
        fail("UNSUPPORTED_INPUT", "settings")

    n_samples = res.n_samples
    n_scols = len(s.samples_columns)
    if n_samples > MAX_TABLE_ROWS or n_scols * n_samples * 9 > MAX_TABLE_DATA_BYTES:
        fail("LIMIT_EXCEEDED", "settings.step")

    k_count = len(s.cores)
    f_count = len(s.features)
    c_count = sum(s.feature_layer_cats)
    logs_set = set(s.logs)
    logged_indices = [j for j, name in enumerate(s.features) if name in logs_set]

    s_values = np.zeros((n_scols, n_samples), dtype="<f8")
    s_valid = np.zeros((n_scols, n_samples), dtype="u1")
    if n_samples > 0:
        s_values[0] = res.core_idx
        s_valid[0] = 1
        s_values[1] = res.x
        s_valid[1] = 1
        s_values[2, res.depth_valid] = res.depth[res.depth_valid]
        s_valid[2] = res.depth_valid
        s_values[3, res.age_valid] = res.age[res.age_valid]
        s_valid[3] = res.age_valid
        col_pos = 4
        if f_count > 0:
            s_values[col_pos:col_pos + f_count] = np.where(res.raw_valid, res.raw, 0.0)
            s_valid[col_pos:col_pos + f_count] = res.raw_valid
            col_pos += f_count
        for j in logged_indices:
            ok_j = res.t_valid[j]
            s_values[col_pos, ok_j] = res.t[j, ok_j]
            s_valid[col_pos] = ok_j
            col_pos += 1
        if c_count > 0:
            s_values[col_pos:col_pos + c_count] = res.cats
            s_valid[col_pos:col_pos + c_count] = 1

    n_stats_rows = k_count + 1
    n_stats_cols = len(s.stats_columns)
    st_values = np.zeros((n_stats_cols, n_stats_rows), dtype="<f8")
    st_valid = np.ones((n_stats_cols, n_stats_rows), dtype="u1")
    core_col = np.empty(n_stats_rows, dtype="<f8")
    if k_count > 0:
        core_col[:k_count] = np.arange(k_count, dtype="<f8")
    core_col[k_count] = -1.0
    st_values[0] = core_col
    for j in range(f_count):
        st_values[1 + 2 * j] = res.mu[:, j]
        st_values[1 + 2 * j + 1] = res.sd[:, j]

    report("samples", 1, 1)
    tables = {
        "samples": {"version": 1, "rows": n_samples, "columns": [{"name": name, "unit": ""} for name in s.samples_columns]},
        "stats": {"version": 1, "rows": n_stats_rows, "columns": [{"name": name, "unit": ""} for name in s.stats_columns]},
    }
    dimensions = {"samples": n_samples, "cores": k_count, "features": f_count, "categories": c_count}
    summary = {
        "samples": n_samples,
        "grid_points": res.grid_points,
        "cores": k_count,
        "interval_mean_series": res.interval_mean_series,
    }
    return Result(
        dimensions=dimensions,
        columns={
            "samples_values": s_values,
            "samples_valid": s_valid,
            "stats_values": st_values,
            "stats_valid": st_valid,
        },
        tables=tables,
        summary=summary,
    )
