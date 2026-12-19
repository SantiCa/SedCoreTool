"""Kernels for multiproxy ``scikit-learn`` classifiers, numeric model tables, CV, core test, and Y6 metrics.

Implements decisions W18-W24 and Y6 for ``multiproxy.train/1``, ``multiproxy.core_test/1``, and ``multiproxy.predict/1``.
Models never use ``pickle`` or ``joblib``: they are exchanged strictly as validated numeric parameter tables.
"""

from __future__ import annotations

import math
import warnings
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np

from .formula import fold_sum
from .samples import IntervalSpec, SamplesResult

if TYPE_CHECKING:
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.naive_bayes import GaussianNB
    from sklearn.neural_network import MLPClassifier

CLASSIFIER_METHODS = ("rf", "knn", "nb", "mlp", "kmeans")
SUPERVISED_METHODS = ("rf", "knn", "nb", "mlp")
HIDDEN_OPTIONS = ("8", "16", "32", "16,8", "32,16", "64,32")

MAX_TABLE_COLUMNS = 256
MAX_TABLE_ROWS = 1_048_576
MAX_TABLE_DATA_BYTES = 8 * 1_048_576

# Parameter specifications mirroring app/js/mlsettings.js (GEO_PARAMS) with [min, 10 * max] numeric bounds.
# Tuple layout: (kind, default, arg1, arg2) where select uses arg1 = options, int/float use [arg1, arg2].
PARAM_SPECS: dict[str, dict[str, tuple]] = {
    "mlp": {
        "hidden": ("select", "16", HIDDEN_OPTIONS, None),
        "activation": ("select", "relu", ("relu", "tanh"), None),
        "epochs": ("int", 200, 20, 20000),
        "lr": ("float", 0.01, 0.0005, 1.0),
        "l2": ("float", 0.0001, 0.0, 1.0),
        "batch": ("int", 32, 4, 2560),
        "balanced": ("bool", True, None, None),
        "patience": ("int", 25, 5, 2000),
    },
    "rf": {
        "trees": ("int", 100, 10, 5000),
        "maxDepth": ("int", 12, 2, 300),
        "minLeaf": ("int", 3, 1, 500),
        "mtry": ("select", "sqrt", ("sqrt", "log2", "all"), None),
        "bins": ("int", 32, 8, 1280),
        "bootstrap": ("bool", True, None, None),
        "balanced": ("bool", True, None, None),
    },
    "knn": {
        "k": ("int", 7, 1, 500),
        "weights": ("select", "distance", ("distance", "uniform"), None),
    },
    "nb": {
        "smoothing": ("float", 1e-6, 1e-9, 1.0),
        "priors": ("select", "uniform", ("uniform", "empirical"), None),
    },
    "kmeans": {
        "k": ("int", 4, 2, 120),
        "restarts": ("int", 5, 1, 200),
        "maxIter": ("int", 100, 10, 5000),
    },
}

METHOD_DEFAULTS: dict[str, dict] = {
    method: {name: spec[1] for name, spec in fields.items()}
    for method, fields in PARAM_SPECS.items()
}

_RF_MTRY_MAP = {"sqrt": "sqrt", "log2": "log2", "all": None}
_PROB_SUM_TOL = 1e-5


@dataclass(frozen=True)
class SampleTransform:
    """Per-column numeric transform fitted on training rows only (W22)."""

    scaling: str
    mu: np.ndarray          # float64 [D]
    sd: np.ndarray          # float64 [D], strictly > 0
    is_num: np.ndarray      # bool [D]


@dataclass(frozen=True)
class PackedModel:
    """Validated numeric parameter table representation of a fitted model (W19)."""

    meta: dict
    columns: tuple[str, ...]
    values: np.ndarray      # float64 [cols, rows]
    valid: np.ndarray       # uint8 [cols, rows], all 1s
    importance: np.ndarray | None  # float64 [D] for RF, else None


@dataclass(frozen=True)
class FittedModel:
    """Fitted ``scikit-learn`` estimator paired with its packed numeric table."""

    method: str
    estimator: object
    packed: PackedModel
    n_classes: int
    mlp_sizes: tuple[int, ...] | None
    mlp_epochs: int | None


@dataclass(frozen=True)
class CoreMetric:
    """Effective sample size metrics for one core (Y6)."""

    core: int
    n: int
    n_eff: float


@dataclass(frozen=True)
class ClassMetric:
    """Per-class out-of-fold classification metrics."""

    class_idx: int
    precision: float | None
    recall: float | None
    f1: float | None
    n: int


@dataclass(frozen=True)
class CVResult:
    """Cross-validation summary, confusion matrix, per-class metrics, and Y6 metrics (W24, Y6)."""

    scheme: str
    folds_total: int
    folds_used: int
    folds_skipped_few_classes: int
    folds_skipped_no_scored: int
    gap: float
    cm: np.ndarray                  # int64 [K, K]
    n_scored: int
    accuracy: float | None
    balanced_accuracy: float | None
    per_class: tuple[ClassMetric, ...]
    fold_balanced_mean: float | None
    fold_balanced_sd: float | None
    fold_balanced_n: int
    coverage_share: float | None
    coverage_accuracy: float | None
    core_metrics: tuple[CoreMetric, ...]
    n_eff_total: float
    event_recall: float | None
    event_total: int
    event_recalled: int
    boundary_error_median: float | None
    boundary_error_p90: float | None
    boundary_matched: int
    boundary_total: int


@dataclass(frozen=True)
class CoreTestResult:
    """Leak-free single-core test predictions and counts (W23)."""

    label_idx: np.ndarray           # int64 [N], -1 if unpredicted
    label_valid: np.ndarray         # bool [N]
    prob: np.ndarray                # float64 [N], 0.0 if unpredicted
    prob_valid: np.ndarray          # bool [N]
    scheme: str
    n_scored: int
    n_ok: int
    n_train: int
    method: str


def _seed_u32(seed: int) -> int:
    return int(seed) & 0xFFFFFFFF


def _check_table_limits(n_cols: int, n_rows: int, field: str = "model") -> None:
    if n_cols < 1 or n_cols > MAX_TABLE_COLUMNS or n_rows < 0 or n_rows > MAX_TABLE_ROWS:
        raise ValueError(f"limit_exceeded:{field}")
    if n_cols * n_rows * 9 > MAX_TABLE_DATA_BYTES:
        raise ValueError(f"limit_exceeded:{field}")


def _parse_hidden(value: str) -> tuple[int, ...]:
    parts = [int(tok) for tok in value.split(",")]
    if not parts or any(p < 1 for p in parts):
        raise ValueError("invalid_param:params.hidden")
    return tuple(parts)


def validate_params(method: str, raw_params: dict | None) -> dict:
    """Validate classifier parameters against ``GEO_PARAMS`` with ``[min, 10 * max]`` bounds."""
    if method not in PARAM_SPECS:
        raise ValueError("invalid_param:method")
    if raw_params is None:
        raw_params = {}
    if not isinstance(raw_params, dict):
        raise ValueError("invalid_param:params")
    specs = PARAM_SPECS[method]
    cleaned = dict(METHOD_DEFAULTS[method])
    for key, val in raw_params.items():
        if key not in specs:
            raise ValueError(f"invalid_param:params.{key}")
        kind, _, arg1, arg2 = specs[key]
        if kind == "select":
            if not isinstance(val, str) or val not in arg1:
                raise ValueError(f"invalid_param:params.{key}")
            cleaned[key] = val
        elif kind == "bool":
            if type(val) is not bool:
                raise ValueError(f"invalid_param:params.{key}")
            cleaned[key] = val
        elif kind == "int":
            if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
                raise ValueError(f"invalid_param:params.{key}")
            if isinstance(val, float) and not val.is_integer():
                raise ValueError(f"invalid_param:params.{key}")
            iv = int(val)
            if iv < arg1 or iv > arg2:
                raise ValueError(f"invalid_param:params.{key}")
            cleaned[key] = iv
        elif kind == "float":
            if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
                raise ValueError(f"invalid_param:params.{key}")
            fv = float(val)
            if fv < arg1 or fv > arg2:
                raise ValueError(f"invalid_param:params.{key}")
            cleaned[key] = fv
    return cleaned


