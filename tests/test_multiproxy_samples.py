"""Tests for ``kernels/samples.py``, ``multiproxy.samples/1``, and ``multiproxy.labels/1``."""

from __future__ import annotations

import csv
import hashlib
import json
import math
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from sedcoretool.engine import specs
from sedcoretool.kernels import samples as ks
from sedcoretool.kernels.formula import to_fixed_number
from sedcoretool.methods import multiproxy_labels, multiproxy_samples
from sedcoretool.methods.errors import MethodError
from test_engine_method_run import download, put_json, put_table, run, unpinned
from test_engine_methods import ENGINE, frames, new_coordinator, run_until_idle

ROOT = Path(__file__).resolve().parents[1]
DEMO_LONG = ROOT / "examples" / "geochem_demo" / "demo_long.csv"
DEMO_INTERVALS = ROOT / "examples" / "geochem_demo" / "intervals.csv"


def _make_table(columns: dict[str, list[float | None]]):
    rows = len(next(iter(columns.values())))
    values = np.array([[0.0 if v is None else float(v) for v in col] for col in columns.values()], dtype="<f8")
    valid = np.array([[0 if v is None else 1 for v in col] for col in columns.values()], dtype="u1")
    meta = {"version": 1, "rows": rows, "columns": [{"name": name, "unit": ""} for name in columns]}
    return meta, values, valid


def _table_inputs(name: str, columns: dict[str, list[float | None]]):
    meta, values, valid = _make_table(columns)
    return {name: meta, f"{name}_values": values, f"{name}_valid": valid}


def _hash_inputs(inputs: dict) -> dict[str, str]:
    out = {}
    for k, v in inputs.items():
        if isinstance(v, np.ndarray):
            out[k] = hashlib.sha256(v.tobytes()).hexdigest()
        else:
            out[k] = hashlib.sha256(json.dumps(v, sort_keys=True).encode("utf-8")).hexdigest()
    return out


def _base_samples_settings(**overrides):
    base = {
        "version": 1,
        "axis": "age",
        "step": 1.0,
        "scaling": "global",
        "missing": "drop",
        "resample": "interpolate",
        "max_gap": None,
        "features": ["Ca"],
        "ratios": [],
        "logs": [],
        "layers": [],
        "cores": [{"table_index": 0, "has_age": True}],
    }
    base.update(overrides)
    return base


def _ordered_bits(values: np.ndarray) -> np.ndarray:
    bits = np.asarray(values, dtype="<f8").view("<i8").astype(object)
    return np.array([b if b >= 0 else -(b & 0x7FFF_FFFF_FFFF_FFFF) - 1 for b in bits], dtype=object)


# ---- Analytical kernel & method tests ---------------------------------------------------------------------------------

def test_w11_grid_multiplication_and_count_without_allocation():
    xs = np.array([0.0, 100.0])
    grid = ks.build_grid(xs, 0.1)
    assert grid.size == 1001
    assert ks.count_grid_points([xs], 0.1) == 1001
    for i in range(grid.size):
        assert grid[i] == to_fixed_number(float(i) * 0.1, 10)
    # Last point is exact 100.0 without accumulated 0.1 addition drift.
    assert grid[-1] == 100.0

    # Non-zero start: ceil(-0.25 / 0.3) = 0 -> starts at 0.0; ceil(0.25 / 0.3) = 1 -> starts at 0.3.
    g2 = ks.build_grid(np.array([0.25, 0.85]), 0.3)
    np.testing.assert_array_equal(g2, np.array([0.3, 0.6]))

    # Exceeds MAX_GRID_POINTS: returns > MAX_GRID_POINTS immediately.
    assert ks.count_grid_points([np.array([0.0, 2_000_000.0])], 1.0) > ks.MAX_GRID_POINTS
    # Overflow / stalled step at extreme float64 scale never hangs.
    assert ks.count_grid_points([np.array([1e308, 1e308 * 1.0])], 1.0) >= 1
    assert ks.count_grid_points([np.array([0.0, 1.0])], 1e-300) > ks.MAX_GRID_POINTS


def test_w12_non_finite_values_treated_as_missing_everywhere():
    xs = np.array([0.0, 1.0, 2.0, math.nan, math.inf, 3.0])
    ys = np.array([10.0, math.nan, 20.0, 30.0, 40.0, math.inf])
    # Valid pairs are only (0.0, 10.0) and (2.0, 20.0); spacing = 2.0 -> auto_gap = 6.0.
    assert ks.series_median_spacing(xs, ys) == 2.0
    assert ks.auto_gap(xs, ys) == 6.0

    grid = np.array([0.0, 1.0, 2.0, 3.0])
    vals, valid, used = ks.resample_series(xs, ys, grid, step=1.0, mode="interpolate", max_gap=None)
    assert not used
    assert valid.tolist() == [True, True, True, False]
    assert vals[:3].tolist() == [10.0, 15.0, 20.0]

    # Ratio overflow (1e308 / 1e-10 -> +inf) becomes missing under W12.
    core = ks.CoreInput(
        depth=(np.array([0.0, 1.0, 2.0]), np.ones(3, dtype=bool)),
        age=(np.array([0.0, 1.0, 2.0]), np.ones(3, dtype=bool)),
        proxies={
            "num": (np.array([1e308, 10.0, 20.0]), np.ones(3, dtype=bool)),
            "den": (np.array([1e-10, 0.0, 2.0]), np.ones(3, dtype=bool)),
        },
    )
    res = ks.build_samples(
        [core],
        axis="age",
        step=1.0,
        features=["num/den"],
        ratios=[ks.RatioSpec("num", "den")],
        logs=["num/den"],
        missing="mean",
    )
    assert res.n_samples == 1
    assert res.x.tolist() == [2.0]
    assert res.raw[0, 0] == 10.0
    assert res.t[0, 0] == pytest.approx(1.0, abs=1e-15)


