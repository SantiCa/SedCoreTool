"""Card M8.5.8h: method `core.columns/1` (contract §9.12) against the reference fixtures of `tests/fixtures/core_columns`, its bounds,
hostile formulas, its refusals and its transport through the real coordinator and worker (`method.run`).

Tolerance, stated before any comparison (contract §9.12, decision Z11), per output column as each fixture names it:
- `exact`: float64 bit patterns equal (compared as unsigned integers, so -0 differs from +0);
- `ulp2`: at most 2 units in the last place (the distance of the two values in the ordered integers of their bit patterns);
- `rel`: |got - reference| <= 1e-12 * max(1, |reference|);
- a column the fixture lists as `fragile` is compared exactly whatever its class;
- the missing pattern of every column, the summary and every error key and argument (the full argument, `full_args`) exactly.
"""

import inspect
import json
import math
import sys
import time
from pathlib import Path
from uuid import uuid4

import numpy as np
import pytest

import section_fixtures
from sedcoretool.engine import specs
from sedcoretool.engine.buffers import MAX_CHUNK
from sedcoretool.kernels import formula
from sedcoretool.kernels.formula import FormulaError, number_to_string, parse_formula, to_fixed_number
from sedcoretool.methods import core_columns, registry, validation
from sedcoretool.methods.errors import Cancelled, MethodError
from test_engine_method_run import put_json, run, unpinned
from test_engine_methods import frames, new_coordinator, put, request, run_until_idle

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "core_columns"
NAMES = sorted(path.name[:-5] for path in FIXTURES.glob("*.json"))
REL = 1e-12
COUNTS = {"exact": 0, "ulp2": 0, "rel": 0, "fragile": 0, "missing": 0, "errors": 0}


def load(name):
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def data_buffers(case):
    meta, raw = case["inputs"]["data"], case["inputs"]
    names, rows = [column["name"] for column in meta["columns"]], meta["rows"]
    if "data_values_file" in raw:
        values = np.fromfile(FIXTURES / raw["data_values_file"], dtype="<f8").reshape(len(names), rows)
        valid = np.fromfile(FIXTURES / raw["data_valid_file"], dtype="u1").reshape(len(names), rows)
    else:
        values = np.array([[0.0 if v is None else v for v in raw["data_columns"][name]] for name in names], dtype="<f8").reshape(len(names), rows)
        valid = np.array([[0 if v is None else 1 for v in raw["data_columns"][name]] for name in names], dtype="u1").reshape(len(names), rows)
    return meta, values, valid


def inputs_of(case):
    meta, values, valid = data_buffers(case)
    return {"settings": case["inputs"]["settings"], "data": meta, "data_values": values, "data_valid": valid}


def expected_columns(case):
    expected, rows = case["expected"], case["expected"]["dimensions"]["rows"]
    if "columns_values_file" in expected:
        values = np.fromfile(FIXTURES / expected["columns_values_file"], dtype="<f8").reshape(-1, rows)
        valid = np.fromfile(FIXTURES / expected["columns_valid_file"], dtype="u1").reshape(-1, rows)
        return values, valid
    columns = [expected["columns"][f"f{k}"] for k in range(len(expected["columns"]))]
    values = np.array([[0.0 if v is None else v for v in column] for column in columns], dtype="<f8").reshape(len(columns), rows)
    valid = np.array([[0 if v is None else 1 for v in column] for column in columns], dtype="u1").reshape(len(columns), rows)
    return values, valid


def ordered(values):
    """Bit patterns mapped to integers whose order is the order of the doubles (-0 just below +0), so a difference counts ulps."""
    bits = np.asarray(values, dtype="<f8").view("<i8").astype(object)
    return np.array([b if b >= 0 else -(b & 0x7FFF_FFFF_FFFF_FFFF) - 1 for b in bits], dtype=object)


def bits(values):
    return np.asarray(values, dtype="<f8").view("<u8")


def assert_matches(case, dimensions, columns, tables, summary):
    """Compare a result with a fixture under Z11; returns the number of values compared in each class."""
    expected = case["expected"]
    rows, formulas = expected["dimensions"]["rows"], len(case["inputs"]["settings"]["formulas"])
    full = expected.get("full_args", {})
    want_errors = [(e["index"], e["key"], full.get(str(e["index"]), e["arg"])) for e in expected["summary"]["errors"]]
    assert dimensions == {"rows": rows}
    assert summary == {"rows": rows, "errors": len(want_errors)}
    assert tables == {"columns": {"version": 1, "rows": rows, "columns": [{"name": f"f{k}", "unit": ""} for k in range(formulas)]}}
    assert tables["columns"] == expected["tables"]["columns"]
    assert core_columns.decode_errors(columns) == want_errors, "error keys and arguments differ"
    got_values, got_valid = columns["columns_values"], columns["columns_valid"]
    want_values, want_valid = expected_columns(case)
    assert got_values.shape == got_valid.shape == want_values.shape == (formulas, rows)
    counts = dict.fromkeys(COUNTS, 0)
    counts["errors"] = len(want_errors)
    for k in range(formulas):
        formula_text = case["inputs"]["settings"]["formulas"][k]["formula"][:80]
        assert np.array_equal(got_valid[k], want_valid[k]), f"f{k} ({formula_text!r}): the missing pattern differs"
        present = want_valid[k] == 1
        counts["missing"] += int(rows - present.sum())
        got, want = got_values[k, present], want_values[k, present]
        tolerance = "fragile" if k in expected["fragile"] else expected["tolerance"][k]
        if tolerance in ("exact", "fragile"):
            differs = np.flatnonzero(bits(got) != bits(want))
        elif tolerance == "ulp2":
            differs = np.flatnonzero(np.abs(ordered(got) - ordered(want)) > 2)
        else:
            differs = np.flatnonzero(np.abs(got - want) > REL * np.maximum(1.0, np.abs(want)))
        assert differs.size == 0, f"f{k} ({formula_text!r}, {tolerance}): row {np.flatnonzero(present)[differs[0]]} " \
                                  f"got {got[differs[0]]!r}, reference {want[differs[0]]!r}"
        counts[tolerance] += int(present.sum())
    return counts