def _check_fit_cost(method: str, params: dict, n_samples: int, n_features: int, n_classes: int) -> None:
    """Reject excessive training workloads before calling ``scikit-learn``."""
    n = max(1, n_samples)
    d = max(1, n_features)
    if method == "rf":
        if params["trees"] * n * d > 100_000_000:
            raise ValueError("limit_exceeded:params.trees")
    elif method == "mlp":
        hidden = _parse_hidden(params["hidden"])
        sizes = (d, *hidden, max(1, n_classes))
        total_weights = sum(sizes[i] * sizes[i + 1] + sizes[i + 1] for i in range(len(sizes) - 1))
        if params["epochs"] * n > 5_000_000 or params["epochs"] * n * max(1, total_weights) > 5_000_000_000:
            raise ValueError("limit_exceeded:params.epochs")
    elif method == "knn":
        if n * d > 1_000_000:
            raise ValueError("limit_exceeded:params.k")
    elif method == "kmeans":
        k_eff = min(params["k"], n)
        if params["restarts"] * params["maxIter"] * n * max(1, k_eff) > 200_000_000:
            raise ValueError("limit_exceeded:params.restarts")


def _pop_stats(vals: np.ndarray) -> tuple[float, float]:
    """Population mean and standard deviation (ddof=0, sd == 0 -> 1.0) in row order via ``fold_sum``."""
    n = vals.size
    if n == 0:
        return 0.0, 1.0
    m = fold_sum(vals) / n
    if not math.isfinite(m):
        raise ValueError("non_finite_stats")
    with np.errstate(all="ignore"):
        diff = vals - m
        sq = fold_sum(diff * diff)
    if not math.isfinite(sq):
        raise ValueError("non_finite_stats")
    sd = math.sqrt(sq / n)
    if not math.isfinite(sd):
        raise ValueError("non_finite_stats")
    return m, (sd if sd != 0.0 else 1.0)


def fit_transform(
    t_train: np.ndarray,
    is_num: np.ndarray,
    scaling: str,
    *,
    t_valid: np.ndarray | None = None,
) -> SampleTransform:
    """Fit per-column transform on training rows only using population SD (W22).

    ``t_train`` has shape ``(D, n_train)`` holding selected columns (numeric slots hold transformed values,
    non-numeric slots are ignored).
    """
    if scaling not in ("global", "core", "none"):
        raise ValueError("invalid_scaling")
    t_arr = np.asarray(t_train, dtype=np.float64)
    num_mask = np.asarray(is_num, dtype=bool)
    d = num_mask.size
    if t_arr.ndim != 2 or t_arr.shape[0] != d:
        raise ValueError("invalid_transform_shape")
    if t_valid is None:
        valid_mask = np.isfinite(t_arr)
    else:
        valid_mask = np.asarray(t_valid, dtype=bool) & np.isfinite(t_arr)
        if valid_mask.shape != t_arr.shape:
            raise ValueError("invalid_transform_shape")

    mu = np.zeros(d, dtype=np.float64)
    sd = np.ones(d, dtype=np.float64)
    if scaling != "core" and t_arr.shape[1] > 0:
        for pos in range(d):
            if not num_mask[pos]:
                continue
            m, s = _pop_stats(t_arr[pos, valid_mask[pos]])
            mu[pos] = m
            sd[pos] = s
    return SampleTransform(scaling=scaling, mu=mu, sd=sd, is_num=num_mask.copy())


def apply_transform(
    t: np.ndarray,
    cats: np.ndarray,
    col_indices: Sequence[int],
    transform: SampleTransform,
    *,
    zc: np.ndarray | None = None,
    t_valid: np.ndarray | None = None,
) -> np.ndarray:
    """Apply ``transform`` to sample matrices and return float64 feature matrix ``X`` of shape ``(N, D)``."""
    t_arr = np.asarray(t, dtype=np.float64)
    c_arr = np.asarray(cats, dtype=np.float64)
    if t_arr.ndim != 2 or c_arr.ndim != 2 or t_arr.shape[1] != c_arr.shape[1]:
        raise ValueError("invalid_sample_shape")
    f_count, n = t_arr.shape
    c_count = c_arr.shape[0]
    d = len(col_indices)
    if transform.mu.size != d or transform.sd.size != d or transform.is_num.size != d:
        raise ValueError("invalid_transform_shape")
    if n == 0:
        return np.empty((0, d), dtype=np.float64)

    if transform.scaling == "core":
        if zc is None:
            raise ValueError("missing_zc")
        zc_arr = np.asarray(zc, dtype=np.float64)
        if zc_arr.shape != t_arr.shape:
            raise ValueError("invalid_sample_shape")
    else:
        zc_arr = None

    if t_valid is None:
        valid_arr = np.isfinite(t_arr)
    else:
        valid_arr = np.asarray(t_valid, dtype=bool) & np.isfinite(t_arr)
        if valid_arr.shape != t_arr.shape:
            raise ValueError("invalid_sample_shape")

    x_out = np.zeros((n, d), dtype=np.float64)
    for pos, col_idx in enumerate(col_indices):
        if col_idx < 0 or col_idx >= f_count + c_count:
            raise ValueError("invalid_col_index")
        if col_idx >= f_count:
            x_out[:, pos] = c_arr[col_idx - f_count]
        elif transform.scaling == "core":
            assert zc_arr is not None
            x_out[:, pos] = np.where(valid_arr[col_idx], zc_arr[col_idx], 0.0)
        elif transform.scaling == "none":
            x_out[:, pos] = np.where(valid_arr[col_idx], t_arr[col_idx], transform.mu[pos])
        else:
            ok = valid_arr[col_idx]
            if np.any(ok):
                with np.errstate(all="ignore"):
                    scaled = (t_arr[col_idx, ok] - transform.mu[pos]) / transform.sd[pos]
                if not np.all(np.isfinite(scaled)):
                    raise ValueError("non_finite_stats")
                x_out[ok, pos] = scaled
    return x_out


def pack_transform(transform: SampleTransform, importance: np.ndarray | None = None) -> tuple[tuple[str, ...], np.ndarray, np.ndarray]:
    """Pack a ``SampleTransform`` and optional RF importances into the ``transform`` table ``(mu, sd, is_num, importance)``."""
    d = transform.mu.size
    _check_table_limits(4, d, "transform")
    values = np.zeros((4, d), dtype="<f8")
    valid = np.ones((4, d), dtype="u1")
    values[0] = transform.mu
    values[1] = transform.sd
    values[2] = transform.is_num.astype(np.float64)
    if importance is None:
        valid[3] = 0
    else:
        imp = np.asarray(importance, dtype=np.float64)
        if imp.shape != (d,) or not np.all(np.isfinite(imp)) or np.any(imp < 0.0):
            raise ValueError("invalid_importance")
        values[3] = imp
    return ("mu", "sd", "is_num", "importance"), values, valid


def unpack_and_validate_transform(
    col_names: Sequence[str],
    values: np.ndarray,
    valid: np.ndarray,
    expected_features: int,
    scaling: str,
    expected_is_num: np.ndarray | None = None,
) -> SampleTransform:
    """Strictly validate a wire ``transform`` table and return a ``SampleTransform``."""
    if tuple(col_names) != ("mu", "sd", "is_num", "importance"):
        raise ValueError("invalid_transform_columns")
    vals = np.asarray(values, dtype=np.float64)
    vld = np.asarray(valid, dtype=np.uint8)
    if vals.ndim != 2 or vld.ndim != 2 or vals.shape != vld.shape or vals.shape != (4, expected_features):
        raise ValueError("invalid_transform_shape")
    if expected_features < 1:
        raise ValueError("invalid_transform_shape")
    if np.any(vld[:3] != 1):
        raise ValueError("invalid_transform_missing")
    mu = vals[0]
    sd = vals[1]
    is_num_f = vals[2]
    if not np.all(np.isfinite(mu)) or not np.all(np.isfinite(sd)) or np.any(sd <= 0.0):
        raise ValueError("invalid_transform_stats")
    if not np.all((is_num_f == 0.0) | (is_num_f == 1.0)):
        raise ValueError("invalid_transform_is_num")
    is_num = is_num_f == 1.0
    if expected_is_num is not None and not np.array_equal(is_num, np.asarray(expected_is_num, dtype=bool)):
        raise ValueError("invalid_transform_is_num")
    imp_ok = vld[3] == 1
    if np.any(imp_ok):
        imp = vals[3, imp_ok]
        if not np.all(np.isfinite(imp)) or np.any(imp < 0.0):
            raise ValueError("invalid_transform_importance")
    if np.any(vals[3, ~imp_ok] != 0.0):
        raise ValueError("invalid_transform_importance")
    return SampleTransform(scaling=scaling, mu=mu.copy(), sd=sd.copy(), is_num=is_num.copy())


