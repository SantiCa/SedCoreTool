"""Tests for ``multiproxy.map_grid/1`` and ``plot.fits/1`` kernels, methods, and engine wire round-trips."""

from __future__ import annotations

import math

import numpy as np
import pytest

from sedcoretool.engine.specs import MULTIPROXY_MAP_GRID, PLOT_FITS
from sedcoretool.kernels.fits import FIT_KIND_CODES, MAX_MOVAVG_ROWS, fit_curve, series_statistics
from sedcoretool.kernels.maps import (
    INTERP_METHODS,
    MAX_GLOBAL_SOLVE_POINTS,
    VARIOGRAM_MODELS,
    fit_variogram,
    interpolate_grid,
    laea_forward,
    variogram,
)
from sedcoretool.methods import multiproxy_map_grid, plot_fits
from sedcoretool.methods.errors import MethodError
from test_engine_method_run import download, put_json, put_table, run, settings
from test_engine_methods import frames, new_coordinator, run_until_idle


def _default_map_settings(**overrides):
    base = {
        "version": 1,
        "bbox": [-10.0, 30.0, 10.0, 50.0],
        "nx": 16,
        "ny": 12,
        "method": "idw",
        "power": 2.0,
        "radius": 0.0,
        "neighbours": 0,
        "rbf": "multiquadric",
        "shape": 200.0,
        "smooth": 0.0,
        "variogram": "spherical",
        "auto_vario": True,
        "nugget": 0.0,
        "sill": 1.0,
        "range": 500.0,
        "hull": True,
    }
    base.update(overrides)
    return base


def _eval_scaled_poly(s_coef: list[float], domain: list[float], x: np.ndarray) -> np.ndarray:
    d0, d1 = domain
    span = d1 - d0
    u = (2.0 * x - (d0 + d1)) / span if span != 0.0 else np.zeros_like(x)
    res = np.zeros_like(x, dtype=np.float64)
    for c in reversed(s_coef):
        res = res * u + c
    return res


# ---- maps kernel tests ------------------------------------------------------------------------------------------------------


def test_laea_forward_centre_symmetry_and_antipode():
    bbox = (-10.0, 30.0, 10.0, 50.0)
    cx, cy = laea_forward([0.0], [40.0], bbox)
    assert abs(cx[0]) < 1e-12 and abs(cy[0]) < 1e-12

    xs, ys = laea_forward([-5.0, 5.0, 0.0, 180.0], [40.0, 40.0, -40.0, -40.0], bbox)
    assert np.isclose(xs[0], -xs[1], atol=1e-9)
    assert np.isclose(ys[0], ys[1], atol=1e-9)
    assert math.isnan(xs[3]) and math.isnan(ys[3])  # exact antipode of (0, 40)


@pytest.mark.parametrize("method", INTERP_METHODS)
def test_all_map_methods_recover_constant_and_stay_finite(method):
    bbox = (-5.0, 35.0, 5.0, 45.0)
    lat = np.array([36.0, 36.0, 44.0, 44.0, 40.0, 38.0, 42.0])
    lon = np.array([-4.0, 4.0, -4.0, 4.0, 0.0, -1.5, 1.5])
    val = np.full(lat.size, 3.25)

    values, valid, info = interpolate_grid(lat, lon, val, bbox, 15, 15, method=method, radius=2000.0, hull=True)
    assert values.shape == (225,) and valid.shape == (225,)
    assert np.any(valid == 1)
    assert np.all(np.isfinite(values))
    np.testing.assert_allclose(values[valid == 1], 3.25, atol=1e-6)
    assert np.all(values[valid == 0] == 0.0)
    assert info["merged"] == 0


