"""Tests for the public Python API modules of slice (d): ``multiproxy``, ``maps``, and ``fits``."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import sedcoretool
from sedcoretool import fits, maps, multiproxy
from sedcoretool.kernels.maps import INTERP_METHODS
from sedcoretool.kernels.samples import RatioSpec
from sedcoretool.multiproxy import (
    Classifier,
    CrossValidation,
    Model,
    SampleSettings,
    build_samples,
    cross_validate,
    fit,
    label_samples,
    predict,
)

DEMO_DIR = Path(__file__).resolve().parents[1] / "examples" / "geochem_demo"

EXPECTED_PUBLIC_ALL = [
    "mask_from_unet",
    "BI_TAYLOR_GOLDRING",
    "II_DROSER_BOTTJER",
    "IndexScheme",
    "CoreSection",
    "analyze_image",
    "analyze_mask",
    "load_image",
    "load_mask",
    "mask_from_palette",
    "mask_from_threshold",
    "__version__",
]


def _load_demo_cores(limit: int | None = None) -> tuple[dict[str, pd.DataFrame], pd.DataFrame]:
    cores: dict[str, pd.DataFrame] = {}
    core_files = sorted((DEMO_DIR / "cores").glob("DEMO-*.csv"))
    if limit is not None:
        core_files = core_files[:limit]
    for path in core_files:
        df = pd.read_csv(path).rename(columns={"depth_m": "depth", "age_ka": "age"})
        cores[path.stem] = df

    raw_iv = pd.read_csv(DEMO_DIR / "intervals.csv")
    rows: list[dict] = []
    for _, row in raw_iv.iterrows():
        core = row["core"]
        if core not in cores:
            continue
        if isinstance(row["Litologia"], str) and row["Litologia"]:
            rows.append(
                {
                    "core": core,
                    "layer": "Litologia",
                    "cat": row["Litologia"],
                    "axis": "depth",
                    "from": float(row["top_m"]),
                    "to": float(row["bottom_m"]),
                }
            )
        if isinstance(row["Turbidita"], str) and row["Turbidita"]:
            rows.append(
                {
                    "core": core,
                    "layer": "Turbidita",
                    "cat": row["Turbidita"],
                    "axis": "depth",
                    "from": float(row["top_m"]),
                    "to": float(row["bottom_m"]),
                }
            )
    return cores, pd.DataFrame(rows)


def _synthetic_cores() -> dict[str, pd.DataFrame]:
    d = np.linspace(0.0, 10.0, 21)
    return {
        "C1": pd.DataFrame(
            {
                "depth": d,
                "age": d * 2.0,
                "Ti": 10.0 + 0.5 * d,
                "Al": np.full_like(d, 2.0),
                "Ca": 30.0 + np.sin(d),
            }
        ),
        "C2": pd.DataFrame(
            {
                "depth": d,
                "age": d * 2.0,
                "Ti": 12.0 + 0.5 * d,
                "Al": np.full_like(d, 2.0),
                "Ca": 20.0 + np.cos(d),
            }
        ),
    }


# ---- Package namespace ------------------------------------------------------------------------------------------------------


def test_package_all_unchanged_and_modules_importable():
    assert sedcoretool.__all__ == EXPECTED_PUBLIC_ALL
    for name in (
        "SampleSettings",
        "build_samples",
        "label_samples",
        "Classifier",
        "Model",
        "fit",
        "predict",
        "CrossValidation",
        "cross_validate",
    ):
        assert name not in sedcoretool.__all__
        assert hasattr(multiproxy, name)
    assert hasattr(maps, "interpolate_grid")
    assert hasattr(fits, "fit_curve")
    assert hasattr(fits, "series_statistics")


# ---- build_samples & label_samples ------------------------------------------------------------------------------------------


@pytest.mark.parametrize("resample_mode", ["interpolate", "interval_mean", "auto"])
def test_build_samples_synthetic_modes_ratios_logs_layers(resample_mode):
    cores = _synthetic_cores()
    settings = SampleSettings(
        axis="age",
        step=2.0,
        features=("Ti/Al", "Ca"),
        ratios=(("Ti", "Al"),),
        logs=("Ti/Al",),
        scaling="global",
        missing="drop",
        resample=resample_mode,
        max_gap=5.0,
    )
    layers = {"Zone": ("Low", "High")}
    intervals = [
        {"core": "C1", "layer": "Zone", "cat": "Low", "axis": "age", "start": 0.0, "end": 10.0},
        {"core": "C2", "layer": "Zone", "cat": "High", "axis": "age", "start": 10.0, "end": 20.0},
    ]
    df = build_samples(cores, settings, intervals=intervals, layers=layers)

    expected_cols = [
        "core",
        "x",
        "depth",
        "age",
        "raw:Ti/Al",
        "t:Ti/Al",
        "zc:Ti/Al",
        "f:Ti/Al",
        "raw:Ca",
        "t:Ca",
        "zc:Ca",
        "f:Ca",
        "Zone: Low",
        "Zone: High",
    ]
    assert list(df.columns) == expected_cols
    assert len(df) > 0
    assert np.allclose(df["t:Ti/Al"], np.log10(df["raw:Ti/Al"]))
    assert set(df["Zone: Low"].unique()) <= {0.0, 1.0}
    assert set(df["Zone: High"].unique()) <= {0.0, 1.0}
    c1_low = df.loc[(df["core"] == "C1") & (df["x"] < 10.0), "Zone: Low"]
    assert np.all(c1_low == 1.0)
    assert "sedcoretool_samples" in df.attrs


def test_build_samples_zero_rows_and_impute_mode():
    cores = {
        "Empty": pd.DataFrame({"depth": [0.0], "age": [0.0], "Ca": [1.0]}),
    }
    settings = SampleSettings(axis="age", step=1.0, features=("Ca",), ratios=[RatioSpec("Ca", "Ca")], logs=["Ca"])
    df_empty = build_samples(cores, settings, layers=[{"name": "L", "categories": ["A"]}])
    assert len(df_empty) == 0
    assert list(df_empty.columns) == ["core", "x", "depth", "age", "raw:Ca", "t:Ca", "zc:Ca", "f:Ca", "L: A"]

    # Missing imputation keeps rows where at least one feature is present and fills f:<name> with finite values.
    d = np.array([0.0, 1.0, 2.0, 3.0, 4.0])
    imp_cores = {
        "C": pd.DataFrame(
            {
                "depth": d,
                "age": d,
                "A": [1.0, 2.0, 3.0, 4.0, 5.0],
                "B": [10.0, np.nan, np.nan, np.nan, 20.0],
            }
        )
    }
    imp_settings = SampleSettings(
        axis="depth",
        step=1.0,
        features=("A", "B"),
        missing="impute",
        max_gap=1.0,
        scaling="core",
    )
    df_imp = build_samples(imp_cores, imp_settings)
    assert len(df_imp) == 5
    assert df_imp["raw:B"].isna().any()
    assert df_imp["zc:B"].isna().any()
    assert np.all(np.isfinite(df_imp["f:B"]))


def test_build_samples_on_geochem_demo_and_label_samples():
    cores, intervals = _load_demo_cores(limit=5)
    settings = SampleSettings(
        axis="age",
        step=2.0,
        features=("Ti/Al", "Zr/Rb", "Ba/Al", "Mn/Al", "Ca_pct", "TOC_pct"),
        logs=("Ba/Al", "Mn/Al"),
        scaling="global",
        resample="auto",
    )
    samples = build_samples(
        cores,
        settings,
        intervals=intervals,
        layers={"Turbidita": ("Turbidita",)},
    )
    assert len(samples) > 100
    assert "Turbidita: Turbidita" in samples.columns

    rules = [
        {
            "layer": "Litologia",
            "cat": "Marga nanofosilifera",
            "enabled": True,
            "conds": [{"feature": "Ca_pct", "op": "z>", "value": 0.0}],
        },
        {
            "layer": "Litologia",
            "cat": "Arcilla limosa",
            "enabled": True,
            "conds": [{"feature": "missing_col", "op": ">", "value": 1.0}],
        },
    ]
    lbl_both = label_samples(samples, intervals=intervals, rules=rules, layer="Litologia", use_rules=True)
    assert list(lbl_both.columns) == ["label", "source", "interval_label", "rule_label"]
    assert lbl_both.index.equals(samples.index)
    assert lbl_both.attrs["missing_var_counts"] == [0, 1]
    assert set(lbl_both["source"].dropna().unique()) <= {"interval", "rule"}
    assert (lbl_both["source"] == "interval").any()

    # use_rules=False suppresses rule fallback while keeping rule_label column populated.
    lbl_iv_only = label_samples(samples, intervals=intervals, rules=rules, layer="Litologia", use_rules=False)
    assert not (lbl_iv_only["source"] == "rule").any()
    assert lbl_iv_only["rule_label"].equals(lbl_both["rule_label"])


# ---- fit & predict ----------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("method", ["rf", "knn", "nb", "mlp"])
def test_fit_and_predict_all_supervised_methods(method):
    rng = np.random.default_rng(7)
    n = 60
    x0 = np.vstack([rng.normal(0.0, 0.4, (n // 2, 3)), rng.normal(3.0, 0.4, (n // 2, 3))])
    df_x = pd.DataFrame(x0, columns=["f0", "f1", "f2"], index=[f"r{i}" for i in range(n)])
    y = ["Alpha"] * (n // 2) + ["Beta"] * (n // 2)

    params = {"epochs": 200, "lr": 0.05} if method == "mlp" else ({"trees": 15} if method == "rf" else {})
    clf = Classifier(method=method, params=params, seed=123)
    m1 = fit(clf, df_x, y)
    m2 = fit(clf, df_x, y)

    assert isinstance(m1, Model)
    assert m1.classes == ("Alpha", "Beta")
    assert m1.feature_names == ("f0", "f1", "f2")
    assert m1.n_train == n
    assert not m1.values.flags.writeable
    assert not m1.valid.flags.writeable
    if method == "rf":
        assert m1.importance is not None
        assert not m1.importance.flags.writeable
    else:
        assert m1.importance is None
    if method == "mlp":
        assert m1.mlp_sizes is not None
        assert m1.mlp_epochs is not None

    # Seed determinism + DataFrame column reordering.
    df_reordered = df_x[["f2", "f0", "f1"]]
    p1 = predict(m1, df_x)
    p2 = predict(m2, df_reordered)
    assert p1.index.equals(df_x.index)
    assert list(p1.columns) == ["label", "probability", "prob:Alpha", "prob:Beta"]
    np.testing.assert_allclose(p1["probability"], p2["probability"], atol=1e-12)
    assert p1["label"].tolist() == y

    # Abstention with min_prob=1.0 (or > max prob).
    p_abstain = predict(m1, df_x.iloc[:4], min_prob=0.999999999)
    if (p_abstain["probability"] < 0.999999999).any():
        assert p_abstain.loc[p_abstain["probability"] < 0.999999999, "label"].isna().all()


def test_fit_and_predict_kmeans():
    rng = np.random.default_rng(19)
    x = np.vstack([rng.normal(-4.0, 0.2, (15, 2)), rng.normal(4.0, 0.2, (15, 2))])
    clf = Classifier(method="kmeans", params={"k": 2, "restarts": 3}, seed=99)
    model = fit(clf, x)
    assert model.classes == ("cluster_0", "cluster_1")
    preds = predict(model, x)
    assert list(preds.columns) == ["label", "probability", "prob:cluster_0", "prob:cluster_1"]
    assert len(set(preds["label"])) == 2
    assert np.all(preds["label"].iloc[:15] == preds["label"].iloc[0])
    assert np.all(preds["label"].iloc[15:] == preds["label"].iloc[15])


# ---- cross_validate ---------------------------------------------------------------------------------------------------------


def test_cross_validate_loco_with_y6_and_skipped_folds():
    cores, intervals = _load_demo_cores(limit=4)
    # Remove intervals from DEMO-04 so one fold is skipped (no scored samples, W24).
    iv_filtered = intervals[intervals["core"] != "DEMO-04"].copy()
    settings = SampleSettings(
        axis="age",
        step=2.0,
        features=("Ti/Al", "Zr/Rb", "Ca_pct", "TOC_pct"),
        scaling="global",
    )
    samples = build_samples(cores, settings)
    # Give DEMO-04 rule-only labels so it is included in folds_total yet has no interval-scored rows.
    rules = [
        {
            "layer": "Litologia",
            "cat": "Marga nanofosilifera",
            "enabled": True,
            "conds": [{"feature": "Ca_pct", "op": ">", "value": 20.0}],
        },
        {
            "layer": "Litologia",
            "cat": "Arcilla limosa",
            "enabled": True,
            "conds": [{"feature": "Ca_pct", "op": "<", "value": 20.1}],
        },
    ]
    labels = label_samples(samples, intervals=iv_filtered, rules=rules, layer="Litologia", use_rules=True)

    cv = cross_validate(
        Classifier("rf", {"trees": 20}, seed=42),
        samples,
        labels,
        feature_columns=["Ti/Al", "Ca_pct", "TOC_pct"],
        intervals=iv_filtered,
        layer="Litologia",
    )
    assert isinstance(cv, CrossValidation)
    assert cv.scheme == "leave-one-core-out"
    assert cv.folds_total == 4
    assert cv.folds_used == 3
    assert cv.folds_skipped_no_scored == 1
    assert cv.classes == ("Marga nanofosilifera", "Arcilla limosa")
    assert not cv.confusion.flags.writeable
    assert cv.confusion.shape == (2, 2)
    assert cv.n_scored == int(cv.confusion.sum())
    assert cv.accuracy is not None and 0.0 <= cv.accuracy <= 1.0
    assert cv.n_eff_total > 0.0
    assert cv.event_total > 0
    assert cv.event_recall is not None
    assert cv.boundary_total > 0


def test_cross_validate_blocked_5_fold_single_core():
    cores, intervals = _load_demo_cores(limit=1)
    settings = SampleSettings(axis="age", step=1.0, features=("Ti/Al", "Ca_pct", "TOC_pct"))
    samples = build_samples(cores, settings)
    labels = label_samples(samples, intervals=intervals, layer="Litologia")

    cv = cross_validate(Classifier("nb"), samples, labels)
    assert cv.scheme == "blocked-5-fold"
    assert cv.folds_total == 5
    assert cv.folds_used >= 1
    assert cv.gap > 0.0
    assert cv.n_scored > 0


# ---- maps.interpolate_grid --------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("method", INTERP_METHODS)
def test_maps_interpolate_grid_all_methods_and_input_formats(method):
    bbox = (-5.0, 35.0, 5.0, 45.0)
    rows = [
        {"lat": 36.0, "lon": -4.0, "value": 10.0},
        {"lat": 36.0, "lon": 4.0, "value": 10.0},
        {"lat": 44.0, "lon": -4.0, "value": 10.0},
        {"lat": 44.0, "lon": 4.0, "value": 10.0},
        {"lat": 40.0, "lon": 0.0, "value": 10.0},
    ]
    df_pts = pd.DataFrame(rows)
    tup_pts = [(r["lat"], r["lon"], r["value"]) for r in rows]

    grid_df, info_df = maps.interpolate_grid(df_pts, bbox, 10, 8, method=method, radius=2000.0, hull=True)
    grid_dict, _ = maps.interpolate_grid(rows, bbox, 10, 8, method=method, radius=2000.0, hull=True)
    grid_tup, _ = maps.interpolate_grid(tup_pts, bbox, 10, 8, method=method, radius=2000.0, hull=True)

    assert grid_df.shape == (8, 10)
    assert grid_df.dtype == np.float64
    assert np.isnan(grid_df).any()  # outside convex hull
    valid = ~np.isnan(grid_df)
    assert np.any(valid)
    np.testing.assert_allclose(grid_df[valid], 10.0, atol=1e-6)
    np.testing.assert_allclose(grid_df, grid_dict, equal_nan=True)
    np.testing.assert_allclose(grid_df, grid_tup, equal_nan=True)
    assert info_df["points"] == 5


def test_maps_singular_fallback_to_idw():
    bbox = (-5.0, 35.0, 5.0, 45.0)
    # Collinear points make RBF/mincurv singular and trigger IDW fallback.
    collinear = [(38.0, 0.0, 1.0), (40.0, 0.0, 2.0), (42.0, 0.0, 3.0)]
    grid, info = maps.interpolate_grid(collinear, bbox, 6, 6, method="rbf", hull=False)
    assert grid.shape == (6, 6)
    assert info.get("fallback") == "idw"
    assert np.all(np.isfinite(grid))


# ---- fits.fit_curve & series_statistics -------------------------------------------------------------------------------------


def test_fits_all_kinds_and_degree_6_years():
    years = np.linspace(1950.0, 2020.0, 25)
    u = (years - 1985.0) / 35.0
    y_poly = 1.5 - 0.8 * u + 2.1 * u**2 - 0.5 * u**4 + 0.3 * u**6

    res_poly = fits.fit_curve(years, y_poly, "poly", degree=6)
    assert res_poly is not None
    assert res_poly["kind"] == "poly"
    assert res_poly["pts"] is None
    assert res_poly["r2"] > 0.999999
    pred = res_poly["predict"](years)
    assert np.max(np.abs(pred - y_poly)) < 1e-8
    assert abs(res_poly["predict"](1985.0) - 1.5) < 1e-8

    x = np.linspace(1.0, 10.0, 20)
    assert fits.fit_curve(x, x, "none") is None

    res_lin = fits.fit_curve(x, 2.0 * x + 3.0, "linear")
    assert res_lin is not None and np.allclose(res_lin["predict"](x), 2.0 * x + 3.0, atol=1e-10)

    res_exp = fits.fit_curve(x, 2.5 * np.exp(0.2 * x), "exp")
    assert res_exp is not None and np.allclose(res_exp["predict"](x), 2.5 * np.exp(0.2 * x), atol=1e-8)

    res_pow = fits.fit_curve(x, 3.0 * np.power(x, 1.5), "power")
    assert res_pow is not None and np.allclose(res_pow["predict"](x), 3.0 * np.power(x, 1.5), atol=1e-8)

    res_log = fits.fit_curve(x, 1.0 + 2.5 * np.log(x), "log")
    assert res_log is not None and np.allclose(res_log["predict"](x), 1.0 + 2.5 * np.log(x), atol=1e-10)

    res_ma = fits.fit_curve(x, np.sin(x), "movavg", window=5)
    assert res_ma is not None
    assert res_ma["predict"] is None
    assert isinstance(res_ma["pts"], np.ndarray)
    assert res_ma["pts"].shape == (20, 2)
    assert res_ma["pts"].dtype == np.float64

    st_no_x = fits.series_statistics([1.0, 2.0, 3.0, np.nan])
    assert st_no_x == {"n": 3, "mean": 2.0, "sd": 1.0, "min": 1.0, "median": 2.0, "max": 3.0, "r": None}

    st_with_x = fits.series_statistics([2.0, 4.0, 6.0], [1.0, 2.0, 3.0])
    assert st_with_x["n"] == 3 and math.isclose(st_with_x["r"], 1.0, abs_tol=1e-12)


# ---- Validation errors ------------------------------------------------------------------------------------------------------


def test_validation_errors_across_all_three_modules():
    # multiproxy
    with pytest.raises(TypeError):
        SampleSettings(axis=123)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        SampleSettings(axis="time")
    with pytest.raises(TypeError):
        SampleSettings(step=True)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        SampleSettings(step=0.0)
    with pytest.raises(ValueError):
        SampleSettings(features=("a", "a"))
    with pytest.raises(ValueError):
        SampleSettings(ratios=(("a",),))  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        SampleSettings(max_gap=False)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        SampleSettings(max_gap=-0.1)
    with pytest.raises(ValueError):
        SampleSettings(missing="mean")

    with pytest.raises(TypeError):
        build_samples(["not_a_mapping"], SampleSettings())  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        build_samples(
            {"C1": pd.DataFrame({"depth": [0.0, 1.0], "age": [0.0, 1.0], "Ca": [1.0, 2.0]})},
            SampleSettings(features=("Ca",)),
            layers={"L": ("A",)},
            intervals=[{"core": "NO_SUCH_CORE", "layer": "L", "cat": "A", "start": 0.0, "end": 1.0}],
        )
    with pytest.raises(ValueError):
        build_samples(
            {"C1": pd.DataFrame({"depth": [0.0, 1.0], "age": [0.0, 1.0], "Ca": [1.0, 2.0]})},
            SampleSettings(features=("Ca",)),
            layers={"L": ("A",)},
            intervals=[{"core": "C1", "layer": "L", "cat": "BAD_CAT", "start": 0.0, "end": 1.0}],
        )
    with pytest.raises(ValueError):
        label_samples(pd.DataFrame({"x": [1.0]}), layer="L")

    with pytest.raises(TypeError):
        Classifier(seed=True)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        Classifier(method="svm")
    with pytest.raises(ValueError):
        Classifier(method="rf", params={"trees": 0})
    with pytest.raises(ValueError):
        fit(Classifier("rf"), np.array([[1.0, np.nan], [2.0, 3.0]]), ["A", "B"])
    with pytest.raises(TypeError):
        fit(Classifier("rf"), np.array([[True, False], [False, True]]), ["A", "B"])
    with pytest.raises(ValueError):
        fit(Classifier("rf"), np.array([[1.0, 2.0], [3.0, 4.0]]), ["A", "A"])

    m = fit(Classifier("nb"), np.array([[0.0], [1.0], [2.0], [3.0]]), ["A", "A", "B", "B"])
    with pytest.raises(ValueError):
        predict(m, np.array([[0.0, 1.0]]))
    with pytest.raises(ValueError):
        predict(m, np.array([[0.0]]), min_prob=1.5)

    # maps
    with pytest.raises(TypeError):
        maps.interpolate_grid("bad", (-1, -1, 1, 1), 4, 4)
    with pytest.raises(ValueError):
        maps.interpolate_grid(pd.DataFrame({"lat": [0.0]}), (-1, -1, 1, 1), 4, 4)
    with pytest.raises(ValueError):
        maps.interpolate_grid([], (1.0, 0.0, 0.0, 1.0), 4, 4)
    with pytest.raises(TypeError):
        maps.interpolate_grid([], (-1, -1, 1, 1), True, 4)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        maps.interpolate_grid([], (-1, -1, 1, 1), 0, 4)
    with pytest.raises(ValueError):
        maps.interpolate_grid([], (-1, -1, 1, 1), 1000, 1000)
    with pytest.raises(ValueError):
        maps.interpolate_grid([], (-1, -1, 1, 1), 4, 4, method="krig")

    # fits
    with pytest.raises(TypeError):
        fits.fit_curve("abc", [1.0, 2.0, 3.0], "linear")
    with pytest.raises(ValueError):
        fits.fit_curve([[1.0, 2.0]], [[1.0, 2.0]], "linear")
    with pytest.raises(ValueError):
        fits.fit_curve([1.0, 2.0], [1.0, 2.0, 3.0], "linear")
    with pytest.raises(ValueError):
        fits.fit_curve([1.0, 2.0, 3.0], [1.0, 2.0, 3.0], "spline")
    with pytest.raises(TypeError):
        fits.fit_curve([1.0, 2.0, 3.0], [1.0, 2.0, 3.0], "poly", degree=True)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        fits.fit_curve([1.0, 2.0, 3.0], [1.0, 2.0, 3.0], "poly", degree=7)
    with pytest.raises(ValueError):
        fits.fit_curve([1.0, 2.0, 3.0], [1.0, 2.0, 3.0], "movavg", window=1)
    with pytest.raises(ValueError):
        fits.series_statistics([1.0, 2.0], [1.0])