def _safe_feature_importances(importances: np.ndarray, n_features: int) -> np.ndarray:
    imp = np.asarray(importances, dtype=np.float64)
    if imp.shape != (n_features,) or not np.all(np.isfinite(imp)):
        return np.zeros(n_features, dtype=np.float64)
    imp = np.maximum(imp, 0.0)
    tot = float(imp.sum())
    if not math.isfinite(tot) or tot <= 0.0:
        return np.zeros(n_features, dtype=np.float64)
    return imp / tot


def _balanced_resample(x: np.ndarray, y: np.ndarray, seed_u32: int) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed_u32)
    classes, counts = np.unique(y, return_counts=True)
    target = int(counts.max())
    parts: list[np.ndarray] = []
    for cls in classes:
        idx = np.flatnonzero(y == cls)
        if idx.size < target:
            extra = rng.choice(idx, size=target - idx.size, replace=True)
            parts.append(np.concatenate((idx, extra)))
        else:
            parts.append(idx)
    chosen = np.concatenate(parts)
    perm = rng.permutation(chosen.size)
    chosen = chosen[perm]
    return x[chosen], y[chosen]


def _pack_rf(clf: RandomForestClassifier, n_features: int, n_classes: int) -> PackedModel:
    n_trees = len(clf.estimators_)
    n_cols = 5 + n_classes
    if n_cols > MAX_TABLE_COLUMNS:
        raise ValueError("limit_exceeded:model")
    total_nodes = sum(int(est.tree_.node_count) for est in clf.estimators_)
    _check_table_limits(n_cols, total_nodes, "model")

    values = np.zeros((n_cols, total_nodes), dtype="<f8")
    valid = np.ones((n_cols, total_nodes), dtype="u1")
    cls_map = np.asarray(clf.classes_, dtype=np.int64)
    offset = 0
    for tree_id, est in enumerate(clf.estimators_):
        tree = est.tree_
        cnt = int(tree.node_count)
        sl = slice(offset, offset + cnt)
        feat = np.asarray(tree.feature, dtype=np.int64)
        left = np.asarray(tree.children_left, dtype=np.int64)
        right = np.asarray(tree.children_right, dtype=np.int64)
        thr = np.asarray(tree.threshold, dtype=np.float64)
        values[0, sl] = float(tree_id)
        values[1, sl] = feat.astype(np.float64)
        values[2, sl] = np.where(feat >= 0, thr, 0.0)
        values[3, sl] = left.astype(np.float64)
        values[4, sl] = right.astype(np.float64)

        raw_val = np.asarray(tree.value, dtype=np.float64)
        if raw_val.ndim == 3:
            raw_val = raw_val[:, 0, :]
        leaves = np.flatnonzero(feat == -2)
        if leaves.size > 0:
            leaf_counts = np.maximum(raw_val[leaves], 0.0)
            sums = leaf_counts.sum(axis=1, keepdims=True)
            uniform = np.full(leaf_counts.shape, 1.0 / leaf_counts.shape[1], dtype=np.float64)
            leaf_probs = np.where(sums > 0.0, leaf_counts / np.where(sums > 0.0, sums, 1.0), uniform)
            for local_k, cat_idx in enumerate(cls_map.tolist()):
                values[5 + cat_idx, offset + leaves] = leaf_probs[:, local_k]
        offset += cnt

    columns = ("tree_id", "feature", "threshold", "left", "right") + tuple(f"p{k}" for k in range(n_classes))
    importance = _safe_feature_importances(clf.feature_importances_, n_features)
    meta = {
        "version": 1,
        "method": "rf",
        "n_features": int(n_features),
        "n_classes": int(n_classes),
        "n_trees": int(n_trees),
    }
    return PackedModel(meta=meta, columns=columns, values=values, valid=valid, importance=importance)


def _pack_knn(x: np.ndarray, y: np.ndarray, k: int, weights: str, n_features: int, n_classes: int) -> PackedModel:
    n_rows = x.shape[0]
    n_cols = n_features + 1
    _check_table_limits(n_cols, n_rows, "model")
    values = np.zeros((n_cols, n_rows), dtype="<f8")
    valid = np.ones((n_cols, n_rows), dtype="u1")
    values[:n_features] = x.T
    values[n_features] = y.astype(np.float64)
    columns = tuple(f"x{j}" for j in range(n_features)) + ("y",)
    meta = {
        "version": 1,
        "method": "knn",
        "n_features": int(n_features),
        "n_classes": int(n_classes),
        "k": int(k),
        "weights": weights,
    }
    return PackedModel(meta=meta, columns=columns, values=values, valid=valid, importance=None)


def _pack_nb(clf: GaussianNB, n_features: int, n_classes: int) -> PackedModel:
    n_cols = 1 + 2 * n_features
    _check_table_limits(n_cols, n_classes, "model")
    values = np.zeros((n_cols, n_classes), dtype="<f8")
    valid = np.ones((n_cols, n_classes), dtype="u1")
    # Default unseen classes to prior=0.0, theta=0.0, var=1.0 so log(prior) stays guarded and var > 0.
    values[1 + n_features :] = 1.0
    for local_k, cat_idx in enumerate(np.asarray(clf.classes_, dtype=np.int64).tolist()):
        values[0, cat_idx] = float(clf.class_prior_[local_k])
        values[1 : 1 + n_features, cat_idx] = clf.theta_[local_k]
        values[1 + n_features :, cat_idx] = clf.var_[local_k]
    columns = ("prior",) + tuple(f"theta{j}" for j in range(n_features)) + tuple(f"var{j}" for j in range(n_features))
    meta = {
        "version": 1,
        "method": "nb",
        "n_features": int(n_features),
        "n_classes": int(n_classes),
    }
    return PackedModel(meta=meta, columns=columns, values=values, valid=valid, importance=None)


def _pack_mlp(
    clf: MLPClassifier,
    mu: np.ndarray,
    sd: np.ndarray,
    activation: str,
    n_features: int,
    n_classes: int,
    hidden: tuple[int, ...],
) -> PackedModel:
    sizes = [int(n_features), *(int(h) for h in hidden), int(n_classes)]
    present_classes = [int(c) for c in np.asarray(clf.classes_, dtype=np.int64).tolist()]
    n_layers = len(sizes) - 1

    parts: list[np.ndarray] = [mu.astype("<f8"), sd.astype("<f8")]
    for layer_idx in range(n_layers):
        in_dim = sizes[layer_idx]
        out_dim = sizes[layer_idx + 1]
        if layer_idx < n_layers - 1:
            w = np.asarray(clf.coefs_[layer_idx], dtype="<f8")
            b = np.asarray(clf.intercepts_[layer_idx], dtype="<f8")
        else:
            # Expand binary logistic output (1 neuron) or partial-class output to full n_classes width.
            w = np.zeros((in_dim, out_dim), dtype="<f8")
            b = np.zeros(out_dim, dtype="<f8")
            raw_w = np.asarray(clf.coefs_[layer_idx], dtype="<f8")
            raw_b = np.asarray(clf.intercepts_[layer_idx], dtype="<f8")
            if len(present_classes) == 2 and raw_w.shape[1] == 1:
                pos_cls = present_classes[1]
                w[:, pos_cls] = raw_w[:, 0]
                b[pos_cls] = raw_b[0]
            else:
                for local_k, cat_idx in enumerate(present_classes):
                    w[:, cat_idx] = raw_w[:, local_k]
                    b[cat_idx] = raw_b[local_k]
        parts.append(w.reshape(-1))
        parts.append(b.reshape(-1))

    flat = np.concatenate(parts)
    _check_table_limits(1, int(flat.size), "model")
    values = flat.reshape(1, -1)
    valid = np.ones_like(values, dtype="u1")
    meta = {
        "version": 1,
        "method": "mlp",
        "n_features": int(n_features),
        "n_classes": int(n_classes),
        "sizes": sizes,
        "activation": activation,
        "present_classes": present_classes,
        "epochs": int(clf.n_iter_),
    }
    return PackedModel(meta=meta, columns=("val",), values=values, valid=valid, importance=None)


