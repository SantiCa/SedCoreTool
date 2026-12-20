"""Computed columns: formulas evaluated over the columns of a table, as the program's Data tab evaluates them.

Public functions of slice (a) (decision Z17). The formula language and its evaluation are those of the engine method
``core.columns/1`` (contract §9.12; TECHNICAL_DOCUMENTATION §17.3 and §25.2): this module only turns a pandas DataFrame into the
method's columns and calls ``methods/core_columns.py::evaluate_formulas``, which uses the tokenizer, parser and evaluator of
``kernels/formula.py``. The language is the program's, as corrected by decisions P13-P21 of card M8.5.8p3: only operator tokens
act as operators, ``mean``, ``std`` and ``median`` pool every argument, a value that is not finite is missing at every step, a missing
or text condition of ``if`` gives missing, and the digits of ``round`` and the ``n`` of ``movavg`` must be present numbers (``movavg``
needs n >= 1).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from numbers import Real

import numpy as np
import pandas as pd

from .kernels.formula import Col, FormulaError
from .methods.core_columns import Snapshot, _parsed, evaluate_formulas

AXIS_NAMES = ("depth", "age")         # names that always mean the table's depth and age columns, never interpolated


@dataclass(frozen=True)
class Formula:
    """One computed column: its ``name``, the formula ``text`` (for example ``"[TOC] / [CaCO3] * 100"`` or ``"=movavg(ti, 5)"``)
    and whether the columns it names are first ``interpolate``d linearly along the axis over their missing cells.

    Raises ``TypeError`` when ``name`` or ``text`` is not a str or ``interpolate`` is not a bool, and ``ValueError`` when ``name`` is
    empty.
    """

    name: str
    text: str
    interpolate: bool = True

    def __post_init__(self):
        if not isinstance(self.name, str):
            raise TypeError(f"Formula.name must be a str, not {type(self.name).__name__}")
        if not self.name:
            raise ValueError("Formula.name must not be empty")
        if not isinstance(self.text, str):
            raise TypeError(f"Formula.text must be a str, not {type(self.text).__name__}")
        if type(self.interpolate) is not bool:
            raise TypeError("Formula.interpolate must be True or False")


def _number(cell) -> float:
    """A cell as a float, NaN unless it is a real number (a bool, a text or a date is not)."""
    if isinstance(cell, (bool, np.bool_)) or not isinstance(cell, Real):
        return math.nan
    try:
        return float(cell)
    except OverflowError:
        return math.nan


def _column(series: pd.Series) -> Col:
    """A column of ``data`` as the method receives it: a finite number is present, anything else is missing."""
    dtype = series.dtype
    if pd.api.types.is_bool_dtype(dtype) or pd.api.types.is_complex_dtype(dtype):
        values = np.full(len(series), np.nan)
    elif pd.api.types.is_numeric_dtype(dtype):
        values = series.to_numpy(dtype="float64", na_value=np.nan)
    else:
        values = np.array([_number(cell) for cell in series], dtype="float64")
    return Col.from_values(values, np.isfinite(values))


def computed_columns(data: pd.DataFrame, formulas, *, axis: str = "depth") -> tuple[pd.DataFrame, dict[str, str]]:
    """Evaluate ``formulas`` in order over the columns of ``data`` (TECHNICAL_DOCUMENTATION §17.3).

    A formula names columns of ``data`` (``[name]`` for any name, or a bare identifier) and the result of an earlier formula by its
    name, which then replaces a data column of that name for later formulas. ``depth`` and ``age`` always name the columns of those
    names (all missing when ``data`` has none) and are never interpolated. A cell is present when it is a finite real number;
    anything else (NaN, an infinity, a text, a bool, a missing value) is missing. When a formula's ``interpolate`` is True, every
    other column it names is first filled linearly along the column ``axis`` (the depth, or the age of a core without depths) over
    its missing cells, between the nearest present cells above and below, in row order; there is no extrapolation.

    Returns the computed columns as a DataFrame with the index of ``data``, one float64 column per formula name in order of first
    appearance (when several formulas share a name, the last one gives the column), NaN where a value is missing or not finite; and
    a dict from the name of each failed column to its error key (for example ``"noCol"``, ``"unkFn"``, ``"expected"``,
    ``"tooLong"``; the keys of the contract's Errors table). A failed column is NaN everywhere and does not replace a data column for
    later formulas. A formula's error is never raised.

    Raises ``TypeError`` when ``data`` is not a DataFrame, a column name of ``data`` is not a str, an item of ``formulas`` is not a
    ``Formula`` or ``axis`` is not a str; ``ValueError`` when ``data`` has two columns of the same name, or when a formula
    interpolates and ``axis`` is not a column of ``data``.
    """
    if not isinstance(data, pd.DataFrame):
        raise TypeError(f"data must be a pandas DataFrame, not {type(data).__name__}")
    formulas = list(formulas)
    for formula in formulas:
        if not isinstance(formula, Formula):
            raise TypeError(f"each formula must be a Formula, not {type(formula).__name__}")
    if not isinstance(axis, str):
        raise TypeError(f"axis must be a str, not {type(axis).__name__}")
    names = list(data.columns)
    for name in names:
        if not isinstance(name, str):
            raise TypeError(f"the column names of data must be str; {name!r} is not")
    if len(set(names)) != len(names):
        raise ValueError("data has two columns of the same name")
    if axis not in names and any(formula.interpolate for formula in formulas):
        raise ValueError(f"axis {axis!r} is not a column of data, and a formula interpolates along it")

    rows = len(data)
    columns = {name: _column(data[name]) for name in names}
    absent = Col.missing(rows)
    snapshot = Snapshot(formulas=[_parsed({"name": f.name, "formula": f.text, "interp": f.interpolate}) for f in formulas],
                        columns={name: column for name, column in columns.items() if name not in AXIS_NAMES},
                        x=columns.get(axis, absent), depth=columns.get("depth", absent), age=columns.get("age", absent), rows=rows)

    results, errors = {}, {}
    for formula, result in zip(formulas, evaluate_formulas(snapshot)):
        if isinstance(result, FormulaError):
            results[formula.name] = np.full(rows, np.nan)
            errors[formula.name] = result.key
        else:
            results[formula.name] = np.where(result.present(), result.vals, np.nan)
            errors.pop(formula.name, None)
    return pd.DataFrame(results, index=data.index, columns=list(results)), errors