def test_convert_axis_duplicate_knots_and_clamping():
    core = ks.CoreInput(
        depth=(np.array([0.0, 10.0, 20.0, 30.0]), np.ones(4, dtype=bool)),
        age=(np.array([0.0, 5.0, 5.0, 15.0]), np.ones(4, dtype=bool)),
        proxies={},
    )
    q = np.array([-2.0, 5.0, 10.0, 20.0])
    unclamped, u_ok = ks.convert_axis(core, q, from_axis="age", to_axis="depth", clamp=False)
    assert u_ok.tolist() == [False, True, True, False]
    # Stable sort keeps (5.0, 10.0) before (5.0, 20.0); searchsorted(side='right')-1 picks index 2 -> depth 20.0.
    assert unclamped[1] == 20.0
    assert unclamped[2] == 25.0

    clamped, c_ok = ks.convert_axis(core, q, from_axis="age", to_axis="depth", clamp=True)
    assert c_ok.tolist() == [True, True, True, True]
    assert clamped.tolist() == [0.0, 20.0, 25.0, 30.0]


def test_w16_interval_mean_empty_window_fallback_and_auto():
    # Samples at x = [0.0, 0.2, 0.4, 2.0, 4.0]; median spacing = 2.0? diffs = [0.2, 0.2, 1.6, 2.0] -> median = 1.6 (idx 2 of 4).
    xs = np.array([0.0, 0.2, 0.4, 2.0, 4.0])
    ys = np.array([1.0, 2.0, 6.0, 10.0, 14.0])
    grid = np.array([0.0, 1.0, 2.0, 3.0, 4.0])

    # Step = 1.0: window at g=0.0 is [-0.5, 0.5) -> {1.0, 2.0, 6.0} mean = 3.0.
    # g=1.0 is [0.5, 1.5) -> empty! Falls back to linear interp between (0.4, 6.0) and (2.0, 10.0) = 6 + (0.6/1.6)*4 = 7.5.
    vals, valid, used = ks.resample_series(xs, ys, grid, step=1.0, mode="interval_mean", max_gap=10.0)
    assert used is True
    assert valid.tolist() == [True, True, True, True, True]
    assert vals.tolist() == [3.0, 7.5, 10.0, 12.0, 14.0]

    # Empty window respects max_gap: with max_gap=1.0, g=1.0 (span 1.6) and g=3.0 (span 2.0) become missing.
    vals_gap, valid_gap, _ = ks.resample_series(xs, ys, grid, step=1.0, mode="interval_mean", max_gap=1.0)
    assert valid_gap.tolist() == [True, False, True, False, True]
    assert vals_gap[0] == 3.0 and vals_gap[2] == 10.0 and vals_gap[4] == 14.0

    # 'auto': median_spacing = 1.6 -> step=1.0 uses interpolate; step=2.0 uses interval_mean.
    _, _, used_small = ks.resample_series(xs, ys, grid, step=1.0, mode="auto")
    _, _, used_large = ks.resample_series(xs, ys, grid, step=2.0, mode="auto")
    assert used_small is False
    assert used_large is True


def test_scaling_missing_and_empty_cores():
    # K = 0 cores returns 0 samples and 1 global stats row.
    settings_k0 = _base_samples_settings(cores=[], features=["Ca", "Fe"])
    snap_k0 = multiproxy_samples.parse({"settings": settings_k0})
    res_k0 = multiproxy_samples.run(snap_k0)
    assert res_k0.dimensions == {"samples": 0, "cores": 0, "features": 2, "categories": 0}
    assert res_k0.tables["samples"]["rows"] == 0
    assert res_k0.tables["stats"]["rows"] == 1
    assert res_k0.columns["stats_values"].T.tolist() == [[-1.0, 0.0, 1.0, 0.0, 1.0]]

    # F = 0 features keeps 'core' column in stats.
    inputs_f0 = {"settings": _base_samples_settings(features=[], cores=[{"table_index": 0, "has_age": True}]),
                 **_table_inputs("core0", {"depth": [0.0, 1.0], "age": [0.0, 2.0]})}
    res_f0 = multiproxy_samples.run(multiproxy_samples.parse(inputs_f0))
    assert [c["name"] for c in res_f0.tables["stats"]["columns"]] == ["core"]
    assert res_f0.tables["samples"]["rows"] == 3
    assert res_f0.columns["stats_values"].tolist() == [[0.0, -1.0]]

    # Missing = 'mean' with scaling = 'none' imputes global mu in f, while keeping raw/t missing.
    core0 = ks.CoreInput(
        depth=None,
        age=(np.array([0.0, 1.0, 2.0]), np.ones(3, dtype=bool)),
        proxies={
            "A": (np.array([10.0, 20.0, 30.0]), np.ones(3, dtype=bool)),
            "B": (np.array([2.0, math.nan, math.nan]), np.array([True, False, False])),
        },
    )
    res_none = ks.build_samples([core0], axis="age", step=1.0, features=["A", "B"], scaling="none", missing="mean")
    assert res_none.n_samples == 3
    assert res_none.raw_valid[1].tolist() == [True, False, False]
    assert res_none.f[1].tolist() == [2.0, 2.0, 2.0]
    assert res_none.mu[-1].tolist() == [20.0, 2.0]
    assert res_none.sd[-1].tolist() == [math.sqrt((100 + 0 + 100) / 3), 1.0]


# ---- Rules and W17 tests ----------------------------------------------------------------------------------------------