def _pack_kmeans(centers: np.ndarray, n_features: int) -> PackedModel:
    k_eff = int(centers.shape[0])
    _check_table_limits(n_features, k_eff, "model")
    values = np.ascontiguousarray(centers.T, dtype="<f8")
    valid = np.ones((n_features, k_eff), dtype="u1")
    columns = tuple(f"c{j}" for j in range(n_features))
    meta = {
        "version": 1,
        "method": "kmeans",
        "n_features": int(n_features),
        "n_classes": k_eff,
    }
    return PackedModel(meta=meta, columns=columns, values=values, valid=valid, importance=None)


def pack_model(fitted: FittedModel) -> PackedModel:
    """Return the validated numeric parameter table representation of ``fitted``."""
    return fitted.packed


def fit_model(
    method: str,
    x: np.ndarray,
    y: np.ndarray | None,
    params: dict | None,
    seed: int,
    n_classes: int,
) -> FittedModel:
    """Fit one of the 5 ``scikit-learn`` estimators and pack it into a numeric table (W18-W21)."""
    if method not in CLASSIFIER_METHODS:
        raise ValueError("invalid_param:method")
    clean = validate_params(method, params)
    x_arr = np.asarray(x, dtype=np.float64)
    if x_arr.ndim != 2 or x_arr.shape[0] < 1 or x_arr.shape[1] < 1:
        raise ValueError("empty_training_data")
    if not np.all(np.isfinite(x_arr)):
        raise ValueError("non_finite_features")
    n_samples, n_features = x_arr.shape
    seed_u32 = _seed_u32(seed)

    if method == "kmeans":
        from sklearn.cluster import KMeans

        k_eff = min(clean["k"], n_samples)
        _check_fit_cost(method, clean, n_samples, n_features, k_eff)
        est = KMeans(
            n_clusters=k_eff,
            n_init=clean["restarts"],
            max_iter=clean["maxIter"],
            init="k-means++",
            random_state=seed_u32,
        )
        est.fit(x_arr)
        packed = _pack_kmeans(np.asarray(est.cluster_centers_, dtype=np.float64), n_features)
        return FittedModel(method=method, estimator=est, packed=packed, n_classes=k_eff, mlp_sizes=None, mlp_epochs=None)

    if y is None:
        raise ValueError("missing_labels")
    y_arr = np.asarray(y, dtype=np.int64)
    if y_arr.shape != (n_samples,) or n_classes < 2:
        raise ValueError("invalid_labels")
    if np.any((y_arr < 0) | (y_arr >= n_classes)):
        raise ValueError("invalid_labels")
    present_classes = np.unique(y_arr)
    if present_classes.size < 2:
        raise ValueError("too_few_classes")

    _check_fit_cost(method, clean, n_samples, n_features, n_classes)

    if method == "rf":
        from sklearn.ensemble import RandomForestClassifier

        est = RandomForestClassifier(
            n_estimators=clean["trees"],
            max_depth=clean["maxDepth"],
            min_samples_leaf=clean["minLeaf"],
            max_features=_RF_MTRY_MAP[clean["mtry"]],
            bootstrap=clean["bootstrap"],
            class_weight="balanced" if clean["balanced"] else None,
            random_state=seed_u32,
            n_jobs=1,
        )
        est.fit(x_arr, y_arr)
        packed = _pack_rf(est, n_features, n_classes)
        return FittedModel(method=method, estimator=est, packed=packed, n_classes=n_classes, mlp_sizes=None, mlp_epochs=None)

    if method == "knn":
        from sklearn.neighbors import KNeighborsClassifier

        k_eff = min(clean["k"], n_samples)
        est = KNeighborsClassifier(
            n_neighbors=k_eff,
            weights=clean["weights"],
            metric="euclidean",
            n_jobs=1,
        )
        est.fit(x_arr, y_arr)
        packed = _pack_knn(x_arr, y_arr, k_eff, clean["weights"], n_features, n_classes)
        return FittedModel(method=method, estimator=est, packed=packed, n_classes=n_classes, mlp_sizes=None, mlp_epochs=None)

    if method == "nb":
        from sklearn.naive_bayes import GaussianNB

        priors = (
            np.full(present_classes.size, 1.0 / present_classes.size, dtype=np.float64)
            if clean["priors"] == "uniform"
            else None
        )
        smoothing = max(float(clean["smoothing"]), 1e-9)
        est = GaussianNB(priors=priors, var_smoothing=smoothing)
        est.fit(x_arr, y_arr)
        # W21: if every feature has zero variance, sklearn sets var_ == 0 and predict_proba yields NaN.
        if float(np.var(x_arr, axis=0).max()) == 0.0:
            est.epsilon_ = smoothing
            est.var_ = np.full_like(est.var_, smoothing, dtype=np.float64)
        packed = _pack_nb(est, n_features, n_classes)
        return FittedModel(method=method, estimator=est, packed=packed, n_classes=n_classes, mlp_sizes=None, mlp_epochs=None)

    # method == "mlp"
    from sklearn.exceptions import ConvergenceWarning
    from sklearn.neural_network import MLPClassifier

    hidden = _parse_hidden(clean["hidden"])
    mu = np.zeros(n_features, dtype=np.float64)
    sd = np.ones(n_features, dtype=np.float64)
    for j in range(n_features):
        m_j, sd_j = _pop_stats(x_arr[:, j])
        mu[j] = m_j
        sd[j] = sd_j
    x_std = (x_arr - mu) / sd
    if not np.all(np.isfinite(x_std)):
        raise ValueError("non_finite_features")

    if clean["balanced"]:
        x_fit, y_fit = _balanced_resample(x_std, y_arr, seed_u32)
    else:
        x_fit, y_fit = x_std, y_arr

    _, fit_counts = np.unique(y_fit, return_counts=True)
    # Guard train_test_split(test_size=0.1, stratify=y) so test_size >= n_present_classes.
    use_early = bool(
        x_fit.shape[0] >= 40
        and np.all(fit_counts >= 4)
        and int(math.ceil(0.1 * x_fit.shape[0])) >= int(fit_counts.size)
    )
    est = MLPClassifier(
        hidden_layer_sizes=hidden,
        activation=clean["activation"],
        alpha=clean["l2"],
        batch_size=min(clean["batch"], x_fit.shape[0]),
        learning_rate_init=clean["lr"],
        max_iter=clean["epochs"],
        early_stopping=use_early,
        n_iter_no_change=clean["patience"],
        random_state=seed_u32,
    )
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", ConvergenceWarning)
        est.fit(x_fit, y_fit)
    packed = _pack_mlp(est, mu, sd, clean["activation"], n_features, n_classes, hidden)
    sizes = (int(n_features), *hidden, int(n_classes))
    return FittedModel(method=method, estimator=est, packed=packed, n_classes=n_classes, mlp_sizes=sizes, mlp_epochs=int(est.n_iter_))


def _require_int_field(meta: dict, key: str, low: int = 1, high: int | None = None) -> int:
    val = meta.get(key)
    if type(val) is not int or val < low or (high is not None and val > high):
        raise ValueError(f"invalid_model_meta:{key}")
    return val


def _is_exact_int_array(arr: np.ndarray) -> bool:
    return bool(np.all(np.isfinite(arr)) and np.all(arr == np.floor(arr)))