@pytest.mark.parametrize("method,rbf_kind", [("tin", "tps"), ("mincurv", "tps"), ("rbf", "multiquadric"), ("rbf", "gaussian"), ("rbf", "tps")])
def test_plane_exactness_for_tin_mincurv_and_rbf(method, rbf_kind):
    bbox = (-5.0, 35.0, 5.0, 45.0)
    rng = np.random.default_rng(11)
    lat = rng.uniform(36.0, 44.0, size=18)
    lon = rng.uniform(-4.0, 4.0, size=18)
    px, py = laea_forward(lon, lat, bbox)
    val = 2.0 + 0.03 * px - 0.02 * py

    values, valid, info = interpolate_grid(lat, lon, val, bbox, 14, 14, method=method, rbf=rbf_kind, hull=True)
    assert "fallback" not in info
    assert np.any(valid == 1)

    iy, ix = np.divmod(np.flatnonzero(valid == 1), 14)
    lat_c = bbox[3] - ((iy + 0.5) / 14) * (bbox[3] - bbox[1])
    lon_c = bbox[0] + ((ix + 0.5) / 14) * (bbox[2] - bbox[0])
    gx, gy = laea_forward(lon_c, lat_c, bbox)
    expected = 2.0 + 0.03 * gx - 0.02 * gy
    np.testing.assert_allclose(values[valid == 1], expected, atol=1e-6)


def test_colocated_10m_merge_and_invalid_coordinate_filtering():
    bbox = (-2.0, 38.0, 2.0, 42.0)
    # 0.00001 deg lat ~ 1.1 m (< 10 m); 0.1 deg lat ~ 11.1 km (> 10 m)
    lat = np.array([40.0, 40.00001, 40.00002, 40.1, 91.0, -95.0, 40.0, 40.0, np.nan])
    lon = np.array([0.0, 0.00001, 0.0, 0.0, 0.0, 0.0, 181.0, -185.0, 0.0])
    val = np.array([10.0, 20.0, 30.0, 50.0, 99.0, 99.0, 99.0, 99.0, np.nan])

    values, valid, info = interpolate_grid(lat, lon, val, bbox, 5, 5, method="nearest", hull=False)
    assert info["merged"] == 2
    assert info["points"] == 2
    # Cell near (0, 40.0) gets mean(10, 20, 30) = 20.0; cell near (0, 40.1) gets 50.0
    assert np.all(valid == 1)
    assert np.isclose(values[12], 20.0)  # row 2, col 2 -> lon=0.0, lat=40.0
    assert 50.0 in values

    # All invalid coordinates -> empty valid mask
    v2, ok2, info2 = interpolate_grid([95.0, np.nan], [0.0, 200.0], [1.0, 2.0], bbox, 4, 4)
    assert info2["points"] == 0 and np.all(ok2 == 0) and np.all(v2 == 0.0)


def test_convex_hull_property_and_interior_equality():
    from scipy.spatial import ConvexHull

    bbox = (-10.0, 30.0, 10.0, 50.0)
    rng = np.random.default_rng(123)
    for _ in range(5):
        lat = rng.uniform(32.0, 48.0, size=14)
        lon = rng.uniform(-8.0, 8.0, size=14)
        val = rng.normal(0.0, 1.0, size=14)

        vals_h, ok_h, _ = interpolate_grid(lat, lon, val, bbox, 25, 25, method="idw", hull=True)
        vals_nh, ok_nh, _ = interpolate_grid(lat, lon, val, bbox, 25, 25, method="idw", hull=False)

        assert np.all(ok_nh == 1)
        assert np.any(ok_h == 1) and np.any(ok_h == 0)
        np.testing.assert_allclose(vals_h[ok_h == 1], vals_nh[ok_h == 1], rtol=0.0, atol=1e-14)

        px, py = laea_forward(lon, lat, bbox)
        hull_obj = ConvexHull(np.column_stack((px, py)))
        eq = hull_obj.equations

        iy, ix = np.divmod(np.arange(625), 25)
        lat_c = bbox[3] - ((iy + 0.5) / 25) * (bbox[3] - bbox[1])
        lon_c = bbox[0] + ((ix + 0.5) / 25) * (bbox[2] - bbox[0])
        gx, gy = laea_forward(lon_c, lat_c, bbox)
        pts = np.column_stack((gx, gy))
        outside = np.any(pts @ eq[:, :2].T + eq[:, 2] > 1e-9, axis=1)
        assert np.all(ok_h[outside] == 0)


