"""Tests for ``kernels/classifiers.py``, ``multiproxy.train/1``, ``multiproxy.core_test/1``, and ``multiproxy.predict/1``."""

from __future__ import annotations

import hashlib
import json
import math
import time

import numpy as np
import pytest

from sedcoretool.engine import specs
from sedcoretool.kernels import classifiers as kc
from sedcoretool.kernels import samples as ks
from sedcoretool.methods import multiproxy_core_test, multiproxy_predict, multiproxy_train
from sedcoretool.methods.errors import MethodError
from test_engine_method_run import download, events, put_json, put_table, run, unpinned
from test_engine_methods import frames, new_coordinator, put, request, run_until_idle


def _table_inputs(name: str, columns: dict[str, list[float | None]]):
    rows = len(next(iter(columns.values())))
    values = np.array([[0.0 if v is None else float(v) for v in col] for col in columns.values()], dtype="<f8")
    valid = np.array([[0 if v is None else 1 for v in col] for col in columns.values()], dtype="u1")
    meta = {"version": 1, "rows": rows, "columns": [{"name": col_name, "unit": ""} for col_name in columns]}
    return {name: meta, f"{name}_values": values, f"{name}_valid": valid}


def _put_raw_table(coordinator, name: str, col_names, values: np.ndarray, valid: np.ndarray):
    vals = np.ascontiguousarray(values, dtype="<f8")
    vld = np.ascontiguousarray(valid, dtype="u1")
    meta = {"version": 1, "rows": int(vals.shape[1]), "columns": [{"name": col_name, "unit": ""} for col_name in col_names]}
    return {
        name: put_json(coordinator, meta),
        f"{name}_values": put(coordinator, vals.tobytes(), "f64le", list(vals.shape)),
        f"{name}_valid": put(coordinator, vld.tobytes(), "u8", list(vld.shape)),
    }


def _hash_inputs(inputs: dict) -> dict[str, str]:
    out = {}
    for k, v in inputs.items():
        if isinstance(v, np.ndarray):
            out[k] = hashlib.sha256(v.tobytes()).hexdigest()
        else:
            out[k] = hashlib.sha256(json.dumps(v, sort_keys=True).encode("utf-8")).hexdigest()
    return out


def _synthetic_dataset(seed: int = 7, n_per_class: int = 25, n_classes: int = 3, n_features: int = 4):
    rng = np.random.default_rng(seed)
    xs, ys = [], []
    for c in range(n_classes):
        center = np.zeros(n_features, dtype=np.float64)
        center[c % n_features] = 3.0 * (c + 1)
        xs.append(rng.normal(loc=center, scale=0.6, size=(n_per_class, n_features)))
        ys.append(np.full(n_per_class, c, dtype=np.int64))
    return np.vstack(xs), np.concatenate(ys)


def _two_core_inputs(*, n_cats: int = 3, held_cores=(), method: str = "rf", params: dict | None = None, step: float = 1.0,
                     extra_cores: int = 0, rules=None, use_rules: bool = True, scaling: str = "global", min_prob: float = 0.0,
                     core0_only_one_class: bool = False):
    inputs: dict = {}
    cores_meta = []
    iv_cols = {"core": [], "layer": [], "cat": [], "axis": [], "from": [], "to": []}

    # Core 0: low Ca = cat 0, high Ca = cat 1 (and optional cat 2)
    d0 = [float(i) for i in range(12)]
    ca0 = [1.0, 1.2, 1.1, 1.3, 10.0, 10.2, 10.1, 10.3, 20.0, 20.2, 20.1, 20.3] if n_cats >= 3 else [1.0] * 6 + [10.0] * 6
    fe0 = [5.0, 5.1, 4.9, 5.2, 1.0, 1.1, 0.9, 1.2, 8.0, 8.1, 7.9, 8.2]
    inputs.update(_table_inputs("core0", {"depth": d0, "age": d0, "Ca": ca0, "Fe": fe0}))
    cores_meta.append({"table_index": 0, "has_age": True})
    if core0_only_one_class:
        iv_cols["core"].append(0.0); iv_cols["layer"].append(0.0); iv_cols["cat"].append(0.0); iv_cols["axis"].append(0.0); iv_cols["from"].append(0.0); iv_cols["to"].append(11.5)
    elif n_cats >= 3:
        for cat, a, b in ((0, 0.0, 3.5), (1, 3.5, 7.5), (2, 7.5, 11.5)):
            iv_cols["core"].append(0.0); iv_cols["layer"].append(0.0); iv_cols["cat"].append(float(cat)); iv_cols["axis"].append(0.0); iv_cols["from"].append(a); iv_cols["to"].append(b)
    else:
        for cat, a, b in ((0, 0.0, 5.5), (1, 5.5, 11.5)):
            iv_cols["core"].append(0.0); iv_cols["layer"].append(0.0); iv_cols["cat"].append(float(cat)); iv_cols["axis"].append(0.0); iv_cols["from"].append(a); iv_cols["to"].append(b)

    # Core 1: similar distribution shifted slightly
    d1 = [float(i) for i in range(12)]
    ca1 = [1.1, 1.3, 1.0, 1.4, 9.8, 10.1, 10.3, 9.9, 19.8, 20.1, 20.3, 19.9] if n_cats >= 3 else [1.2] * 6 + [10.2] * 6
    fe1 = [5.1, 4.9, 5.2, 5.0, 1.1, 0.9, 1.2, 1.0, 8.1, 7.9, 8.2, 8.0]
    inputs.update(_table_inputs("core1", {"depth": d1, "age": d1, "Ca": ca1, "Fe": fe1}))
    cores_meta.append({"table_index": 1, "has_age": True})
    if n_cats >= 3:
        for cat, a, b in ((0, 0.0, 3.5), (1, 3.5, 7.5), (2, 7.5, 11.5)):
            iv_cols["core"].append(1.0); iv_cols["layer"].append(0.0); iv_cols["cat"].append(float(cat)); iv_cols["axis"].append(0.0); iv_cols["from"].append(a); iv_cols["to"].append(b)
    else:
        for cat, a, b in ((0, 0.0, 5.5), (1, 5.5, 11.5)):
            iv_cols["core"].append(1.0); iv_cols["layer"].append(0.0); iv_cols["cat"].append(float(cat)); iv_cols["axis"].append(0.0); iv_cols["from"].append(a); iv_cols["to"].append(b)

    for extra in range(extra_cores):
        idx = 2 + extra
        inputs.update(_table_inputs(f"core{idx}", {"depth": d0, "age": d0, "Ca": ca0, "Fe": fe0}))
        cores_meta.append({"table_index": idx, "has_age": True})

    inputs.update(_table_inputs("intervals", iv_cols))
    settings = {
        "version": 1,
        "axis": "depth",
        "step": step,
        "scaling": scaling,
        "missing": "drop",
        "resample": "interpolate",
        "max_gap": None,
        "features": ["Ca", "Fe"],
        "ratios": [],
        "logs": [],
        "layers": [{"cats": n_cats, "as_feature": False, "as_label": True}],
        "cores": cores_meta,
        "rules": [] if rules is None else rules,
        "target_layer": 0,
        "col_indices": [0, 1],
        "method": method,
        "params": {} if params is None else params,
        "seed": 42,
        "min_prob": min_prob,
        "use_rules": use_rules,
        "held_cores": list(held_cores),
    }
    inputs["settings"] = settings
    return inputs


