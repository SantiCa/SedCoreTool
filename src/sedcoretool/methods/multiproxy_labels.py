"""Engine method ``multiproxy.labels/1``: interval and rule labels for every sample and target layer.

Implements decisions W4, W6, W17.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..kernels.samples import (
    MAX_CATEGORIES,
    MAX_GRID_POINTS,
    MAX_LAYERS,
    MAX_RULE_CONDS,
    MAX_RULES,
    RULE_OPS,
    CoreInput,
    IntervalSpec,
    RatioSpec,
    RuleCond,
    RuleSpec,
    build_samples,
    count_grid_points,
    label_samples,
)
from ..kernels.samples import (
    is_cached as _is_cached,
)
from .errors import Cancelled
from .multiproxy_samples import (
    CoreMeta,
    bounded_name,
    build_cache_key,
    check_project_inputs,
    parse_cores,
    parse_intervals,
    parse_sample_settings,
)
from .validation import MAX_TABLE_COLUMNS, MAX_TABLE_DATA_BYTES, MAX_TABLE_ROWS, boolean, fail, integer, number, record

NAME = "multiproxy.labels/1"
INPUT_NAMES = ("settings", "intervals", "intervals_values", "intervals_valid")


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
    target_layers: tuple[int, ...]
    feature_names: tuple[str, ...]
    rules: tuple[RuleSpec, ...]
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
    """Worker-owned per-method statistics for ``multiproxy.labels/1``."""
    return {"hits": 0, "misses": 0}


def parse(inputs: dict, *, hashes: dict | None = None, memo: dict | None = None, derived: dict | None = None) -> Snapshot:
    """Validate ``inputs`` for ``multiproxy.labels/1`` and return a ``Snapshot``."""
    has_intervals, k_count = check_project_inputs(inputs)
    raw = inputs["settings"]
    common = parse_sample_settings(
        raw,
        k_count,
        extra_required=frozenset(("rules",)),
        extra_optional=frozenset(("feature_names",)),
    )

    raw_layers = raw["layers"]
    if not isinstance(raw_layers, list):
        fail("INVALID_REQUEST", "settings.layers")
    if len(raw_layers) > MAX_LAYERS:
        fail("LIMIT_EXCEEDED", "settings.layers")

    layer_cats: list[int] = []
    feature_layers: list[int] = []
    target_layers: list[int] = []
    for idx, item in enumerate(raw_layers):
        layer = record(item, ("cats", "as_feature", "as_label"), "settings.layers")
        cats = integer(layer["cats"], "settings.layers", 0)
        as_feature = boolean(layer["as_feature"], "settings.layers")
        as_label = boolean(layer["as_label"], "settings.layers")
        layer_cats.append(cats)
        if as_feature:
            feature_layers.append(idx)
        if as_label:
            target_layers.append(idx)

    if sum(layer_cats) > MAX_CATEGORIES:
        fail("LIMIT_EXCEEDED", "settings.layers")
    if len(target_layers) < 1:
        fail("INVALID_REQUEST", "settings.layers")
    if 2 * len(target_layers) > MAX_TABLE_COLUMNS:
        fail("LIMIT_EXCEEDED", "settings.layers")

    feature_layer_cats = tuple(layer_cats[idx] for idx in feature_layers)
    feature_layer_map = {orig_idx: pos for pos, orig_idx in enumerate(feature_layers)}
    c_feat = sum(feature_layer_cats)

    features = common["features"]
    if "feature_names" in raw:
        raw_fn = raw["feature_names"]
        if not isinstance(raw_fn, list):
            fail("INVALID_REQUEST", "settings.feature_names")
        if len(raw_fn) > MAX_TABLE_COLUMNS:
            fail("LIMIT_EXCEEDED", "settings.feature_names")
        feature_names = tuple(bounded_name(item, "settings.feature_names") for item in raw_fn)
        if len(feature_names) != len(features) + c_feat or feature_names[:len(features)] != features:
            fail("INVALID_REQUEST", "settings.feature_names")
    else:
        derived_names = list(features) + [
            f"layer{orig_idx}: cat{cat_idx}"
            for orig_idx in feature_layers
            for cat_idx in range(layer_cats[orig_idx])
        ]
        if len(derived_names) > MAX_TABLE_COLUMNS:
            fail("LIMIT_EXCEEDED", "settings.layers")
        feature_names = tuple(derived_names)

    raw_rules = raw["rules"]
    if not isinstance(raw_rules, list):
        fail("INVALID_REQUEST", "settings.rules")
    if len(raw_rules) > MAX_RULES:
        fail("LIMIT_EXCEEDED", "settings.rules")

    n_layers = len(layer_cats)
    parsed_rules: list[RuleSpec] = []
    for item in raw_rules:
        r = record(item, ("layer", "cat", "enabled", "conds"), "settings.rules")
        layer_idx = integer(r["layer"], "settings.rules", 0, n_layers - 1)
        max_cat = layer_cats[layer_idx] - 1
        if max_cat < 0:
            fail("INVALID_REQUEST", "settings.rules")
        cat_idx = integer(r["cat"], "settings.rules", 0, max_cat)
        enabled = boolean(r["enabled"], "settings.rules")
        raw_conds = r["conds"]
        if not isinstance(raw_conds, list):
            fail("INVALID_REQUEST", "settings.rules")
        if len(raw_conds) > MAX_RULE_CONDS:
            fail("LIMIT_EXCEEDED", "settings.rules")
        conds: list[RuleCond] = []
        for raw_cond in raw_conds:
            c = record(raw_cond, ("feature", "op", "value"), "settings.rules")
            feat = bounded_name(c["feature"], "settings.rules")
            op = c["op"]
            if not isinstance(op, str) or op not in RULE_OPS:
                fail("INVALID_REQUEST", "settings.rules")
            val = float(number(c["value"], "settings.rules"))
            conds.append(RuleCond(feat, op, val))
        parsed_rules.append(RuleSpec(layer_idx, cat_idx, enabled, tuple(conds)))

    cores = parse_cores(inputs, common["core_meta"])
    intervals = parse_intervals(inputs, has_intervals, k_count, tuple(layer_cats))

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
        target_layers=tuple(target_layers),
        feature_names=feature_names,
        rules=tuple(parsed_rules),
        core_meta=common["core_meta"],
        cores=cores,
        intervals=intervals,
        cache_key=cache_key,
    )


def run(snapshot: Snapshot, report=lambda stage, completed, total: None, cancelled=lambda: False, *, memo: dict | None = None) -> Result:
    """Evaluate interval and rule labels for every target layer and pack the ``labels`` table."""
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
    tl = len(s.target_layers)
    n_cols = 2 * tl
    if n_samples > MAX_TABLE_ROWS or n_cols * n_samples * 9 > MAX_TABLE_DATA_BYTES:
        fail("LIMIT_EXCEEDED", "settings.step")

    values, valid_bool, missing_var_counts = label_samples(
        samples,
        cores=s.cores,
        axis=s.axis,
        target_layers=s.target_layers,
        feature_names=s.feature_names,
        intervals=s.intervals,
        rules=s.rules,
        check_cancel=check_cancel,
    )
    valid = valid_bool.astype("u1")

    col_names: list[str] = []
    for m in range(tl):
        col_names.append(f"iv{m}")
        col_names.append(f"rule{m}")

    report("labels", 1, 1)
    tables = {
        "labels": {"version": 1, "rows": n_samples, "columns": [{"name": name, "unit": ""} for name in col_names]},
    }
    dimensions = {"samples": n_samples, "layers": tl, "rules": len(s.rules)}
    summary = {"samples": n_samples, "rules": len(s.rules), "missing_var_counts": missing_var_counts}
    return Result(
        dimensions=dimensions,
        columns={"labels_values": np.ascontiguousarray(values, dtype="<f8"), "labels_valid": np.ascontiguousarray(valid, dtype="u1")},
        tables=tables,
        summary=summary,
    )
