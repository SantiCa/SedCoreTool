"""Card M8.5.8o (decision Z17): ``sedcoretool.formulas.computed_columns`` against the reference fixtures of ``core.columns/1``
(``tests/fixtures/core_columns``), and its argument errors.

Tolerance, stated before any comparison, is decision Z11 of the method, per output column as each fixture names it: ``exact`` and
``fragile`` bit-identical (-0 included), ``ulp2`` at most 2 units in the last place, ``rel`` |difference| <= 1e-12 * max(1, |reference|).
The missing pattern (NaN here) and each failed column's error key are compared exactly.

Each fixture's ``data`` table becomes a DataFrame: one column per core column (``settings.columns``), plus ``depth`` and ``age`` (the
table's own columns, or the axis ``x`` under the name of the core's axis, which the fixtures show are the same values). The one case
whose core has data columns named ``depth`` and ``age`` besides its depths and ages cannot be a DataFrame and is left out.
"""

import math

import numpy as np
import pandas as pd
import pytest

from sedcoretool.formulas import Formula, computed_columns
from test_core_columns import NAMES, REL, data_buffers, expected_columns, load, ordered

NOT_A_DATAFRAME = {"column-named-depth"}


def bits(values):
    return np.asarray(values, dtype="<f8").view("<u8")


def dataframe_of(case):
    """The DataFrame, formulas and axis of a fixture, as described in the module's docstring."""
    meta, values, valid = data_buffers(case)
    table = {column["name"]: np.where(valid[k] == 1, values[k], math.nan) for k, column in enumerate(meta["columns"])}
    settings = case["inputs"]["settings"]
    axis = case["page_core"]["axis"]
    data = {entry["name"]: table[f"c{j}"] for j, entry in enumerate(settings["columns"])}
    for name in ("depth", "age"):
        assert name not in data
        if name in table:
            data[name] = table[name]
        elif name == axis:
            data[name] = table["x"]
    formulas = [Formula(entry["name"], entry["formula"], entry["interp"]) for entry in settings["formulas"]]
    return pd.DataFrame(data, index=range(meta["rows"])), formulas, axis


def test_only_the_case_with_data_columns_named_depth_and_age_is_left_out():
    left_out = {name for name in NAMES if {e["name"] for e in load(name)["inputs"]["settings"]["columns"]} & {"depth", "age"}}
    assert left_out == NOT_A_DATAFRAME


@pytest.mark.parametrize("name", sorted(set(NAMES) - NOT_A_DATAFRAME))
def test_computed_columns_equals_core_columns_within_z11_on_every_fixture(name):
    case = load(name)
    data, formulas, axis = dataframe_of(case)
    result, errors = computed_columns(data, formulas, axis=axis)
    expected = case["expected"]
    want_values, want_valid = expected_columns(case)
    last = {formula.name: k for k, formula in enumerate(formulas)}           # the formula that gives each column
    failed = {e["index"]: e["key"] for e in expected["summary"]["errors"]}
    assert list(result.columns) == list(dict.fromkeys(formula.name for formula in formulas))
    assert result.index.equals(data.index)
    assert errors == {formula_name: failed[k] for formula_name, k in last.items() if k in failed}
    for formula_name, k in last.items():
        got = result[formula_name].to_numpy()
        present = want_valid[k] == 1
        assert np.array_equal(~np.isnan(got), present), f"f{k}: the missing pattern differs"
        got, want = got[present], want_values[k, present]
        tolerance = "fragile" if k in expected["fragile"] else expected["tolerance"][k]
        if tolerance in ("exact", "fragile"):
            differs = bits(got) != bits(want)
        elif tolerance == "ulp2":
            differs = np.abs(ordered(got) - ordered(want)) > 2
        else:
            differs = np.abs(got - want) > REL * np.maximum(1.0, np.abs(want))
        assert not np.any(differs), f"f{k} ({tolerance}) differs from the reference"


def test_chains_interpolation_and_cells_that_are_not_numbers():
    data = pd.DataFrame({"depth": [0.0, 1.0, 2.0, 3.0], "age": [10.0, None, 30.0, 40.0], "a": [1, None, 3, "x"],
                         "flag": [True, False, True, True]}, index=list("pqrs"))
    result, errors = computed_columns(data, [
        Formula("filled", "a * 2"),                     # a is filled at row q (between 1 and 3), row s is text: missing
        Formula("raw", "a * 2", interpolate=False),
        Formula("next", "filled + 1"),                  # an earlier result by its name
        Formula("ages", "age"),                         # age is never filled
        Formula("flags", "flag"),                       # a bool is not a number
        Formula("bad", "nothing + 1"),
        Formula("worse", "bad * 2"),                    # a failed column is not published
    ])
    assert result.index.tolist() == list("pqrs")
    np.testing.assert_array_equal(result["filled"], [2, 4, 6, math.nan])
    np.testing.assert_array_equal(result["raw"], [2, math.nan, 6, math.nan])
    np.testing.assert_array_equal(result["next"], [3, 5, 7, math.nan])
    np.testing.assert_array_equal(result["ages"], [10, math.nan, 30, 40])
    assert result[["flags", "bad", "worse"]].isna().all().all()
    assert errors == {"bad": "noCol", "worse": "noCol"}