def test_w17_rules_missing_var_counts_z_on_categories_and_interval_priority():
    ks.clear_samples_cache()
    inputs = {
        "settings": {
            "version": 1,
            "axis": "depth",
            "step": 1.0,
            "scaling": "global",
            "missing": "drop",
            "resample": "interpolate",
            "max_gap": None,
            "features": ["Ca", "Ti"],
            "ratios": [],
            "logs": ["Ti"],
            "layers": [
                {"cats": 2, "as_feature": True, "as_label": False},
                {"cats": 3, "as_feature": False, "as_label": True},
            ],
            "feature_names": ["Ca", "Ti", "Lith: A", "Lith: B"],
            "cores": [{"table_index": 0, "has_age": False}],
            "rules": [
                {"layer": 1, "cat": 0, "enabled": True, "conds": [{"feature": "MissingVar", "op": ">", "value": 0.0}]},
                {"layer": 1, "cat": 1, "enabled": False, "conds": [{"feature": "Ca", "op": ">", "value": 0.0}]},
                {"layer": 1, "cat": 2, "enabled": True, "conds": [
                    {"feature": "Lith: A", "op": "z>", "value": 0.5},
                    {"feature": "Ca", "op": "z<", "value": 0.0},
                ]},
                {"layer": 1, "cat": 1, "enabled": True, "conds": [{"feature": "Ti", "op": ">", "value": 5.0}]},
                {"layer": 1, "cat": 0, "enabled": True, "conds": []},
            ],
        },
        **_table_inputs("core0", {"depth": [0.0, 1.0, 2.0, 3.0], "Ca": [1.0, 2.0, 3.0, 4.0], "Ti": [1.0, 2.0, 10.0, 20.0]}),
        # Overlapping intervals on target layer 1 at x in [0, 1) -> first interval (cat 2) must win over second (cat 0).
        **_table_inputs("intervals", {
            "core": [0.0, 0.0, 0.0],
            "layer": [0.0, 1.0, 1.0],
            "cat": [0.0, 2.0, 0.0],
            "axis": [0.0, 0.0, 0.0],
            "from": [0.0, 0.0, 0.0],
            "to": [2.0, 1.0, 1.5],
        }),
    }
    res = multiproxy_labels.run(multiproxy_labels.parse(inputs))
    assert res.dimensions == {"samples": 4, "layers": 1, "rules": 5}
    assert res.summary == {"samples": 4, "rules": 5, "missing_var_counts": [1, 0, 0, 0, 0]}

    vals = res.columns["labels_values"]
    valid = res.columns["labels_valid"]
    # iv0: x=0 -> cat 2 (first overlapping interval); x=1 -> cat 0; x=2,3 -> missing (0.0, valid=0).
    assert vals[0].tolist() == [2.0, 0.0, 0.0, 0.0]
    assert valid[0].tolist() == [1, 1, 0, 0]
    # rule0: x=0,1 have Lith:A==1 and Ca z<0 -> cat 2; x=2,3 have Ti>5 -> cat 1.
    assert vals[1].tolist() == [2.0, 2.0, 1.0, 1.0]
    assert valid[1].tolist() == [1, 1, 1, 1]


def test_w17_z_condition_requires_raw_valid_not_t_valid():
    # When Ti <= 0 and Ti is logged: raw is valid, t is missing, zc is 0.0, so `z< 0.5` is True (0.0 < 0.5).
    # When Ti is missing: raw is missing, so `z< 0.5` is False.
    inputs = {
        "settings": {
            "version": 1,
            "axis": "depth",
            "step": 1.0,
            "scaling": "global",
            "missing": "mean",
            "max_gap": 0.5,
            "layers": [{"cats": 2, "as_feature": False, "as_label": True}],
            "features": ["A", "Ti"],
            "ratios": [],
            "logs": ["Ti"],
            "cores": [{"table_index": 0, "has_age": False}],
            "rules": [{"layer": 0, "cat": 1, "enabled": True, "conds": [{"feature": "Ti", "op": "z<", "value": 0.5}]}],
        },
        **_table_inputs("core0", {
            "depth": [0.0, 1.0, 2.0],
            "A": [1.0, 2.0, 3.0],
            "Ti": [-5.0, None, 100.0],
        }),
    }
    res = multiproxy_labels.run(multiproxy_labels.parse(inputs))
    assert res.columns["labels_valid"][1].tolist() == [1, 0, 1]


# ---- Worker memo & bounded cache tests (W4) ---------------------------------------------------------------------------