def evaluate(case_or_inputs):
    inputs = inputs_of(case_or_inputs) if "expected" in case_or_inputs else case_or_inputs
    return core_columns.run(core_columns.parse(inputs))


# ---- every fixture ----------------------------------------------------------------------------------------------------------------

def test_the_fixtures_are_the_cases_of_card_m858g():
    assert len(NAMES) == 63 and sum(name.startswith("random-") for name in NAMES) == 40 and "rows-100000" in NAMES and "bounds-cost" in NAMES


@pytest.mark.parametrize("name", NAMES)
def test_every_reference_fixture_is_reproduced_within_z11(name):
    case = load(name)
    result = evaluate(case)
    counts = assert_matches(case, result.dimensions, result.columns, result.tables, result.summary)
    for key, value in counts.items():
        COUNTS[key] += value
    print(f"{name}: {counts}")


def test_the_random_corpus_has_2000_formulas_and_no_fragile_column():
    formulas = fragile = 0
    for name in NAMES:
        if name.startswith("random-"):
            case = load(name)
            formulas += len(case["inputs"]["settings"]["formulas"])
            fragile += len(case["expected"]["fragile"])
    assert (formulas, fragile) == (2000, 0)


# ---- the language: rules that differ from Python's defaults ------------------------------------------------------------------------

def one(text, columns=None, rows=3):
    """The value of one formula over plain columns (lists, None = missing)."""
    env = {name: formula.Col.from_values(np.array([0.0 if v is None else v for v in values]), np.array([v is not None for v in values]))
           for name, values in (columns or {}).items()}
    return formula.evaluate(parse_formula(text), env, rows)


def failure(text, columns=None, rows=3):
    with pytest.raises(FormulaError) as caught:
        one(text, columns, rows)
    return caught.value.key, caught.value.arg


def test_precedence_associativity_and_the_token_kinds():
    assert one("-2^2") == -4.0 and one("2^3^2") == 512.0 and one("2^-2^2") == 2.0 ** -4 and one("1 < 2 < 3") == 1.0
    # Decision P13: only an operator token acts as an operator; a string or a bracketed name with the same text is an operand.
    assert failure('2 "^" 3') == ("extra", "^") and failure("[-]5") == ("extra", "5") and failure('"-" 3') == ("extra", "3")
    assert failure('sum(1 "," 2)') == ("expected", ")") and failure('(1 ")"') == ("expected", ")") and failure('sum"(" 1)') == ("extra", "(")
    assert failure("sum(1 [,] 2)") == ("expected", ")") and failure("2 ^ [-]") == ("noCol", "-")
    assert one("[-]", {"-": [4.0, 5.0, 6.0]}).vals.tolist() == [4.0, 5.0, 6.0], "a column may be named like an operator"
    assert one("2 ^ -[-]", {"-": [1.0, 2.0, 3.0]}).vals.tolist() == [0.5, 0.25, 0.125]
    assert failure("+3") == ("unexpected", "+") and failure("1.2.3") == ("extra", "0.3") and failure("0x10") == ("extra", "x10")
    assert failure("a:b") == ("badChar", ":") and failure("1 1e21") == ("extra", "1e+21") and failure("1 1e-7") == ("extra", "1e-7")


@pytest.mark.parametrize("value, text", [(0.0, "0"), (2.0, "2"), (0.3, "0.3"), (1e21, "1e+21"), (1e-7, "1e-7"), (1.5e-7, "1.5e-7"),
                                         (123456789012345680000.0, "123456789012345680000"), (float("inf"), "Infinity"),
                                         (1e-6, "0.000001"), (123.456, "123.456"), (5e-324, "5e-324"), (1.7976931348623157e308, "1.7976931348623157e+308")])
def test_numbers_are_written_as_ecmascript_number_to_string(value, text):
    assert number_to_string(value) == text


def test_round_is_to_fixed_on_the_exact_binary_value():
    assert [to_fixed_number(v, d) for v, d in ((2.5, 0), (-2.5, 0), (0.125, 2), (1.005, 2), (0.5, 0))] == [3.0, -3.0, 0.13, 1.0, 1.0]
    assert str(to_fixed_number(-0.4, 0)) == "-0.0" and str(to_fixed_number(-0.0, 0)) == "0.0" and to_fixed_number(1e21, 2) == 1e21


@pytest.mark.parametrize("digits", [0, 1, 2, 3, 7, 12, 17, 20, 22, 23, 40, 100])
def test_the_vectorised_round_equals_the_exact_integer_rule_bit_for_bit(digits):
    rng = np.random.default_rng(digits)
    k = min(digits, 15)
    ties = (rng.integers(-10**6, 10**6, size=3000) + 0.5) / 10.0 ** k
    values = np.concatenate([rng.normal(size=6000) * 10.0 ** rng.integers(-25, 17, size=6000), ties, np.nextafter(ties, np.inf),
                             np.nextafter(ties, -np.inf), rng.integers(-2**53, 2**53, size=1000) / 10.0 ** k,
                             [0.0, -0.0, 0.5, -0.5, 1.005, 2.5, -2.5, 1e21, -1e21, 1e20, 5e-324, -0.4, 4503599627370495.5, 2.0**52]])
    exact = np.array([to_fixed_number(v, digits) for v in values.tolist()])
    assert np.array_equal(bits(formula.to_fixed_vector(values, digits)), bits(exact))


def test_sums_are_left_folds_from_plus_zero_in_row_order():
    values = [1e16, 1.0, -1e16, 1.0]                            # a pairwise or exact sum gives 2; the left fold gives 1
    assert one("sum([a])", {"a": values}, 4) == 1.0 and one("mean([a])", {"a": values}, 4) == 0.25
    assert str(one("sum([a])", {"a": [-0.0]}, 1)) == "0.0" and str(one("min(0, -0)")) == "-0.0" and str(one("max(-0, 0)")) == "0.0"
    assert str(one("min2(0, -0)")) == "-0.0" and str(one("max2(-0, 0)")) == "0.0"