def test_a_later_formula_of_the_same_name_gives_the_column_and_its_error():
    data = pd.DataFrame({"depth": [0.0, 1.0]})
    result, errors = computed_columns(data, [Formula("x", "depth + 1"), Formula("y", "x * 10"), Formula("x", "depth +")])
    assert list(result.columns) == ["x", "y"] and errors == {"x": "incomplete"}
    assert result["x"].isna().all() and result["y"].tolist() == [10, 20]
    result, errors = computed_columns(data, [Formula("x", "(("), Formula("x", "depth * 3")])
    assert errors == {} and result["x"].tolist() == [0, 3]


def test_errors_of_formulas_are_keys_and_never_raised():
    data = pd.DataFrame({"depth": [0.0, 1.0], "a": [1.0, 2.0]})
    texts = {"unknown": "foo(a)", "paren": "(a", "char": "a # 2", "long": "a+" * 2500 + "a", "empty": "", "kind": "round(a, a)"}
    _, errors = computed_columns(data, [Formula(name, text) for name, text in texts.items()])
    assert errors == {"unknown": "unkFn", "paren": "expected", "char": "badChar", "long": "tooLong", "empty": "incomplete", "kind": "argKind"}


def test_depth_and_age_are_missing_without_those_columns_and_the_axis_is_needed_only_to_interpolate():
    data = pd.DataFrame({"a": [1.0, 2.0]})
    result, errors = computed_columns(data, [Formula("d", "depth", interpolate=False), Formula("b", "a + 1", interpolate=False)])
    assert errors == {} and result["d"].isna().all() and result["b"].tolist() == [2, 3]
    with pytest.raises(ValueError, match="^axis 'depth' is not a column of data, and a formula interpolates along it$"):
        computed_columns(data, [Formula("b", "a + 1")])
    result, _ = computed_columns(pd.DataFrame({"mcd": [0.0, 1.0, 2.0], "a": [1.0, None, 3.0]}), [Formula("b", "a")], axis="mcd")
    assert result["b"].tolist() == [1, 2, 3]


def test_no_formulas_and_no_rows():
    data = pd.DataFrame({"depth": [0.0, 1.0]})
    result, errors = computed_columns(data, [])
    assert result.shape == (2, 0) and errors == {}
    result, errors = computed_columns(data.iloc[:0], [Formula("b", "depth * 2"), Formula("c", "zz")])
    assert result.shape == (0, 2) and errors == {"c": "noCol"}


@pytest.mark.parametrize(("arguments", "error", "message"), [
    (({"depth": [0.0]}, []), TypeError, "^data must be a pandas DataFrame, not dict$"),
    ((pd.DataFrame({"depth": [0.0]}), ["depth"]), TypeError, "^each formula must be a Formula, not str$"),
    ((pd.DataFrame({"depth": [0.0]}), 5), TypeError, "not iterable"),
    ((pd.DataFrame({0: [0.0]}), []), TypeError, "^the column names of data must be str; 0 is not$"),
    ((pd.DataFrame([[0.0, 1.0]], columns=["a", "a"]), []), ValueError, "^data has two columns of the same name$"),
])
def test_computed_columns_errors(arguments, error, message):
    with pytest.raises(error, match=message):
        computed_columns(*arguments)
    with pytest.raises(TypeError, match="^axis must be a str, not NoneType$"):
        computed_columns(pd.DataFrame({"depth": [0.0]}), [], axis=None)


@pytest.mark.parametrize(("arguments", "error", "message"), [
    ((1, "a"), TypeError, "^Formula.name must be a str, not int$"),
    (("", "a"), ValueError, "^Formula.name must not be empty$"),
    (("b", None), TypeError, "^Formula.text must be a str, not NoneType$"),
    (("b", "a", 1), TypeError, "^Formula.interpolate must be True or False$"),
])
def test_formula_errors(arguments, error, message):
    with pytest.raises(error, match=message):
        Formula(*arguments)
    assert Formula("b", "a") == Formula("b", "a", True) and Formula("b", "a").interpolate is True