# ---- Determinism & round-trip wire equivalence ------------------------------------------------------------------------

@pytest.mark.parametrize("method,params", [
    ("rf", {"trees": 20, "maxDepth": 6, "minLeaf": 1, "mtry": "sqrt", "bootstrap": True, "balanced": True}),
    ("knn", {"k": 5, "weights": "distance"}),
    ("knn", {"k": 5, "weights": "uniform"}),
    ("nb", {"smoothing": 1e-6, "priors": "uniform"}),
    ("nb", {"smoothing": 1e-4, "priors": "empirical"}),
    ("mlp", {"hidden": "8", "activation": "relu", "epochs": 60, "batch": 16, "balanced": True}),
    ("mlp", {"hidden": "16,8", "activation": "tanh", "epochs": 60, "batch": 16, "balanced": False}),
    ("kmeans", {"k": 3, "restarts": 4, "maxIter": 50}),
])
def test_seed_determinism_and_pack_unpack_roundtrip_match_sklearn(method, params):
    x, y = _synthetic_dataset(seed=11, n_per_class=20, n_classes=3, n_features=4)
    y_arg = None if method == "kmeans" else y

    m1 = kc.fit_model(method, x, y_arg, params, 123, 3)
    m2 = kc.fit_model(method, x, y_arg, params, 123, 3)
    np.testing.assert_array_equal(m1.packed.values, m2.packed.values)
    assert m1.packed.meta == m2.packed.meta

    unpacked = kc.unpack_and_validate_model(m1.packed.meta, m1.packed.columns, m1.packed.values, m1.packed.valid)
    p_wire = kc.predict_model(unpacked, x)
    assert np.all(np.isfinite(p_wire))
    np.testing.assert_allclose(p_wire.sum(axis=1), 1.0, atol=1e-12)

    if method == "kmeans":
        np.testing.assert_array_equal(np.argmax(p_wire, axis=1), m1.estimator.predict(x))
        p_ref = kc._kmeans_proba(m1.estimator.cluster_centers_, x)
        np.testing.assert_allclose(p_wire, p_ref, rtol=0.0, atol=1e-12)
    else:
        x_eval = (x - unpacked["mu"]) / unpacked["sd"] if method == "mlp" else x
        p_ref = m1.estimator.predict_proba(x_eval)
        np.testing.assert_allclose(p_wire, p_ref, rtol=0.0, atol=1e-12)