def test_math_pow_and_division_follow_ecmascript_not_python():
    # Decision P17: a value that is not finite is missing at every step, so these scalars are missing, not NaN or an infinity.
    assert one("(-8)^(1/3)") is None and one("0^-1") is None and one("(-0)^-1") is None and one("1/0") is None
    assert one("exp(1000)") is None and one("sqrt(-1)") is None and one("log10(0)") is None and one("ln(-1)") is None
    assert one("2^3") == 8.0 and one("exp(1)") == math.e


# ---- card M8.5.8p3: decisions P13-P21, expectations written by hand ------------------------------------------------------------------

def cells(value):
    """A column as a list: its number or None for every missing cell."""
    return [float(value.vals[i]) if value.kind[i] == formula.NUM else None for i in range(len(value))]


def test_p14_mean_std_and_median_pool_every_argument_as_sum_does():
    columns = {"a": [1.0, 2.0, 3.0], "b": [5.0, None, 7.0]}   # the values 1, 2, 3, 5, 7: mean 3.6, sum of squares 23.2
    assert one("mean([a], [b])", columns) == 3.6 and one("average([a], [b])", columns) == 3.6
    assert one("std([a], [b])", columns) == pytest.approx(math.sqrt(23.2 / 4), rel=1e-12)
    assert one("stdev([a], [b])", columns) == pytest.approx(math.sqrt(5.8), rel=1e-12)
    assert one("median([a], [b])", columns) == 3.0 and one("median([a], [b], 4)", columns) == 3.5
    assert one("mean(1, \"x\", 3)") == 2.0 and one("stdev(1, 3)") == pytest.approx(math.sqrt(2.0), rel=1e-12)
    assert one("mean()") is None and one("median()") is None and one("std(1)") is None and one("mean([a])", columns) == 2.0


def test_p15_round_digits_and_movavg_n_must_be_present_numbers():
    for text in ('round(1.2345, "2")', 'round(1.2345, "")', 'round(1.2345, mean("x"))', "round(1.2345, 1e400)", "round(1.2345, sqrt(-1))",
                 "round(1.2345, -1)", "round(1.2345, 101)", "round(1.2345, [a])"):
        assert failure(text, {"a": [1.0, 2.0, 3.0]}) == ("argKind", "round"), text
    assert one("round(1.2345, 2)") == 1.23 and one("round(1.2345)") == 1.0 and one("round(2.5, 0.9)") == 3.0 and one("round(2.5, 100.9)") == 2.5
    assert one("round(1.2345, if(0, 1))") == 1.0, "an absent argument keeps its default (0)"
    seven = {"a": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0]}
    for text in ('movavg([a], "5")', "movavg([a], 0)", "movavg([a], 0.5)", "movavg([a], -3)", 'movavg([a], mean("x"))', "movavg([a], 1e400)",
                 "movavg([a], sqrt(-1))", "movavg([a], [a])"):
        assert failure(text, seven, 7) == ("argKind", "movavg"), text
    assert failure("movavg(3, 1)", seven, 7) == ("argKind", "movavg")
    assert cells(one("movavg([a], 1)", seven, 7)) == seven["a"] and cells(one("movavg([a], 1.9)", seven, 7)) == seven["a"]
    assert cells(one("movavg([a])", seven, 7)) == [1.5, 2.0, 3.0, 4.0, 5.0, 6.0, 6.5], "n absent means 3"


def test_p16_an_even_n_gives_the_window_of_the_next_odd_n():
    seven = {"a": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0]}
    four = cells(one("movavg([a], 4)", seven, 7))
    assert four == [2.0, 2.5, 3.0, 4.0, 5.0, 5.5, 6.0], "five rows (2 x floor(4 / 2) + 1), shorter at the ends"
    assert four == cells(one("movavg([a], 5)", seven, 7))


def test_p17_a_value_that_is_not_finite_is_missing_at_every_step():
    big = {"a": [1e308, 1e308, 1e308]}
    for text in ("exp(1000)", "sqrt(-1)", "ln(-1)", "log10(0)", "0^-1", "1e400", "-1e400", "sum(1e308, 1e308)", "mean(1e308, 1e308)", "1e308 * 10",
                 "median(1e308, 1e308)", "1e308 + 1e308"):
        assert one(text) is None, text
    assert cells(one("movavg([a], 3)", big)) == [None, None, None], "every window sum overflows"
    assert cells(one("cumsum([a])", big)) == [1e308, None, None] and cells(one("diff([a])", {"a": [1e308, -1e308, 0.0]})) == [None, None, 1e308]
    assert cells(one("if(movavg([a], 3), 1, 2)", big)) == [None, None, None], "later formulas see missing cells, not an infinity"
    assert cells(one("if([a] > 0, 1e400, 2)", big)) == [None, None, None] and one("if(1, 1e400, 2)") is None
    for text in ("movavg([a], 3)", "cumsum([a])", "if([a] > 0, [a] * 10, 1)", "diff([a] * 10)"):
        column = one(text, big)
        assert np.isfinite(column.vals[column.kind == formula.NUM]).all(), text


def test_p18_a_scalar_condition_must_be_a_present_number():
    for text in ('if("a", 1, 2)', 'if("", 1, 2)', 'if(mean("x"), 1, 2)', "if(1e400, 1, 2)", "if(sqrt(-1), 1, 2)", "if(exp(1000), 1, 2)",
                 "if(median([e]), 1, 2)", "if(if(1), 1, 2)"):
        assert one(text, {"e": [None, None, None]}) is None, text
    assert one("if(0, 1, 2)") == 2.0 and one("if(-0, 1, 2)") == 2.0 and one("if(3, 1, 2)") == 1.0 and one("if(-0.5, 1, 2)") == 1.0
    assert one("if(1)") is formula.ABSENT and one("if(0, 1)") is formula.ABSENT, "a missing branch is absent, as before"
    column = {"a": [1.0, 0.0, None]}
    assert cells(one("if([a], 10, 20)", column)) == [10.0, 20.0, None], "a column condition is unchanged"
    assert cells(one("if(mean([a]), [a], 0)", column)) == [1.0, 0.0, None]


