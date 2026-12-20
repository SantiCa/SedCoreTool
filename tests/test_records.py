"""Card M8.5.8o (decision Z17): the public functions of ``sedcoretool.records`` against the reference fixtures of their engine methods
(``tests/fixtures/age_model``, ``core_ages``, ``core_depths``), and their argument errors.

Tolerances, stated before any comparison, are those of the methods: ``parse_age_model``, ``bacon_age_model`` and ``depths_at`` are
bit-identical to the JavaScript reference (decisions Y4 and Z4: float64 bit patterns compared, so -0 differs from +0); ``ages_at`` is
within an absolute 1e-9 in age units of the reference (contract §9.8) and bit-identical to the method ``core.ages/1`` it mirrors. The
missing pattern (NaN here, a missing slot in the methods) is compared exactly.
"""

import dataclasses
import json
import math
import re
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import sedcoretool
from sedcoretool.methods import core_age_model, core_ages
from sedcoretool.records import AGE_UNIT_YEARS, AgeModel, ages_at, bacon_age_model, depths_at, parse_age_model

FIXTURES = Path(__file__).resolve().parent / "fixtures"
AGE_NAMES = sorted(path.name[:-5] for path in (FIXTURES / "age_model").glob("age-*.json"))
BACON_NAMES = sorted(path.name[:-5] for path in (FIXTURES / "age_model").glob("bacon-*.json"))
AGES_NAMES = sorted(path.name[:-5] for path in (FIXTURES / "core_ages").glob("*.json"))
DEPTHS_NAMES = sorted(path.name[:-5] for path in (FIXTURES / "core_depths").glob("*.json"))
AGE_UNIT_OF_DIVISOR = {1: "a", 1000: "ka", 1_000_000: "Ma"}
AGES_TOLERANCE = 1e-9


def load(folder, name):
    return json.loads((FIXTURES / folder / f"{name}.json").read_text(encoding="utf-8"))


def bits(values):
    return np.asarray(values, dtype="<f8").view("<u8")


def nan_column(values):
    return np.array([math.nan if v is None else float(v) for v in values], dtype=float)


def binary_column(folder, values_file, valid_file):
    values = np.fromfile(FIXTURES / folder / values_file, dtype="<f8")
    return np.where(np.fromfile(FIXTURES / folder / valid_file, dtype="u1") == 1, values, math.nan)


def assert_model_equals(model, expected):
    """``model`` (an AgeModel) equals ``expected`` (``read_age_model``'s dict, or a fixture's ``model``) bit for bit."""
    for name in ("depth", "age", "age_min", "age_max"):
        want = expected.get(name)
        got = getattr(model, name)
        if want is None:
            assert got is None, f"{name} should be None"
        else:
            assert np.array_equal(bits(got), bits(np.asarray(want, dtype=float))), f"{name} differs in its bits"


def test_the_public_functions_are_not_added_to_the_package_namespace():
    for name in ("AgeModel", "parse_age_model", "bacon_age_model", "ages_at", "depths_at", "Formula", "computed_columns"):
        assert name not in sedcoretool.__all__


# ---- parse_age_model ---------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("name", AGE_NAMES)
def test_parse_age_model_equals_core_age_model_on_every_fixture(name):
    case = load("age_model", name)
    summary = case["expected"]["summary"]
    if summary["issue"] == "dupDepth":
        with pytest.raises(ValueError, match=f"^depth {re.escape(repr(float(summary['issue_depth'])))} has two different rows"):
            parse_age_model(case["inputs"]["text"])
        return
    if summary["rows"] < 2:
        with pytest.raises(ValueError, match="^the age model has fewer than two usable rows"):
            parse_age_model(case["inputs"]["text"])
        return
    model = parse_age_model(case["inputs"]["text"])
    assert_model_equals(model, case["expected"]["model"])
    assert (model.reversals, model.range_ignored, model.bacon) == (summary["reversals"], summary["range_ignored"], summary["bacon"])


def test_parse_age_model_reads_a_header_a_range_and_reversals():
    model = parse_age_model("# core A\ndepth;age;min;max\n10;2,5;2;3\n0;0;0;0\n20;2;1,5;2,5\n")
    assert model.depth.tolist() == [0, 10, 20] and model.age.tolist() == [0, 2.5, 2]
    assert model.age_min.tolist() == [0, 2, 1.5] and model.age_max.tolist() == [0, 3, 2.5]
    assert (model.reversals, model.range_ignored, model.bacon) == (1, 0, False)
    ignored = parse_age_model("depth,age,min,max\n0,0,0,0\n10,5,6,7\n")
    assert ignored.age_min is None and ignored.age_max is None and ignored.range_ignored == 1