def test_w4_worker_memo_hits_across_rule_and_target_only_edits(monkeypatch):
    ks.clear_samples_cache()
    calls = []
    real_resample = ks.resample_series

    def tracked_resample(*args, **kwargs):
        calls.append(1)
        return real_resample(*args, **kwargs)

    monkeypatch.setattr(ks, "resample_series", tracked_resample)

    core_bufs = _table_inputs("core0", {"depth": [0.0, 1.0, 2.0, 3.0], "age": [0.0, 1.0, 2.0, 3.0], "Ca": [1.0, 2.0, 3.0, 4.0]})
    iv_bufs_1 = _table_inputs("intervals", {
        "core": [0.0, 0.0],
        "layer": [0.0, 1.0],
        "cat": [0.0, 1.0],
        "axis": [0.0, 0.0],
        "from": [0.0, 0.5],
        "to": [1.5, 2.5],
    })
    # Edit target layer 1 interval only; feature layer 0 interval stays identical!
    iv_bufs_2 = _table_inputs("intervals", {
        "core": [0.0, 0.0],
        "layer": [0.0, 1.0],
        "cat": [0.0, 0.0],
        "axis": [0.0, 0.0],
        "from": [0.0, 1.0],
        "to": [1.5, 3.0],
    })
    # Edit feature layer 0 interval -> must bust cache!
    iv_bufs_3 = _table_inputs("intervals", {
        "core": [0.0, 0.0],
        "layer": [0.0, 1.0],
        "cat": [0.0, 0.0],
        "axis": [0.0, 0.0],
        "from": [0.0, 1.0],
        "to": [2.0, 3.0],
    })

    base_settings = {
        "version": 1,
        "axis": "age",
        "step": 1.0,
        "scaling": "global",
        "missing": "drop",
        "resample": "interpolate",
        "max_gap": None,
        "features": ["Ca"],
        "ratios": [],
        "logs": [],
        "cores": [{"table_index": 0, "has_age": True}],
    }
    samples_inputs = {
        **core_bufs,
        "intervals": _make_table({"core": [0.0], "layer": [0.0], "cat": [0.0], "axis": [0.0], "from": [0.0], "to": [1.5]})[0],
        "intervals_values": _make_table({"core": [0.0], "layer": [0.0], "cat": [0.0], "axis": [0.0], "from": [0.0], "to": [1.5]})[1],
        "intervals_valid": _make_table({"core": [0.0], "layer": [0.0], "cat": [0.0], "axis": [0.0], "from": [0.0], "to": [1.5]})[2],
        "settings": {**base_settings, "layers": [{"cats": 2}]},
    }
    memo_s = multiproxy_samples.new_memo()
    multiproxy_samples.run(multiproxy_samples.parse(samples_inputs, hashes=_hash_inputs(samples_inputs), memo=memo_s), memo=memo_s)
    assert len(calls) == 1
    assert memo_s == {"hits": 0, "misses": 1}

    # Now multiproxy.labels/1 with same feature layer (layer 0) and target layer (layer 1) hits the samples cache!
    labels_settings = {
        **base_settings,
        "layers": [
            {"cats": 2, "as_feature": True, "as_label": False},
            {"cats": 2, "as_feature": False, "as_label": True},
        ],
        "feature_names": ["Ca", "L0: C0", "L0: C1"],
        "rules": [{"layer": 1, "cat": 0, "enabled": True, "conds": [{"feature": "Ca", "op": ">", "value": 2.0}]}],
    }
    labels_in_1 = {**core_bufs, **iv_bufs_1, "settings": labels_settings}
    memo_l = multiproxy_labels.new_memo()
    multiproxy_labels.run(multiproxy_labels.parse(labels_in_1, hashes=_hash_inputs(labels_in_1), memo=memo_l), memo=memo_l)
    assert len(calls) == 1, "multiproxy.labels/1 hit cached samples from multiproxy.samples/1"
    assert memo_l == {"hits": 1, "misses": 0}

    # Rule edit + target-only interval edit still hit cached samples!
    labels_in_2 = {
        **core_bufs,
        **iv_bufs_2,
        "settings": {**labels_settings, "rules": [{"layer": 1, "cat": 1, "enabled": True, "conds": [{"feature": "Ca", "op": "<", "value": 2.5}]}]},
    }
    res2 = multiproxy_labels.run(multiproxy_labels.parse(labels_in_2, hashes=_hash_inputs(labels_in_2), memo=memo_l), memo=memo_l)
    assert len(calls) == 1
    assert memo_l == {"hits": 2, "misses": 0}
    assert res2.columns["labels_values"][0].tolist() == [0.0, 0.0, 0.0, 0.0]
    assert res2.columns["labels_valid"][0].tolist() == [0, 1, 1, 0]

    # Feature-layer interval edit misses and recomputes!
    labels_in_3 = {**core_bufs, **iv_bufs_3, "settings": labels_settings}
    multiproxy_labels.run(multiproxy_labels.parse(labels_in_3, hashes=_hash_inputs(labels_in_3), memo=memo_l), memo=memo_l)
    assert len(calls) == 2
    assert memo_l == {"hits": 2, "misses": 1}

    # Unverified inputs (hashes=None) never hit or populate cache.
    multiproxy_labels.run(multiproxy_labels.parse(labels_in_3, hashes=None, memo=memo_l), memo=memo_l)
    assert len(calls) == 3

    # Bounded LRU eviction keeps <= MAX_CACHE_ENTRIES.
    ks.clear_samples_cache()
    for step_val in (0.5, 0.6, 0.7, 0.8, 0.9, 1.0):
        inp = {**samples_inputs, "settings": {**samples_inputs["settings"], "step": step_val}}
        multiproxy_samples.run(multiproxy_samples.parse(inp, hashes=_hash_inputs(inp), memo=memo_s), memo=memo_s)
    assert len(ks._SAMPLES_CACHE) == ks.MAX_CACHE_ENTRIES


# ---- Hostile inputs & limits (W6, W13) --------------------------------------------------------------------------------