@pytest.mark.parametrize("method,params", [
    ("rf", {"trees": 10, "maxDepth": 4, "minLeaf": 1}),
    ("knn", {"k": 3, "weights": "distance"}),
    ("nb", {"smoothing": 1e-6, "priors": "uniform"}),
    ("mlp", {"hidden": "8", "activation": "relu", "epochs": 50}),
    ("mlp", {"hidden": "8", "activation": "tanh", "epochs": 50}),
])
def test_w20_partial_classes_align_with_target_category_order(method, params):
    # Target layer has 4 categories (0, 1, 2, 3), but training only sees {1, 3}.
    x, y_bin = _synthetic_dataset(seed=3, n_per_class=25, n_classes=2, n_features=3)
    y = np.where(y_bin == 0, 1, 3).astype(np.int64)
    fitted = kc.fit_model(method, x, y, params, 42, 4)
    unpacked = kc.unpack_and_validate_model(fitted.packed.meta, fitted.packed.columns, fitted.packed.values, fitted.packed.valid)
    p_wire = kc.predict_model(unpacked, x)
    assert p_wire.shape == (x.shape[0], 4)
    # Unseen categories 0 and 2 get exact 0.0 probability.
    np.testing.assert_array_equal(p_wire[:, 0], 0.0)
    np.testing.assert_array_equal(p_wire[:, 2], 0.0)
    # Present categories 1 and 3 match sklearn exactly.
    x_eval = (x - unpacked["mu"]) / unpacked["sd"] if method == "mlp" else x
    np.testing.assert_allclose(p_wire[:, [1, 3]], fitted.estimator.predict_proba(x_eval), rtol=0.0, atol=1e-12)


def test_w20_tie_breaking_picks_first_class_index():
    proba = np.array([[0.5, 0.5, 0.0], [0.2, 0.4, 0.4], [0.1, 0.2, 0.7]], dtype=np.float64)
    idx, valid, prob = kc.predict_labels(proba, 0.4)
    assert idx.tolist() == [0, 1, 2]
    assert valid.tolist() == [True, True, True]
    assert prob.tolist() == [0.5, 0.4, 0.7]

    idx_hi, valid_hi, _ = kc.predict_labels(proba, 0.45)
    assert idx_hi.tolist() == [0, -1, 2]
    assert valid_hi.tolist() == [True, False, True]


def test_w21_constant_column_gaussian_nb_produces_no_nan():
    x_const = np.ones((10, 2), dtype=np.float64)
    y = np.array([0] * 5 + [1] * 5, dtype=np.int64)
    fitted = kc.fit_model("nb", x_const, y, {"smoothing": 1e-6, "priors": "uniform"}, 42, 2)
    probs = kc.predict_model(fitted.packed, x_const)
    assert np.all(np.isfinite(probs))
    np.testing.assert_allclose(probs, 0.5, atol=1e-12)

    # Mixed constant and varying columns.
    x_mixed = np.column_stack([np.ones(10), np.linspace(0.0, 9.0, 10)])
    fitted_m = kc.fit_model("nb", x_mixed, y, {"smoothing": 1e-6, "priors": "empirical"}, 42, 2)
    probs_m = kc.predict_model(fitted_m.packed, x_mixed)
    assert np.all(np.isfinite(probs_m))
    np.testing.assert_allclose(probs_m, fitted_m.estimator.predict_proba(x_mixed), atol=1e-12)


# ---- Parameter validation & hostile wire table refusal ----------------------------------------------------------------

def test_param_validation_and_cost_bounds():
    assert kc.validate_params("rf", {"trees": 5000})["trees"] == 5000
    with pytest.raises(ValueError, match="limit_exceeded|invalid_param"):
        kc.validate_params("rf", {"trees": 5001})
    with pytest.raises(ValueError, match="invalid_param"):
        kc.validate_params("rf", {"trees": True})
    with pytest.raises(ValueError, match="invalid_param"):
        kc.validate_params("rf", {"trees": 10.5})
    with pytest.raises(ValueError, match="invalid_param"):
        kc.validate_params("nb", {"smoothing": math.nan})
    with pytest.raises(ValueError, match="invalid_param"):
        kc.validate_params("knn", {"unknown": 1})
    with pytest.raises(ValueError, match="invalid_param"):
        kc.validate_params("mlp", {"hidden": "128"})

    x_big = np.zeros((30_000, 2), dtype=np.float64)
    y_big = np.array([0, 1] * 15_000, dtype=np.int64)
    with pytest.raises(ValueError, match="limit_exceeded:params.trees"):
        kc.fit_model("rf", x_big, y_big, {"trees": 2000}, 1, 2)