def test_p19_and_p20_negative_zero_and_the_natural_log_are_kept():
    assert math.copysign(1.0, one("round(-0.4)")) == -1.0 and math.copysign(1.0, one("round(-0)")) == 1.0
    assert one("log(100)") == one("ln(100)") == math.log(100) and one("sum()") == 0.0


def test_p21_bad_character_outside_the_basic_plane_is_reported_whole():
    assert failure("1 + \U0001F600") == ("badChar", "\U0001F600") and failure("a\U0001F600b") == ("badChar", "\U0001F600")


# ---- hostile names and bounds ------------------------------------------------------------------------------------------------------

HOSTILE_NAMES = ["__class__", "__proto__", "constructor", "__import__", "eval", "exec", "compile", "getattr", "globals", "__builtins__",
                 "toString", "valueOf", "hasOwnProperty", "__dict__", "mro"]


@pytest.mark.parametrize("name", HOSTILE_NAMES)
def test_names_of_python_and_javascript_objects_are_plain_names(name):
    assert failure(f"[{name}]") == ("noCol", name)
    assert failure(f"{name}(1)") == ("unkFn", name.lower())
    if name.isidentifier():
        assert failure(name) == ("noCol", name)
    assert failure(f'{name}("os")') == ("unkFn", name.lower())
    assert one(f"[{name}] * 2", {name: [1.0, None, 3.0]}).vals.tolist() == [2.0, 0.0, 6.0], "a column may have any name"


def test_ten_thousand_nested_parentheses_are_refused_without_recursion_error():
    assert failure("(" * 10_000 + "1" + ")" * 10_000) == ("tooLong", None), "more than 4,096 bytes (the page never sends it)"
    assert failure("(" * 4000 + "1") == ("tooManyTokens", None), "more than 1,024 tokens fail before parsing"
    depth = len(inspect.stack())
    limit = sys.getrecursionlimit()
    sys.setrecursionlimit(depth + 300)                         # the parser recurses at most 4 frames per nesting level (64 levels)
    try:
        assert failure("(" * 1000 + "1") == ("tooDeep", None)
        assert failure("-" * 1000 + "1") == ("tooDeep", None) and failure("abs(" * 500 + "1") == ("tooDeep", None)
        assert failure("2^" * 500 + "2") == ("tooDeep", None) and failure("1^-" * 300 + "1") == ("tooDeep", None)
        for opener in (("op", "("), ("op", "-")):                          # 10,000 tokens given to the parser itself
            with pytest.raises(FormulaError) as caught:
                formula._Parser([opener] * 10_000 + [("num", 1.0)]).formula()
            assert caught.value.key == "tooDeep"
    finally:
        sys.setrecursionlimit(limit)


def nested(open_text, close_text, levels, inner="1"):
    return open_text * levels + inner + close_text * levels


@pytest.mark.parametrize("make", [lambda n: nested("(", ")", n), lambda n: nested("abs(", ")", n), lambda n: "-" * n + "1",
                                  lambda n: "1" + "^1" * n, lambda n: nested("(", ")", n - 1, "-1")])
def test_nesting_at_64_is_accepted_and_at_65_is_too_deep(make):
    assert not isinstance(one(make(64)), formula.Col)
    assert failure(make(65)) == ("tooDeep", None)


def test_tokens_and_arguments_at_their_bound_and_beyond():
    accepted = "-1" + "+1" * 511                                # 1,024 tokens
    assert len(formula.tokenize(accepted)) == 1024 and one(accepted + "   ") == 510.0
    assert failure(accepted + "+") == ("tooManyTokens", None)
    assert failure(accepted + "+ !") == ("tooManyTokens", None), "nothing after the 1,025th token is examined, whitespace included"
    assert failure(accepted + "!") == ("badChar", "!"), "an error met while reading the 1,025th token comes first"
    assert one("sum(" + ",".join(["1"] * 64) + ")") == 64.0
    assert failure("sum(" + ",".join(["1"] * 65) + ")") == ("tooManyArgs", "sum")
    assert failure("NoSuch(" + ",".join(["1"] * 65) + ")") == ("tooManyArgs", "nosuch")


def slice_lengths(rows, n):
    """The sum over the cells of the length of the window x.slice(max(0, i - h), i + h + 1), h = floor(n / 2) >= 0, counted cell by
    cell (the windows are clipped to the column)."""
    h = math.floor(n / 2)
    return sum(min(rows, i + h + 1) - max(0, i - h) for i in range(rows))


@pytest.mark.parametrize("rows", [1, 2, 3, 7, 20, 61])
def test_movavg_additions_are_the_slice_lengths_for_every_n(rows):
    x = formula.Col.from_values(np.ones(rows), np.ones(rows, dtype=bool))
    for n in (1, 1.5, 2, 3, 5, 12, 39, 40, 41, 121, 122, 500, 2.5, 1e9):
        assert formula.movavg_additions([x, float(n)], rows) == slice_lengths(rows, float(n)), (rows, n)
    assert formula.movavg_additions([x], rows) == slice_lengths(rows, 3.0), "n absent means 3"
    # Decision P15: n must be a present number of at least 1 (checked before the cost is charged).
    for n in (0.0, -0.0, 0.5, -1.0, -40.0, math.nan, math.inf, -math.inf, "7", "abc", None, formula.Col.missing(rows)):
        with pytest.raises(FormulaError) as caught:
            formula.movavg_additions([x, n], rows)
        assert (caught.value.key, caught.value.arg) == ("argKind", "movavg"), (rows, n)


