"""Engine method ``multiproxy.train/1``: train a ``scikit-learn`` classifier and run leak-free CV with Y6 metrics.

Implements decisions W4, W6, W18-W22, W24, and Y6.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..kernels.classifiers import (
    CLASSIFIER_METHODS,
    apply_transform,
    cross_validate,
    fit_model,
    fit_transform,
    pack_transform,
    predict_labels,
    predict_model,
    validate_params,
)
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
    SamplesResult,
    build_samples,
    convert_axis,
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

NAME = "multiproxy.train/1"
INPUT_NAMES = ("settings", "intervals", "intervals_values", "intervals_valid")

_TRAIN_REQUIRED = frozenset(("rules", "target_layer", "col_indices", "method", "params", "seed", "min_prob", "use_rules", "held_cores"))
_TRAIN_OPTIONAL = frozenset(("feature_names",))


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
    layer_cats: tuple[int, ...]
    target_layer: int
    target_layers: tuple[int, ...]
    feature_names: tuple[str, ...]
    rules: tuple[RuleSpec, ...]
    col_indices: tuple[int, ...]
    method: str
    params: dict
    seed: int
    min_prob: float
    use_rules: bool
    held_cores: tuple[int, ...]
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
    """Worker-owned per-method statistics for ``multiproxy.train/1``."""
    return {"hits": 0, "misses": 0}


def parse_layers(raw_layers, *, require_target: bool = True) -> tuple[tuple[int, ...], tuple[int, ...], dict[int, int], tuple[int, ...], list[int]]:
    """Validate ``settings.layers`` matching ``multiproxy.labels/1``."""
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
    if require_target and len(target_layers) < 1:
        fail("INVALID_REQUEST", "settings.layers")

    feature_layer_cats = tuple(layer_cats[idx] for idx in feature_layers)
    feature_layer_map = {orig_idx: pos for pos, orig_idx in enumerate(feature_layers)}
    return tuple(layer_cats), feature_layer_cats, feature_layer_map, tuple(target_layers), feature_layers


def parse_feature_names(raw: dict, features: tuple[str, ...], layer_cats: tuple[int, ...], feature_layers: list[int], c_feat: int) -> tuple[str, ...]:
    """Validate optional ``settings.feature_names`` or synthesize default names."""
    if "feature_names" in raw:
        raw_fn = raw["feature_names"]
        if not isinstance(raw_fn, list):
            fail("INVALID_REQUEST", "settings.feature_names")
        if len(raw_fn) > MAX_TABLE_COLUMNS:
            fail("LIMIT_EXCEEDED", "settings.feature_names")
        names = tuple(bounded_name(item, "settings.feature_names") for item in raw_fn)
        if len(names) != len(features) + c_feat or names[: len(features)] != features:
            fail("INVALID_REQUEST", "settings.feature_names")
        return names
    derived = list(features) + [
        f"layer{orig_idx}: cat{cat_idx}"
        for orig_idx in feature_layers
        for cat_idx in range(layer_cats[orig_idx])
    ]
    if len(derived) > MAX_TABLE_COLUMNS:
        fail("LIMIT_EXCEEDED", "settings.layers")
    return tuple(derived)


def parse_rules(raw_rules, layer_cats: tuple[int, ...]) -> tuple[RuleSpec, ...]:
    """Validate ``settings.rules`` matching ``multiproxy.labels/1``."""
    if not isinstance(raw_rules, list):
        fail("INVALID_REQUEST", "settings.rules")
    if len(raw_rules) > MAX_RULES:
        fail("LIMIT_EXCEEDED", "settings.rules")

    n_layers = len(layer_cats)
    parsed: list[RuleSpec] = []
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
        parsed.append(RuleSpec(layer_idx, cat_idx, enabled, tuple(conds)))
    return tuple(parsed)


def parse_col_indices(raw_cols, total_cols: int) -> tuple[int, ...]:
    """Validate non-empty unique ``settings.col_indices`` into ``0..F+C_feat-1``."""
    if not isinstance(raw_cols, list) or not raw_cols:
        fail("INVALID_REQUEST", "settings.col_indices")
    if len(raw_cols) > MAX_TABLE_COLUMNS:
        fail("LIMIT_EXCEEDED", "settings.col_indices")
    if total_cols < 1:
        fail("INVALID_REQUEST", "settings.col_indices")
    out: list[int] = []
    seen: set[int] = set()
    for item in raw_cols:
        idx = integer(item, "settings.col_indices", 0, total_cols - 1)
        if idx in seen:
            fail("INVALID_REQUEST", "settings.col_indices")
        seen.add(idx)
        out.append(idx)
    return tuple(out)


def parse_held_cores(raw_held, k_count: int) -> tuple[int, ...]:
    """Validate unique ``settings.held_cores`` table indices."""
    if not isinstance(raw_held, list):
        fail("INVALID_REQUEST", "settings.held_cores")
    out: list[int] = []
    seen: set[int] = set()
    for item in raw_held:
        if k_count < 1:
            fail("INVALID_REQUEST", "settings.held_cores")
        idx = integer(item, "settings.held_cores", 0, k_count - 1)
        if idx in seen:
            fail("INVALID_REQUEST", "settings.held_cores")
        seen.add(idx)
        out.append(idx)
    return tuple(out)


def raise_kernel_error(exc: ValueError) -> None:
    """Translate kernel ``ValueError`` tags into ``MethodError`` with the offending field."""
    msg = str(exc)
    if msg.startswith("limit_exceeded:"):
        field = msg.split(":", 1)[1]
        if field in ("model", "transform", "preds"):
            fail("LIMIT_EXCEEDED", field)
        fail("LIMIT_EXCEEDED", f"settings.{field}")
    if msg in ("too_few_classes", "empty_training_data", "missing_labels", "invalid_labels"):
        fail("UNSUPPORTED_INPUT", "labels")
    if msg.startswith("invalid_param:"):
        field = msg.split(":", 1)[1]
        fail("INVALID_REQUEST", f"settings.{field}")
    fail("UNSUPPORTED_INPUT", "settings")


def check_output_table(n_cols: int, n_rows: int, field: str) -> None:
    """Enforce output table bounds before returning (``LIMIT_EXCEEDED``)."""
    if n_cols < 1 or n_cols > MAX_TABLE_COLUMNS or n_rows < 0 or n_rows > MAX_TABLE_ROWS or n_cols * n_rows * 9 > MAX_TABLE_DATA_BYTES:
        fail("LIMIT_EXCEEDED", field)


def table_meta(rows: int, col_names) -> dict:
    return {"version": 1, "rows": int(rows), "columns": [{"name": name, "unit": ""} for name in col_names]}


def compose_target_labels(
    samples: SamplesResult,
    *,
    cores: tuple[CoreInput, ...],
    axis: str,
    target_layers: tuple[int, ...],
    target_layer: int,
    feature_names: tuple[str, ...],
    intervals: tuple[IntervalSpec, ...],
    rules: tuple[RuleSpec, ...],
    use_rules: bool,
    held_cores: tuple[int, ...],
    check_cancel,
) -> tuple[np.ndarray, np.ndarray]:
    """Compose target-layer labels (interval first, optional rule second) with ``held_cores`` hidden."""
    values, valid_bool, _ = label_samples(
        samples,
        cores=cores,
        axis=axis,
        target_layers=target_layers,
        feature_names=feature_names,
        intervals=intervals,
        rules=rules,
        check_cancel=check_cancel,
    )
    t_pos = target_layers.index(target_layer)
    iv_vals = values[2 * t_pos]
    iv_ok = valid_bool[2 * t_pos]
    rule_vals = values[2 * t_pos + 1]
    rule_ok = valid_bool[2 * t_pos + 1]

    n = samples.n_samples
    labels = np.full(n, -1, dtype=np.int64)
    is_scored = np.zeros(n, dtype=bool)
    if np.any(iv_ok):
        labels[iv_ok] = iv_vals[iv_ok].astype(np.int64)
        is_scored[iv_ok] = True
    if use_rules:
        use_rule_mask = (~iv_ok) & rule_ok
        if np.any(use_rule_mask):
            labels[use_rule_mask] = rule_vals[use_rule_mask].astype(np.int64)
    if held_cores and n > 0:
        for h_core in held_cores:
            h_mask = samples.core_idx == float(h_core)
            labels[h_mask] = -1
            is_scored[h_mask] = False
    return labels, is_scored


def convert_target_intervals(
    intervals: tuple[IntervalSpec, ...],
    cores: tuple[CoreInput, ...],
    axis: str,
    target_layer: int,
    held_cores: tuple[int, ...],
) -> list[tuple[int, int, float, float]]:
    """Convert non-held target-layer described intervals onto ``axis`` for Y6 metrics."""
    held_set = set(held_cores)
    target_code = 1 if axis == "age" else 0
    by_core: dict[int, list[IntervalSpec]] = {}
    for iv in intervals:
        if iv.layer == target_layer and iv.core not in held_set:
            by_core.setdefault(iv.core, []).append(iv)

    out: list[tuple[int, int, float, float]] = []
    for c_idx, ivs in by_core.items():
        core = cores[c_idx]
        need_other = [iv for iv in ivs if iv.axis != target_code]
        for iv in ivs:
            if iv.axis == target_code:
                out.append((c_idx, iv.cat, iv.start, iv.end))
        if need_other:
            by_src: dict[int, list[IntervalSpec]] = {}
            for iv in need_other:
                by_src.setdefault(iv.axis, []).append(iv)
            for src_code, src_ivs in by_src.items():
                src_axis = "age" if src_code == 1 else "depth"
                starts = np.array([iv.start for iv in src_ivs], dtype=np.float64)
                ends = np.array([iv.end for iv in src_ivs], dtype=np.float64)
                s_conv, s_ok = convert_axis(core, starts, np.ones(len(src_ivs), dtype=bool), from_axis=src_axis, to_axis=axis, clamp=True)
                e_conv, e_ok = convert_axis(core, ends, np.ones(len(src_ivs), dtype=bool), from_axis=src_axis, to_axis=axis, clamp=True)
                for k, iv in enumerate(src_ivs):
                    if s_ok[k] and e_ok[k]:
                        a, b = float(s_conv[k]), float(e_conv[k])
                        if a != b:
                            out.append((c_idx, iv.cat, min(a, b), max(a, b)))
    return out


def parse_training_settings(
    inputs: dict,
    *,
    hashes: dict | None,
    memo: dict | None,
    extra_required: frozenset[str] = frozenset(),
) -> tuple[dict, tuple[CoreInput, ...], tuple[IntervalSpec, ...], tuple | None]:
    """Shared strict parser for ``multiproxy.train/1`` and ``multiproxy.core_test/1``."""
    has_intervals, k_count = check_project_inputs(inputs)
    raw = inputs["settings"]
    common = parse_sample_settings(raw, k_count, extra_required=_TRAIN_REQUIRED | extra_required, extra_optional=_TRAIN_OPTIONAL)

    layer_cats, feature_layer_cats, feature_layer_map, target_layers, feature_layers = parse_layers(raw["layers"])
    c_feat = sum(feature_layer_cats)
    features = common["features"]
    feature_names = parse_feature_names(raw, features, layer_cats, feature_layers, c_feat)
    rules = parse_rules(raw["rules"], layer_cats)

    target_layer = integer(raw["target_layer"], "settings.target_layer", 0, len(layer_cats) - 1)
    if target_layer not in target_layers or layer_cats[target_layer] < 1:
        fail("INVALID_REQUEST", "settings.target_layer")

    col_indices = parse_col_indices(raw["col_indices"], len(features) + c_feat)

    method = raw["method"]
    if not isinstance(method, str) or method not in CLASSIFIER_METHODS:
        fail("INVALID_REQUEST", "settings.method")

    try:
        params = validate_params(method, raw["params"])
    except ValueError as exc:
        raise_kernel_error(exc)

    seed = integer(raw["seed"], "settings.seed", -(2**31), 2**32 - 1)
    min_prob = float(number(raw["min_prob"], "settings.min_prob", 0.0, 1.0))
    use_rules = boolean(raw["use_rules"], "settings.use_rules")
    held_cores = parse_held_cores(raw["held_cores"], k_count)

    cores = parse_cores(inputs, common["core_meta"])
    intervals = parse_intervals(inputs, has_intervals, k_count, layer_cats)
    grid_points = count_grid_points([(c.age if common["axis"] == "age" else c.depth) for c in cores], common["step"])
    if grid_points > MAX_GRID_POINTS:
        fail("LIMIT_EXCEEDED", "settings.step")

    cache_key = build_cache_key(hashes, memo, has_intervals, common, feature_layer_cats, feature_layer_map, intervals)
    parsed = {
        **common,
        "layer_cats": layer_cats,
        "feature_layer_cats": feature_layer_cats,
        "feature_layer_map": feature_layer_map,
        "target_layer": target_layer,
        "target_layers": target_layers,
        "feature_names": feature_names,
        "rules": rules,
        "col_indices": col_indices,
        "method": method,
        "params": params,
        "seed": seed,
        "min_prob": min_prob,
        "use_rules": use_rules,
        "held_cores": held_cores,
    }
    return parsed, cores, intervals, cache_key


def parse(inputs: dict, *, hashes: dict | None = None, memo: dict | None = None, derived: dict | None = None) -> Snapshot:
    """Validate ``inputs`` for ``multiproxy.train/1`` and return a ``Snapshot``."""
    p, cores, intervals, cache_key = parse_training_settings(inputs, hashes=hashes, memo=memo)
    return Snapshot(
        axis=p["axis"],
        step=p["step"],
        scaling=p["scaling"],
        missing=p["missing"],
        resample=p["resample"],
        max_gap=p["max_gap"],
        features=p["features"],
        ratios=p["ratios"],
        logs=p["logs"],
        feature_layer_cats=p["feature_layer_cats"],
        feature_layer_map=p["feature_layer_map"],
        layer_cats=p["layer_cats"],
        target_layer=p["target_layer"],
        target_layers=p["target_layers"],
        feature_names=p["feature_names"],
        rules=p["rules"],
        col_indices=p["col_indices"],
        method=p["method"],
        params=p["params"],
        seed=p["seed"],
        min_prob=p["min_prob"],
        use_rules=p["use_rules"],
        held_cores=p["held_cores"],
        core_meta=p["core_meta"],
        cores=cores,
        intervals=intervals,
        cache_key=cache_key,
    )


def run(snapshot: Snapshot, report=lambda stage, completed, total: None, cancelled=lambda: False, *, memo: dict | None = None) -> Result:
    """Fit classifier, run leak-free CV with Y6 metrics, predict all samples, and pack output tables."""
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

    report("samples", 0, 1)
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
    report("samples", 1, 1)

    n_samples = samples.n_samples
    f_count = len(s.features)
    d_count = len(s.col_indices)
    is_num = np.array([idx < f_count for idx in s.col_indices], dtype=bool)
    check_output_table(2, n_samples, "preds")

    labels, is_scored = compose_target_labels(
        samples,
        cores=s.cores,
        axis=s.axis,
        target_layers=s.target_layers,
        target_layer=s.target_layer,
        feature_names=s.feature_names,
        intervals=s.intervals,
        rules=s.rules,
        use_rules=s.use_rules,
        held_cores=s.held_cores,
        check_cancel=check_cancel,
    )

    if s.method == "kmeans":
        if n_samples == 0:
            fail("UNSUPPORTED_INPUT", "labels")
        held_set = set(s.held_cores)
        if held_set:
            keep = np.ones(n_samples, dtype=bool)
            for h_core in held_set:
                keep &= samples.core_idx != float(h_core)
            train_idx = np.flatnonzero(keep)
        else:
            train_idx = np.arange(n_samples, dtype=np.int64)
        if train_idx.size == 0:
            fail("UNSUPPORTED_INPUT", "labels")
        n_classes_fit = min(s.params["k"], int(train_idx.size))
    else:
        train_idx = np.flatnonzero(labels >= 0)
        if train_idx.size == 0 or np.unique(labels[train_idx]).size < 2:
            fail("UNSUPPORTED_INPUT", "labels")
        n_classes_fit = s.layer_cats[s.target_layer]

    t_sub = np.zeros((d_count, train_idx.size), dtype=np.float64)
    v_sub = np.zeros((d_count, train_idx.size), dtype=bool)
    for pos, col_idx in enumerate(s.col_indices):
        if col_idx < f_count:
            t_sub[pos] = samples.t[col_idx, train_idx]
            v_sub[pos] = samples.t_valid[col_idx, train_idx]

    check_cancel()
    report("fit", 0, 1)
    try:
        transform = fit_transform(t_sub, is_num, s.scaling, t_valid=v_sub)
        x_all = apply_transform(samples.t, samples.cats, s.col_indices, transform, zc=samples.zc, t_valid=samples.t_valid)
        y_train = None if s.method == "kmeans" else labels[train_idx]
        fitted = fit_model(s.method, x_all[train_idx], y_train, s.params, s.seed, n_classes_fit)
        packed = fitted.packed
        tfm_cols, tfm_values, tfm_valid = pack_transform(transform, packed.importance)
    except ValueError as exc:
        raise_kernel_error(exc)
    report("fit", 1, 1)

    k_out = fitted.n_classes
    check_output_table(len(packed.columns), packed.values.shape[1], "model")
    check_output_table(len(tfm_cols), tfm_values.shape[1], "transform")

    if s.method == "kmeans":
        cv = None
        met_values = np.zeros((5, 0), dtype="<f8")
        met_valid = np.zeros((5, 0), dtype="u1")
        cm_values = np.zeros((k_out, 0), dtype="<f8")
        cm_valid = np.zeros((k_out, 0), dtype="u1")
        cm_rows = 0
        met_rows = 0
        core_values = np.zeros((3, 0), dtype="<f8")
        core_valid = np.zeros((3, 0), dtype="u1")
        core_rows = 0
    else:
        described_ivs = convert_target_intervals(s.intervals, s.cores, s.axis, s.target_layer, s.held_cores)
        try:
            cv = cross_validate(
                samples,
                labels,
                is_scored,
                s.col_indices,
                is_num,
                s.scaling,
                s.method,
                s.params,
                s.seed,
                s.min_prob,
                k_out,
                s.step,
                described_ivs,
                report=report,
                check_cancel=check_cancel,
            )
        except ValueError as exc:
            raise_kernel_error(exc)

        met_rows = k_out
        met_values = np.zeros((5, met_rows), dtype="<f8")
        met_valid = np.ones((5, met_rows), dtype="u1")
        for k_idx, cm_item in enumerate(cv.per_class):
            met_values[0, k_idx] = float(cm_item.class_idx)
            if cm_item.precision is None:
                met_valid[1, k_idx] = 0
            else:
                met_values[1, k_idx] = cm_item.precision
            if cm_item.recall is None:
                met_valid[2, k_idx] = 0
            else:
                met_values[2, k_idx] = cm_item.recall
            if cm_item.f1 is None:
                met_valid[3, k_idx] = 0
            else:
                met_values[3, k_idx] = cm_item.f1
            met_values[4, k_idx] = float(cm_item.n)

        cm_rows = k_out
        cm_values = np.ascontiguousarray(cv.cm.astype("<f8"))
        cm_valid = np.ones((k_out, cm_rows), dtype="u1")

        core_rows = len(cv.core_metrics)
        core_values = np.zeros((3, core_rows), dtype="<f8")
        core_valid = np.ones((3, core_rows), dtype="u1")
        for i, cm_row in enumerate(cv.core_metrics):
            core_values[0, i] = float(cm_row.core)
            core_values[1, i] = float(cm_row.n)
            core_values[2, i] = float(cm_row.n_eff)

    check_output_table(5, met_rows, "metrics")
    check_output_table(k_out, cm_rows, "confusion")
    check_output_table(3, core_rows, "core_metrics")

    check_cancel()
    min_prob_eff = 0.0 if s.method == "kmeans" else s.min_prob
    proba = predict_model(packed, x_all)
    pred_idx, pred_ok, pred_prob = predict_labels(proba, min_prob_eff)
    preds_values = np.zeros((2, n_samples), dtype="<f8")
    preds_valid = np.zeros((2, n_samples), dtype="u1")
    if n_samples > 0:
        preds_values[0, pred_ok] = pred_idx[pred_ok].astype("<f8")
        preds_valid[0] = pred_ok.astype("u1")
        preds_values[1] = pred_prob
        preds_valid[1] = 1
    report("predict", 1, 1)

    cm_cols = tuple(f"c{k}" for k in range(k_out))
    tables = {
        "model": table_meta(packed.values.shape[1], packed.columns),
        "transform": table_meta(tfm_values.shape[1], tfm_cols),
        "preds": table_meta(n_samples, ("label", "prob")),
        "metrics": table_meta(met_rows, ("class_idx", "precision", "recall", "f1", "n")),
        "confusion": table_meta(cm_rows, cm_cols),
        "core_metrics": table_meta(core_rows, ("core", "n", "n_eff")),
    }
    folds_total = cv.folds_total if cv is not None else 0
    dimensions = {"samples": n_samples, "classes": k_out, "features": d_count, "folds": folds_total}
    summary = {
        "method": s.method,
        "model_meta": packed.meta,
        "classes": k_out,
        "n_train": int(train_idx.size),
        "n_scored": cv.n_scored if cv is not None else 0,
        "scheme": cv.scheme if cv is not None else None,
        "folds_total": folds_total,
        "folds_used": cv.folds_used if cv is not None else 0,
        "folds_skipped_few_classes": cv.folds_skipped_few_classes if cv is not None else 0,
        "folds_skipped_no_scored": cv.folds_skipped_no_scored if cv is not None else 0,
        "gap": cv.gap if cv is not None else 0.0,
        "accuracy": cv.accuracy if cv is not None else None,
        "balanced_accuracy": cv.balanced_accuracy if cv is not None else None,
        "fold_balanced_mean": cv.fold_balanced_mean if cv is not None else None,
        "fold_balanced_sd": cv.fold_balanced_sd if cv is not None else None,
        "fold_balanced_n": cv.fold_balanced_n if cv is not None else 0,
        "coverage_share": cv.coverage_share if cv is not None else None,
        "coverage_accuracy": cv.coverage_accuracy if cv is not None else None,
        "min_prob": min_prob_eff,
        "n_eff_total": cv.n_eff_total if cv is not None else 0.0,
        "event_recall": cv.event_recall if cv is not None else None,
        "event_total": cv.event_total if cv is not None else 0,
        "event_recalled": cv.event_recalled if cv is not None else 0,
        "boundary_error_median": cv.boundary_error_median if cv is not None else None,
        "boundary_error_p90": cv.boundary_error_p90 if cv is not None else None,
        "boundary_matched": cv.boundary_matched if cv is not None else 0,
        "boundary_total": cv.boundary_total if cv is not None else 0,
        "mlp_sizes": list(fitted.mlp_sizes) if fitted.mlp_sizes is not None else None,
        "mlp_epochs": fitted.mlp_epochs,
    }
    return Result(
        dimensions=dimensions,
        columns={
            "model_values": np.ascontiguousarray(packed.values, dtype="<f8"),
            "model_valid": np.ascontiguousarray(packed.valid, dtype="u1"),
            "transform_values": np.ascontiguousarray(tfm_values, dtype="<f8"),
            "transform_valid": np.ascontiguousarray(tfm_valid, dtype="u1"),
            "preds_values": preds_values,
            "preds_valid": preds_valid,
            "metrics_values": met_values,
            "metrics_valid": met_valid,
            "confusion_values": cm_values,
            "confusion_valid": cm_valid,
            "core_metrics_values": core_values,
            "core_metrics_valid": core_valid,
        },
        tables=tables,
        summary=summary,
    )