def unpack_and_validate_model(
    model_meta: dict,
    col_names: Sequence[str],
    values: np.ndarray,
    valid: np.ndarray,
) -> dict:
    """Strictly validate a wire ``model`` table and return an internal immutable prediction dict (W19)."""
    if not isinstance(model_meta, dict):
        raise ValueError("invalid_model_meta")
    if type(model_meta.get("version")) is not int or model_meta["version"] != 1:
        raise ValueError("invalid_model_meta:version")
    method = model_meta.get("method")
    if not isinstance(method, str) or method not in CLASSIFIER_METHODS:
        raise ValueError("invalid_model_meta:method")
    n_features = _require_int_field(model_meta, "n_features", 1, MAX_TABLE_COLUMNS)
    n_classes = _require_int_field(model_meta, "n_classes", 1, MAX_TABLE_COLUMNS)

    vals = np.asarray(values, dtype=np.float64)
    vld = np.asarray(valid, dtype=np.uint8)
    if vals.ndim != 2 or vld.ndim != 2 or vals.shape != vld.shape:
        raise ValueError("invalid_model_shape")
    n_cols, n_rows = vals.shape
    if n_cols != len(col_names) or n_cols < 1 or n_rows < 1:
        raise ValueError("invalid_model_shape")
    if n_cols > MAX_TABLE_COLUMNS or n_rows > MAX_TABLE_ROWS or n_cols * n_rows * 9 > MAX_TABLE_DATA_BYTES:
        raise ValueError("limit_exceeded:model")
    if np.any(vld != 1) or not np.all(np.isfinite(vals)):
        raise ValueError("invalid_model_values")

    if method == "rf":
        if set(model_meta) != {"version", "method", "n_features", "n_classes", "n_trees"}:
            raise ValueError("invalid_model_meta")
        n_trees = _require_int_field(model_meta, "n_trees", 1, MAX_TABLE_ROWS)
        expected_cols = ("tree_id", "feature", "threshold", "left", "right") + tuple(f"p{k}" for k in range(n_classes))
        if tuple(col_names) != expected_cols:
            raise ValueError("invalid_model_columns")
        tree_id_f = vals[0]
        feat_f = vals[1]
        thr = vals[2]
        left_f = vals[3]
        right_f = vals[4]
        probs = vals[5:]
        if not (_is_exact_int_array(tree_id_f) and _is_exact_int_array(feat_f) and _is_exact_int_array(left_f) and _is_exact_int_array(right_f)):
            raise ValueError("invalid_model_integers")
        tree_ids = tree_id_f.astype(np.int64)
        feats = feat_f.astype(np.int64)
        lefts = left_f.astype(np.int64)
        rights = right_f.astype(np.int64)
        if tree_ids[0] != 0 or tree_ids[-1] != n_trees - 1:
            raise ValueError("invalid_rf_tree_ids")
        diffs = np.diff(tree_ids)
        if np.any((diffs != 0) & (diffs != 1)):
            raise ValueError("invalid_rf_tree_ids")

        if np.any((feats < -2) | (feats == -1) | (feats >= n_features)):
            raise ValueError("invalid_rf_feature")
        if np.any(probs < 0.0):
            raise ValueError("invalid_rf_probs")

        # Locate contiguous tree slices and verify strict acyclicity (children strictly > local index).
        boundaries = np.concatenate(([0], np.flatnonzero(diffs == 1) + 1, [n_rows]))
        if boundaries.size - 1 != n_trees:
            raise ValueError("invalid_rf_tree_ids")
        trees = []
        for t in range(n_trees):
            start = int(boundaries[t])
            end = int(boundaries[t + 1])
            cnt = end - start
            if cnt < 1:
                raise ValueError("invalid_rf_tree_empty")
            t_feat = feats[start:end]
            t_thr = thr[start:end]
            t_left = lefts[start:end]
            t_right = rights[start:end]
            t_probs = probs[:, start:end].T  # [cnt, n_classes]
            is_leaf = t_feat == -2
            if np.any(t_left[is_leaf] != -1) or np.any(t_right[is_leaf] != -1):
                raise ValueError("invalid_rf_leaf_children")
            if np.any(is_leaf):
                leaf_sums = t_probs[is_leaf].sum(axis=1)
                if np.any(np.abs(leaf_sums - 1.0) > _PROB_SUM_TOL):
                    raise ValueError("invalid_rf_leaf_probs")
            internal = ~is_leaf
            if np.any(internal):
                local_idx = np.flatnonzero(internal)
                li = t_left[internal]
                ri = t_right[internal]
                if np.any((li <= local_idx) | (li >= cnt)) or np.any((ri <= local_idx) | (ri >= cnt)):
                    raise ValueError("invalid_rf_cycle_or_child")
            trees.append((t_feat.copy(), t_thr.copy(), t_left.copy(), t_right.copy(), t_probs.copy()))
        return {"method": "rf", "n_features": n_features, "n_classes": n_classes, "trees": tuple(trees)}

    if method == "knn":
        if set(model_meta) != {"version", "method", "n_features", "n_classes", "k", "weights"}:
            raise ValueError("invalid_model_meta")
        k = _require_int_field(model_meta, "k", 1, n_rows)
        weights = model_meta.get("weights")
        if weights not in ("distance", "uniform"):
            raise ValueError("invalid_model_meta:weights")
        expected_cols = tuple(f"x{j}" for j in range(n_features)) + ("y",)
        if tuple(col_names) != expected_cols:
            raise ValueError("invalid_model_columns")
        y_f = vals[n_features]
        if not _is_exact_int_array(y_f):
            raise ValueError("invalid_knn_labels")
        y_train = y_f.astype(np.int64)
        if np.any((y_train < 0) | (y_train >= n_classes)):
            raise ValueError("invalid_knn_labels")
        from sklearn.neighbors import KNeighborsClassifier

        x_train = np.ascontiguousarray(vals[:n_features].T, dtype=np.float64)
        est = KNeighborsClassifier(n_neighbors=k, weights=weights, metric="euclidean", n_jobs=1)
        est.fit(x_train, y_train)
        return {"method": "knn", "n_features": n_features, "n_classes": n_classes, "estimator": est}

    if method == "nb":
        if set(model_meta) != {"version", "method", "n_features", "n_classes"}:
            raise ValueError("invalid_model_meta")
        expected_cols = ("prior",) + tuple(f"theta{j}" for j in range(n_features)) + tuple(f"var{j}" for j in range(n_features))
        if tuple(col_names) != expected_cols:
            raise ValueError("invalid_model_columns")
        if n_rows != n_classes:
            raise ValueError("invalid_nb_rows")
        prior = vals[0].copy()
        theta = vals[1 : 1 + n_features].T.copy()
        var = vals[1 + n_features :].T.copy()
        if np.any(prior < 0.0) or abs(float(prior.sum()) - 1.0) > _PROB_SUM_TOL:
            raise ValueError("invalid_nb_prior")
        if np.any(var <= 0.0):
            raise ValueError("invalid_nb_var")
        return {"method": "nb", "n_features": n_features, "n_classes": n_classes, "prior": prior, "theta": theta, "var": var}

    if method == "mlp":
        allowed = {"version", "method", "n_features", "n_classes", "sizes", "activation", "present_classes", "epochs"}
        required = {"version", "method", "n_features", "n_classes", "sizes", "activation"}
        if not required <= set(model_meta) or not set(model_meta) <= allowed:
            raise ValueError("invalid_model_meta")
        if tuple(col_names) != ("val",):
            raise ValueError("invalid_model_columns")
        activation = model_meta.get("activation")
        if activation not in ("relu", "tanh"):
            raise ValueError("invalid_model_meta:activation")
        raw_sizes = model_meta.get("sizes")
        if not isinstance(raw_sizes, list) or len(raw_sizes) < 3 or any(type(s) is not int or s < 1 for s in raw_sizes):
            raise ValueError("invalid_model_meta:sizes")
        if raw_sizes[0] != n_features or raw_sizes[-1] != n_classes:
            raise ValueError("invalid_model_meta:sizes")
        if "epochs" in model_meta and (type(model_meta["epochs"]) is not int or model_meta["epochs"] < 0):
            raise ValueError("invalid_model_meta:epochs")
        if "present_classes" in model_meta:
            raw_pc = model_meta["present_classes"]
            if (
                not isinstance(raw_pc, list)
                or len(raw_pc) < 2
                or any(type(c) is not int or c < 0 or c >= n_classes for c in raw_pc)
                or any(raw_pc[i] >= raw_pc[i + 1] for i in range(len(raw_pc) - 1))
            ):
                raise ValueError("invalid_model_meta:present_classes")
            present_classes = tuple(raw_pc)
        else:
            present_classes = tuple(range(n_classes))
        expected_len = 2 * n_features + sum(raw_sizes[i] * raw_sizes[i + 1] + raw_sizes[i + 1] for i in range(len(raw_sizes) - 1))
        if n_rows != expected_len:
            raise ValueError("invalid_mlp_length")
        flat = vals[0]
        mu = flat[:n_features].copy()
        sd = flat[n_features : 2 * n_features].copy()
        if np.any(sd <= 0.0):
            raise ValueError("invalid_mlp_sd")
        pos = 2 * n_features
        weights_list = []
        biases_list = []
        for i in range(len(raw_sizes) - 1):
            in_d, out_d = raw_sizes[i], raw_sizes[i + 1]
            w_end = pos + in_d * out_d
            b_end = w_end + out_d
            weights_list.append(flat[pos:w_end].reshape(in_d, out_d).copy())
            biases_list.append(flat[w_end:b_end].copy())
            pos = b_end
        return {
            "method": "mlp",
            "n_features": n_features,
            "n_classes": n_classes,
            "mu": mu,
            "sd": sd,
            "weights": tuple(weights_list),
            "biases": tuple(biases_list),
            "activation": activation,
            "present_classes": np.asarray(present_classes, dtype=np.int64),
        }

    # method == "kmeans"
    if set(model_meta) != {"version", "method", "n_features", "n_classes"}:
        raise ValueError("invalid_model_meta")
    expected_cols = tuple(f"c{j}" for j in range(n_features))
    if tuple(col_names) != expected_cols:
        raise ValueError("invalid_model_columns")
    if n_rows != n_classes:
        raise ValueError("invalid_kmeans_rows")
    centers = np.ascontiguousarray(vals.T, dtype=np.float64)
    return {"method": "kmeans", "n_features": n_features, "n_classes": n_classes, "centers": centers}