@pytest.mark.parametrize("method", ["rbf", "mincurv", "kriging"])
def test_singular_and_collinear_fallback_to_idw(method):
    bbox = (-5.0, 35.0, 5.0, 45.0)
    # Points along the central meridian lon=0 are strictly collinear (x=0) in LAEA
    lat = np.array([37.0, 39.0, 41.0, 43.0])
    lon = np.array([0.0, 0.0, 0.0, 0.0])
    val = np.array([1.0, 2.0, 3.0, 4.0])

    # For kriging, make manual variogram singular (sill=0, nugget=0) to force solver singularity
    extra = {"auto_vario": False, "nugget": 0.0, "sill": 0.0, "range_": 100.0} if method == "kriging" else {}
    vals, ok, info = interpolate_grid(lat, lon, val, bbox, 8, 8, method=method, hull=False, **extra)
    assert info.get("fallback") == "idw"
    assert np.all(ok == 1) and np.all(np.isfinite(vals))

    # When hull=True on collinear points, no cell lies inside degenerate hull, yet fallback metadata is still recorded
    vals_h, ok_h, info_h = interpolate_grid(lat, lon, val, bbox, 8, 8, method=method, hull=True, **extra)
    assert info_h.get("fallback") == "idw"
    assert np.all(ok_h == 0) and np.all(vals_h == 0.0)


def test_tin_collinear_and_few_points_never_falls_back():
    bbox = (-5.0, 35.0, 5.0, 45.0)
    for lat, lon, val in [
        ([40.0, 40.0], [-1.0, 1.0], [1.0, 2.0]),
        ([37.0, 39.0, 41.0, 43.0], [0.0, 0.0, 0.0, 0.0], [1.0, 2.0, 3.0, 4.0]),
    ]:
        vals, ok, info = interpolate_grid(lat, lon, val, bbox, 6, 6, method="tin", hull=False)
        assert "fallback" not in info
        assert np.all(ok == 0) and np.all(vals == 0.0)


def test_variogram_models_and_fit_variogram():
    for model in VARIOGRAM_MODELS:
        assert variogram(model, 0.0, 0.1, 1.0, 100.0) == 0.0
        g_arr = variogram(model, np.array([0.0, 50.0, 200.0]), 0.1, 1.0, 100.0)
        assert g_arr[0] == 0.0
        assert 0.1 < g_arr[1] <= 1.0
        assert g_arr[2] <= 1.0 + 1e-12

    # n < 3 fallback
    vg_small = fit_variogram(np.array([[0.0, 0.0], [10.0, 0.0]]), np.array([1.0, 3.0]), "spherical")
    assert vg_small == {"nugget": 0.0, "sill": 2.0, "range": 1.0}

    # Spatial structure recovery
    rng = np.random.default_rng(7)
    xy = rng.uniform(0.0, 200.0, size=(30, 2))
    v = np.sin(xy[:, 0] / 40.0) + np.cos(xy[:, 1] / 40.0)
    for model in VARIOGRAM_MODELS:
        vg = fit_variogram(xy, v, model)
        assert 0.0 <= vg["nugget"] <= 0.5 * vg["sill"] + 1e-9
        assert vg["sill"] > 0.0 and vg["range"] > 0.0


def test_idw_neighbours_radius_and_exact_match():
    bbox = (-1.0, 39.0, 1.0, 41.0)
    lat = np.array([40.0, 40.5, 39.5])
    lon = np.array([0.0, 0.5, -0.5])
    val = np.array([7.5, 1.0, 2.0])
    # nx=3, ny=3 -> centre cell (1,1) is exactly (lon=0.0, lat=40.0)
    vals, ok, _ = interpolate_grid(lat, lon, val, bbox, 3, 3, method="idw", neighbours=2, radius=10.0, hull=False)
    assert ok[4] == 1 and vals[4] == 7.5
    assert ok[0] == 0  # corners are > 10 km from all points