def test_parse_age_model_errors():
    with pytest.raises(TypeError, match="^text must be a str, not bytes$"):
        parse_age_model(b"0,0\n1,1")
    with pytest.raises(ValueError, match=r"^depth 5\.0 has two different rows in the age model"):
        parse_age_model("0,0\n5,1\n5,2\n")
    for text in ("0,0\nx,y\n", "", "# only a comment"):
        with pytest.raises(ValueError, match="^the age model has fewer than two usable rows; it needs at least two rows"):
            parse_age_model(text)


# ---- bacon_age_model ---------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("name", BACON_NAMES)
def test_bacon_age_model_is_the_model_the_program_reads_from_the_converted_text(name):
    case = load("age_model", name)
    settings, expected = case["inputs"]["settings"], case["expected"]
    options = {"center": settings["center"], "depth_unit": settings["depth_unit"], "age_unit": AGE_UNIT_OF_DIVISOR[settings["age_divisor"]]}
    text = case["inputs"]["table_text"]
    if "refused" in expected:                                  # decision P9: a conversion that overflows is refused
        with pytest.raises(ValueError, match="overflows"):
            bacon_age_model(text, **options)
        return
    if expected["text_lines"] is None:
        with pytest.raises(ValueError, match="^the text is not a Bacon age-depth table"):
            bacon_age_model(text, **options)
        return
    # The box text the page writes (`agemodel.js::baconAgeText`: two comment lines, then the rows), read as the program reads it.
    program = core_age_model.read_age_model("# Bacon\n# depth, age, min, max\n" + "\n".join(expected["text_lines"]))
    if program["issue"] == "dupDepth" or program["depth"].size < 2:
        with pytest.raises(ValueError):
            bacon_age_model(text, **options)
        return
    model = bacon_age_model(text, **options)
    assert_model_equals(model, program)
    assert (model.reversals, model.range_ignored, model.bacon) == (program["reversals"], 0, False)


def test_yr_bp_is_years_like_a():
    table = "depth min max median mean\n0 100 300 200 210\n50 900 1100 1000 1010\n"
    years = bacon_age_model(table, age_unit="yr BP")
    assert years.age.tolist() == [200, 1000] and years.age_min.tolist() == [100, 900] and years.age_max.tolist() == [300, 1100]
    assert_model_equals(years, {name: getattr(bacon_age_model(table, age_unit="a"), name) for name in ("depth", "age", "age_min", "age_max")})
    assert bacon_age_model(table).age.tolist() == [0.2, 1.0]                                # ka by default
    assert AGE_UNIT_YEARS == {"a": 1, "ka": 1000, "Ma": 1_000_000, "yr BP": 1}


def test_bacon_age_model_converts_units_and_rounds_to_eight_digits():
    table = "depth min max median mean\n0 100 300 200 210\n123.456789 1234567.85 1234567.95 1234567.9 1234568\n"
    model = bacon_age_model(table, center="mean", depth_unit="mm", age_unit="Ma")
    assert model.depth.tolist() == [0, 1234.5679] and model.age.tolist() == [0.00021, 1.234568]


def test_bacon_age_model_errors():
    table = "depth min max median mean\n0 1 3 2 2\n10 4 6 5 5\n"
    with pytest.raises(TypeError, match="^text must be a str, not NoneType$"):
        bacon_age_model(None)
    with pytest.raises(ValueError, match=r"^unknown age_unit 'yr'; expected one of 'a', 'ka', 'Ma', 'yr BP'$"):
        bacon_age_model(table, age_unit="yr")
    with pytest.raises(ValueError, match=r"^unknown center 'mode'; expected one of 'median', 'mean'$"):
        bacon_age_model(table, center="mode")
    with pytest.raises(ValueError, match=r"^unknown depth_unit 'km'; expected one of 'mm', 'cm', 'm'$"):
        bacon_age_model(table, depth_unit="km")
    with pytest.raises(TypeError, match="^age_unit must be a str, not int$"):
        bacon_age_model(table, age_unit=1000)
    with pytest.raises(ValueError, match="^the text is not a Bacon age-depth table"):
        bacon_age_model("depth,age\n0,0\n1,1\n")
    with pytest.raises(ValueError, match="^depth 0.0 has two different rows"):
        bacon_age_model("depth min max median mean\n0 1 3 2 2\n0 4 6 5 5\n")


