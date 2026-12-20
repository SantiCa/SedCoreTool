"""Engine method ``multiproxy.core_test/1``: leak-free single-core classification test.

Implements decisions W4, W6, W18-W23.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..kernels.classifiers import core_test
from ..kernels.samples import CoreInput, IntervalSpec, RatioSpec, RuleSpec, build_samples
from ..kernels.samples import is_cached as _is_cached
from .errors import Cancelled
from .multiproxy_samples import CoreMeta
from .multiproxy_train import (
    check_output_table,
    compose_target_labels,
    parse_training_settings,
    raise_kernel_error,
    table_meta,
)
from .validation import fail, integer

NAME = "multiproxy.core_test/1"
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
    test_core: int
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
    """Worker-owned per-method statistics for ``multiproxy.core_test/1``."""
    return {"hits": 0, "misses": 0}


def parse(inputs: dict, *, hashes: dict | None = None, memo: dict | None = None, derived: dict | None = None) -> Snapshot:
    """Validate ``inputs`` for ``multiproxy.core_test/1`` and return a ``Snapshot``."""
    p, cores, intervals, cache_key = parse_training_settings(
        inputs,
        hashes=hashes,
        memo=memo,
        extra_required=frozenset(("test_core",)),
    )
    k_count = len(cores)
    if k_count < 1:
        fail("INVALID_REQUEST", "settings.test_core")
    test_core = integer(inputs["settings"]["test_core"], "settings.test_core", 0, k_count - 1)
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
        test_core=test_core,
        core_meta=p["core_meta"],
        cores=cores,
        intervals=intervals,
        cache_key=cache_key,
    )


def run(snapshot: Snapshot, report=lambda stage, completed, total: None, cancelled=lambda: False, *, memo: dict | None = None) -> Result:
    """Run leak-free classification test on ``snapshot.test_core`` and pack ``preds``."""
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
    check_output_table(2, n_samples, "preds")

    labels, _ = compose_target_labels(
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

    f_count = len(s.features)
    is_num = np.array([idx < f_count for idx in s.col_indices], dtype=bool)
    k_out = s.layer_cats[s.target_layer]

    report("core_test", 0, 1)
    try:
        res = core_test(
            samples,
            labels,
            s.test_core,
            s.col_indices,
            is_num,
            s.scaling,
            s.method,
            s.params,
            s.seed,
            s.min_prob,
            k_out,
            held_cores=s.held_cores,
            check_cancel=check_cancel,
        )
    except ValueError as exc:
        raise_kernel_error(exc)
    report("core_test", 1, 1)

    preds_values = np.zeros((2, n_samples), dtype="<f8")
    preds_valid = np.zeros((2, n_samples), dtype="u1")
    if n_samples > 0:
        preds_values[0, res.label_valid] = res.label_idx[res.label_valid].astype("<f8")
        preds_valid[0] = res.label_valid.astype("u1")
        preds_values[1, res.prob_valid] = res.prob[res.prob_valid]
        preds_valid[1] = res.prob_valid.astype("u1")

    tables = {"preds": table_meta(n_samples, ("label", "prob"))}
    dimensions = {"samples": n_samples, "classes": k_out}
    summary = {
        "scheme": res.scheme,
        "n": res.n_scored,
        "ok": res.n_ok,
        "classes": k_out,
        "n_train": res.n_train,
        "method": res.method,
    }
    return Result(
        dimensions=dimensions,
        columns={"preds_values": preds_values, "preds_valid": preds_valid},
        tables=tables,
        summary=summary,
    )