def test_global_solve_point_limit():
    bbox = (-10.0, 30.0, 10.0, 50.0)
    rng = np.random.default_rng(3)
    n = MAX_GLOBAL_SOLVE_POINTS + 1
    lat = rng.uniform(31.0, 49.0, size=n)
    lon = rng.uniform(-9.0, 9.0, size=n)
    val = rng.normal(0.0, 1.0, size=n)

    # IDW succeeds
    _, ok, _ = interpolate_grid(lat, lon, val, bbox, 10, 10, method="idw")
    assert np.any(ok == 1)

    # Global solvers reject with MapLimitError('points') -> LIMIT_EXCEEDED
    for method in ("rbf", "mincurv", "kriging"):
        with pytest.raises(ValueError, match="points"):
            interpolate_grid(lat, lon, val, bbox, 10, 10, method=method)


# ---- fits kernel tests ------------------------------------------------------------------------------------------------------


def test_series_statistics_and_pearson_r():
    assert series_statistics([np.nan, np.inf]) == {"n": 0, "mean": None, "sd": None, "min": None, "median": None, "max": None, "r": None}

    st1 = series_statistics([5.0], [1.0], compute_r=True)
    assert st1 == {"n": 1, "mean": 5.0, "sd": 0.0, "min": 5.0, "median": 5.0, "max": 5.0, "r": None}

    st = series_statistics([2.0, 4.0, 6.0, 8.0], [1.0, 2.0, 3.0, 4.0], compute_r=True)
    assert st["n"] == 4 and st["mean"] == 5.0 and np.isclose(st["sd"], math.sqrt(20.0 / 3.0))
    assert st["min"] == 2.0 and st["median"] == 5.0 and st["max"] == 8.0
    assert np.isclose(st["r"], 1.0)

    # Constant x -> r is None
    st_const = series_statistics([1.0, 2.0, 3.0], [5.0, 5.0, 5.0], compute_r=True)
    assert st_const["r"] is None


def test_all_analytical_curve_fits():
    x = np.linspace(1.0, 10.0, 30)

    # linear
    lin = fit_curve(x, 2.5 * x - 1.25, "linear")
    assert lin is not None and lin["r2"] > 0.999999
    np.testing.assert_allclose(lin["coef"], [-1.25, 2.5], atol=1e-9)

    # poly deg 2..6 on well-conditioned x
    for deg in range(2, 7):
        y = sum((k + 1) * (0.2 * x) ** k for k in range(deg + 1))
        poly = fit_curve(x, y, "poly", deg=deg)
        assert poly is not None and poly["r2"] > 0.999999
        yhat = _eval_scaled_poly(poly["scaled_coef"], poly["domain"], x)
        np.testing.assert_allclose(yhat, y, atol=1e-8)

    # exp: y = 3.0 * exp(-0.25 * x)
    y_exp = 3.0 * np.exp(-0.25 * x)
    exp_fit = fit_curve(x, y_exp, "exp")
    assert exp_fit is not None and exp_fit["r2"] > 0.999999
    np.testing.assert_allclose(exp_fit["coef"], [3.0, -0.25], rtol=1e-6)

    # power: y = 2.5 * x^1.7
    y_pow = 2.5 * (x ** 1.7)
    pow_fit = fit_curve(x, y_pow, "power")
    assert pow_fit is not None and pow_fit["r2"] > 0.999999
    np.testing.assert_allclose(pow_fit["coef"], [2.5, 1.7], rtol=1e-6)

    # log: y = 4.0 - 1.5 * ln(x)
    y_log = 4.0 - 1.5 * np.log(x)
    log_fit = fit_curve(x, y_log, "log")
    assert log_fit is not None and log_fit["r2"] > 0.999999
    np.testing.assert_allclose(log_fit["coef"], [4.0, -1.5], atol=1e-9)

    # movavg: centred window=4 -> h=2 -> window_eff=5
    xm = np.array([3.0, 1.0, 2.0, 5.0, 4.0])
    ym = np.array([30.0, 10.0, 20.0, 50.0, 40.0])
    ma = fit_curve(xm, ym, "movavg", window=4)
    assert ma is not None and ma["window"] == 5 and ma["r2"] is None
    np.testing.assert_array_equal(ma["pts_x"], [1.0, 2.0, 3.0, 4.0, 5.0])
    np.testing.assert_allclose(ma["pts_y"], [20.0, 25.0, 30.0, 35.0, 40.0])