def test_hostile_model_and_transform_tables_rejected():
    rf_cols = ("tree_id", "feature", "threshold", "left", "right", "p0", "p1")
    rf_meta = {"version": 1, "method": "rf", "n_features": 2, "n_classes": 2, "n_trees": 1}

    def check_rf_bad(vals):
        v = np.asarray(vals, dtype="<f8")
        ok = np.ones_like(v, dtype="u1")
        with pytest.raises(ValueError):
            kc.unpack_and_validate_model(rf_meta, rf_cols, v, ok)

    # Self-loop at root (node 0 -> left=0)
    check_rf_bad([[0, 0], [0, -2], [0.5, 0.0], [0, -1], [1, -1], [0.0, 0.5], [0.0, 0.5]])
    # Cycle (node 1 points back to node 0)
    check_rf_bad([[0, 0, 0], [0, 0, -2], [0.5, 0.5, 0.0], [1, 0, -1], [2, 2, -1], [0.0, 0.0, 1.0], [0.0, 0.0, 0.0]])
    # Out-of-range feature index
    check_rf_bad([[0, 0, 0], [5, -2, -2], [0.5, 0.0, 0.0], [1, -1, -1], [2, -1, -1], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]])
    # Out-of-range child index
    check_rf_bad([[0, 0], [0, -2], [0.5, 0.0], [1, -1], [9, -1], [0.0, 1.0], [0.0, 0.0]])
    # Negative / bad-sum / NaN leaf probabilities
    check_rf_bad([[0], [-2], [0.0], [-1], [-1], [-0.2], [1.2]])
    check_rf_bad([[0], [-2], [0.0], [-1], [-1], [0.4], [0.4]])
    check_rf_bad([[0], [-2], [0.0], [-1], [-1], [math.nan], [0.5]])
    # Non-contiguous tree_id
    rf_meta_2 = {**rf_meta, "n_trees": 2}
    with pytest.raises(ValueError):
        kc.unpack_and_validate_model(
            rf_meta_2,
            rf_cols,
            np.array([[0, 2], [-2, -2], [0.0, 0.0], [-1, -1], [-1, -1], [1.0, 0.0], [0.0, 1.0]]),
            np.ones((7, 2), dtype="u1"),
        )

    # Wrong MLP length & zero sd
    mlp_meta = {"version": 1, "method": "mlp", "n_features": 2, "n_classes": 2, "sizes": [2, 2, 2], "activation": "relu", "present_classes": [0, 1], "epochs": 1}
    with pytest.raises(ValueError):
        kc.unpack_and_validate_model(mlp_meta, ("val",), np.ones((1, 5)), np.ones((1, 5), dtype="u1"))
    expected_len = 4 + (2 * 2 + 2) + (2 * 2 + 2)
    bad_sd = np.ones((1, expected_len), dtype="<f8")
    bad_sd[0, 2] = 0.0
    with pytest.raises(ValueError):
        kc.unpack_and_validate_model(mlp_meta, ("val",), bad_sd, np.ones((1, expected_len), dtype="u1"))

    # NB var <= 0 and bad prior sum
    nb_meta = {"version": 1, "method": "nb", "n_features": 1, "n_classes": 2}
    nb_cols = ("prior", "theta0", "var0")
    with pytest.raises(ValueError):
        kc.unpack_and_validate_model(nb_meta, nb_cols, np.array([[0.5, 0.5], [0.0, 1.0], [0.0, 1.0]]), np.ones((3, 2), dtype="u1"))
    with pytest.raises(ValueError):
        kc.unpack_and_validate_model(nb_meta, nb_cols, np.array([[0.2, 0.2], [0.0, 1.0], [1.0, 1.0]]), np.ones((3, 2), dtype="u1"))

    # Transform sd <= 0
    with pytest.raises(ValueError):
        kc.unpack_and_validate_transform(
            ("mu", "sd", "is_num", "importance"),
            np.array([[0.0], [0.0], [1.0], [0.0]]),
            np.array([[1], [1], [1], [0]], dtype="u1"),
            1,
            "global",
        )

    # Through multiproxy.predict/1: hostile model/transform -> INVALID_BUFFER naming 'model' or 'transform'.
    train_in = _two_core_inputs(n_cats=2, method="nb")
    t_res = multiproxy_train.run(multiproxy_train.parse(train_in))
    pred_base = {k: v for k, v in train_in.items() if k != "settings"}
    pred_base["settings"] = {
        k: train_in["settings"][k]
        for k in ("version", "axis", "step", "scaling", "missing", "resample", "max_gap", "features", "ratios", "logs", "layers", "cores", "col_indices", "min_prob")
    }
    pred_base["settings"]["model_meta"] = t_res.summary["model_meta"]
    bad_nb = t_res.columns["model_values"].copy()
    bad_nb[3, 0] = -1.0  # var0 <= 0
    with pytest.raises(MethodError) as exc_m:
        multiproxy_predict.parse({
            **pred_base,
            "model": t_res.tables["model"],
            "model_values": bad_nb,
            "model_valid": t_res.columns["model_valid"],
            "transform": t_res.tables["transform"],
            "transform_values": t_res.columns["transform_values"],
            "transform_valid": t_res.columns["transform_valid"],
        })
    assert (exc_m.value.code, exc_m.value.field) == ("INVALID_BUFFER", "model")

    bad_tfm = t_res.columns["transform_values"].copy()
    bad_tfm[1, 0] = 0.0  # sd <= 0
    with pytest.raises(MethodError) as exc_t:
        multiproxy_predict.parse({
            **pred_base,
            "model": t_res.tables["model"],
            "model_values": t_res.columns["model_values"],
            "model_valid": t_res.columns["model_valid"],
            "transform": t_res.tables["transform"],
            "transform_values": bad_tfm,
            "transform_valid": t_res.columns["transform_valid"],
        })
    assert (exc_t.value.code, exc_t.value.field) == ("INVALID_BUFFER", "transform")


# ---- Leak-free CV, W22, W23, W24, and analytical Y6 metrics -----------------------------------------------------------