def test_one_budget_of_ten_to_the_eight_cell_operations_per_formula():
    rows = 10_000
    x = {"x": [None if i % 7 == 3 else float(i) for i in range(rows)]}
    # movavg(x, 19996) adds 10,000 x 19,997 - 9,998 x 9,999 = 99,999,998 cells; 19996 + 0 * 1 spends 2 more: exactly 10^8.
    assert isinstance(one("movavg([x], 19996 + 0 * 1)", x, rows), formula.Col)
    assert failure("movavg([x], 19996 + 0 * (1 + 1))", x, rows) == ("tooCostly", "movavg"), "10^8 + 1, refused before it runs"
    assert failure("0 * 1 + movavg([x], 1e9)", x, rows) == ("tooCostly", "movavg"), "every window over all rows"
    assert failure("movavg([x], 1e9) + 0", x, rows) == ("tooCostly", "+"), "the operator at which the budget runs out"
    assert failure("-movavg([x], 1e9)", x, rows) == ("tooCostly", "-")
    assert failure("abs(movavg([x], 1e9))", x, rows) == ("tooCostly", "abs")
    # Decision P15: a negative or an infinite n is an argument error, not a cost.
    assert failure("movavg([x], -15000)", x, rows) == ("argKind", "movavg") and failure("movavg([x], 1e400)", x, rows) == ("argKind", "movavg")
    # Element-wise operations and functions alone: 499 additions of a 200,000-row column and sum reading it spend exactly 10^8.
    z, chain = {"z": [1.0] * 200_000}, "[z]" + "+[z]" * 499
    assert one(f"sum({chain})", z, 200_000) == 1e8
    assert failure(f"sum({chain}, 1)", z, 200_000) == ("tooCostly", "sum"), "one more cell read"
    assert failure(f"sum({chain}) + 0", z, 200_000) == ("tooCostly", "+"), "two scalars cost 1"


def test_at_most_64_intermediate_columns_alive_at_once():
    x = {"x": [1.0, 2.0, 3.0, 4.0]}

    def live(k):
        return "sum(" + ",".join(["[x]+0"] * k) + ")"

    assert one(live(64), x, 4) == 640.0, "64 computed arguments waiting for sum"
    assert failure("[x]*1+" + live(64), x, 4) == ("tooCostly", "+"), "the 65th is made by +"
    assert failure("abs([x])*1+" + live(64), x, 4) == ("tooCostly", "+")
    assert one("[x]+" + live(64), x, 4).vals[0] == 641.0, "a column name is not an intermediate column"
    assert one("sum(" + ",".join(["[x]"] * 64) + ") + [x]*1", x, 4).vals[0] == 641.0, "consumed columns are released"
    assert failure("sum([x]*1, " + live(64) + ")", x, 4) == ("tooCostly", "+")


# ---- refusals ----------------------------------------------------------------------------------------------------------------------

def plain_inputs(formulas, columns=None, rows=3, extra=()):
    """Inputs with data columns `columns` (name -> list) and `x` = 0, 1, 2…; `extra` names data columns added after the c columns."""
    columns = columns or {}
    names = ["x", *(f"c{j}" for j in range(len(columns))), *extra]
    data = [list(map(float, range(rows))), *columns.values(), *([[1.0] * rows] * len(extra))]
    values = np.array([[0.0 if v is None else v for v in column] for column in data], dtype="<f8")
    valid = np.array([[v is not None for v in column] for column in data], dtype="u1")
    settings = {"version": 1, "formulas": [f if isinstance(f, dict) else {"name": f"r{k}", "formula": f, "interp": False}
                                           for k, f in enumerate(formulas)],
                "columns": [{"name": name} for name in columns]}
    meta = {"version": 1, "rows": rows, "columns": [{"name": name, "unit": ""} for name in names]}
    return {"settings": settings, "data": meta, "data_values": values, "data_valid": valid}


def refused(inputs, code, field):
    with pytest.raises(MethodError) as caught:
        core_columns.parse(inputs)
    assert (caught.value.code, caught.value.field) == (code, field)


def with_settings(change):
    inputs = plain_inputs(["1"])
    change(inputs["settings"])
    return inputs


def test_settings_are_closed_and_name_the_field_at_fault():
    base = plain_inputs(["1"])
    assert core_columns.parse(base).formulas[0].tree == ("num", 1.0)
    cases = [
        (lambda s: s.update(version=2), "UNSUPPORTED_INPUT", "settings"),
        (lambda s: s.update(version=True), "UNSUPPORTED_INPUT", "settings"),
        (lambda s: s.update(other=1), "INVALID_REQUEST", "settings"),
        (lambda s: s.pop("columns"), "INVALID_REQUEST", "settings"),
        (lambda s: s.update(formulas={}), "INVALID_REQUEST", "settings.formulas"),
        (lambda s: s.update(formulas=[]), "INVALID_REQUEST", "settings.formulas"),
        (lambda s: s.update(formulas=[{"name": "a", "formula": "1"}]), "INVALID_REQUEST", "settings.formulas"),
        (lambda s: s.update(formulas=[{"name": "a", "formula": 1, "interp": False}]), "INVALID_REQUEST", "settings.formulas"),
        (lambda s: s.update(formulas=[{"name": "a", "formula": "1", "interp": 1}]), "INVALID_REQUEST", "settings.formulas"),
        (lambda s: s.update(formulas=[{"name": "a", "formula": "1" * 4097, "interp": False}]), "INVALID_REQUEST", "settings.formulas"),
        (lambda s: s.update(formulas=[{"name": "", "formula": "1", "interp": False}]), "INVALID_REQUEST", "settings.formulas.name"),
        (lambda s: s.update(formulas=[{"name": "__proto__", "formula": "1", "interp": False}]), "INVALID_REQUEST", "settings.formulas.name"),
        (lambda s: s.update(formulas=[{"name": "é" * 129, "formula": "1", "interp": False}]), "INVALID_REQUEST", "settings.formulas.name"),
        (lambda s: s.update(formulas=[{"name": "a", "formula": "1", "interp": False}] * 257), "LIMIT_EXCEEDED", "settings.formulas"),
        (lambda s: s.update(columns={}), "INVALID_REQUEST", "settings.columns"),
        (lambda s: s.update(columns=[{"name": 1}]), "INVALID_REQUEST", "settings.columns"),
        (lambda s: s.update(columns=[{"name": "a", "unit": ""}]), "INVALID_REQUEST", "settings.columns"),
        (lambda s: s.update(columns=[{"name": "x" * 4097}]), "INVALID_REQUEST", "settings.columns"),
    ]
    for change, code, field in cases:
        refused(with_settings(change), code, field)
    refused({"settings": base["settings"]}, "INVALID_REQUEST", "inputs")