def test_ill_conditioned_degree6_polynomial_on_years_1950_2020():
    years = np.linspace(1950.0, 2020.0, 71)
    t = (years - 1985.0) / 35.0
    y = 10.0 - 3.0 * t + 2.5 * t**2 - 1.2 * t**3 + 0.8 * t**4 - 0.5 * t**5 + 0.3 * t**6

    fit = fit_curve(years, y, "poly", deg=6)
    assert fit is not None
    assert fit["r2"] is not None and fit["r2"] > 0.999999
    yhat = _eval_scaled_poly(fit["scaled_coef"], fit["domain"], years)
    assert float(np.max(np.abs(yhat - y))) < 1e-8


def test_fits_graceful_none_cases():
    assert fit_curve([1.0, 2.0], [1.0, 2.0], "linear") is None
    assert fit_curve([1.0, 2.0, 3.0], [1.0, 2.0, 3.0], "none") is None
    assert fit_curve([5.0, 5.0, 5.0, 5.0], [1.0, 2.0, 3.0, 4.0], "linear") is None
    assert fit_curve([1.0, 1.0, 2.0, 2.0], [1.0, 2.0, 3.0, 4.0], "poly", deg=3) is None
    assert fit_curve([1.0, 2.0, 3.0], [-1.0, 0.0, -2.0], "exp") is None
    assert fit_curve([-1.0, 0.0, -2.0], [1.0, 2.0, 3.0], "power") is None
    assert fit_curve([-1.0, 0.0, -2.0], [1.0, 2.0, 3.0], "log") is None


# ---- wire-level coordinator round-trips and hostile refusals ----------------------------------------------------------------


def test_wire_map_grid_round_trip_and_hostile_refusals():
    coordinator, session = new_coordinator()
    try:
        pts = {"lat": [36.0, 36.0, 44.0, 44.0, 40.0], "lon": [-4.0, 4.0, -4.0, 4.0, 0.0], "value": [1.0, 2.0, 3.0, 4.0, 2.5]}
        pts_inputs = put_table(coordinator, "points", pts)
        s_handle, digest = settings(coordinator, **_default_map_settings(version=1, method="kriging", nx=10, ny=8)[1:] if False else {
            k: v for k, v in _default_map_settings(method="kriging", nx=10, ny=8).items() if k != "version"
        })
        job = run(session, MULTIPROXY_MAP_GRID, "project", {**pts_inputs, "settings": s_handle}, digest)
        coordinator.receive(job)
        run_until_idle(coordinator)
        resp = frames(coordinator)[0][job["id"]]
        assert resp["status"] == "ok", resp
        res = resp["result"]
        assert res["dimensions"] == {"cells": 80, "points": 5}
        assert res["summary"]["nx"] == 10 and res["summary"]["ny"] == 8
        assert res["summary"]["few"] is True
        assert res["summary"]["variogram"]["model"] == "spherical"
        cols = download(coordinator, session, res)
        assert cols["grid_values"].shape == (1, 80) and cols["grid_valid"].shape == (1, 80)
        assert np.any(cols["grid_valid"] == 1)

        # Batch priority refused at coordinator
        bad_prio = run(session, MULTIPROXY_MAP_GRID, "project", {**pts_inputs, "settings": s_handle}, digest, priority="batch")
        coordinator.receive(bad_prio)
        err_prio = frames(coordinator)[0][bad_prio["id"]]["error"]
        assert (err_prio["code"], err_prio["details"].get("field")) == ("INVALID_REQUEST", "priority")

        # Worker-level hostile settings refusals
        for bad_cfg, exp_code, exp_field in [
            ({"version": 2}, "UNSUPPORTED_INPUT", "settings"),
            ({"bbox": [10.0, 30.0, -10.0, 50.0]}, "INVALID_REQUEST", "settings.bbox"),
            ({"nx": 1001}, "LIMIT_EXCEEDED", "settings.nx"),
            ({"nx": 1000, "ny": 501}, "LIMIT_EXCEEDED", "settings.nx"),
            ({"method": "spline"}, "INVALID_REQUEST", "settings.method"),
            ({"extra": 1}, "INVALID_REQUEST", "settings"),
        ]:
            cfg = _default_map_settings()
            cfg.update(bad_cfg)
            h_bad = put_json(coordinator, cfg)
            d_bad = coordinator.store.buffers[h_bad].expected_hash
            j_bad = run(session, MULTIPROXY_MAP_GRID, "project", {**pts_inputs, "settings": h_bad}, d_bad)
            coordinator.receive(j_bad)
            run_until_idle(coordinator)
            err = frames(coordinator)[0][j_bad["id"]]["error"]
            assert (err["code"], err["details"].get("field")) == (exp_code, exp_field)
    finally:
        coordinator.close()