# ---- AgeModel --------------------------------------------------------------------------------------------------------------------

def test_an_age_model_built_by_hand_is_validated_copied_and_immutable():
    depth = [0.0, 10.0, 20.0]
    model = AgeModel(depth, [0, 5, 4])
    depth[0] = 99.0
    assert model.depth.tolist() == [0, 10, 20] and model.depth.dtype == np.float64
    assert (model.reversals, model.range_ignored, model.bacon, model.age_min, model.age_max) == (1, 0, False, None, None)
    with pytest.raises(dataclasses.FrozenInstanceError):
        model.age = np.zeros(3)
    with pytest.raises(ValueError):
        model.depth[0] = 1.0                                       # read-only array
    assert model != AgeModel([0, 10, 20], [0, 5, 4]) and model == model     # compared by identity


@pytest.mark.parametrize(("kwargs", "error", "message"), [
    ({"depth": [0, 1], "age": ["a", "b"]}, TypeError, "^AgeModel.age must be a sequence of numbers$"),
    ({"depth": [[0, 1]], "age": [0, 1]}, ValueError, "^AgeModel.depth must be one-dimensional$"),
    ({"depth": [0, math.nan], "age": [0, 1]}, ValueError, "^AgeModel.depth must hold finite numbers only$"),
    ({"depth": [0, 1, 2], "age": [0, 1]}, ValueError, "^AgeModel.depth and AgeModel.age must have the same length$"),
    ({"depth": [0], "age": [0]}, ValueError, "^an age model needs at least two rows$"),
    ({"depth": [0, 0], "age": [0, 1]}, ValueError, "^AgeModel.depth must be strictly increasing$"),
    ({"depth": [1, 0], "age": [0, 1]}, ValueError, "^AgeModel.depth must be strictly increasing$"),
    ({"depth": [0, 1], "age": [0, 1], "age_min": [0, 1]}, ValueError, "must both be given or both be None$"),
    ({"depth": [0, 1], "age": [0, 1], "age_min": [0], "age_max": [0]}, ValueError, "must have the length of AgeModel.depth$"),
    ({"depth": [0, 1], "age": [0, 1], "age_min": [0, 2], "age_max": [1, 3]}, ValueError, r"^the age range must contain the age"),
    ({"depth": [0, 1], "age": [0, 1], "range_ignored": True}, TypeError, "^AgeModel.range_ignored must be a non-negative integer$"),
    ({"depth": [0, 1], "age": [0, 1], "bacon": 1}, TypeError, "^AgeModel.bacon must be True or False$"),
])
def test_age_model_errors(kwargs, error, message):
    with pytest.raises(error, match=message):
        AgeModel(**kwargs)


# ---- ages_at ---------------------------------------------------------------------------------------------------------------------

def ages_case(name):
    case = load("core_ages", name)
    query = case["inputs"]["query"]
    if "depth_file" in query:
        depths = binary_column("core_ages", query["depth_file"], query["valid_file"])
    else:
        depths = nan_column(query["depth"])
    ages = case["expected"]["ages"]
    if "age_file" in ages:
        expected = {"age": binary_column("core_ages", ages["age_file"], ages["valid_file"])}
    else:
        expected = {column: nan_column(values) for column, values in ages.items()}
    return case, depths, expected


