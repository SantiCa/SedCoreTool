"""Card M8.5.8p1: the age-model text and Bacon-table rules decided as P2-P9 (docs/roadmap.md "Decisions for card M8.5.8p").

Every input and expected result is written by hand (not taken from a regeneration); `tests/app/age-model-rules.test.mjs` holds the same
cases for the JavaScript. Tolerance: none; the numbers are exact decimals of the texts.
"""

import numpy as np
import pytest

from sedcoretool.kernels import jstext
from sedcoretool.methods import core_age_model, core_bacon
from sedcoretool.methods.errors import MethodError

BACON = {"version": 1, "center": "median", "depth_unit": "cm", "age_divisor": 1000}


def model(text):
    return core_age_model.read_age_model(text)


def columns(text, *names):
    m = model(text)
    return [m[name].tolist() if m[name] is not None else None for name in names]


def bacon_rows(text, **settings):
    """The converted rows as lists [depth, age, min, max], through the method (parse and run)."""
    table = np.frombuffer(text.encode("utf-8"), dtype="u1")
    result = core_bacon.run(core_bacon.parse({"settings": {**BACON, **settings}, "table_text": table}))
    return result.columns["rows_values"].T.tolist()


def test_p2_a_lone_cr_ends_a_line():
    assert list(jstext.iter_lines("a\rb\r\nc\nd e\r\r\n\n")) == ["a", "b", "c", "d e", "", "", ""]
    assert list(jstext.iter_lines("a b c")) == ["a b c"], "U+2028 and U+2029 stay whitespace inside a line"
    assert columns("10,1\r20,2\r30,3", "depth", "age") == [[10, 20, 30], [1, 2, 3]]
    assert columns("depth,age\r1,2\r\n3,4\n5,6\r", "depth", "age") == [[1, 3, 5], [2, 4, 6]]
    assert model("1 2 3 4")["depth"].size == 0, "one line of four cells: no second row"
    assert bacon_rows("depth min max median mean\r0 10 30 20 21\r5 40 90 60 62\r") == [[0, 0.02, 0.01, 0.03], [5, 0.06, 0.04, 0.09]]


def test_p3_an_absent_and_an_empty_range_cell_are_the_same_row():
    m = model("5,10\n5,10,\n6,11")
    assert m["issue"] is None
    assert (m["depth"].tolist(), m["age"].tolist(), m["age_min"]) == ([5, 6], [10, 11], None)


def test_p4_a_first_line_holding_infinity_is_data_not_a_header():
    assert columns("Infinity,5,1,9\n1,2,1,3\n3,4,3,5", "depth", "age", "age_min", "age_max") == [[1, 3], [2, 4], [1, 3], [3, 5]]


def test_p5_the_age_is_not_a_range_column_and_a_missing_depth_or_age_is_the_first_free_column():
    names = ("depth", "age", "age_min", "age_max")
    assert columns("depth,age_min,age,age_max\n1,2,3,4\n3,4,5,6", *names) == [[1, 3], [3, 5], [2, 4], [4, 6]]
    assert columns("depth,min.95%,max.95%,best,accrate\n1,10,30,20,5\n3,12,40,25,6", *names) == [[1, 3], [20, 25], [10, 12], [30, 40]]
    assert columns("Age, Tiefe\n1,2\n3,4", "depth", "age") == [[2, 4], [1, 3]]
    assert columns("x, depth_cm\n5,1\n6,2", "depth", "age") == [[1, 2], [5, 6]]


def test_p6_spanish_and_spaced_range_names_with_accents_in_either_case():
    names = ("depth", "age", "age_min", "age_max")
    assert columns("profundidad;edad;mínimo;máximo\n1,5;2,25;2;2,5\n3,5;4,75;4;5", *names) == [[1.5, 3.5], [2.25, 4.75], [2, 4], [2.5, 5]]
    assert columns("depth,age,MÍN,MÁX\n1,2,1,3\n4,5,4,6", "age", "age_min", "age_max") == [[2, 5], [1, 4], [3, 6]]
    assert columns("depth,age min,age,age max\n1,1,2,3\n4,4,5,6", "age", "age_min", "age_max") == [[2, 5], [1, 4], [3, 6]]
    assert columns("prof;edad;edad mín;edad máx\n1;2;1;3\n4;5;4;6", "age", "age_min", "age_max") == [[2, 5], [1, 4], [3, 6]]
    assert jstext.lower_ascii("MÍN MÁX Ñ") == "mín máx Ñ", "only the two accented capitals of the range names are added"


def test_p7_a_bacon_table_with_decimal_commas_is_split_like_an_age_model_line():
    table = "depth;min;max;median;mean\n10,5;1200,3;1300,1;1250,2;1251,0\n11,5;1300,4;1400,2;1350,3;1351,1\n"
    assert bacon_rows(table) == [[10.5, 1.2502, 1.2003, 1.3001], [11.5, 1.3503, 1.3004, 1.4002]]


def test_p7_an_empty_cell_is_not_a_number_so_its_row_is_dropped():
    table = "depth,min,max,median,mean\n,10,30,20,21\n5,40,90,60,62\n10,100,200,150,149\n"
    assert bacon_rows(table) == [[5, 0.06, 0.04, 0.09], [10, 0.15, 0.1, 0.2]]


def test_p8_comment_lines_of_a_bacon_table_are_skipped_and_the_header_may_follow_them():
    table = "# Bacon output\n  # another\ndepth min max median mean\n0 10 30 20 21\n5 40 90 60 62\n"
    assert bacon_rows(table) == [[0, 0.02, 0.01, 0.03], [5, 0.06, 0.04, 0.09]]


def test_p9_a_conversion_that_overflows_is_refused_naming_the_table_text():
    table = "depth min max median mean\n1e308 1 2 1.5 1.5\n5 1 2 1.5 1.5\n"
    with pytest.raises(MethodError) as caught:
        bacon_rows(table, depth_unit="mm")
    assert (caught.value.code, caught.value.field) == ("UNSUPPORTED_INPUT", "table_text")
    # fewer than two usable rows is "not a Bacon table", as in JavaScript
    assert bacon_rows("depth min max median mean\n1e308 1 2 1.5 1.5\n5 NA 2 1.5 1.5\n", depth_unit="mm") == []
