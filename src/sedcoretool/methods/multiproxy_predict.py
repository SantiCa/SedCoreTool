"""Engine method ``multiproxy.predict/1``: validate wire model/transform tables and predict all samples.

Implements decisions W4, W6, W18-W20.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np

from ..kernels.classifiers import (
    SampleTransform,
    apply_transform,
    predict_labels,
    predict_model,
    unpack_and_validate_model,
    unpack_and_validate_transform,
)
from ..kernels.samples import MAX_GRID_POINTS, CoreInput, IntervalSpec, RatioSpec, build_samples, count_grid_points
from ..kernels.samples import is_cached as _is_cached
from .errors import Cancelled, MethodError
from .multiproxy_samples import (
    MAX_FAMILY_CORES,
    CoreMeta,
    build_cache_key,
    parse_cores,
    parse_intervals,
    parse_sample_settings,
)
from .multiproxy_train import check_output_table, parse_col_indices, parse_layers, table_meta
from .validation import fail, number, table

NAME = "multiproxy.predict/1"
INPUT_NAMES = (
    "settings",
    "model",
    "model_values",
    "model_valid",
    "transform",
    "transform_values",
    "transform_valid",
    "intervals",
    "intervals_values",
    "intervals_valid",
)

_CORE_INPUT_RE = re.compile(r"^core(0|[1-9][0-9]{0,2})(|_values|_valid)$")
_PREDICT_REQUIRED = frozenset(("model_meta", "col_indices", "min_prob"))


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
    feature_layer_map: dict[int, int]
    col_indices: tuple[int, ...]
    min_prob: float
    model: dict
    transform: SampleTransform
    core_meta: tuple[CoreMeta, ...]
    cores: tuple[CoreInput, ...]
    intervals: tuple[IntervalSpec, ...]
    cache_key: tuple | None


@dataclass
class Result:
    dimensions: dict
    columns: dict
    tables: dict
    summary: dict


def new_memo() -> dict:
    """Worker-owned per-method statistics for ``multiproxy.predict/1``."""
    return {"hits": 0, "misses": 0}


def _check_predict_inputs(inputs: dict) -> tuple[bool, int]:
    required_fixed = ("settings", "model", "model_values", "model_valid", "transform", "transform_values", "transform_valid")
    if not isinstance(inputs, dict) or any(inputs.get(name) is None for name in required_fixed):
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


def _decode_wire_table(inputs: dict, name: str) -> tuple[tuple[str, ...], np.ndarray, np.ndarray]:
    try:
        cols = table(inputs, name)
    except MethodError as exc:
        if exc.code == "LIMIT_EXCEEDED":
            raise
        fail("INVALID_BUFFER", name)
    col_names = tuple(cols)
    first = next(iter(cols.values()))
    n_rows = int(first.values.size)
    n_cols = len(col_names)
    values = np.empty((n_cols, n_rows), dtype="<f8")
    valid = np.empty((n_cols, n_rows), dtype="u1")
    for i, col in enumerate(cols.values()):
        values[i] = col.values
        valid[i] = col.valid.astype("u1")
    return col_names, values, valid


def parse(inputs: dict, *, hashes: dict | None = None, memo: dict | None = None, derived: dict | None = None) -> Snapshot:
    """Validate ``inputs``, wire ``model``, and wire ``transform`` for ``multiproxy.predict/1``."""
    has_intervals, k_count = _check_predict_inputs(inputs)
    raw = inputs["settings"]
    common = parse_sample_settings(raw, k_count, extra_required=_PREDICT_REQUIRED)

    layer_cats, feature_layer_cats, feature_layer_map, _, _ = parse_layers(raw["layers"], require_target=False)
    c_feat = sum(feature_layer_cats)
    features = common["features"]
    f_count = len(features)
    col_indices = parse_col_indices(raw["col_indices"], f_count + c_feat)
    min_prob = float(number(raw["min_prob"], "settings.min_prob", 0.0, 1.0))

    model_meta = raw["model_meta"]
    m_cols, m_values, m_valid = _decode_wire_table(inputs, "model")
    try:
        model = unpack_and_validate_model(model_meta, m_cols, m_values, m_valid)
    except ValueError:
        fail("INVALID_BUFFER", "model")

    if model["n_features"] != len(col_indices):
        fail("INVALID_BUFFER", "model")

    t_cols, t_values, t_valid = _decode_wire_table(inputs, "transform")
    expected_is_num = np.array([idx < f_count for idx in col_indices], dtype=bool)
    try:
        transform = unpack_and_validate_transform(
            t_cols,
            t_values,
            t_valid,
            len(col_indices),
            common["scaling"],
            expected_is_num=expected_is_num,
        )
    except ValueError:
        fail("INVALID_BUFFER", "transform")

    cores = parse_cores(inputs, common["core_meta"])
    intervals = parse_intervals(inputs, has_intervals, k_count, layer_cats)
    grid_points = count_grid_points([(c.age if common["axis"] == "age" else c.depth) for c in cores], common["step"])
    if grid_points > MAX_GRID_POINTS:
        fail("LIMIT_EXCEEDED", "settings.step")

    cache_key = build_cache_key(hashes, memo, has_intervals, common, feature_layer_cats, feature_layer_map, intervals)
    return Snapshot(
        axis=common["axis"],
        step=common["step"],
        scaling=common["scaling"],
        missing=common["missing"],
        resample=common["resample"],
        max_gap=common["max_gap"],
        features=features,
        ratios=common["ratios"],
        logs=common["logs"],
        feature_layer_cats=feature_layer_cats,
        feature_layer_map=feature_layer_map,
        col_indices=col_indices,
        min_prob=min_prob,
        model=model,
        transform=transform,
        core_meta=common["core_meta"],
        cores=cores,
        intervals=intervals,
        cache_key=cache_key,
    )


def run(snapshot: Snapshot, report=lambda stage, completed, total: None, cancelled=lambda: False, *, memo: dict | None = None) -> Result:
    """Predict class indices and probabilities for every sample using the validated model/transform."""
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

    try:
        samples = build_samples(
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
            feature_layer_map=s.feature_layer_map,
            intervals=s.intervals,
            cache_key=s.cache_key,
            check_cancel=check_cancel,
        )
    except ValueError as exc:
        if str(exc) == "too_many_samples":
            fail("LIMIT_EXCEEDED", "settings.step")
        fail("UNSUPPORTED_INPUT", "settings")

    n_samples = samples.n_samples
    k_out = s.model["n_classes"]
    check_output_table(2, n_samples, "preds")

    try:
        x_all = apply_transform(samples.t, samples.cats, s.col_indices, s.transform, zc=samples.zc, t_valid=samples.t_valid)
        min_prob_eff = 0.0 if s.model["method"] == "kmeans" else s.min_prob
        proba = predict_model(s.model, x_all)
        pred_idx, pred_ok, pred_prob = predict_labels(proba, min_prob_eff)
    except ValueError:
        fail("UNSUPPORTED_INPUT", "settings")

    preds_values = np.zeros((2, n_samples), dtype="<f8")
    preds_valid = np.zeros((2, n_samples), dtype="u1")
    if n_samples > 0:
        preds_values[0, pred_ok] = pred_idx[pred_ok].astype("<f8")
        preds_valid[0] = pred_ok.astype("u1")
        preds_values[1] = pred_prob
        preds_valid[1] = 1

    report("predict", 1, 1)
    tables = {"preds": table_meta(n_samples, ("label", "prob"))}
    dimensions = {"samples": n_samples, "classes": k_out}
    summary = {"samples": n_samples, "classes": k_out, "method": s.model["method"]}
    return Result(
        dimensions=dimensions,
        columns={"preds_values": preds_values, "preds_valid": preds_valid},
        tables=tables,
        summary=summary,
    )