def test_held_cores_hidden_from_training_transform_cv_and_core_test():
    base_in = _two_core_inputs(n_cats=2, method="nb", held_cores=())
    # Add a third core with extreme outlier values and conflicting labels, marked as held.
    held_in = _two_core_inputs(n_cats=2, method="nb", held_cores=(2,))
    held_vals = _table_inputs("core2", {"depth": [0.0, 1.0, 2.0, 3.0], "age": [0.0, 1.0, 2.0, 3.0], "Ca": [1e6, 1e6, -1e6, -1e6], "Fe": [1e6, -1e6, 1e6, -1e6]})
    held_in.update(held_vals)
    held_in["settings"]["cores"].append({"table_index": 2, "has_age": True})
    iv_meta = held_in["intervals"]
    iv_vals = held_in["intervals_values"]
    iv_ok = held_in["intervals_valid"]
    extra_iv = np.array([[2.0, 2.0], [0.0, 0.0], [1.0, 0.0], [0.0, 0.0], [0.0, 2.0], [2.0, 4.0]], dtype="<f8")
    held_in["intervals"] = {**iv_meta, "rows": iv_meta["rows"] + 2}
    held_in["intervals_values"] = np.concatenate([iv_vals, extra_iv], axis=1)
    held_in["intervals_valid"] = np.concatenate([iv_ok, np.ones((6, 2), dtype="u1")], axis=1)

    res_base = multiproxy_train.run(multiproxy_train.parse(base_in))
    res_held = multiproxy_train.run(multiproxy_train.parse(held_in))

    # Transform, fitted model, CV metrics, and Y6 metrics must be identical despite huge held core!
    np.testing.assert_array_equal(res_base.columns["transform_values"], res_held.columns["transform_values"])
    np.testing.assert_array_equal(res_base.columns["model_values"], res_held.columns["model_values"])
    np.testing.assert_array_equal(res_base.columns["confusion_values"], res_held.columns["confusion_values"])
    assert res_base.summary["accuracy"] == res_held.summary["accuracy"]
    assert res_base.summary["n_eff_total"] == res_held.summary["n_eff_total"]
    assert res_base.summary["event_total"] == res_held.summary["event_total"]

    # core_test on core 0 with held core 2 must match without core 2 present!
    ct_base_in = {**base_in, "settings": {**base_in["settings"], "test_core": 0}}
    ct_held_in = {**held_in, "settings": {**held_in["settings"], "test_core": 0}}
    ct_base = multiproxy_core_test.run(multiproxy_core_test.parse(ct_base_in))
    ct_held = multiproxy_core_test.run(multiproxy_core_test.parse(ct_held_in))
    assert ct_base.summary == ct_held.summary
    np.testing.assert_array_equal(ct_base.columns["preds_values"][:, :12], ct_held.columns["preds_values"][:, :12])

    # core_test falls back from kmeans to rf, and switches to 'blocks' when other cores have < 2 classes.
    ct_km_in = {**base_in, "settings": {**base_in["settings"], "method": "kmeans", "params": {"k": 3}, "test_core": 0}}
    ct_km = multiproxy_core_test.run(multiproxy_core_test.parse(ct_km_in))
    assert ct_km.summary["method"] == "rf"
    assert ct_km.summary["scheme"] == "others"

    blocks_in = _two_core_inputs(n_cats=2, method="nb", core0_only_one_class=True)
    blocks_in["settings"]["test_core"] = 1
    ct_blocks = multiproxy_core_test.run(multiproxy_core_test.parse(blocks_in))
    assert ct_blocks.summary["scheme"] == "blocks"


def test_w22_population_sd_and_w24_skipped_folds():
    # Two cores: core 0 has only rule labels (no scored intervals), core 1 has 2 classes of intervals.
    # Leaving out core 0 has 2 training classes but 0 scored samples -> folds_skipped_no_scored == 1!
    # Leaving out core 1 has only 1 training class (Wait: core 0 rule labels give 2 classes if both fire).
    # Give core 0 only class 0 rule labels -> leaving out core 1 has 1 training class -> folds_skipped_few_classes == 1!
    inputs = _two_core_inputs(
        n_cats=2,
        method="nb",
        rules=[{"layer": 0, "cat": 0, "enabled": True, "conds": [{"feature": "Ca", "op": ">", "value": -100.0}]}],
        use_rules=True,
    )
    # Remove core 0's intervals so core 0 has rule labels only (class 0).
    mask_c1 = inputs["intervals_values"][0] == 1.0
    inputs["intervals"] = {**inputs["intervals"], "rows": int(np.count_nonzero(mask_c1))}
    inputs["intervals_values"] = inputs["intervals_values"][:, mask_c1]
    inputs["intervals_valid"] = inputs["intervals_valid"][:, mask_c1]

    res = multiproxy_train.run(multiproxy_train.parse(inputs))
    assert res.summary["folds_total"] == 2
    assert res.summary["folds_used"] == 0
    assert res.summary["folds_skipped_no_scored"] == 1
    assert res.summary["folds_skipped_few_classes"] == 1

    # Verify W22 population SD (ddof=0) on transform table.
    ca_vals = np.array(
        [1.0] * 6 + [10.0] * 6 + [1.2] * 6 + [10.2] * 6,
        dtype=np.float64,
    )
    expected_mu = float(ca_vals.mean())
    expected_sd = float(ca_vals.std(ddof=0))
    np.testing.assert_allclose(res.columns["transform_values"][0, 0], expected_mu, rtol=1e-14, atol=1e-14)
    np.testing.assert_allclose(res.columns["transform_values"][1, 0], expected_sd, rtol=1e-14, atol=1e-14)