def _softmax_rows(logits: np.ndarray) -> np.ndarray:
    max_val = np.max(logits, axis=1, keepdims=True)
    with np.errstate(all="ignore"):
        shifted = np.exp(logits - max_val)
    sums = shifted.sum(axis=1, keepdims=True)
    return np.where(sums > 0.0, shifted / np.where(sums > 0.0, sums, 1.0), 1.0 / logits.shape[1])


def _kmeans_proba(centers: np.ndarray, x: np.ndarray) -> np.ndarray:
    n = x.shape[0]
    k_eff = centers.shape[0]
    dist = np.empty((n, k_eff), dtype=np.float64)
    for k in range(k_eff):
        with np.errstate(all="ignore"):
            diff = x - centers[k]
            row_max = np.max(np.abs(diff), axis=1)
            safe_max = np.where(row_max > 0.0, row_max, 1.0)
            scaled = diff / safe_max[:, None]
            d = np.sqrt(np.sum(scaled * scaled, axis=1)) * row_max
        dist[:, k] = np.where(row_max > 0.0, d, 0.0)

    out = np.zeros((n, k_eff), dtype=np.float64)
    d_min = dist.min(axis=1)
    zero_rows = d_min == 0.0
    if np.any(zero_rows):
        hits = dist[zero_rows] == 0.0
        out[zero_rows] = hits / hits.sum(axis=1, keepdims=True)
    pos_rows = ~zero_rows
    if np.any(pos_rows):
        d_pos = dist[pos_rows]
        m_pos = d_min[pos_rows, None]
        with np.errstate(all="ignore"):
            ratio = np.where(np.isfinite(d_pos), m_pos / np.where(d_pos > 0.0, d_pos, 1.0), 0.0)
        r_sum = ratio.sum(axis=1, keepdims=True)
        out[pos_rows] = np.where(r_sum > 0.0, ratio / np.where(r_sum > 0.0, r_sum, 1.0), 1.0 / k_eff)
    return out


def predict_model(model: dict | PackedModel, x: np.ndarray) -> np.ndarray:
    """Predict class probabilities ``[N, n_classes]`` from a validated model dict or ``PackedModel``."""
    if isinstance(model, PackedModel):
        unpacked = unpack_and_validate_model(model.meta, model.columns, model.values, model.valid)
    else:
        unpacked = model

    x_arr = np.asarray(x, dtype=np.float64)
    n_features = unpacked["n_features"]
    n_classes = unpacked["n_classes"]
    if x_arr.ndim != 2 or x_arr.shape[1] != n_features:
        raise ValueError("invalid_feature_shape")
    n = x_arr.shape[0]
    if n == 0:
        return np.empty((0, n_classes), dtype=np.float64)
    if not np.all(np.isfinite(x_arr)):
        raise ValueError("non_finite_features")

    method = unpacked["method"]
    if method == "rf":
        # sklearn trees cast input X to float32 before comparing against float64 thresholds.
        x32 = x_arr.astype(np.float32)
        trees = unpacked["trees"]
        acc = np.zeros((n, n_classes), dtype=np.float64)
        sample_idx = np.arange(n, dtype=np.int64)
        for feats, thrs, lefts, rights, probs in trees:
            node = np.zeros(n, dtype=np.int64)
            active = feats[node] >= 0
            while np.any(active):
                act_pos = sample_idx[active]
                cur = node[act_pos]
                go_left = x32[act_pos, feats[cur]] <= thrs[cur]
                node[act_pos] = np.where(go_left, lefts[cur], rights[cur])
                active[act_pos] = feats[node[act_pos]] >= 0
            acc += probs[node]
        return acc / len(trees)

    if method == "knn":
        est = unpacked["estimator"]
        raw_proba = np.asarray(est.predict_proba(x_arr), dtype=np.float64)
        if raw_proba.shape[1] == n_classes and np.array_equal(est.classes_, np.arange(n_classes)):
            return raw_proba
        out = np.zeros((n, n_classes), dtype=np.float64)
        out[:, np.asarray(est.classes_, dtype=np.int64)] = raw_proba
        return out

    if method == "nb":
        prior = unpacked["prior"]
        theta = unpacked["theta"]
        var = unpacked["var"]
        active = np.flatnonzero(prior > 0.0)
        jll = np.full((n, active.size), -np.inf, dtype=np.float64)
        for col_i, k in enumerate(active.tolist()):
            log_p = math.log(float(prior[k]))
            const = -0.5 * float(np.sum(np.log(2.0 * math.pi * var[k])))
            with np.errstate(all="ignore"):
                diff = x_arr - theta[k]
                quad = -0.5 * np.sum((diff * diff) / var[k], axis=1)
                jll[:, col_i] = log_p + const + quad
        active_proba = np.zeros((n, active.size), dtype=np.float64)
        finite_row = np.any(np.isfinite(jll), axis=1)
        if np.any(finite_row):
            active_proba[finite_row] = _softmax_rows(jll[finite_row])
        if np.any(~finite_row):
            fallback = prior[active] / prior[active].sum()
            active_proba[~finite_row] = fallback
        out = np.zeros((n, n_classes), dtype=np.float64)
        out[:, active] = active_proba
        return out

    if method == "mlp":
        a = (x_arr - unpacked["mu"]) / unpacked["sd"]
        weights_list = unpacked["weights"]
        biases_list = unpacked["biases"]
        is_tanh = unpacked["activation"] == "tanh"
        last = len(weights_list) - 1
        for layer_idx in range(len(weights_list)):
            with np.errstate(all="ignore"):
                z = a @ weights_list[layer_idx] + biases_list[layer_idx]
            if layer_idx < last:
                a = np.tanh(z) if is_tanh else np.maximum(z, 0.0)
            else:
                present = unpacked["present_classes"]
                out = np.zeros((n, n_classes), dtype=np.float64)
                out[:, present] = _softmax_rows(z[:, present])
                return out

    return _kmeans_proba(unpacked["centers"], x_arr)


