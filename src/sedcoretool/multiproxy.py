"""Multiproxy sample preparation, interval/rule labelling, and supervised/unsupervised classifiers.

Public functions of slice (d). They wrap ``kernels/samples.py`` and ``kernels/classifiers.py`` for pandas DataFrames and
NumPy arrays without duplicating any scientific formulas.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from numbers import Real
from types import MappingProxyType

import numpy as np
import pandas as pd

from .kernels.classifiers import (
    CLASSIFIER_METHODS,
    SUPERVISED_METHODS,
    ClassMetric,
    CoreMetric,
    fit_model,
    pack_model,
    predict_labels,
    predict_model,
    unpack_and_validate_model,
    validate_params,
)
from .kernels.classifiers import (
    cross_validate as _kernel_cross_validate,
)
from .kernels.samples import (
    AXES,
    RESAMPLE_MODES,
    RULE_OPS,
    SCALING_MODES,
    CoreInput,
    IntervalSpec,
    RatioSpec,
    RuleCond,
    RuleSpec,
    SamplesResult,
    convert_axis,
)
from .kernels.samples import (
    build_samples as _kernel_build_samples,
)
from .kernels.samples import (
    label_samples as _kernel_label_samples,
)

MISSING_MODES = ("drop", "impute")
_SAMPLES_ATTR = "sedcoretool_samples"


def _choice(value, name: str, choices: Sequence[str]) -> str:
    if not isinstance(value, str):
        raise TypeError(f"{name} must be a str, not {type(value).__name__}")
    if value not in choices:
        raise ValueError(f"unknown {name} {value!r}; expected one of {', '.join(repr(c) for c in choices)}")
    return value


def _real_number(value, name: str) -> float:
    if isinstance(value, (bool, np.bool_)) or not isinstance(value, Real):
        raise TypeError(f"{name} must be a real number, not {type(value).__name__}")
    try:
        out = float(value)
    except OverflowError:
        raise ValueError(f"{name} overflows float64") from None
    if not math.isfinite(out):
        raise ValueError(f"{name} must be finite")
    return out


def _nonempty_str(value, name: str) -> str:
    if not isinstance(value, str):
        raise TypeError(f"{name} must be a str, not {type(value).__name__}")
    if not value:
        raise ValueError(f"{name} must not be empty")
    return value


def _str_tuple(values, name: str, *, unique: bool = False) -> tuple[str, ...]:
    if isinstance(values, (str, bytes, Mapping)) or not isinstance(values, Sequence):
        raise TypeError(f"{name} must be a sequence of strings, not {type(values).__name__}")
    out: list[str] = []
    seen: set[str] = set()
    for item in values:
        text = _nonempty_str(item, name)
        if unique:
            if text in seen:
                raise ValueError(f"duplicate entry {text!r} in {name}")
            seen.add(text)
        out.append(text)
    return tuple(out)


def _coerce_ratios(values) -> tuple[tuple[str, str], ...]:
    if isinstance(values, (str, bytes, Mapping)) or not isinstance(values, Sequence):
        raise TypeError(f"ratios must be a sequence, not {type(values).__name__}")
    out: list[tuple[str, str]] = []
    for item in values:
        if isinstance(item, RatioSpec):
            a, b = item.a, item.b
        elif isinstance(item, Mapping):
            if "a" not in item or "b" not in item:
                raise ValueError("each ratio mapping must contain 'a' and 'b'")
            a, b = item["a"], item["b"]
        elif isinstance(item, Sequence) and not isinstance(item, (str, bytes)):
            if len(item) != 2:
                raise ValueError("each ratio sequence must have length 2")
            a, b = item[0], item[1]
        else:
            raise TypeError(f"each ratio must be (a, b), RatioSpec, or mapping, not {type(item).__name__}")
        out.append((_nonempty_str(a, "ratio.a"), _nonempty_str(b, "ratio.b")))
    return tuple(out)


def _freeze_array(arr: np.ndarray, *, dtype=None) -> np.ndarray:
    copy = np.array(arr, dtype=dtype, copy=True)
    copy.flags.writeable = False
    return copy


def _number(cell) -> float:
    if isinstance(cell, (bool, np.bool_)) or not isinstance(cell, Real):
        return math.nan
    try:
        return float(cell)
    except OverflowError:
        return math.nan


def _series_to_pair(series: pd.Series) -> tuple[np.ndarray, np.ndarray]:
    """Convert a Series into ``(values, valid)`` matching ``formulas._column``."""
    dtype = series.dtype
    if pd.api.types.is_bool_dtype(dtype) or pd.api.types.is_complex_dtype(dtype):
        values = np.full(len(series), np.nan, dtype=np.float64)
    elif pd.api.types.is_numeric_dtype(dtype):
        values = series.to_numpy(dtype="float64", na_value=np.nan, copy=True)
    else:
        values = np.array([_number(cell) for cell in series], dtype="float64")
    valid = np.isfinite(values)
    return np.where(valid, values, 0.0), valid


@dataclass(frozen=True)
class SampleSettings:
    """Configuration for building resampled multi-core sample matrices.

    Raises ``TypeError`` for invalid argument types and ``ValueError`` for out-of-range or unknown options.
    """

    axis: str = "age"
    step: float = 0.5
    features: tuple[str, ...] = ()
    ratios: tuple[tuple[str, str], ...] = ()
    logs: tuple[str, ...] = ()
    scaling: str = "global"
    missing: str = "drop"
    resample: str = "interpolate"
    max_gap: float | None = None

    def __post_init__(self):
        axis = _choice(self.axis, "axis", AXES)
        step = _real_number(self.step, "step")
        if step <= 0.0:
            raise ValueError("step must be > 0")
        features = _str_tuple(self.features, "features", unique=True)
        ratios = _coerce_ratios(self.ratios)
        logs = _str_tuple(self.logs, "logs", unique=False)
        scaling = _choice(self.scaling, "scaling", SCALING_MODES)
        missing = _choice(self.missing, "missing", MISSING_MODES)
        resample = _choice(self.resample, "resample", RESAMPLE_MODES)
        if self.max_gap is None:
            max_gap = None
        else:
            max_gap = _real_number(self.max_gap, "max_gap")
            if max_gap < 0.0:
                raise ValueError("max_gap must be >= 0")

        for name, val in (
            ("axis", axis),
            ("step", step),
            ("features", features),
            ("ratios", ratios),
            ("logs", logs),
            ("scaling", scaling),
            ("missing", missing),
            ("resample", resample),
            ("max_gap", max_gap),
        ):
            object.__setattr__(self, name, val)


def _to_core_input(df: pd.DataFrame, features: Sequence[str], ratios: Sequence[tuple[str, str]]) -> CoreInput:
    """Convert one core DataFrame into a ``CoreInput`` with depth, age, and referenced proxy series."""
    depth = _series_to_pair(df["depth"]) if "depth" in df.columns else None
    age = _series_to_pair(df["age"]) if "age" in df.columns else None
    ratio_names = {f"{a}/{b}" for a, b in ratios}
    needed: set[str] = set()
    for name in features:
        if name not in ratio_names:
            needed.add(name)
    for a, b in ratios:
        needed.add(a)
        needed.add(b)
    proxies = {col: _series_to_pair(df[col]) for col in needed if col in df.columns}
    return CoreInput(depth=depth, age=age, proxies=proxies)


def _parse_layers(layers) -> tuple[list[tuple[str, tuple[str, ...]]], dict[str, int], dict[tuple[str, str], int]]:
    """Parse layer definitions into ``(parsed_layers, layer_index, cat_index)``."""
    if layers is None:
        return [], {}, {}

    parsed: list[tuple[str, tuple[str, ...]]] = []
    layer_index: dict[str, int] = {}
    cat_index: dict[tuple[str, str], int] = {}

    if isinstance(layers, Mapping):
        items = list(layers.items())
    elif isinstance(layers, Sequence) and not isinstance(layers, (str, bytes)):
        items = []
        for entry in layers:
            if not isinstance(entry, Mapping):
                raise TypeError(f"each layer entry must be a mapping, not {type(entry).__name__}")
            if "name" not in entry or "categories" not in entry:
                raise ValueError("each layer mapping must contain 'name' and 'categories'")
            items.append((entry["name"], entry["categories"]))
    else:
        raise TypeError(f"layers must be a mapping or sequence of mappings, not {type(layers).__name__}")

    for raw_name, raw_cats in items:
        layer_name = _nonempty_str(raw_name, "layer name")
        if layer_name in layer_index:
            raise ValueError(f"duplicate layer {layer_name!r}")
        cats = _str_tuple(raw_cats, f"categories for layer {layer_name!r}", unique=True)
        idx = len(parsed)
        parsed.append((layer_name, cats))
        layer_index[layer_name] = idx
        for c_idx, cat_name in enumerate(cats):
            cat_index[(layer_name, cat_name)] = c_idx

    return parsed, layer_index, cat_index


def _iter_interval_records(intervals) -> list[dict]:
    if intervals is None:
        return []
    if isinstance(intervals, pd.DataFrame):
        if len(intervals) == 0:
            return []
        return intervals.to_dict("records")
    if isinstance(intervals, (str, bytes, Mapping)) or not isinstance(intervals, Sequence):
        raise TypeError(f"intervals must be a DataFrame or sequence of mappings, not {type(intervals).__name__}")
    out: list[dict] = []
    for item in intervals:
        if not isinstance(item, Mapping):
            raise TypeError(f"each interval must be a mapping, not {type(item).__name__}")
        out.append(dict(item))
    return out


def _interval_field(rec: Mapping, key_a: str, key_b: str | None = None):
    if key_a in rec:
        return rec[key_a]
    if key_b is not None and key_b in rec:
        return rec[key_b]
    names = f"{key_a!r}" if key_b is None else f"{key_a!r} or {key_b!r}"
    raise ValueError(f"interval is missing required field {names}")


def _parse_intervals(
    intervals,
    core_index: Mapping[str, int],
    layer_index: Mapping[str, int],
    cat_index: Mapping[tuple[str, str], int],
    default_axis: str,
) -> list[IntervalSpec]:
    """Parse intervals from a DataFrame or sequence of dicts into ``IntervalSpec`` items."""
    records = _iter_interval_records(intervals)
    out: list[IntervalSpec] = []
    for rec in records:
        core_name = _nonempty_str(_interval_field(rec, "core"), "interval.core")
        if core_name not in core_index:
            raise ValueError(f"unknown core {core_name!r} in intervals")
        layer_name = _nonempty_str(_interval_field(rec, "layer"), "interval.layer")
        if layer_name not in layer_index:
            continue
        cat_name = _nonempty_str(_interval_field(rec, "cat", "category"), "interval.cat")
        if (layer_name, cat_name) not in cat_index:
            raise ValueError(f"unknown category {cat_name!r} for layer {layer_name!r}")

        raw_axis = rec.get("axis")
        if raw_axis is None or (isinstance(raw_axis, float) and math.isnan(raw_axis)):
            axis_str = default_axis
        else:
            axis_str = _choice(raw_axis, "interval.axis", AXES)

        start = _real_number(_interval_field(rec, "start", "from"), "interval.start")
        end = _real_number(_interval_field(rec, "end", "to"), "interval.end")
        if start >= end:
            raise ValueError("interval start must be less than end")

        out.append(
            IntervalSpec(
                core=core_index[core_name],
                layer=layer_index[layer_name],
                cat=cat_index[(layer_name, cat_name)],
                axis=0 if axis_str == "depth" else 1,
                start=start,
                end=end,
            )
        )
    return out


def build_samples(
    cores: Mapping[str, pd.DataFrame],
    settings: SampleSettings,
    *,
    intervals=None,
    layers=None,
) -> pd.DataFrame:
    """Resample multi-core records onto a regular depth or age grid and attach feature/category columns.

    Metadata for downstream ``label_samples`` and ``cross_validate`` is stored in ``df.attrs['sedcoretool_samples']``.
    """
    if not isinstance(cores, Mapping):
        raise TypeError(f"cores must be a mapping of core name to DataFrame, not {type(cores).__name__}")
    if not isinstance(settings, SampleSettings):
        raise TypeError(f"settings must be a SampleSettings, not {type(settings).__name__}")

    core_names_list: list[str] = []
    core_inputs_list: list[CoreInput] = []
    for raw_name, df in cores.items():
        name = _nonempty_str(raw_name, "core name")
        if not isinstance(df, pd.DataFrame):
            raise TypeError(f"cores[{name!r}] must be a pandas DataFrame, not {type(df).__name__}")
        col_names = list(df.columns)
        for col in col_names:
            if not isinstance(col, str):
                raise TypeError(f"column names of core {name!r} must be str; {col!r} is not")
        if len(set(col_names)) != len(col_names):
            raise ValueError(f"core {name!r} has duplicate column names")
        core_names_list.append(name)
        core_inputs_list.append(_to_core_input(df, settings.features, settings.ratios))

    core_names = tuple(core_names_list)
    core_inputs = tuple(core_inputs_list)
    core_index = {name: i for i, name in enumerate(core_names)}

    parsed_layers, layer_index, cat_index = _parse_layers(layers)
    layer_names = tuple(name for name, _ in parsed_layers)
    layer_cats = {name: cats for name, cats in parsed_layers}
    feature_layer_cats = tuple(len(cats) for _, cats in parsed_layers)
    feature_layer_map = {i: i for i in range(len(parsed_layers))}

    iv_specs = _parse_intervals(intervals, core_index, layer_index, cat_index, settings.axis)
    res = _kernel_build_samples(
        core_inputs,
        axis=settings.axis,
        step=settings.step,
        features=settings.features,
        ratios=[RatioSpec(a, b) for a, b in settings.ratios],
        logs=settings.logs,
        scaling=settings.scaling,
        missing="mean" if settings.missing == "impute" else "drop",
        resample=settings.resample,
        max_gap=settings.max_gap,
        feature_layer_cats=feature_layer_cats,
        feature_layer_map=feature_layer_map,
        intervals=iv_specs,
    )
    res.freeze()

    n = res.n_samples
    data: dict[str, object] = {
        "core": [core_names[int(idx)] for idx in res.core_idx] if n > 0 else pd.Series([], dtype=object),
        "x": res.x.copy(),
        "depth": np.where(res.depth_valid, res.depth, np.nan),
        "age": np.where(res.age_valid, res.age, np.nan),
    }

    for j, name in enumerate(settings.features):
        data[f"raw:{name}"] = np.where(res.raw_valid[j], res.raw[j], np.nan)
        data[f"t:{name}"] = np.where(res.t_valid[j], res.t[j], np.nan)
        data[f"zc:{name}"] = np.where(res.t_valid[j], res.zc[j], np.nan)
        data[f"f:{name}"] = res.f[j].copy()

    cat_col_names: list[str] = []
    cat_pos = 0
    for layer_name, cats in parsed_layers:
        for cat_name in cats:
            col_name = f"{layer_name}: {cat_name}"
            cat_col_names.append(col_name)
            data[col_name] = res.cats[cat_pos].copy()
            cat_pos += 1

    out = pd.DataFrame(data)
    feature_names = tuple(settings.features) + tuple(cat_col_names)
    f_cols = tuple(f"f:{name}" for name in settings.features) + tuple(cat_col_names)
    is_num = _freeze_array(
        np.array([True] * len(settings.features) + [False] * len(cat_col_names), dtype=bool),
        dtype=bool,
    )
    out.attrs[_SAMPLES_ATTR] = {
        "cores": core_inputs,
        "core_names": core_names,
        "settings": settings,
        "feature_names": feature_names,
        "layer_names": layer_names,
        "layer_cats": dict(layer_cats),
        "result": res,
        "feature_columns": f_cols,
        "is_num": is_num,
    }
    return out


def _require_samples_meta(samples: pd.DataFrame) -> Mapping:
    if not isinstance(samples, pd.DataFrame):
        raise TypeError(f"samples must be a pandas DataFrame, not {type(samples).__name__}")
    meta = samples.attrs.get(_SAMPLES_ATTR)
    if not isinstance(meta, Mapping) or not isinstance(meta.get("result"), SamplesResult):
        raise ValueError("samples must be created by build_samples")
    if len(samples) != meta["result"].n_samples:
        raise ValueError("samples rows do not match build_samples metadata")
    return meta


def _parse_rules_for_layer(rules, layer: str) -> list[tuple[str, bool, tuple[RuleCond, ...]]]:
    if rules is None:
        return []
    if isinstance(rules, (str, bytes, Mapping)) or not isinstance(rules, Sequence):
        raise TypeError(f"rules must be a sequence of mappings, not {type(rules).__name__}")
    parsed: list[tuple[str, bool, tuple[RuleCond, ...]]] = []
    for item in rules:
        if not isinstance(item, Mapping):
            raise TypeError(f"each rule must be a mapping, not {type(item).__name__}")
        if "layer" in item and item["layer"] is not None:
            r_layer = _nonempty_str(item["layer"], "rule.layer")
            if r_layer != layer:
                continue
        cat_name = _nonempty_str(_interval_field(item, "cat", "category"), "rule.cat")
        enabled = item.get("enabled", True)
        if type(enabled) is not bool:
            raise TypeError("rule.enabled must be True or False")
        raw_conds = item.get("conds")
        if raw_conds is None or isinstance(raw_conds, (str, bytes, Mapping)) or not isinstance(raw_conds, Sequence):
            raise TypeError("rule.conds must be a sequence of conditions")
        conds: list[RuleCond] = []
        for cond in raw_conds:
            if isinstance(cond, RuleCond):
                feat = _nonempty_str(cond.feature, "rule.cond.feature")
                op = _choice(cond.op, "rule.cond.op", RULE_OPS)
                val = _real_number(cond.value, "rule.cond.value")
                conds.append(RuleCond(feat, op, val))
            elif isinstance(cond, Mapping):
                if "feature" not in cond or "op" not in cond or "value" not in cond:
                    raise ValueError("each rule condition mapping must contain 'feature', 'op', and 'value'")
                feat = _nonempty_str(cond["feature"], "rule.cond.feature")
                op = _choice(cond["op"], "rule.cond.op", RULE_OPS)
                val = _real_number(cond["value"], "rule.cond.value")
                conds.append(RuleCond(feat, op, val))
            else:
                raise TypeError(f"each rule condition must be a RuleCond or mapping, not {type(cond).__name__}")
        parsed.append((cat_name, enabled, tuple(conds)))
    return parsed


def label_samples(
    samples: pd.DataFrame,
    *,
    intervals=(),
    rules=(),
    layer: str,
    categories: Sequence[str] | None = None,
    use_rules: bool = True,
) -> pd.DataFrame:
    """Assign interval and rule labels to samples for a target ``layer``.

    Returns a DataFrame aligned to ``samples.index`` with columns ``label``, ``source``, ``interval_label``,
    and ``rule_label``, and stores ``missing_var_counts`` in ``out.attrs['missing_var_counts']``.
    """
    meta = _require_samples_meta(samples)
    layer = _nonempty_str(layer, "layer")
    if type(use_rules) is not bool:
        raise TypeError("use_rules must be True or False")

    core_index = {name: i for i, name in enumerate(meta["core_names"])}
    default_axis = meta["settings"].axis

    raw_iv_records = _iter_interval_records(intervals)
    filtered_ivs: list[tuple[int, str, int, float, float]] = []
    for rec in raw_iv_records:
        iv_layer = _nonempty_str(_interval_field(rec, "layer"), "interval.layer")
        if iv_layer != layer:
            continue
        core_name = _nonempty_str(_interval_field(rec, "core"), "interval.core")
        if core_name not in core_index:
            raise ValueError(f"unknown core {core_name!r} in intervals")
        cat_name = _nonempty_str(_interval_field(rec, "cat", "category"), "interval.cat")
        raw_axis = rec.get("axis")
        if raw_axis is None or (isinstance(raw_axis, float) and math.isnan(raw_axis)):
            axis_str = default_axis
        else:
            axis_str = _choice(raw_axis, "interval.axis", AXES)
        start = _real_number(_interval_field(rec, "start", "from"), "interval.start")
        end = _real_number(_interval_field(rec, "end", "to"), "interval.end")
        if start >= end:
            raise ValueError("interval start must be less than end")
        filtered_ivs.append((core_index[core_name], cat_name, 0 if axis_str == "depth" else 1, start, end))

    parsed_rules = _parse_rules_for_layer(rules, layer)

    if categories is not None:
        cats = _str_tuple(categories, "categories", unique=True)
    elif layer in meta["layer_cats"]:
        cats = meta["layer_cats"][layer]
    else:
        inferred: list[str] = []
        seen: set[str] = set()
        for _, cat_name, _, _, _ in filtered_ivs:
            if cat_name not in seen:
                seen.add(cat_name)
                inferred.append(cat_name)
        for cat_name, _, _ in parsed_rules:
            if cat_name not in seen:
                seen.add(cat_name)
                inferred.append(cat_name)
        cats = tuple(inferred)

    cat_to_idx = {name: i for i, name in enumerate(cats)}
    iv_specs: list[IntervalSpec] = []
    for c_idx, cat_name, ax_code, start, end in filtered_ivs:
        if cat_name not in cat_to_idx:
            raise ValueError(f"unknown category {cat_name!r} for layer {layer!r}")
        iv_specs.append(IntervalSpec(core=c_idx, layer=0, cat=cat_to_idx[cat_name], axis=ax_code, start=start, end=end))

    rule_specs: list[RuleSpec] = []
    for cat_name, enabled, conds in parsed_rules:
        if cat_name not in cat_to_idx:
            raise ValueError(f"unknown category {cat_name!r} for layer {layer!r}")
        rule_specs.append(RuleSpec(layer=0, cat=cat_to_idx[cat_name], enabled=enabled, conds=conds))

    values, valid_bool, missing_var_counts = _kernel_label_samples(
        meta["result"],
        cores=meta["cores"],
        axis=default_axis,
        target_layers=[0],
        feature_names=meta["feature_names"],
        intervals=iv_specs,
        rules=rule_specs,
    )

    iv_vals = values[0]
    iv_ok = valid_bool[0]
    rule_vals = values[1]
    rule_ok = valid_bool[1]
    n = len(samples)

    interval_labels = [cats[int(iv_vals[i])] if iv_ok[i] else None for i in range(n)]
    rule_labels = [cats[int(rule_vals[i])] if rule_ok[i] else None for i in range(n)]
    combined: list[str | None] = []
    sources: list[str | None] = []
    for i in range(n):
        if iv_ok[i]:
            combined.append(interval_labels[i])
            sources.append("interval")
        elif use_rules and rule_ok[i]:
            combined.append(rule_labels[i])
            sources.append("rule")
        else:
            combined.append(None)
            sources.append(None)

    out = pd.DataFrame(
        {
            "label": combined,
            "source": sources,
            "interval_label": interval_labels,
            "rule_label": rule_labels,
        },
        index=samples.index,
    )
    out.attrs["missing_var_counts"] = list(missing_var_counts)
    return out


@dataclass(frozen=True)
class Classifier:
    """Configuration of a multiproxy classifier or clustering estimator.

    Raises ``TypeError`` for invalid field types and ``ValueError`` for unknown methods or invalid hyperparameters.
    """

    method: str = "rf"
    params: Mapping[str, object] = field(default_factory=dict)
    seed: int = 42

    def __post_init__(self):
        method = _choice(self.method, "method", CLASSIFIER_METHODS)
        if self.params is None:
            raw_params = {}
        elif isinstance(self.params, Mapping):
            raw_params = dict(self.params)
        else:
            raise TypeError(f"params must be a mapping, not {type(self.params).__name__}")
        cleaned = validate_params(method, raw_params)
        if type(self.seed) is not int:
            raise TypeError(f"seed must be an int, not {type(self.seed).__name__}")

        object.__setattr__(self, "method", method)
        object.__setattr__(self, "params", MappingProxyType(cleaned))


@dataclass(frozen=True, eq=False)
class Model:
    """Fitted classifier stored as validated read-only numeric parameter tables."""

    method: str
    classes: tuple[str, ...]
    feature_names: tuple[str, ...]
    meta: Mapping[str, object]
    columns: tuple[str, ...]
    values: np.ndarray
    valid: np.ndarray
    importance: np.ndarray | None
    n_train: int
    mlp_sizes: tuple[int, ...] | None = None
    mlp_epochs: int | None = None

    def __post_init__(self):
        object.__setattr__(self, "classes", tuple(self.classes))
        object.__setattr__(self, "feature_names", tuple(self.feature_names))
        object.__setattr__(self, "meta", MappingProxyType(dict(self.meta)))
        object.__setattr__(self, "columns", tuple(self.columns))
        object.__setattr__(self, "values", _freeze_array(self.values, dtype=np.float64))
        object.__setattr__(self, "valid", _freeze_array(self.valid, dtype=np.uint8))
        if self.importance is not None:
            object.__setattr__(self, "importance", _freeze_array(self.importance, dtype=np.float64))
        if self.mlp_sizes is not None:
            object.__setattr__(self, "mlp_sizes", tuple(int(s) for s in self.mlp_sizes))


def _extract_features(X, expected_names: tuple[str, ...] | None = None) -> tuple[np.ndarray, tuple[str, ...], pd.Index | None]:
    if isinstance(X, pd.DataFrame):
        cols = list(X.columns)
        for col in cols:
            if not isinstance(col, str):
                raise TypeError(f"feature column names must be str; {col!r} is not")
        if len(set(cols)) != len(cols):
            raise ValueError("DataFrame has duplicate column names")

        if expected_names is not None:
            if all(name in X.columns for name in expected_names):
                frame = X[list(expected_names)]
                feat_names = tuple(expected_names)
            elif X.shape[1] == len(expected_names):
                frame = X
                feat_names = tuple(expected_names)
            else:
                raise ValueError(f"expected {len(expected_names)} features ({expected_names}), got {X.shape[1]} columns")
        else:
            frame = X
            feat_names = tuple(cols)

        arr = np.empty((len(frame), len(feat_names)), dtype=np.float64)
        for j in range(len(feat_names)):
            series = frame.iloc[:, j]
            dtype = series.dtype
            if pd.api.types.is_bool_dtype(dtype) or pd.api.types.is_complex_dtype(dtype):
                raise TypeError(f"feature column {feat_names[j]!r} must be real numeric, not {dtype}")
            if pd.api.types.is_numeric_dtype(dtype):
                col_vals = series.to_numpy(dtype="float64", na_value=np.nan, copy=True)
            else:
                converted = []
                for cell in series:
                    if isinstance(cell, (bool, np.bool_)):
                        raise TypeError(f"feature column {feat_names[j]!r} must not contain booleans")
                    if cell is None or (isinstance(cell, float) and math.isnan(cell)):
                        converted.append(math.nan)
                    elif isinstance(cell, Real):
                        converted.append(float(cell))
                    else:
                        raise TypeError(f"feature column {feat_names[j]!r} must contain real numbers")
                col_vals = np.asarray(converted, dtype=np.float64)
            if not np.all(np.isfinite(col_vals)):
                raise ValueError(f"feature column {feat_names[j]!r} must hold finite numbers only")
            arr[:, j] = col_vals
        return arr, feat_names, frame.index

    if isinstance(X, (str, bytes, Mapping)):
        raise TypeError(f"X must be a DataFrame or 2-D array-like, not {type(X).__name__}")
    raw_arr = np.asarray(X)
    if raw_arr.dtype == bool or np.issubdtype(raw_arr.dtype, np.complexfloating):
        raise TypeError("X must contain real numbers")
    if raw_arr.dtype == object:
        if any(isinstance(v, (bool, np.bool_)) for v in raw_arr.flat):
            raise TypeError("X must not contain booleans")
    try:
        arr = np.asarray(raw_arr, dtype=np.float64)
    except (TypeError, ValueError):
        raise TypeError("X must be a 2-D array of real numbers") from None
    if arr.ndim != 2:
        raise ValueError(f"X must be 2-dimensional, got {arr.ndim} dimensions")
    if not np.all(np.isfinite(arr)):
        raise ValueError("X must hold finite numbers only")
    if expected_names is not None:
        if arr.shape[1] != len(expected_names):
            raise ValueError(f"expected {len(expected_names)} features, got {arr.shape[1]}")
        feat_names = tuple(expected_names)
    else:
        feat_names = tuple(f"x{j}" for j in range(arr.shape[1]))
    return arr, feat_names, None


def _coerce_supervised_labels(y, n_samples: int, classes: Sequence[str] | None) -> tuple[np.ndarray, tuple[str, ...]]:
    if y is None:
        raise ValueError("y is required for supervised classifiers")
    if isinstance(y, (str, bytes, Mapping, pd.DataFrame)):
        raise TypeError(f"y must be a 1-D sequence of class labels, not {type(y).__name__}")
    if isinstance(y, pd.Series):
        items = y.tolist()
    else:
        y_arr = np.asarray(y, dtype=object)
        if y_arr.ndim != 1:
            raise ValueError(f"y must be 1-dimensional, got {y_arr.ndim} dimensions")
        items = y_arr.tolist()
    if len(items) != n_samples:
        raise ValueError(f"y length ({len(items)}) must match X rows ({n_samples})")

    labels_str: list[str] = []
    for val in items:
        if val is None or (isinstance(val, float) and math.isnan(val)) or pd.isna(val):
            raise ValueError("y must not contain missing values")
        labels_str.append(val if isinstance(val, str) else str(val))

    if classes is not None:
        class_names = _str_tuple(classes, "classes", unique=True)
    else:
        class_names = tuple(dict.fromkeys(labels_str))

    if len(class_names) < 2:
        raise ValueError("at least 2 distinct classes are required")

    class_to_idx = {name: i for i, name in enumerate(class_names)}
    indices = np.empty(n_samples, dtype=np.int64)
    for i, lbl in enumerate(labels_str):
        if lbl not in class_to_idx:
            raise ValueError(f"unknown label {lbl!r} not in classes")
        indices[i] = class_to_idx[lbl]
    if np.unique(indices).size < 2:
        raise ValueError("at least 2 distinct classes must be present in y")
    return indices, class_names


def fit(classifier: Classifier, X, y=None, *, classes: Sequence[str] | None = None) -> Model:
    """Fit ``classifier`` on feature matrix ``X`` (and targets ``y`` for supervised methods)."""
    if not isinstance(classifier, Classifier):
        raise TypeError(f"classifier must be a Classifier, not {type(classifier).__name__}")
    x_arr, feat_names, _ = _extract_features(X)
    if x_arr.shape[0] < 1 or x_arr.shape[1] < 1:
        raise ValueError("X must have at least one row and one column")

    if classifier.method == "kmeans":
        n_classes = int(classifier.params["k"])
        fitted = fit_model(classifier.method, x_arr, None, dict(classifier.params), classifier.seed, n_classes)
        packed = pack_model(fitted)
        class_names = tuple(f"cluster_{i}" for i in range(packed.meta["n_classes"]))
    else:
        y_idx, class_names = _coerce_supervised_labels(y, x_arr.shape[0], classes)
        fitted = fit_model(classifier.method, x_arr, y_idx, dict(classifier.params), classifier.seed, len(class_names))
        packed = pack_model(fitted)

    return Model(
        method=classifier.method,
        classes=class_names,
        feature_names=feat_names,
        meta=packed.meta,
        columns=packed.columns,
        values=packed.values,
        valid=packed.valid,
        importance=packed.importance,
        n_train=int(x_arr.shape[0]),
        mlp_sizes=fitted.mlp_sizes,
        mlp_epochs=fitted.mlp_epochs,
    )


def predict(model: Model, X, *, min_prob: float = 0.0) -> pd.DataFrame:
    """Predict class labels and probabilities on ``X`` using ``model``."""
    if not isinstance(model, Model):
        raise TypeError(f"model must be a Model, not {type(model).__name__}")
    min_p = _real_number(min_prob, "min_prob")
    if min_p < 0.0 or min_p > 1.0:
        raise ValueError("min_prob must be between 0.0 and 1.0")

    x_arr, _, index = _extract_features(X, expected_names=model.feature_names)
    unpacked = unpack_and_validate_model(dict(model.meta), model.columns, model.values, model.valid)
    proba = predict_model(unpacked, x_arr)
    best_idx, valid, best_prob = predict_labels(proba, min_p)

    pred_labels = [model.classes[int(idx)] if ok else None for idx, ok in zip(best_idx, valid)]
    data: dict[str, object] = {
        "label": pred_labels,
        "probability": best_prob,
    }
    for k, cls in enumerate(model.classes):
        data[f"prob:{cls}"] = proba[:, k]
    return pd.DataFrame(data, index=index)


@dataclass(frozen=True, eq=False)
class CrossValidation:
    """Leak-free cross-validation results, confusion matrix, and Y6 event/boundary metrics."""

    scheme: str
    classes: tuple[str, ...]
    confusion: np.ndarray
    per_class: tuple[ClassMetric, ...]
    core_metrics: tuple[CoreMetric, ...]
    n_eff_total: float
    event_recall: float | None
    event_total: int
    event_recalled: int
    boundary_error_median: float | None
    boundary_error_p90: float | None
    boundary_matched: int
    boundary_total: int
    folds_total: int
    folds_used: int
    folds_skipped_few_classes: int
    folds_skipped_no_scored: int
    gap: float
    n_scored: int
    accuracy: float | None
    balanced_accuracy: float | None
    fold_balanced_mean: float | None
    fold_balanced_sd: float | None
    fold_balanced_n: int
    coverage_share: float | None
    coverage_accuracy: float | None

    def __post_init__(self):
        object.__setattr__(self, "classes", tuple(self.classes))
        object.__setattr__(self, "confusion", _freeze_array(self.confusion, dtype=np.int64))
        object.__setattr__(self, "per_class", tuple(self.per_class))
        object.__setattr__(self, "core_metrics", tuple(self.core_metrics))


def _convert_described_intervals(
    intervals: Sequence[IntervalSpec],
    cores: Sequence[CoreInput],
    axis: str,
) -> list[tuple[int, int, float, float]]:
    if not intervals:
        return []
    target_code = 1 if axis == "age" else 0
    by_core: dict[int, list[IntervalSpec]] = {}
    for iv in intervals:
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


def cross_validate(
    classifier: Classifier,
    samples: pd.DataFrame,
    labels: pd.DataFrame,
    *,
    feature_columns: Sequence[str] | None = None,
    scaling: str | None = None,
    min_prob: float = 0.0,
    step: float | None = None,
    intervals=(),
    layer: str | None = None,
    classes: Sequence[str] | None = None,
) -> CrossValidation:
    """Run leak-free LOCO or blocked-5-fold cross-validation on ``samples`` and ``labels``."""
    if not isinstance(classifier, Classifier):
        raise TypeError(f"classifier must be a Classifier, not {type(classifier).__name__}")
    if classifier.method not in SUPERVISED_METHODS:
        raise ValueError(f"cross_validate requires a supervised method, not {classifier.method!r}")

    meta = _require_samples_meta(samples)
    res: SamplesResult = meta["result"]
    settings: SampleSettings = meta["settings"]

    if not isinstance(labels, pd.DataFrame):
        raise TypeError(f"labels must be a pandas DataFrame, not {type(labels).__name__}")
    if "label" not in labels.columns or "source" not in labels.columns:
        raise ValueError("labels must contain 'label' and 'source' columns")
    if len(labels) != len(samples):
        raise ValueError(f"labels length ({len(labels)}) must match samples length ({len(samples)})")

    min_p = _real_number(min_prob, "min_prob")
    if min_p < 0.0 or min_p > 1.0:
        raise ValueError("min_prob must be between 0.0 and 1.0")

    eff_scaling = settings.scaling if scaling is None else _choice(scaling, "scaling", SCALING_MODES)
    if step is None:
        eff_step = settings.step
    else:
        eff_step = _real_number(step, "step")
        if eff_step <= 0.0:
            raise ValueError("step must be > 0")

    if layer is not None:
        layer = _nonempty_str(layer, "layer")

    all_feat_names: tuple[str, ...] = meta["feature_names"]
    all_feat_cols: tuple[str, ...] = meta["feature_columns"]
    f_count = len(settings.features)

    if feature_columns is None:
        col_indices = list(range(len(all_feat_names)))
    else:
        req_cols = _str_tuple(feature_columns, "feature_columns", unique=True)
        if not req_cols:
            raise ValueError("feature_columns must not be empty")
        name_to_idx: dict[str, int] = {}
        for idx, name in enumerate(all_feat_names):
            if name not in name_to_idx:
                name_to_idx[name] = idx
        col_to_idx: dict[str, int] = {}
        for idx, name in enumerate(all_feat_cols):
            if name not in col_to_idx:
                col_to_idx[name] = idx
        col_indices = []
        for col in req_cols:
            if col in name_to_idx:
                col_indices.append(name_to_idx[col])
            elif col in col_to_idx:
                col_indices.append(col_to_idx[col])
            else:
                raise ValueError(f"unknown feature column {col!r}")

    if not col_indices:
        raise ValueError("at least one feature column is required for cross_validate")
    is_num = np.array([idx < f_count for idx in col_indices], dtype=bool)

    raw_lbls = labels["label"].tolist()
    if classes is not None:
        class_names = _str_tuple(classes, "classes", unique=True)
    else:
        inferred: list[str] = []
        seen_cls: set[str] = set()
        for v in raw_lbls:
            if v is None or (isinstance(v, float) and math.isnan(v)) or pd.isna(v):
                continue
            s_val = v if isinstance(v, str) else str(v)
            if s_val not in seen_cls:
                seen_cls.add(s_val)
                inferred.append(s_val)
        class_names = tuple(inferred)

    if len(class_names) < 2:
        raise ValueError("at least 2 distinct classes are required for cross_validate")

    class_to_idx = {name: i for i, name in enumerate(class_names)}
    y_arr = np.full(len(raw_lbls), -1, dtype=np.int64)
    for i, v in enumerate(raw_lbls):
        if v is None or (isinstance(v, float) and math.isnan(v)) or pd.isna(v):
            continue
        s_val = v if isinstance(v, str) else str(v)
        if s_val not in class_to_idx:
            raise ValueError(f"unknown label {s_val!r} not in classes")
        y_arr[i] = class_to_idx[s_val]

    is_scored = (labels["source"] == "interval").to_numpy(dtype=bool, na_value=False)

    core_index = {name: i for i, name in enumerate(meta["core_names"])}
    iv_specs: list[IntervalSpec] = []
    for rec in _iter_interval_records(intervals):
        iv_layer = _nonempty_str(_interval_field(rec, "layer"), "interval.layer")
        if layer is not None and iv_layer != layer:
            continue
        core_name = _nonempty_str(_interval_field(rec, "core"), "interval.core")
        if core_name not in core_index:
            raise ValueError(f"unknown core {core_name!r} in intervals")
        cat_name = _nonempty_str(_interval_field(rec, "cat", "category"), "interval.cat")
        if cat_name not in class_to_idx:
            raise ValueError(f"unknown category {cat_name!r} in intervals")
        raw_axis = rec.get("axis")
        if raw_axis is None or (isinstance(raw_axis, float) and math.isnan(raw_axis)):
            axis_str = settings.axis
        else:
            axis_str = _choice(raw_axis, "interval.axis", AXES)
        start = _real_number(_interval_field(rec, "start", "from"), "interval.start")
        end = _real_number(_interval_field(rec, "end", "to"), "interval.end")
        if start >= end:
            raise ValueError("interval start must be less than end")
        iv_specs.append(
            IntervalSpec(
                core=core_index[core_name],
                layer=0,
                cat=class_to_idx[cat_name],
                axis=0 if axis_str == "depth" else 1,
                start=start,
                end=end,
            )
        )

    described = _convert_described_intervals(iv_specs, meta["cores"], settings.axis)
    cv = _kernel_cross_validate(
        res,
        y_arr,
        is_scored,
        col_indices,
        is_num,
        eff_scaling,
        classifier.method,
        dict(classifier.params),
        classifier.seed,
        min_p,
        len(class_names),
        eff_step,
        described,
    )

    return CrossValidation(
        scheme=cv.scheme,
        classes=class_names,
        confusion=cv.cm,
        per_class=cv.per_class,
        core_metrics=cv.core_metrics,
        n_eff_total=cv.n_eff_total,
        event_recall=cv.event_recall,
        event_total=cv.event_total,
        event_recalled=cv.event_recalled,
        boundary_error_median=cv.boundary_error_median,
        boundary_error_p90=cv.boundary_error_p90,
        boundary_matched=cv.boundary_matched,
        boundary_total=cv.boundary_total,
        folds_total=cv.folds_total,
        folds_used=cv.folds_used,
        folds_skipped_few_classes=cv.folds_skipped_few_classes,
        folds_skipped_no_scored=cv.folds_skipped_no_scored,
        gap=cv.gap,
        n_scored=cv.n_scored,
        accuracy=cv.accuracy,
        balanced_accuracy=cv.balanced_accuracy,
        fold_balanced_mean=cv.fold_balanced_mean,
        fold_balanced_sd=cv.fold_balanced_sd,
        fold_balanced_n=cv.fold_balanced_n,
        coverage_share=cv.coverage_share,
        coverage_accuracy=cv.coverage_accuracy,
    )