def test_y6_metrics_analytical():
    # Core 0: alternating correct [0, 1, 0, 1] -> rho1 = -0.75 clipped to 0 -> n_eff = 4.0.
    # Core 1: clustered correct [1, 1, 1, 0, 0, 0] -> rho1 = 0.5 -> n_eff = 6 * 0.5 / 1.5 = 2.0.
    oof_core = np.array([0, 0, 0, 0, 1, 1, 1, 1, 1, 1], dtype=np.float64)
    oof_x = np.array([0.0, 1.0, 2.0, 3.0, 0.0, 1.0, 2.0, 3.0, 4.0, 5.0], dtype=np.float64)
    oof_pred = np.array([0, 0, 0, 0, 0, 0, 1, 1, 1, 1], dtype=np.int64)
    oof_correct = np.array([False, True, False, True, True, True, True, False, False, False], dtype=bool)
    # Described intervals (step = 1.0):
    #   Core 0: (0, 0, -0.5, 3.5) -> pred run (0, -0.5, 3.5), overlap 4/4 -> recalled!
    #   Core 1: (1, 0, -0.5, 1.5) -> pred run (0, -0.5, 1.5), overlap 2/2 -> recalled!
    #           (1, 1, 1.5, 5.5)  -> pred run (1, 1.5, 5.5), overlap 4/4 -> recalled!
    #           Add an unrecalled interval with <50% overlap (0, 2, 10.0, 14.0) and a borderline 50% (0, 0, 1.5, 5.5).
    described = [
        (0, 0, -0.5, 3.5),
        (0, 2, 10.0, 14.0),   # 0% overlap -> not recalled
        (0, 0, 1.5, 5.5),     # overlap with [-0.5, 3.5) is 2.0 / 4.0 == exact 50% -> recalled!
        (1, 0, -0.5, 2.5),    # boundary (0 -> 1) at 2.5; pred boundary (0 -> 1) at 1.5 -> err = 1.0
        (1, 1, 2.5, 5.5),
    ]
    cm, n_eff_tot, ev_recall, ev_tot, ev_rec, b_med, b_p90, b_match, b_tot = kc._compute_y6_metrics(
        oof_core, oof_x, oof_pred, oof_correct, described, step=1.0
    )
    assert [(m.core, m.n, round(m.n_eff, 12)) for m in cm] == [(0, 4, 4.0), (1, 6, 2.0)]
    assert n_eff_tot == pytest.approx(6.0, abs=1e-12)
    assert (ev_tot, ev_rec) == (5, 4)
    assert ev_recall == pytest.approx(0.8, abs=1e-12)
    assert (b_tot, b_match) == (1, 1)
    assert b_med == pytest.approx(1.0, abs=1e-12)
    assert b_p90 == pytest.approx(1.0, abs=1e-12)

    # Check percentile calculation with multiple errors [0.0, 1.0, 2.0, 10.0].
    oof_core2 = np.array([0] * 8, dtype=np.float64)
    oof_x2 = np.arange(8, dtype=np.float64)
    oof_pred2 = np.array([0, 1, 0, 1, 0, 1, 0, 1], dtype=np.int64)
    # Predicted boundaries: (0->1) at 0.5, 2.5, 4.5, 6.5 and (1->0) at 1.5, 3.5, 5.5.
    described2 = [
        (0, 0, -0.5, 0.5), (0, 1, 0.5, 1.5),   # (0->1) at 0.5 -> err 0.0; (1->0) at 1.5 -> err 0.0
        (0, 0, 1.5, 3.5), (0, 1, 3.5, 4.0),    # (0->1) at 3.5 -> err 1.0 (nearest 2.5 or 4.5)
    ]
    _, _, _, _, _, b_med2, b_p90_2, b_m2, b_t2 = kc._compute_y6_metrics(
        oof_core2, oof_x2, oof_pred2, np.ones(8, dtype=bool), described2, step=1.0
    )
    assert (b_t2, b_m2) == (3, 3)
    assert b_med2 == pytest.approx(0.0, abs=1e-12)
    assert b_p90_2 == pytest.approx(float(np.percentile([0.0, 0.0, 1.0], 90)), abs=1e-12)


def test_summary_stays_under_8_kib_for_128_cores_and_128_classes():
    inputs: dict = {}
    cores_meta = []
    iv_cols = {"core": [], "layer": [], "cat": [], "axis": [], "from": [], "to": []}
    for k in range(128):
        d = [0.0, 1.0]
        ca = [float(k), float((k + 1) % 128)]
        inputs.update(_table_inputs(f"core{k}", {"depth": d, "Ca": ca}))
        cores_meta.append({"table_index": k, "has_age": False})
        iv_cols["core"].extend([float(k), float(k)])
        iv_cols["layer"].extend([0.0, 0.0])
        iv_cols["cat"].extend([float(k), float((k + 1) % 128)])
        iv_cols["axis"].extend([0.0, 0.0])
        iv_cols["from"].extend([-0.5, 0.5])
        iv_cols["to"].extend([0.5, 1.5])
    inputs.update(_table_inputs("intervals", iv_cols))
    inputs["settings"] = {
        "version": 1,
        "axis": "depth",
        "step": 1.0,
        "scaling": "global",
        "missing": "drop",
        "resample": "interpolate",
        "max_gap": None,
        "features": ["Ca"],
        "ratios": [],
        "logs": [],
        "layers": [{"cats": 128, "as_feature": False, "as_label": True}],
        "cores": cores_meta,
        "rules": [],
        "target_layer": 0,
        "col_indices": [0],
        "method": "nb",
        "params": {},
        "seed": 42,
        "min_prob": 0.0,
        "use_rules": False,
        "held_cores": [],
    }
    res = multiproxy_train.run(multiproxy_train.parse(inputs))
    encoded = json.dumps(res.summary, separators=(",", ":")).encode("utf-8")
    assert len(encoded) <= specs.MAX_SUMMARY_BYTES, f"summary too large: {len(encoded)} bytes"
    assert res.tables["core_metrics"]["rows"] == 128
    assert res.tables["confusion"]["rows"] == 128