def test_bounds_of_the_settings_at_their_limit_are_accepted():
    at_limit = with_settings(lambda s: s.update(formulas=[{"name": "é" * 128, "formula": "1" * 4096, "interp": True}] * 256))
    snapshot = core_columns.parse(at_limit)
    assert len(snapshot.formulas) == 256 and snapshot.formulas[0].tree == ("num", float("1" * 4096))


def test_the_data_table_must_carry_exactly_the_named_columns():
    ok = plain_inputs(["[a] + depth"], {"a": [1.0, 2.0, 3.0]}, extra=("depth",))
    assert core_columns.parse(ok)
    refused(plain_inputs(["[a]"], {"a": [1.0, 2.0, 3.0]}, extra=("depth",)), "INVALID_REQUEST", "data.columns")
    refused(plain_inputs(["depth + age"], extra=("depth",)), "INVALID_REQUEST", "data.columns")
    refused(plain_inputs(["age + depth"], extra=("age", "depth")), "INVALID_REQUEST", "data.columns")
    inputs = plain_inputs(["1"], {"a": [1.0, 2.0, 3.0]})
    inputs["settings"]["columns"].append({"name": "b"})
    refused(inputs, "INVALID_REQUEST", "data.columns")
    inputs = plain_inputs(["1"])
    inputs["data"]["columns"][0]["name"] = "c0"
    refused(inputs, "INVALID_REQUEST", "data.columns")


def test_an_output_table_beyond_the_limits_is_refused_before_any_evaluation():
    rows = validation.MAX_TABLE_DATA_BYTES // (9 * 9)             # 103,563 rows: 9 formulas fit, 10 do not
    core_columns.parse(plain_inputs(["1"] * 9, rows=rows))
    refused(plain_inputs(["1"] * 10, rows=rows), "LIMIT_EXCEEDED", "settings.formulas")
    core_columns.parse(plain_inputs(["1"] * 256, rows=3640))
    refused(plain_inputs(["1"] * 256, rows=3641), "LIMIT_EXCEEDED", "settings.formulas")


# ---- the error columns -------------------------------------------------------------------------------------------------------------