def test_hostile_inputs_and_limits_refused_cleanly():
    core0 = _table_inputs("core0", {"depth": [0.0, 1.0], "age": [0.0, 10.0], "Ca": [1.0, 2.0]})

    # Bad settings fields
    for bad_override, code, field in [
        ({"version": 2}, "UNSUPPORTED_INPUT", "settings"),
        ({"version": True}, "UNSUPPORTED_INPUT", "settings"),
        ({"axis": "time"}, "INVALID_REQUEST", "settings.axis"),
        ({"step": 0.0}, "INVALID_REQUEST", "settings.step"),
        ({"step": -1.0}, "INVALID_REQUEST", "settings.step"),
        ({"step": True}, "INVALID_REQUEST", "settings.step"),
        ({"scaling": "robust"}, "INVALID_REQUEST", "settings.scaling"),
        ({"missing": "zero"}, "INVALID_REQUEST", "settings.missing"),
        ({"resample": "cubic"}, "INVALID_REQUEST", "settings.resample"),
        ({"max_gap": -0.1}, "INVALID_REQUEST", "settings.max_gap"),
        ({"features": [f"f{i}" for i in range(65)]}, "LIMIT_EXCEEDED", "settings.features"),
        ({"features": ["Ca", "Ca"]}, "INVALID_REQUEST", "settings.features"),
        ({"features": ["a" * 257]}, "LIMIT_EXCEEDED", "settings.features"),
        ({"features": [""]}, "INVALID_REQUEST", "settings.features"),
        ({"ratios": [{"a": "A", "b": "B"}] * 65}, "LIMIT_EXCEEDED", "settings.ratios"),
        ({"logs": ["Missing"]}, "INVALID_REQUEST", "settings.logs"),
        ({"layers": [{"cats": 1}] * 129}, "LIMIT_EXCEEDED", "settings.layers"),
        ({"layers": [{"cats": 129}]}, "LIMIT_EXCEEDED", "settings.layers"),
        ({"cores": []}, "INVALID_REQUEST", "settings.cores"),
        ({"cores": [{"table_index": 0, "has_age": False}]}, "INVALID_REQUEST", "core0.columns"),
        ({"step": 1e-6}, "LIMIT_EXCEEDED", "settings.step"),  # > 1,000,000 grid points
    ]:
        inp = {**core0, "settings": _base_samples_settings(**bad_override)}
        with pytest.raises(MethodError) as exc_info:
            multiproxy_samples.parse(inp)
        assert (exc_info.value.code, exc_info.value.field) == (code, field), bad_override

    # Partial intervals buffers rejected.
    iv = _table_inputs("intervals", {"core": [0.0], "layer": [0.0], "cat": [0.0], "axis": [0.0], "from": [0.0], "to": [1.0]})
    with pytest.raises(MethodError) as exc_info:
        multiproxy_samples.parse({**core0, "settings": _base_samples_settings(layers=[{"cats": 1}]), "intervals": iv["intervals"]})
    assert (exc_info.value.code, exc_info.value.field) == ("INVALID_REQUEST", "inputs")

    # Bad intervals contents rejected.
    for col, bad_vals, field in [
        ("core", [1.0], "intervals.core"),
        ("layer", [1.0], "intervals.layer"),
        ("cat", [1.0], "intervals.cat"),
        ("axis", [2.0], "intervals.axis"),
        ("to", [0.0], "intervals.to"),
    ]:
        bad_iv = {"core": [0.0], "layer": [0.0], "cat": [0.0], "axis": [0.0], "from": [1.0], "to": [2.0], col: bad_vals}
        with pytest.raises(MethodError) as exc_info:
            multiproxy_samples.parse({**core0, "settings": _base_samples_settings(layers=[{"cats": 1}]), **_table_inputs("intervals", bad_iv)})
        assert (exc_info.value.code, exc_info.value.field) == ("INVALID_REQUEST", field)

    # Output table > 8 MiB refused as LIMIT_EXCEEDED (never INTERNAL).
    # 500,000 grid points with 2 features (4 + 2 = 6 cols): 500,000 * 6 * 9 = 27 MiB > 8 MiB!
    big_core = _table_inputs("core0", {"depth": [0.0, 500_000.0], "age": [0.0, 500_000.0], "Ca": [1.0, 2.0], "Fe": [3.0, 4.0]})
    big_snap = multiproxy_samples.parse({**big_core, "settings": _base_samples_settings(features=["Ca", "Fe"], step=1.0)})
    with pytest.raises(MethodError) as exc_info:
        multiproxy_samples.run(big_snap)
    assert exc_info.value.code == "LIMIT_EXCEEDED"

    # Labels limits: > 256 rules, > 16 conds, 0 target layers.
    lbl_settings = {
        **_base_samples_settings(layers=[{"cats": 2, "as_feature": False, "as_label": True}]),
        "rules": [{"layer": 0, "cat": 0, "enabled": True, "conds": [{"feature": "Ca", "op": ">", "value": 0.0}]}] * 257,
    }
    with pytest.raises(MethodError) as exc_info:
        multiproxy_labels.parse({**core0, "settings": lbl_settings})
    assert (exc_info.value.code, exc_info.value.field) == ("LIMIT_EXCEEDED", "settings.rules")

    lbl_settings["rules"] = [{"layer": 0, "cat": 0, "enabled": True, "conds": [{"feature": "Ca", "op": ">", "value": 0.0}] * 17}]
    with pytest.raises(MethodError) as exc_info:
        multiproxy_labels.parse({**core0, "settings": lbl_settings})
    assert (exc_info.value.code, exc_info.value.field) == ("LIMIT_EXCEEDED", "settings.rules")

    lbl_settings["rules"] = []
    lbl_settings["layers"] = [{"cats": 2, "as_feature": True, "as_label": False}]
    with pytest.raises(MethodError) as exc_info:
        multiproxy_labels.parse({**core0, "settings": lbl_settings})
    assert (exc_info.value.code, exc_info.value.field) == ("INVALID_REQUEST", "settings.layers")


# ---- Parity test against geo.js on examples/geochem_demo -------------------------------------------------------------