def test_map_grid_direct_limit_exceeded_for_global_solve():
    rng = np.random.default_rng(1)
    n = MAX_GLOBAL_SOLVE_POINTS + 1
    meta = {"version": 1, "rows": n, "columns": [{"name": c, "unit": ""} for c in ("lat", "lon", "value")]}
    vals = np.vstack([rng.uniform(35.0, 45.0, n), rng.uniform(-5.0, 5.0, n), np.ones(n)]).astype("<f8")
    valid = np.ones((3, n), dtype="u1")
    snap = multiproxy_map_grid.parse({
        "settings": _default_map_settings(method="rbf"),
        "points": meta,
        "points_values": vals,
        "points_valid": valid,
    })
    with pytest.raises(MethodError) as exc:
        multiproxy_map_grid.run(snap)
    assert (exc.value.code, exc.value.field) == ("LIMIT_EXCEEDED", "points")


def test_wire_plot_fits_round_trip_and_hostile_refusals():
    coordinator, session = new_coordinator()
    try:
        years = np.linspace(1950.0, 2020.0, 35)
        t = (years - 1985.0) / 35.0
        y_poly = 2.0 + t + 0.5 * t**2 - 0.3 * t**3 + 0.2 * t**4 - 0.1 * t**5 + 0.05 * t**6
        s0 = put_table(coordinator, "series0", {"x": years.tolist(), "y": y_poly.tolist()})
        s1 = put_table(coordinator, "series1", {"x": [1.0, 2.0, 3.0, 4.0, 5.0], "y": [10.0, 20.0, 30.0, 40.0, 50.0]})

        series_cfg = [
            {"table": 0, "fit": "poly", "deg": 6, "window": 5, "compute_r": True},
            {"table": 1, "fit": "movavg", "deg": 2, "window": 3, "compute_r": False},
            {"table": None, "fit": "linear", "deg": 2, "window": 5, "compute_r": True},
            {"table": 1, "fit": "none", "deg": 2, "window": 5, "compute_r": False},
        ]
        s_handle, digest = settings(coordinator, series=series_cfg)
        job = run(session, PLOT_FITS, "project", {**s0, **s1, "settings": s_handle}, digest)
        coordinator.receive(job)
        run_until_idle(coordinator)
        resp = frames(coordinator)[0][job["id"]]
        assert resp["status"] == "ok", resp
        res = resp["result"]
        assert res["dimensions"] == {"series": 4, "movavg_points": 5}
        assert res["summary"] == {"series": 4, "fits": 2, "movavg_points": 5}
        cols = download(coordinator, session, res)

        # Check series 0 poly deg 6 scaled evaluation
        fv = cols["fits_values"]
        fok = cols["fits_valid"]
        assert fv[0, 0] == 1.0 and fv[1, 0] == float(FIT_KIND_CODES["poly"]) and fv[3, 0] > 0.999999
        s_coef = [float(fv[14 + j, 0]) for j in range(7)]
        domain = [float(fv[5, 0]), float(fv[6, 0])]
        np.testing.assert_allclose(_eval_scaled_poly(s_coef, domain, years), y_poly, atol=1e-8)

        # Check series 1 movavg
        assert fv[0, 1] == 1.0 and fv[4, 1] == 0.0 and fv[7, 1] == 3.0 and fok[3, 1] == 0
        mv = cols["movavg_values"]
        assert mv.shape == (3, 5)
        np.testing.assert_array_equal(mv[0], np.ones(5))
        np.testing.assert_allclose(mv[2], [15.0, 20.0, 30.0, 40.0, 45.0])

        # Check empty series 2
        sv = cols["stats_values"]
        sok = cols["stats_valid"]
        assert sv[0, 2] == 0.0 and sok[0, 2] == 1 and np.all(sok[1:, 2] == 0)
        assert fv[0, 2] == 0.0 and fv[0, 3] == 0.0

        # Empty series list -> 0-byte result buffer
        h_empty, d_empty = settings(coordinator, series=[])
        j_empty = run(session, PLOT_FITS, "project", {"settings": h_empty}, d_empty)
        coordinator.receive(j_empty)
        run_until_idle(coordinator)
        r_empty = frames(coordinator)[0][j_empty["id"]]["result"]
        assert r_empty["dimensions"] == {"series": 0, "movavg_points": 0}
        assert r_empty["outputs"] == {}

        # Batch priority refused
        j_batch = run(session, PLOT_FITS, "project", {**s0, "settings": s_handle}, digest, priority="batch")
        coordinator.receive(j_batch)
        assert frames(coordinator)[0][j_batch["id"]]["error"]["details"] == {"field": "priority"}

        # Hostile series settings refusals
        for bad_cfg, exp_code, exp_field in [
            ({"version": 2, "series": []}, "UNSUPPORTED_INPUT", "settings"),
            ({"version": 1, "series": [{"table": 5, "fit": "linear", "deg": 2, "window": 5, "compute_r": False}]}, "INVALID_REQUEST", "settings.series.table"),
            ({"version": 1, "series": [{"table": 0, "fit": "bogus", "deg": 2, "window": 5, "compute_r": False}]}, "INVALID_REQUEST", "settings.series.fit"),
            ({"version": 1, "series": [{"table": 0, "fit": "poly", "deg": 7, "window": 5, "compute_r": False}]}, "INVALID_REQUEST", "settings.series.deg"),
            ({"version": 1, "series": [{"table": 0, "fit": "linear", "deg": 2, "window": 5, "compute_r": False}] * 129}, "LIMIT_EXCEEDED", "settings.series"),
        ]:
            h_b = put_json(coordinator, bad_cfg)
            d_b = coordinator.store.buffers[h_b].expected_hash
            j_b = run(session, PLOT_FITS, "project", {**s0, "settings": h_b}, d_b)
            coordinator.receive(j_b)
            run_until_idle(coordinator)
            err = frames(coordinator)[0][j_b["id"]]["error"]
            assert (err["code"], err["details"].get("field")) == (exp_code, exp_field)
    finally:
        coordinator.close()


def test_plot_fits_movavg_limit_exceeded():
    # Create a series table whose movavg rows exceed MAX_MOVAVG_ROWS across multiple series specs
    n = 160_000
    meta = {"version": 1, "rows": n, "columns": [{"name": "x", "unit": ""}, {"name": "y", "unit": ""}]}
    vals = np.vstack([np.arange(n, dtype="<f8"), np.ones(n, dtype="<f8")])
    valid = np.ones((2, n), dtype="u1")
    snap = plot_fits.parse({
        "settings": {
            "version": 1,
            "series": [
                {"table": 0, "fit": "movavg", "deg": 2, "window": 5, "compute_r": False},
                {"table": 0, "fit": "movavg", "deg": 2, "window": 5, "compute_r": False},
            ],
        },
        "series0": meta,
        "series0_values": vals,
        "series0_valid": valid,
    })
    assert 2 * n > MAX_MOVAVG_ROWS
    with pytest.raises(MethodError) as exc:
        plot_fits.run(snap)
    assert (exc.value.code, exc.value.field) == ("LIMIT_EXCEEDED", "movavg")