def test_samples_cache_reused_across_train_predict_and_core_test():
    ks.clear_samples_cache()
    inputs = _two_core_inputs(n_cats=2, method="rf", params={"trees": 10})
    memo = multiproxy_train.new_memo()
    t_res = multiproxy_train.run(multiproxy_train.parse(inputs, hashes=_hash_inputs(inputs), memo=memo), memo=memo)
    assert memo == {"hits": 0, "misses": 1}

    # core_test hits the cached samples!
    ct_in = {**inputs, "settings": {**inputs["settings"], "test_core": 0}}
    multiproxy_core_test.run(multiproxy_core_test.parse(ct_in, hashes=_hash_inputs(ct_in), memo=memo), memo=memo)
    assert memo == {"hits": 1, "misses": 1}

    # predict hits the cached samples!
    pred_in = {k: v for k, v in inputs.items() if k != "settings"}
    pred_in["settings"] = {
        k: inputs["settings"][k]
        for k in ("version", "axis", "step", "scaling", "missing", "resample", "max_gap", "features", "ratios", "logs", "layers", "cores", "col_indices", "min_prob")
    }
    pred_in["settings"]["model_meta"] = t_res.summary["model_meta"]
    pred_in.update({
        "model": t_res.tables["model"],
        "model_values": t_res.columns["model_values"],
        "model_valid": t_res.columns["model_valid"],
        "transform": t_res.tables["transform"],
        "transform_values": t_res.columns["transform_values"],
        "transform_valid": t_res.columns["transform_valid"],
    })
    p_res = multiproxy_predict.run(multiproxy_predict.parse(pred_in, hashes=_hash_inputs(pred_in), memo=memo), memo=memo)
    assert memo == {"hits": 2, "misses": 1}
    np.testing.assert_array_equal(p_res.columns["preds_values"], t_res.columns["preds_values"])
    np.testing.assert_array_equal(p_res.columns["preds_valid"], t_res.columns["preds_valid"])


# ---- End-to-end coordinator + dual-worker tests -----------------------------------------------------------------------