def predict_labels(proba: np.ndarray, min_prob: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Select the winning class (first index on ties, W20) and mask predictions below ``min_prob``."""
    p_arr = np.asarray(proba, dtype=np.float64)
    if p_arr.ndim != 2:
        raise ValueError("invalid_proba_shape")
    n = p_arr.shape[0]
    if n == 0:
        return np.empty(0, dtype=np.int64), np.empty(0, dtype=bool), np.empty(0, dtype=np.float64)
    best_idx = np.argmax(p_arr, axis=1).astype(np.int64)
    best_prob = p_arr[np.arange(n), best_idx]
    valid = np.isfinite(best_prob) & (best_prob >= float(min_prob))
    best_idx = np.where(valid, best_idx, -1)
    best_prob = np.where(np.isfinite(best_prob), best_prob, 0.0)
    return best_idx, valid, best_prob


def _build_runs(xs: np.ndarray, preds: np.ndarray, step: float) -> list[tuple[int, float, float]]:
    """Group sorted core predictions into contiguous event runs ``(cls, a0, a1)`` (split on gap > 1.5 * step)."""
    if xs.size == 0:
        return []
    half = 0.5 * step
    max_step = 1.5 * step + 1e-9
    runs: list[tuple[int, float, float]] = []
    cur_cls = int(preds[0])
    start_x = float(xs[0])
    prev_x = start_x
    for i in range(1, xs.size):
        xi = float(xs[i])
        ci = int(preds[i])
        if ci != cur_cls or (xi - prev_x) > max_step:
            runs.append((cur_cls, start_x - half, prev_x + half))
            cur_cls = ci
            start_x = xi
        prev_x = xi
    runs.append((cur_cls, start_x - half, prev_x + half))
    return runs


def _compute_y6_metrics(
    oof_core: np.ndarray,
    oof_x: np.ndarray,
    oof_pred: np.ndarray,
    oof_correct: np.ndarray,
    described_intervals: Sequence[IntervalSpec | tuple[int, int, float, float]],
    step: float,
) -> tuple[tuple[CoreMetric, ...], float, float | None, int, int, float | None, float | None, int, int]:
    """Compute Y6 metrics: per-core ``n_eff``, event recall (>= 50 % overlap), and boundary-position errors."""
    if oof_core.size == 0:
        return (), 0.0, None, 0, 0, None, None, 0, 0

    iv_by_core: dict[int, list[tuple[int, float, float]]] = {}
    for item in described_intervals:
        if isinstance(item, IntervalSpec):
            iv_by_core.setdefault(int(item.core), []).append((int(item.cat), float(item.start), float(item.end)))
        else:
            c_idx, cat_idx, start, end = item
            iv_by_core.setdefault(int(c_idx), []).append((int(cat_idx), float(start), float(end)))

    core_metrics: list[CoreMetric] = []
    n_eff_total = 0.0
    event_total = 0
    event_recalled = 0
    boundary_total = 0
    boundary_errors: list[float] = []
    max_gap = 1.5 * step + 1e-9

    for c_val in np.unique(oof_core).tolist():
        c_idx = int(c_val)
        mask = oof_core == c_val
        order = np.argsort(oof_x[mask], kind="stable")
        xs = oof_x[mask][order]
        preds = oof_pred[mask][order]
        corr = oof_correct[mask][order].astype(np.float64)
        n = int(corr.size)

        if n < 2:
            rho1 = 0.0
        else:
            mean_c = float(corr.mean())
            centered = corr - mean_c
            denom = float(np.dot(centered, centered))
            if denom <= 0.0:
                rho1 = 0.0
            else:
                rho1 = float(np.dot(centered[:-1], centered[1:]) / denom)
        rho1 = float(min(max(rho1, 0.0), 1.0 - 1e-12))
        n_eff = float(n * (1.0 - rho1) / (1.0 + rho1))
        core_metrics.append(CoreMetric(core=c_idx, n=n, n_eff=n_eff))
        n_eff_total += n_eff

        core_ivs = iv_by_core.get(c_idx, [])
        if not core_ivs:
            continue
        runs = _build_runs(xs, preds, step)

        # Event recall: total overlap with predicted event runs of the same class >= 50 % of interval length.
        for cat, start, end in core_ivs:
            length = end - start
            if length <= 0.0:
                continue
            event_total += 1
            overlap = 0.0
            for r_cls, a0, a1 in runs:
                if r_cls == cat:
                    ov = min(end, a1) - max(start, a0)
                    if ov > 0.0:
                        overlap += ov
            if overlap >= 0.5 * length:
                event_recalled += 1

        # Boundary-position error: distance from each described (A -> B) transition to nearest predicted (A -> B).
        sorted_ivs = sorted(core_ivs, key=lambda item: (item[1], item[2]))
        pred_bounds: dict[tuple[int, int], list[float]] = {}
        for i in range(1, len(runs)):
            r_prev, r_curr = runs[i - 1], runs[i]
            if r_prev[0] != r_curr[0] and (r_curr[1] - r_prev[2]) <= max_gap:
                pred_bounds.setdefault((r_prev[0], r_curr[0]), []).append(0.5 * (r_prev[2] + r_curr[1]))

        for i in range(1, len(sorted_ivs)):
            p_cat, _, p_end = sorted_ivs[i - 1]
            c_cat, c_start, _ = sorted_ivs[i]
            if p_cat != c_cat and -1e-9 <= (c_start - p_end) <= max_gap:
                boundary_total += 1
                pos = 0.5 * (p_end + c_start)
                candidates = pred_bounds.get((p_cat, c_cat))
                if candidates:
                    boundary_errors.append(min(abs(cand - pos) for cand in candidates))

    event_recall = (event_recalled / event_total) if event_total > 0 else None
    if boundary_errors:
        err_arr = np.asarray(boundary_errors, dtype=np.float64)
        err_med = float(np.median(err_arr))
        err_p90 = float(np.percentile(err_arr, 90))
    else:
        err_med = None
        err_p90 = None

    boundary_matched = len(boundary_errors)
    return (
        tuple(core_metrics),
        n_eff_total,
        event_recall,
        event_total,
        event_recalled,
        err_med,
        err_p90,
        boundary_matched,
        boundary_total,
    )


def _select_t_rows(samples: SamplesResult, col_indices: Sequence[int], row_idx: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    f_count = samples.raw.shape[0]
    d = len(col_indices)
    t_sub = np.zeros((d, row_idx.size), dtype=np.float64)
    v_sub = np.zeros((d, row_idx.size), dtype=bool)
    for pos, col_idx in enumerate(col_indices):
        if col_idx < f_count:
            t_sub[pos] = samples.t[col_idx, row_idx]
            v_sub[pos] = samples.t_valid[col_idx, row_idx]
    return t_sub, v_sub


def _fit_transform_on_indices(
    samples: SamplesResult,
    col_indices: Sequence[int],
    is_num: np.ndarray,
    scaling: str,
    train_idx: np.ndarray,
) -> SampleTransform:
    t_sub, v_sub = _select_t_rows(samples, col_indices, train_idx)
    return fit_transform(t_sub, is_num, scaling, t_valid=v_sub)


def cross_validate(
    samples: SamplesResult,
    labels: np.ndarray,
    is_scored: np.ndarray,
    col_indices: Sequence[int],
    is_num: np.ndarray,
    scaling: str,
    method: str,
    params: dict | None,
    seed: int,
    min_prob: float,
    n_classes: int,
    step: float,
    described_intervals: Sequence[IntervalSpec | tuple[int, int, float, float]] = (),
    *,
    report: Callable[[str, int, int], None] | None = None,
    check_cancel: Callable[[], None] | None = None,
) -> CVResult:
    """Run leak-free LOCO or blocked-5-fold cross-validation with Y6 metrics (W22, W24, Y6)."""
    if method not in SUPERVISED_METHODS:
        raise ValueError("invalid_param:method")
    clean = validate_params(method, params)
    lbl = np.asarray(labels, dtype=np.int64)
    scored_mask = np.asarray(is_scored, dtype=bool)
    lbl_idx = np.flatnonzero(lbl >= 0)
    lbl_cores = np.unique(samples.core_idx[lbl_idx]) if lbl_idx.size else np.empty(0, dtype=np.float64)

    if lbl_cores.size >= 2:
        scheme = "leave-one-core-out"
        folds = [lbl_idx[samples.core_idx[lbl_idx] == c] for c in lbl_cores]
        gap = 0.0
    else:
        scheme = "blocked-5-fold"
        if lbl_idx.size == 0:
            folds = []
            gap = 0.0
        else:
            sorted_idx = lbl_idx[np.argsort(samples.x[lbl_idx], kind="stable")]
            k_folds = min(5, int(sorted_idx.size))
            m = int(sorted_idx.size)
            folds = [sorted_idx[(f * m) // k_folds : ((f + 1) * m) // k_folds] for f in range(k_folds)]
            gap = float((samples.x[sorted_idx[-1]] - samples.x[sorted_idx[0]]) * 0.05)

    n_folds = len(folds)
    cm = np.zeros((n_classes, n_classes), dtype=np.int64)
    per_fold: list[float] = []
    n_scored = 0
    n_covered = 0
    n_cov_ok = 0
    folds_used = 0
    folds_skipped_few_classes = 0
    folds_skipped_no_scored = 0

    oof_cores: list[np.ndarray] = []
    oof_xs: list[np.ndarray] = []
    oof_preds: list[np.ndarray] = []
    oof_corrs: list[np.ndarray] = []

    all_pos = np.arange(samples.n_samples, dtype=np.int64)
    for fi, test in enumerate(folds):
        if check_cancel is not None:
            check_cancel()
        if report is not None:
            report("cv", fi, n_folds)

        is_test = np.zeros(samples.n_samples, dtype=bool)
        is_test[test] = True
        train_mask = (lbl >= 0) & (~is_test)
        if gap > 0.0 and test.size > 0:
            lo = float(samples.x[test].min()) - gap
            hi = float(samples.x[test].max()) + gap
            train_mask = train_mask & ~((samples.x > lo) & (samples.x < hi))
        train = all_pos[train_mask]
        tst = test[scored_mask[test]]

        if train.size == 0 or np.unique(lbl[train]).size < 2:
            folds_skipped_few_classes += 1
            continue
        if tst.size == 0:
            folds_skipped_no_scored += 1
            continue

        folds_used += 1
        tfm = _fit_transform_on_indices(samples, col_indices, is_num, scaling, train)
        x_all = apply_transform(samples.t, samples.cats, col_indices, tfm, zc=samples.zc, t_valid=samples.t_valid)
        fitted = fit_model(method, x_all[train], lbl[train], clean, seed, n_classes)
        proba = predict_model(fitted.packed, x_all[tst])
        pred_idx, _, pred_prob = predict_labels(proba, 0.0)
        true_y = lbl[tst]

        np.add.at(cm, (true_y, pred_idx), 1)
        correct = pred_idx == true_y
        n_scored += int(tst.size)
        cov = pred_prob >= float(min_prob)
        n_covered += int(np.count_nonzero(cov))
        n_cov_ok += int(np.count_nonzero(cov & correct))

        rc: list[float] = []
        for cls in np.unique(true_y).tolist():
            cls_mask = true_y == cls
            rc.append(float(np.count_nonzero(correct & cls_mask) / np.count_nonzero(cls_mask)))
        if rc:
            per_fold.append(sum(rc) / len(rc))

        oof_cores.append(samples.core_idx[tst])
        oof_xs.append(samples.x[tst])
        oof_preds.append(pred_idx)
        oof_corrs.append(correct)

    if report is not None:
        report("cv", n_folds, n_folds)

    total = int(cm.sum())
    correct_tot = int(np.trace(cm))
    accuracy = (correct_tot / total) if total > 0 else None
    per_class: list[ClassMetric] = []
    recalls: list[float] = []
    for k in range(n_classes):
        tp = int(cm[k, k])
        row_sum = int(cm[k].sum())
        col_sum = int(cm[:, k].sum())
        prec = (tp / col_sum) if col_sum > 0 else None
        rec = (tp / row_sum) if row_sum > 0 else None
        f1 = (2.0 * prec * rec / (prec + rec)) if (prec is not None and rec is not None and (prec + rec) > 0.0) else (0.0 if row_sum > 0 or col_sum > 0 else None)
        per_class.append(ClassMetric(class_idx=k, precision=prec, recall=rec, f1=f1, n=row_sum))
        if rec is not None:
            recalls.append(rec)

    balanced_accuracy = (sum(recalls) / len(recalls)) if recalls else None
    fold_balanced_mean = (sum(per_fold) / len(per_fold)) if per_fold else None
    if len(per_fold) > 1:
        m_f = fold_balanced_mean if fold_balanced_mean is not None else 0.0
        fold_balanced_sd = math.sqrt(sum((v - m_f) ** 2 for v in per_fold) / (len(per_fold) - 1))
    else:
        fold_balanced_sd = None

    cov_share = (n_covered / n_scored) if n_scored > 0 else None
    cov_acc = (n_cov_ok / n_covered) if n_covered > 0 else None

    if oof_cores:
        core_metrics, n_eff_total, ev_recall, ev_tot, ev_rec, b_med, b_p90, b_match, b_tot = _compute_y6_metrics(
            np.concatenate(oof_cores),
            np.concatenate(oof_xs),
            np.concatenate(oof_preds),
            np.concatenate(oof_corrs),
            described_intervals,
            step,
        )
    else:
        core_metrics, n_eff_total, ev_recall, ev_tot, ev_rec, b_med, b_p90, b_match, b_tot = ((), 0.0, None, 0, 0, None, None, 0, 0)

    return CVResult(
        scheme=scheme,
        folds_total=n_folds,
        folds_used=folds_used,
        folds_skipped_few_classes=folds_skipped_few_classes,
        folds_skipped_no_scored=folds_skipped_no_scored,
        gap=gap,
        cm=cm,
        n_scored=n_scored,
        accuracy=accuracy,
        balanced_accuracy=balanced_accuracy,
        per_class=tuple(per_class),
        fold_balanced_mean=fold_balanced_mean,
        fold_balanced_sd=fold_balanced_sd,
        fold_balanced_n=len(per_fold),
        coverage_share=cov_share,
        coverage_accuracy=cov_acc,
        core_metrics=core_metrics,
        n_eff_total=n_eff_total,
        event_recall=ev_recall,
        event_total=ev_tot,
        event_recalled=ev_rec,
        boundary_error_median=b_med,
        boundary_error_p90=b_p90,
        boundary_matched=b_match,
        boundary_total=b_tot,
    )


def core_test(
    samples: SamplesResult,
    labels: np.ndarray,
    test_core: int,
    col_indices: Sequence[int],
    is_num: np.ndarray,
    scaling: str,
    method: str,
    params: dict | None,
    seed: int,
    min_prob: float,
    n_classes: int,
    *,
    held_cores: Sequence[int] = (),
    check_cancel: Callable[[], None] | None = None,
) -> CoreTestResult:
    """Leak-free classification test on one core without using its own or held cores' labels (W23)."""
    eff_method = "rf" if method == "kmeans" else method
    clean = validate_params(eff_method, METHOD_DEFAULTS["rf"] if method == "kmeans" else params)

    n = samples.n_samples
    label_idx = np.full(n, -1, dtype=np.int64)
    label_valid = np.zeros(n, dtype=bool)
    prob = np.zeros(n, dtype=np.float64)
    prob_valid = np.zeros(n, dtype=bool)

    held_set = {int(c) for c in held_cores}
    visible = np.asarray(labels, dtype=np.int64).copy()
    if held_set and n > 0:
        for h_core in held_set:
            visible[samples.core_idx == float(h_core)] = -1

    mine = np.flatnonzero(samples.core_idx == float(test_core))
    if mine.size == 0:
        return CoreTestResult(label_idx, label_valid, prob, prob_valid, "none", 0, 0, 0, eff_method)

    others = np.flatnonzero((samples.core_idx != float(test_core)) & (visible >= 0))
    n_train = 0
    if others.size > 0 and np.unique(visible[others]).size >= 2:
        scheme = "others"
        if check_cancel is not None:
            check_cancel()
        tfm = _fit_transform_on_indices(samples, col_indices, is_num, scaling, others)
        x_all = apply_transform(samples.t, samples.cats, col_indices, tfm, zc=samples.zc, t_valid=samples.t_valid)
        fitted = fit_model(eff_method, x_all[others], visible[others], clean, seed, n_classes)
        n_train = int(others.size)
        proba = predict_model(fitted.packed, x_all[mine])
        p_idx, p_ok, p_val = predict_labels(proba, min_prob)
        label_idx[mine] = p_idx
        label_valid[mine] = p_ok
        prob[mine] = p_val
        prob_valid[mine] = True
    else:
        scheme = "blocks"
        used_train = np.zeros(n, dtype=bool)
        sorted_mine = mine[np.argsort(samples.x[mine], kind="stable")]
        k_folds = min(5, int(sorted_mine.size))
        m = int(sorted_mine.size)
        for f in range(k_folds):
            if check_cancel is not None:
                check_cancel()
            test = sorted_mine[(f * m) // k_folds : ((f + 1) * m) // k_folds]
            is_test = np.zeros(n, dtype=bool)
            is_test[test] = True
            train = np.flatnonzero((visible >= 0) & (~is_test))
            if train.size == 0 or np.unique(visible[train]).size < 2:
                continue
            used_train[train] = True
            tfm = _fit_transform_on_indices(samples, col_indices, is_num, scaling, train)
            x_all = apply_transform(samples.t, samples.cats, col_indices, tfm, zc=samples.zc, t_valid=samples.t_valid)
            fitted = fit_model(eff_method, x_all[train], visible[train], clean, seed, n_classes)
            proba = predict_model(fitted.packed, x_all[test])
            p_idx, p_ok, p_val = predict_labels(proba, min_prob)
            label_idx[test] = p_idx
            label_valid[test] = p_ok
            prob[test] = p_val
            prob_valid[test] = True
        n_train = int(np.count_nonzero(used_train))

    scored_mask = (visible[mine] >= 0) & label_valid[mine]
    n_scored = int(np.count_nonzero(scored_mask))
    n_ok = int(np.count_nonzero(label_idx[mine][scored_mask] == visible[mine][scored_mask]))
    return CoreTestResult(label_idx, label_valid, prob, prob_valid, scheme, n_scored, n_ok, n_train, eff_method)