def _load_demo_cores_and_intervals():
    cores_by_name: dict[str, dict] = {}
    proxy_names = ["Ti/Al", "Zr/Rb", "Ba/Al", "Mn/Al", "Ca_pct", "TOC_pct"]
    with DEMO_LONG.open("r", encoding="utf-8", newline="") as f:
        lines = [line for line in f if line.strip() and not line.lstrip().startswith("#")]
    reader = csv.DictReader(lines)
    for row in reader:
        name = row["core"]
        c = cores_by_name.setdefault(name, {"id": name, "name": name, "depth": [], "age": [], "proxies": {p: [] for p in proxy_names}})
        c["depth"].append(float(row["depth_m"]))
        c["age"].append(float(row["age_ka"]))
        for p in proxy_names:
            c["proxies"][p].append(float(row[p]) if row[p] != "" else None)

    cores = list(cores_by_name.values())
    core_idx_map = {c["id"]: i for i, c in enumerate(cores)}

    layers = [
        {"id": "Litologia", "name": "Litologia", "cats": [{"id": "Marga nanofosilifera", "name": "Marga nanofosilifera"},
                                                          {"id": "Arcilla limosa", "name": "Arcilla limosa"}]},
        {"id": "Turbidita", "name": "Turbidita", "cats": [{"id": "Turbidita", "name": "Turbidita"}]},
    ]
    layer_idx_map = {l["id"]: i for i, l in enumerate(layers)}
    cat_idx_maps = [{c["id"]: j for j, c in enumerate(l["cats"])} for l in layers]

    intervals_js = []
    intervals_py = {"core": [], "layer": [], "cat": [], "axis": [], "from": [], "to": []}
    with DEMO_INTERVALS.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            core_name = row["core"]
            a, b = float(row["top_m"]), float(row["bottom_m"])
            lo, hi = min(a, b), max(a, b)
            for layer_id in ("Litologia", "Turbidita"):
                val = row[layer_id].strip()
                if val:
                    li = layer_idx_map[layer_id]
                    ci = cat_idx_maps[li][val]
                    intervals_js.append({"core": core_name, "layer": layer_id, "cat": val, "axis": "depth", "from": lo, "to": hi})
                    intervals_py["core"].append(float(core_idx_map[core_name]))
                    intervals_py["layer"].append(float(li))
                    intervals_py["cat"].append(float(ci))
                    intervals_py["axis"].append(0.0)
                    intervals_py["from"].append(lo)
                    intervals_py["to"].append(hi)
    return cores, layers, intervals_js, intervals_py


def test_parity_with_geo_js_on_geochem_demo():
    node = shutil.which("node")
    if not node:
        pytest.skip("node not available")
    cores, layers, intervals_js, intervals_py = _load_demo_cores_and_intervals()
    features = ["Ti/Al", "Ca_pct", "TOC_pct", "Ca_pct/TOC_pct"]
    ratios = [{"a": "Ca_pct", "b": "TOC_pct"}]
    logs = ["Ti/Al", "Ca_pct/TOC_pct"]
    rules_js = [
        {"layer": "Turbidita", "cat": "Turbidita", "enabled": True, "conds": [
            {"feature": "Litologia: Arcilla limosa", "op": "z>", "value": 0.5},
            {"feature": "Ti/Al", "op": "z>", "value": 0.5},
        ]},
    ]
    payload = {
        "cores": cores,
        "layers": layers,
        "intervals": intervals_js,
        "cfg": {"axis": "age", "step": 0.5, "features": features, "ratios": ratios, "logs": logs, "scaling": "global", "maxGap": None, "missing": "drop"},
        "rules": rules_js,
    }
    js_script = r"""
import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
const input = JSON.parse(readFileSync(0, 'utf8'));
const geo = await import(pathToFileURL(process.argv[1]).href);
const featLayers = [input.layers[0]];
const samples = geo.buildSamples(input.cores, { ...input.cfg, layers: featLayers, intervals: input.intervals });
const featNames = [...input.cfg.features, ...geo.layerFeatureNames(featLayers)];
const labelsIv = geo.labelSamples(samples, { intervals: input.intervals, rules: input.rules, useRules: false, features: featNames, axis: input.cfg.axis, cores: input.cores, layer: 'Turbidita' });
const labelsRule = geo.labelSamples(samples, { intervals: input.intervals, rules: input.rules, useRules: true, features: featNames, axis: input.cfg.axis, cores: input.cores, layer: 'Turbidita' });
const coreIdx = new Map(input.cores.map((c, i) => [c.id, i]));
const catIdx = new Map([['Turbidita', 0]]);
process.stdout.write(JSON.stringify({
  core: samples.map((s) => coreIdx.get(s.core)),
  x: samples.map((s) => s.x),
  depth: samples.map((s) => s.depth),
  age: samples.map((s) => s.age),
  raw: samples.map((s) => s.raw),
  t: samples.map((s) => s.t),
  zc: samples.map((s) => s.zc),
  f: samples.map((s) => s.f),
  iv: labelsIv.map((l) => (l.label == null ? null : catIdx.get(l.label))),
  rule_combined: labelsRule.map((l) => (l.label == null ? null : catIdx.get(l.label))),
}));
"""
    proc = subprocess.run(
        [node, "--input-type=module", "-e", js_script, str(ROOT / "app" / "js" / "geo.js")],
        input=json.dumps(payload),
        text=True,
        capture_output=True,
        check=True,
        timeout=60,
    )
    js_ref = json.loads(proc.stdout)

    # Run Python multiproxy.samples/1 and multiproxy.labels/1
    core_inputs = {}
    for k, c in enumerate(cores):
        core_inputs.update(_table_inputs(f"core{k}", {"depth": c["depth"], "age": c["age"], **c["proxies"]}))
    iv_inputs = _table_inputs("intervals", intervals_py)

    s_settings = {
        "version": 1,
        "axis": "age",
        "step": 0.5,
        "scaling": "global",
        "missing": "drop",
        "resample": "interpolate",
        "max_gap": None,
        "features": features,
        "ratios": ratios,
        "logs": logs,
        "layers": [{"cats": 2}],
        "cores": [{"table_index": k, "has_age": True} for k in range(len(cores))],
    }
    # Pass only feature-layer intervals to multiproxy.samples/1 (layer 0), and all intervals to multiproxy.labels/1.
    iv_feat_only = {col: [val for idx, val in enumerate(vals) if intervals_py["layer"][idx] == 0.0] for col, vals in intervals_py.items()}
    s_res = multiproxy_samples.run(multiproxy_samples.parse({**core_inputs, **_table_inputs("intervals", iv_feat_only), "settings": s_settings}))

    n = len(js_ref["x"])
    assert s_res.dimensions == {"samples": n, "cores": len(cores), "features": 4, "categories": 2}
    sv, sk = s_res.columns["samples_values"], s_res.columns["samples_valid"]
    assert sk.all()  # no missing in demo with drop
    np.testing.assert_array_equal(sv[0], np.array(js_ref["core"], dtype=np.float64))
    np.testing.assert_array_equal(sv[1], np.array(js_ref["x"], dtype=np.float64))
    np.testing.assert_array_equal(sv[2], np.array(js_ref["depth"], dtype=np.float64))
    np.testing.assert_array_equal(sv[3], np.array(js_ref["age"], dtype=np.float64))

    js_raw = np.array(js_ref["raw"], dtype=np.float64).T  # [6, N]
    for j in range(4):
        np.testing.assert_array_equal(sv[4 + j], js_raw[j])
    # Logged columns: t0 (Ti/Al) and t3 (Ca_pct/TOC_pct) within 2 ULP
    js_t = np.array(js_ref["t"], dtype=np.float64).T
    for col_offset, feat_j in ((8, 0), (9, 3)):
        assert np.all(np.abs(_ordered_bits(sv[col_offset]) - _ordered_bits(js_t[feat_j])) <= 2)
    # 0/1 feature layer categories exact
    np.testing.assert_array_equal(sv[10], js_raw[4])
    np.testing.assert_array_equal(sv[11], js_raw[5])

    # Reconstruct zc and f from stats (W15) and verify <= 1e-12 * max(1, |ref|)
    stats_v = s_res.columns["stats_values"]
    mu_g = stats_v[1::2, -1]
    sd_g = stats_v[2::2, -1]
    t_mat = np.vstack([sv[8], sv[5], sv[6], sv[9]])
    f_rebuilt = (t_mat - mu_g[:, None]) / sd_g[:, None]
    js_f = np.array(js_ref["f"], dtype=np.float64).T[:4]
    np.testing.assert_allclose(f_rebuilt, js_f, rtol=1e-12, atol=1e-12)

    # Labels parity
    l_settings = {
        "version": 1,
        "axis": "age",
        "step": 0.5,
        "scaling": "global",
        "missing": "drop",
        "resample": "interpolate",
        "max_gap": None,
        "features": features,
        "ratios": ratios,
        "logs": logs,
        "layers": [
            {"cats": 2, "as_feature": True, "as_label": False},
            {"cats": 1, "as_feature": False, "as_label": True},
        ],
        "feature_names": [*features, "Litologia: Marga nanofosilifera", "Litologia: Arcilla limosa"],
        "cores": [{"table_index": k, "has_age": True} for k in range(len(cores))],
        "rules": [{"layer": 1, "cat": 0, "enabled": True, "conds": [
            {"feature": "Litologia: Arcilla limosa", "op": "z>", "value": 0.5},
            {"feature": "Ti/Al", "op": "z>", "value": 0.5},
        ]}],
    }
    l_res = multiproxy_labels.run(multiproxy_labels.parse({**core_inputs, **iv_inputs, "settings": l_settings}))
    lv, lk = l_res.columns["labels_values"], l_res.columns["labels_valid"]
    py_iv = [int(lv[0, i]) if lk[0, i] else None for i in range(n)]
    py_combined = [int(lv[0, i]) if lk[0, i] else (int(lv[1, i]) if lk[1, i] else None) for i in range(n)]
    assert py_iv == js_ref["iv"]
    assert py_combined == js_ref["rule_combined"]