def test_coordinator_train_predict_core_test_and_batch_interactive_concurrency():
    coordinator, session = new_coordinator()
    try:
        core0 = put_table(coordinator, "core0", {
            "depth": [float(i) for i in range(12)],
            "age": [float(i) for i in range(12)],
            "Ca": [1.0] * 6 + [10.0] * 6,
            "Fe": [5.0] * 6 + [1.0] * 6,
        })
        core1 = put_table(coordinator, "core1", {
            "depth": [float(i) for i in range(12)],
            "age": [float(i) for i in range(12)],
            "Ca": [1.2] * 6 + [10.2] * 6,
            "Fe": [4.9] * 6 + [1.1] * 6,
        })
        iv_tbl = put_table(coordinator, "intervals", {
            "core": [0.0, 0.0, 1.0, 1.0],
            "layer": [0.0, 0.0, 0.0, 0.0],
            "cat": [0.0, 1.0, 0.0, 1.0],
            "axis": [0.0, 0.0, 0.0, 0.0],
            "from": [0.0, 5.5, 0.0, 5.5],
            "to": [5.5, 11.5, 5.5, 11.5],
        })
        base_settings = {
            "version": 1,
            "axis": "depth",
            "step": 1.0,
            "scaling": "global",
            "missing": "drop",
            "resample": "interpolate",
            "max_gap": None,
            "features": ["Ca", "Fe"],
            "ratios": [],
            "logs": [],
            "layers": [{"cats": 2, "as_feature": False, "as_label": True}],
            "cores": [{"table_index": 0, "has_age": True}, {"table_index": 1, "has_age": True}],
        }
        train_settings = {
            **base_settings,
            "rules": [],
            "target_layer": 0,
            "col_indices": [0, 1],
            "method": "rf",
            "params": {"trees": 15, "maxDepth": 6, "minLeaf": 1},
            "seed": 42,
            "min_prob": 0.5,
            "use_rules": False,
            "held_cores": [],
        }
        t_handle = put_json(coordinator, train_settings)
        t_hash = coordinator.store.buffers[t_handle].expected_hash
        train_job = run(
            session,
            specs.MULTIPROXY_TRAIN,
            "project",
            {**core0, **core1, **iv_tbl, "settings": t_handle},
            t_hash,
            priority="batch",
        )
        coordinator.receive(train_job)
        run_until_idle(coordinator)
        t_resp = frames(coordinator)[0][train_job["id"]]
        assert t_resp["status"] == "ok", t_resp
        t_result = t_resp["result"]
        assert t_result["dimensions"] == {"samples": 24, "classes": 2, "features": 2, "folds": 2}
        assert t_result["summary"]["accuracy"] == pytest.approx(1.0)
        assert len(json.dumps(t_result["summary"], separators=(",", ":")).encode("utf-8")) <= specs.MAX_SUMMARY_BYTES
        recorded_events = events(coordinator, train_job["id"])
        assert len(recorded_events) >= 1
        assert all(ev["payload"]["stage"] in {"samples", "fit", "cv", "predict"} for ev in recorded_events)
        t_cols = download(coordinator, session, t_result)

        # Feed the downloaded model & transform back into multiproxy.predict/1 (interactive lane).
        pred_settings = {
            **base_settings,
            "model_meta": t_result["summary"]["model_meta"],
            "col_indices": [0, 1],
            "min_prob": 0.5,
        }
        p_handle = put_json(coordinator, pred_settings)
        p_hash = coordinator.store.buffers[p_handle].expected_hash
        model_tbl = _put_raw_table(
            coordinator,
            "model",
            [c["name"] for c in t_result["tables"]["model"]["columns"]],
            t_cols["model_values"],
            t_cols["model_valid"],
        )
        tfm_tbl = _put_raw_table(
            coordinator,
            "transform",
            [c["name"] for c in t_result["tables"]["transform"]["columns"]],
            t_cols["transform_values"],
            t_cols["transform_valid"],
        )
        pred_job = run(
            session,
            specs.MULTIPROXY_PREDICT,
            "project",
            {**core0, **core1, **model_tbl, **tfm_tbl, "settings": p_handle},
            p_hash,
            priority="interactive",
        )
        coordinator.receive(pred_job)
        run_until_idle(coordinator)
        p_resp = frames(coordinator)[0][pred_job["id"]]
        assert p_resp["status"] == "ok", p_resp
        p_cols = download(coordinator, session, p_resp["result"])
        np.testing.assert_array_equal(p_cols["preds_values"], t_cols["preds_values"])
        np.testing.assert_array_equal(p_cols["preds_valid"], t_cols["preds_valid"])

        # Run multiproxy.core_test/1 (batch lane).
        ct_handle = put_json(coordinator, {**train_settings, "test_core": 0})
        ct_hash = coordinator.store.buffers[ct_handle].expected_hash
        ct_job = run(
            session,
            specs.MULTIPROXY_CORE_TEST,
            "project",
            {**core0, **core1, **iv_tbl, "settings": ct_handle},
            ct_hash,
            priority="batch",
        )
        coordinator.receive(ct_job)
        run_until_idle(coordinator)
        ct_resp = frames(coordinator)[0][ct_job["id"]]
        assert ct_resp["status"] == "ok", ct_resp
        assert ct_resp["result"]["summary"]["scheme"] == "others"
        assert ct_resp["result"]["summary"]["n"] == 12
        assert ct_resp["result"]["summary"]["ok"] == 12

        # Concurrency & cancellation: heavy batch RF train while interactive samples/1 runs & completes.
        heavy_settings = {**train_settings, "params": {"trees": 2000, "maxDepth": 20, "minLeaf": 1}}
        h_handle = put_json(coordinator, heavy_settings)
        h_hash = coordinator.store.buffers[h_handle].expected_hash
        s_settings = {
            "version": 1,
            "axis": "depth",
            "step": 1.0,
            "scaling": "global",
            "missing": "drop",
            "resample": "interpolate",
            "max_gap": None,
            "features": ["Ca", "Fe"],
            "ratios": [],
            "logs": [],
            "layers": [],
            "cores": [{"table_index": 0, "has_age": True}, {"table_index": 1, "has_age": True}],
        }
        s_handle = put_json(coordinator, s_settings)
        s_hash = coordinator.store.buffers[s_handle].expected_hash
        heavy_job = run(
            session,
            specs.MULTIPROXY_TRAIN,
            "project",
            {**core0, **core1, **iv_tbl, "settings": h_handle},
            h_hash,
            priority="batch",
        )
        inter_job = run(
            session,
            specs.MULTIPROXY_SAMPLES,
            "project",
            {**core0, **core1, "settings": s_handle},
            s_hash,
            priority="interactive",
        )
        coordinator.receive(heavy_job)
        coordinator.receive(inter_job)
        assert coordinator.batch_active is not None and coordinator.active is not None
        inter_pid = coordinator.runner.process.pid
        assert inter_pid != coordinator.batch_runner.process.pid

        # Wait for interactive job while batch is running.
        deadline = time.monotonic() + 15
        while coordinator.active is not None and time.monotonic() < deadline:
            coordinator.poll()
            time.sleep(0.005)
        assert coordinator.active is None
        assert frames(coordinator)[0][inter_job["id"]]["status"] == "ok"

        # Cancel batch job promptly and verify interactive worker stayed alive.
        cancel = request(session, "job.cancel", {"request_id": heavy_job["id"]})
        coordinator.receive(cancel)
        run_until_idle(coordinator, timeout=10)
        responses = frames(coordinator)[0]
        assert responses[cancel["id"]]["result"] == {"state": "requested"}
        assert responses[heavy_job["id"]]["status"] == "cancelled"
        assert coordinator.runner.alive() and coordinator.runner.process.pid == inter_pid
        assert unpinned(coordinator)
    finally:
        coordinator.close()