def long_failures(count=256, length=4000):
    """`count` formulas that fail with long arguments: noCol, unkFn, extra and badChar of non-ASCII text."""
    makers = [lambda k: f"[{'n' * (length - 8)}{k:04d}]", lambda k: f"f{'u' * (length - 10)}{k:04d}(1)", lambda k: "1 '" + "é" * (length // 2 - 4) + "'",
              lambda k: "€", lambda k: "(1", lambda k: "col()"]
    return [makers[k % len(makers)](k) for k in range(count)]


def test_256_failing_formulas_with_long_arguments_are_packed_in_full():
    result = evaluate(plain_inputs(long_failures()))
    errors = core_columns.decode_errors(result.columns)
    assert result.summary == {"rows": 3, "errors": 256} and len(errors) == 256
    keys = [key for _, key, _ in errors]
    assert keys[:6] == ["noCol", "unkFn", "extra", "badChar", "expected", "invalid"]
    assert len(errors[0][2].encode()) == 3996 and errors[2][2] == "é" * 1996 and errors[3][2] == "€" and errors[5][2] is None
    columns = result.columns
    assert columns["error_key"].dtype == np.dtype("u1") and columns["error_key"].shape == (256,)
    assert columns["error_arg_offsets"].dtype == np.dtype("<u4") and columns["error_arg_offsets"].shape == (257,)
    assert columns["error_arg_offsets"][-1] == columns["error_arg_bytes"].size and columns["error_arg_bytes"].dtype == np.dtype("u1")
    assert not columns["columns_valid"].any()


def test_a_result_without_errors_has_empty_argument_bytes():
    result = evaluate(plain_inputs(["1"]))
    assert result.summary == {"rows": 3, "errors": 0} and result.columns["error_arg_bytes"].shape == (0,)
    assert result.columns["error_key"].tolist() == [0] and result.columns["error_arg_offsets"].tolist() == [0, 0]


def test_error_codes_follow_the_contract_table():
    assert core_columns.ERROR_KEYS == ("noBracket", "noQuote", "badChar", "expected", "incomplete", "unexpected", "extra", "unkFn",
                                       "invalid", "colOnly", "noCol", "argKind", "tooManyTokens", "tooDeep", "tooManyArgs", "tooCostly")
    contract = (Path(__file__).resolve().parents[1] / "docs" / "roadmap-engine-contract.md").read_text(encoding="utf-8")
    row = "| `error_key` codes |"
    assert row in contract
    line = next(text for text in contract.splitlines() if text.startswith(row))
    assert [part.split("`")[1] for part in line.split(row)[1].split(",")] == list(core_columns.ERROR_KEYS)


# ---- the worst accepted formulas finish within the interactive deadline --------------------------------------------------------------

LARGEST_ROWS_ONE_COLUMN = validation.MAX_TABLE_DATA_BYTES // (2 * 9)      # 466,033 rows: x and one data column (contract §4)


def timed(inputs):
    started = time.perf_counter()
    result = evaluate(inputs)
    elapsed = time.perf_counter() - started
    assert elapsed < specs.INTERACTIVE_DEADLINE, f"{elapsed:.1f} s is beyond the job deadline"
    return result, elapsed


def worst_tokens_formula():
    """1,024 tokens nesting 64 deep over a column: 61 parentheses around abs( ... ), inside which ln([a]^2) reaches depth 64."""
    unit = "-[a]*[a]/[a]+sqrt([a])-ln([a]^2)+"
    text = "(" * 61 + "abs(" + unit * 47 + "[a])" + ")" * 61 + "+[a]+-[a]"
    deeper = "(" * 62 + "abs(" + unit * 47 + "[a])" + ")" * 62 + "+-[a]"
    assert len(formula.tokenize(text)) == len(formula.tokenize(deeper)) == 1024
    assert failure(deeper)[0] == "tooDeep"
    return text


def worst_power_formula(powers):
    """``powers`` ECMAScript ``^`` (one Python call of ``js_pow`` per cell, the slowest operation per cell) in groups of at most 63
    (right-nested, depth 63) joined by ``+``."""
    groups = [63] * (powers // 63) + ([powers % 63] if powers % 63 else [])
    return "+".join("^".join(["[a]"] * (k + 1)) for k in groups)


def test_the_worst_accepted_formulas_finish_within_the_interactive_deadline():
    rows = LARGEST_ROWS_ONE_COLUMN
    a = [1.0 + float(i % 97) / 1000 for i in range(rows)]      # powers of these stay finite, so every cell is computed
    operations = int(formula.MAX_OPERATIONS // rows)           # 214 element-wise operations of a column fit the budget
    assert operations == 214
    # Decision Z18: the worst formula of card M8.5.8h (about 420 operations of a column) is refused when the budget runs out.
    result, tokens_time = timed(plain_inputs([worst_tokens_formula()], {"a": a}, rows=rows))
    assert result.summary["errors"] == 1 and result.columns["error_key"].tolist() == [core_columns.ERROR_CODES["tooCostly"]]
    # 211 powers and 3 additions: 214 x 466,033 = 99,731,062 cell operations (accepted); one more power is refused at the last +.
    text = worst_power_formula(211)
    assert len(formula.tokenize(text)) <= formula.MAX_TOKENS
    result, power_time = timed(plain_inputs([text], {"a": a}, rows=rows))
    assert result.summary["errors"] == 0 and result.columns["columns_valid"].all()
    # movavg at the budget: n = 213 adds rows x 213 - 106 x 107 = 99,253,687 cells, n = 215 adds 100,185,539 (refused).
    assert formula.movavg_additions([formula.Col.missing(rows), 213.0], rows) <= 1e8 < formula.movavg_additions([formula.Col.missing(rows), 215.0], rows)
    result, movavg_time = timed(plain_inputs(["movavg([a], 213)", "movavg([a], 215)"], {"a": a}, rows=rows))
    assert result.summary == {"rows": rows, "errors": 1} and result.columns["columns_valid"][0].all()
    print(f"on {rows} rows: the 1,024-token formula refused in {tokens_time:.2f} s; 211 powers and 3 additions {power_time:.2f} s; "
          f"movavg at the budget {movavg_time:.2f} s")


MOVAVG_ARGUMENTS = [("1", 1.0), ("1.5", 1.5), ("2", 2.0), ("3", 3.0), ("4", 4.0), ("5", 5.0), ("9", 9.0), ("41", 41.0), ("2*3", 6.0),
                    ("1e9", 1e9), ("if(0, 1)", 3.0)]


@pytest.mark.parametrize("rows", [1, 2, 5, 17, 40])
def test_movavg_windows_equal_a_transcription_of_the_window_rule(rows):
    rng = np.random.default_rng(rows)
    values = [None if rng.random() < 0.2 else float(rng.normal()) * 10.0 ** int(rng.integers(-3, 4)) for _ in range(rows)]
    for argument, number in MOVAVG_ARGUMENTS:
        got = one(f"movavg([a], {argument})", {"a": values}, rows)
        h = float(np.floor(np.float64(number) / 2))
        want = []
        for i in range(rows):
            cells = [v for v in values[int(max(0.0, i - h)):int(min(i + h + 1, rows))] if v is not None]
            total = 0.0
            for v in cells:
                total += v
            want.append(total / len(cells) if cells else None)
        got_cells = [float(got.vals[i]).hex() if got.kind[i] == formula.NUM else None for i in range(rows)]
        assert got_cells == [None if v is None else v.hex() for v in want], (rows, argument)


# ---- registration and transport through the real coordinator and worker ---------------------------------------------------------

def test_the_method_is_registered_and_agrees_with_the_method_table():
    entry = specs.METHOD_SPECS[specs.CORE_COLUMNS]
    assert registry.get(specs.CORE_COLUMNS) is core_columns and core_columns.NAME == specs.CORE_COLUMNS
    assert entry.inputs is specs.METHOD_INPUTS[specs.CORE_COLUMNS] and set(entry.inputs) == set(core_columns.INPUT_NAMES)
    assert entry.inputs == {"settings": ("utf8json", 1, True), "data": ("utf8json", 1, True), "data_values": ("f64le", 2, True),
                            "data_valid": ("u8", 2, True)}
    assert (entry.scope, entry.priorities, entry.families, entry.dimensions, entry.tables) == ("core", ("interactive",), (), ("rows",), ("columns",))


def test_cancellation_is_polled_while_evaluating_and_leaves_no_result():
    polls = []

    def cancelled():
        polls.append(1)
        return len(polls) > 3
    rows = 100_000
    snapshot = core_columns.parse(plain_inputs(["movavg([a], 999)"], {"a": [1.0] * rows}, rows=rows))
    with pytest.raises(Cancelled):
        core_columns.run(snapshot, cancelled=cancelled)


@pytest.fixture
def engine():
    coordinator, session = new_coordinator()
    try:
        yield coordinator, session
    finally:
        coordinator.close()


def columns_job(coordinator, session, inputs, *, target=None, revision=1):
    handle = put_json(coordinator, inputs["settings"])
    values, valid = np.ascontiguousarray(inputs["data_values"]), np.ascontiguousarray(inputs["data_valid"])
    buffers = {"settings": handle, "data": put_json(coordinator, inputs["data"]),
               "data_values": put(coordinator, values.tobytes(), "f64le", list(values.shape)),
               "data_valid": put(coordinator, valid.tobytes(), "u8", list(valid.shape))}
    return run(session, specs.CORE_COLUMNS, "core", buffers, coordinator.store.buffers[handle].expected_hash, target=target, revision=revision)


def download(coordinator, session, result):
    """The result's columns, read with `buffer.read` in chunks of at most MAX_CHUNK bytes and cut up by the layout."""
    item, data = result["outputs"]["result"], bytearray()
    while len(data) < item["byte_length"]:
        asked = request(session, "buffer.read", {"handle": item["handle"], "offset": len(data),
                                                 "byte_length": min(MAX_CHUNK, item["byte_length"] - len(data))})
        coordinator.receive(asked)
        data += frames(coordinator)[1][asked["id"]]
    return {name: np.frombuffer(bytes(data), dtype=section_fixtures.DTYPES[part["dtype"]], count=int(np.prod(part["shape"])),
                                offset=part["offset"]).reshape(part["shape"]) for name, part in result["layout"].items()}


def answer(coordinator, job):
    coordinator.receive(job)
    run_until_idle(coordinator)
    return frames(coordinator)[0][job["id"]]


@pytest.mark.parametrize("name", ["errors", "names-and-tokens", "chains", "interp-gaps", "overflow-kept", "round-ties", "random-14",
                                  "rows-100000"])
def test_fixtures_through_method_run_of_the_real_coordinator_and_worker(engine, name):
    coordinator, session = engine
    case = load(name)
    response = answer(coordinator, columns_job(coordinator, session, inputs_of(case), revision=4))
    assert response["status"] == "ok", response
    result = response["result"]
    assert (result["method"], result["scope"], result["revision"]) == ("core.columns/1", "core", 4)
    assert set(result["layout"]) == {"columns_values", "columns_valid", "error_key", "error_arg_offsets", "error_arg_bytes"}
    assert_matches(case, result["dimensions"], download(coordinator, session, result), result["tables"], result["summary"])
    assert unpinned(coordinator)


def test_256_failing_formulas_with_long_arguments_through_the_coordinator(engine):
    coordinator, session = engine
    response = answer(coordinator, columns_job(coordinator, session, plain_inputs(long_failures())))
    assert response["status"] == "ok", response
    result = response["result"]
    assert result["summary"] == {"rows": 3, "errors": 256}
    layout = result["layout"]
    assert (layout["error_key"]["dtype"], layout["error_key"]["shape"]) == ("u8", [256])
    assert (layout["error_arg_offsets"]["dtype"], layout["error_arg_offsets"]["shape"]) == ("u32le", [257])
    columns = download(coordinator, session, result)
    assert core_columns.decode_errors(columns) == core_columns.decode_errors(evaluate(plain_inputs(long_failures())).columns)
    assert layout["error_arg_bytes"]["byte_length"] > 256 * 1024 // 2, "the arguments travel in full, not cut to 128 bytes"
    assert unpinned(coordinator)


def test_a_refusal_reaches_the_client_naming_the_field(engine):
    coordinator, session = engine
    inputs = plain_inputs(["[a]"], {"a": [1.0, 2.0, 3.0]}, extra=("depth",))
    error = answer(coordinator, columns_job(coordinator, session, inputs))["error"]
    assert (error["code"], error["details"]) == ("INVALID_REQUEST", {"field": "data.columns"}) and unpinned(coordinator)
    error = answer(coordinator, columns_job(coordinator, session, plain_inputs(["1"] * 10, rows=103_563)))["error"]
    assert (error["code"], error["details"]) == ("LIMIT_EXCEEDED", {"field": "settings.formulas"}) and unpinned(coordinator)


def test_a_waiting_job_is_cancelled_and_a_newer_revision_supersedes_the_older_ones(engine):
    coordinator, session = engine
    rows = LARGEST_ROWS_ONE_COLUMN
    slow = plain_inputs(["movavg([a], 213)"] * 5, {"a": [1.0] * (rows // 5)}, rows=rows // 5)
    target, other = str(uuid4()), str(uuid4())
    running = columns_job(coordinator, session, slow, target=target, revision=1)
    waiting_cancel = columns_job(coordinator, session, slow, target=other)
    waiting_old = columns_job(coordinator, session, slow, target=target, revision=2)
    newest = columns_job(coordinator, session, plain_inputs(["[a] * 2"], {"a": [1.0, None, 3.0]}), target=target, revision=3)
    coordinator.receive(running)
    coordinator.receive(waiting_cancel)
    coordinator.receive(request(session, "job.cancel", {"request_id": waiting_cancel["id"]}))
    assert frames(coordinator)[0][waiting_cancel["id"]]["status"] == "cancelled"
    coordinator.receive(waiting_old)                           # supersedes the running job of the same target
    coordinator.receive(newest)                                # supersedes the waiting job: answered `cancelled` at once
    assert frames(coordinator)[0][waiting_old["id"]]["status"] == "cancelled"
    run_until_idle(coordinator)
    responses = frames(coordinator)[0]
    assert responses[running["id"]]["status"] == "cancelled", "the running job polls the cancellation while it evaluates"
    result = responses[newest["id"]]["result"]
    assert responses[newest["id"]]["status"] == "ok" and result["revision"] == 3 and result["summary"] == {"rows": 3, "errors": 0}
    columns = download(coordinator, session, result)
    assert columns["columns_values"].tolist() == [[2.0, 0.0, 6.0]] and columns["columns_valid"].tolist() == [[1, 0, 1]]
    assert unpinned(coordinator)