# ---- End-to-end coordinator + worker method.run tests ----------------------------------------------------------------

def test_coordinator_worker_end_to_end_samples_and_labels():
    coordinator, session = new_coordinator()
    try:
        core0 = put_table(coordinator, "core0", {"depth": [0.0, 1.0, 2.0], "age": [0.0, 2.0, 4.0], "Ca": [10.0, 20.0, 30.0]})
        core1 = put_table(coordinator, "core1", {"depth": [0.0, 1.0], "age": [1.0, 3.0], "Ca": [5.0, 15.0]})
        iv_tbl = put_table(coordinator, "intervals", {
            "core": [0.0, 1.0],
            "layer": [0.0, 0.0],
            "cat": [0.0, 1.0],
            "axis": [1.0, 1.0],
            "from": [0.0, 0.0],
            "to": [2.5, 4.0],
        })
        s_settings = {
            "version": 1,
            "axis": "age",
            "step": 1.0,
            "scaling": "global",
            "missing": "drop",
            "resample": "interpolate",
            "max_gap": None,
            "features": ["Ca"],
            "ratios": [],
            "logs": [],
            "layers": [{"cats": 2}],
            "cores": [{"table_index": 0, "has_age": True}, {"table_index": 1, "has_age": True}],
        }
        s_handle = put_json(coordinator, s_settings)
        s_hash = coordinator.store.buffers[s_handle].expected_hash
        s_job = run(
            session,
            specs.MULTIPROXY_SAMPLES,
            "project",
            {**core0, **core1, **iv_tbl, "settings": s_handle},
            s_hash,
        )
        coordinator.receive(s_job)
        run_until_idle(coordinator)
        s_resp = frames(coordinator)[0][s_job["id"]]
        assert s_resp["status"] == "ok", s_resp
        s_result = s_resp["result"]
        assert s_result["dimensions"] == {"samples": 8, "cores": 2, "features": 1, "categories": 2}
        assert s_result["summary"] == {"samples": 8, "grid_points": 8, "cores": 2, "interval_mean_series": 0}
        s_cols = download(coordinator, session, s_result)
        assert s_cols["samples_values"].shape == (7, 8)
        assert s_cols["stats_values"].shape == (3, 3)

        # Now run multiproxy.labels/1 on the same core buffers (hitting worker cache!).
        l_settings = {
            **s_settings,
            "layers": [{"cats": 2, "as_feature": True, "as_label": True}],
            "feature_names": ["Ca", "L0: C0", "L0: C1"],
            "rules": [{"layer": 0, "cat": 1, "enabled": True, "conds": [{"feature": "Ca", "op": ">", "value": 15.0}]}],
        }
        l_handle = put_json(coordinator, l_settings)
        l_hash = coordinator.store.buffers[l_handle].expected_hash
        l_job = run(
            session,
            specs.MULTIPROXY_LABELS,
            "project",
            {**core0, **core1, **iv_tbl, "settings": l_handle},
            l_hash,
        )
        coordinator.receive(l_job)
        run_until_idle(coordinator)
        l_resp = frames(coordinator)[0][l_job["id"]]
        assert l_resp["status"] == "ok", l_resp
        l_result = l_resp["result"]
        assert l_result["dimensions"] == {"samples": 8, "layers": 1, "rules": 1}
        assert l_result["summary"] == {"samples": 8, "rules": 1, "missing_var_counts": [0]}
        l_cols = download(coordinator, session, l_result)
        assert l_cols["labels_values"].shape == (2, 8)
        assert l_cols["labels_valid"][0].tolist() == [1, 1, 1, 0, 0, 1, 1, 1]
        assert l_cols["labels_valid"][1].tolist() == [0, 0, 1, 1, 1, 0, 0, 0]

        # Empty-samples labels job produces 0 rows with outputs == {} (no buffer).
        empty_l_settings = {**l_settings, "features": ["NonExistentProxy"], "feature_names": ["NonExistentProxy", "L0: C0", "L0: C1"]}
        e_handle = put_json(coordinator, empty_l_settings)
        e_hash = coordinator.store.buffers[e_handle].expected_hash
        e_job = run(
            session,
            specs.MULTIPROXY_LABELS,
            "project",
            {**core0, **core1, "settings": e_handle},
            e_hash,
        )
        coordinator.receive(e_job)
        run_until_idle(coordinator)
        e_resp = frames(coordinator)[0][e_job["id"]]
        assert e_resp["status"] == "ok", e_resp
        assert e_resp["result"]["outputs"] == {}
        assert e_resp["result"]["dimensions"] == {"samples": 0, "layers": 1, "rules": 1}
        assert unpinned(coordinator)
    finally:
        coordinator.close()