@pytest.mark.parametrize("name", AGES_NAMES)
def test_ages_at_equals_core_ages_on_every_fixture(name):
    case, depths, expected = ages_case(name)
    model_columns = case["inputs"]["age_model"]
    model = AgeModel(**{column: model_columns[column] for column in ("depth", "age", "age_min", "age_max") if column in model_columns})
    result = ages_at(model, depths)
    assert list(result.columns) == list(expected) and list(result.index) == list(range(depths.size))
    for column, want in expected.items():
        got = result[column].to_numpy()
        assert np.array_equal(np.isnan(got), np.isnan(want)), f"{column}: the missing pattern differs"
        present = ~np.isnan(want)
        assert np.max(np.abs(got[present] - want[present]), initial=0.0) <= AGES_TOLERANCE
    # And bit for bit what the method computes on the same model and depths.
    table = {column: np.asarray(getattr(model, column)) for column in ("depth", "age", "age_min", "age_max") if getattr(model, column) is not None}
    meta = {"version": 1, "rows": model.depth.size, "columns": [{"name": column, "unit": ""} for column in table]}
    present = ~np.isnan(depths)
    inputs = {"settings": {"version": 1}, "age_model": meta, "age_model_values": np.array(list(table.values()), dtype="<f8"),
              "age_model_valid": np.ones((len(table), model.depth.size), dtype="u1"),
              "query": {"version": 1, "rows": depths.size, "columns": [{"name": "depth", "unit": ""}]},
              "query_values": np.where(present, depths, 0.0).reshape(1, -1), "query_valid": present.astype("u1").reshape(1, -1)}
    method = core_ages.run(core_ages.parse(inputs))
    for k, column in enumerate(expected):
        valid = method.columns["ages_valid"][k] == 1
        got = result[column].to_numpy()
        assert np.array_equal(valid, ~np.isnan(got))
        assert np.array_equal(bits(got[valid]), bits(method.columns["ages_values"][k][valid]))


def test_ages_at_keeps_the_index_of_a_series_and_has_no_extrapolation():
    model = AgeModel([0, 10], [0, 1], [0, 0.5], [0, 2])
    result = ages_at(model, pd.Series([5.0, -1.0, 10.0, math.inf], index=["a", "b", "c", "d"]))
    assert list(result.index) == ["a", "b", "c", "d"] and list(result.columns) == ["age", "age_min", "age_max"]
    assert result.loc["a"].tolist() == [0.5, 0.25, 1.0] and result.loc["c"].tolist() == [1, 0.5, 2]
    assert result.loc[["b", "d"]].isna().all().all()
    assert list(ages_at(AgeModel([0, 10], [0, 1]), []).columns) == ["age"]


def test_ages_at_errors():
    model = AgeModel([0, 1], [0, 1])
    with pytest.raises(TypeError, match="^model must be an AgeModel, not dict$"):
        ages_at({"depth": [0, 1], "age": [0, 1]}, [0.5])
    with pytest.raises(TypeError, match="^depths must be numbers$"):
        ages_at(model, ["top"])
    with pytest.raises(ValueError, match="^depths must be one-dimensional$"):
        ages_at(model, [[0.5]])
    with pytest.raises(ValueError, match="^an interpolated value overflows"):
        ages_at(AgeModel([0, 1], [-1.7e308, 1.7e308]), [0.5])


# ---- depths_at -------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("name", DEPTHS_NAMES)
def test_depths_at_equals_core_depths_bit_for_bit_on_every_fixture(name):
    case = load("core_depths", name)
    query, expected = case["inputs"]["query"], case["expected"]["depths"]
    ages = binary_column("core_depths", query["age_file"], query["valid_file"]) if "age_file" in query else nan_column(query["age"])
    want = binary_column("core_depths", expected["depth_file"], expected["valid_file"]) if "depth_file" in expected else nan_column(expected["depth"])
    model_columns = case["inputs"]["age_model"]
    model = AgeModel(**{column: model_columns[column] for column in ("depth", "age", "age_min", "age_max") if column in model_columns})
    got = depths_at(model, ages)
    assert got.shape == ages.shape
    assert np.array_equal(np.isnan(got), np.isnan(want)), "the missing pattern differs"
    present = ~np.isnan(want)
    assert np.array_equal(bits(got[present]), bits(want[present]))


def test_depths_at_keeps_the_shape_and_has_no_extrapolation():
    model = AgeModel([0, 10, 20], [0, 1, 1])
    assert depths_at(model, 0.5).shape == () and float(depths_at(model, 0.5)) == 5.0
    np.testing.assert_array_equal(depths_at(model, [[1.0, 2.0], [math.nan, -0.5]]), [[10.0, math.nan], [math.nan, math.nan]])


def test_depths_at_errors():
    with pytest.raises(TypeError, match="^model must be an AgeModel, not NoneType$"):
        depths_at(None, [1])
    with pytest.raises(TypeError, match="^ages must be numbers$"):
        depths_at(AgeModel([0, 1], [0, 1]), "old")
    with pytest.raises(ValueError, match="^an interpolated value overflows"):
        depths_at(AgeModel([-1.7e308, 1.7e308], [0, 1]), [0.5])