def test_method_worker_run_memo_end_to_end(tmp_path):
    import sys

    ks.clear_samples_cache()
    sys.path.insert(0, str(ENGINE))
    try:
        import method_worker
        modules = method_worker.load_modules()
    finally:
        sys.path.remove(str(ENGINE))
        sys.modules.pop("method_worker", None)

    def write_job(folder: Path, method_name: str, inputs: dict, *, hashes: bool = True) -> Path:
        folder.mkdir(parents=True, exist_ok=True)
        spec = {}
        for name, val in inputs.items():
            path = folder / name
            if isinstance(val, np.ndarray):
                data = val.tobytes()
                dtype = "f64le" if val.dtype == np.dtype("<f8") else "u8"
                shape = list(val.shape)
            else:
                data = json.dumps(val, separators=(",", ":")).encode("utf-8")
                dtype = "utf8json"
                shape = [len(data)]
            path.write_bytes(data)
            spec[name] = {"path": str(path), "dtype": dtype, "shape": shape, **({"sha256": hashlib.sha256(data).hexdigest()} if hashes else {})}
        job_path = folder / "job.json"
        job_path.write_text(json.dumps({"method": method_name, "cancel_path": str(folder / "cancel"), "output_dir": str(folder / "out"), "inputs": spec}), encoding="utf-8")
        return job_path

    core0 = _table_inputs("core0", {"depth": [0.0, 1.0, 2.0], "age": [0.0, 1.0, 2.0], "Ca": [10.0, 20.0, 30.0]})
    s_settings = _base_samples_settings(layers=[{"cats": 2}])
    iv = _table_inputs("intervals", {"core": [0.0, 0.0], "layer": [0.0, 1.0], "cat": [0.0, 1.0], "axis": [1.0, 1.0], "from": [0.0, 0.5], "to": [1.5, 2.0]})
    iv_feat = _table_inputs("intervals", {"core": [0.0], "layer": [0.0], "cat": [0.0], "axis": [1.0], "from": [0.0], "to": [1.5]})

    memos = {}
    r1 = method_worker.run(write_job(tmp_path / "j1", specs.MULTIPROXY_SAMPLES, {**core0, **iv_feat, "settings": s_settings}), modules, memos)
    assert r1["ok"] and memos[specs.MULTIPROXY_SAMPLES] == {"hits": 0, "misses": 1}

    l_settings = {
        **s_settings,
        "layers": [{"cats": 2, "as_feature": True, "as_label": False}, {"cats": 2, "as_feature": False, "as_label": True}],
        "feature_names": ["Ca", "L0: C0", "L0: C1"],
        "rules": [{"layer": 1, "cat": 0, "enabled": True, "conds": [{"feature": "Ca", "op": ">", "value": 15.0}]}],
    }
    r2 = method_worker.run(write_job(tmp_path / "j2", specs.MULTIPROXY_LABELS, {**core0, **iv, "settings": l_settings}), modules, memos)
    assert r2["ok"] and memos[specs.MULTIPROXY_LABELS] == {"hits": 1, "misses": 0}

    r3 = method_worker.run(write_job(tmp_path / "j3", specs.MULTIPROXY_LABELS, {**core0, **iv, "settings": l_settings}, hashes=False), modules, memos)
    assert r3["ok"] and memos[specs.MULTIPROXY_LABELS] == {"hits": 1, "misses": 0}
