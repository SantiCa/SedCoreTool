"""Age models of down-core records: read from text, applied to depths and inverted to ages.

Public functions of slice (a) (decision Z17). They read and interpolate exactly as the engine methods ``core.age_model/1``,
``core.bacon/1``, ``core.ages/1`` and ``core.depths/1`` do (contract §9.8, §9.10, §9.11; TECHNICAL_DOCUMENTATION §5 and §25.2), by
calling the same readers (``methods/core_age_model.py::read_age_model``, ``methods/core_bacon.py::read_bacon``) and kernels
(``kernels/ages.py``). The text readers follow the program's JavaScript and the reading rules decided for them (card M8.5.8p1: lines
end at CR, LF or CRLF; a missing and an empty range cell are alike; the age, depth and range columns of a header are chosen as
contract §9.11 says; a Bacon table is split like an age-model line); the quirks of the JavaScript that other cards correct are not
promised.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .kernels.ages import interpolate_age, interpolate_depth
from .kernels.formula import number_to_string
from .methods.core_age_model import read_age_model
from .methods.core_bacon import AGE_UNITS, CENTERS, UNIT_TO_CM, read_bacon

# Years per age unit of a Bacon table's converted ages: the divisors of ``core.bacon/1``, plus "yr BP", which is years (divisor 1).
AGE_UNIT_YEARS = {unit: divisor for divisor, unit in AGE_UNITS.items()} | {"yr BP": 1}


def _model_column(value, name: str) -> np.ndarray:
    try:
        column = np.array(value, dtype=float)               # a private copy
    except (TypeError, ValueError):
        raise TypeError(f"AgeModel.{name} must be a sequence of numbers") from None
    if column.ndim != 1:
        raise ValueError(f"AgeModel.{name} must be one-dimensional")
    if not np.isfinite(column).all():
        raise ValueError(f"AgeModel.{name} must hold finite numbers only")
    column.flags.writeable = False
    return column


@dataclass(frozen=True, eq=False)
class AgeModel:
    """A core's age model: ages (and optionally an age range) at increasing depths.

    ``depth``, ``age``, ``age_min`` and ``age_max`` are read-only float64 arrays of equal length (at least 2 rows), finite, with
    ``depth`` strictly increasing; ``age_min`` and ``age_max`` are both ``None`` when the model has no range, and otherwise
    ``age_min <= age <= age_max`` in every row. Ages may decrease downwards (a reversal). Units are those of the source and are not
    converted. ``reversals`` (computed) is the number of rows whose age is smaller than the age of the row above. ``range_ignored``
    and ``bacon`` describe how a text was read (see ``parse_age_model``); they are 0 and False for a model built by hand.

    Raises ``TypeError`` for a column that is not a sequence of numbers and ``ValueError`` for any other rule above. Instances are
    immutable and compare by identity.
    """

    depth: np.ndarray
    age: np.ndarray
    age_min: np.ndarray | None = None
    age_max: np.ndarray | None = None
    reversals: int = field(init=False)
    range_ignored: int = 0
    bacon: bool = False

    def __post_init__(self):
        depth, age = _model_column(self.depth, "depth"), _model_column(self.age, "age")
        if depth.size != age.size:
            raise ValueError("AgeModel.depth and AgeModel.age must have the same length")
        if depth.size < 2:
            raise ValueError("an age model needs at least two rows")
        with np.errstate(over="ignore"):
            increasing = np.all(np.diff(depth) > 0)
        if not increasing:
            raise ValueError("AgeModel.depth must be strictly increasing")
        if (self.age_min is None) != (self.age_max is None):
            raise ValueError("AgeModel.age_min and AgeModel.age_max must both be given or both be None")
        low = high = None
        if self.age_min is not None:
            low, high = _model_column(self.age_min, "age_min"), _model_column(self.age_max, "age_max")
            if low.size != depth.size or high.size != depth.size:
                raise ValueError("AgeModel.age_min and AgeModel.age_max must have the length of AgeModel.depth")
            if not np.all(low <= age) or not np.all(age <= high):
                raise ValueError("the age range must contain the age in every row (age_min <= age <= age_max)")
        if type(self.range_ignored) is not int or self.range_ignored < 0:
            raise TypeError("AgeModel.range_ignored must be a non-negative integer")
        if type(self.bacon) is not bool:
            raise TypeError("AgeModel.bacon must be True or False")
        for name, value in (("depth", depth), ("age", age), ("age_min", low), ("age_max", high)):
            object.__setattr__(self, name, value)
        object.__setattr__(self, "reversals", int(np.count_nonzero(age[1:] < age[:-1])))


def _text(text) -> str:
    if not isinstance(text, str):
        raise TypeError(f"text must be a str, not {type(text).__name__}")
    return text


def _choice(value, name: str, choices) -> str:
    if not isinstance(value, str):
        raise TypeError(f"{name} must be a str, not {type(value).__name__}")
    if value not in choices:
        raise ValueError(f"unknown {name} {value!r}; expected one of {', '.join(repr(c) for c in choices)}")
    return value


def parse_age_model(text: str) -> AgeModel:
    """The age model of an age-model text, read as the program reads its age box (TECHNICAL_DOCUMENTATION §5).

    Lines that are empty or start with ``#`` are skipped. A first line holding text is a header that names the depth, age, minimum
    and maximum columns (English or Spanish names); without one, the columns are depth, age and optionally minimum and maximum.
    Cells are separated by ``;`` or tabs (a decimal comma is then accepted), commas or spaces. A row without a finite depth and age
    is dropped. Rows are sorted by depth and identical rows merged. The range is kept only when every row has a finite minimum and
    maximum around its age; otherwise the model has no range, and ``range_ignored`` counts the rows that broke the rule when the
    header named both range columns. ``bacon`` is True when the header is that of a Bacon age-depth table pasted as it is.

    Raises ``TypeError`` when ``text`` is not a str, and ``ValueError`` naming the depth when one depth has two different rows, or
    when fewer than two rows remain.
    """
    model = read_age_model(_text(text))
    if model["issue"] == "dupDepth":
        raise ValueError(f"depth {model['issue_depth']!r} has two different rows in the age model; write a hiatus as two depths a "
                         "small distance apart")
    if model["depth"].size < 2:
        raise ValueError("the age model has fewer than two usable rows; it needs at least two rows with a finite depth and age")
    return AgeModel(model["depth"], model["age"], model["age_min"], model["age_max"], range_ignored=int(model["range_ignored"]),
                    bacon=bool(model["bacon"]))


def bacon_age_model(text: str, *, center: str = "median", depth_unit: str = "cm", age_unit: str = "ka") -> AgeModel:
    """The age model the program reads from a Bacon age-depth table (``*_ages.txt`` of rbacon) opened in its age box.

    The header must name ``depth``, ``min``, ``max`` and ``median`` or ``mean`` (cells separated by commas, semicolons, tabs or
    spaces). Each row with four finite values becomes depth = Bacon depth (cm) in ``depth_unit`` ("mm", "cm" or "m"), and age,
    minimum and maximum = the Bacon value (calendar years) divided by the years of ``age_unit`` ("a" and "yr BP": years, divisor 1;
    "ka": 1,000; "Ma": 1,000,000); the age is the ``center`` column ("median" or "mean"; the other one when the table lacks it).
    Every value is rounded to 8 significant digits, ties away from zero. The rows are then read as ``parse_age_model`` reads the
    converted text, so its rules (sorting, merging, the range) apply.

    Raises ``TypeError`` when an argument is not a str; ``ValueError`` for an unknown ``center``, ``depth_unit`` or ``age_unit``,
    when the text is not a Bacon table with at least two complete rows, when a converted value overflows, and as
    ``parse_age_model``.
    """
    text = _text(text)
    center = _choice(center, "center", CENTERS)
    depth_unit = _choice(depth_unit, "depth_unit", tuple(UNIT_TO_CM))
    age_unit = _choice(age_unit, "age_unit", tuple(AGE_UNIT_YEARS))
    rows = read_bacon(text, center, depth_unit, AGE_UNIT_YEARS[age_unit])
    if rows.shape[1] == 0:
        raise ValueError("the text is not a Bacon age-depth table: it needs a header naming depth, min, max and median or mean, "
                         "and at least two rows with four finite values")
    if not np.isfinite(rows).all():
        raise ValueError("a converted value of the Bacon table overflows (it is beyond the range of a float64)")
    # The program writes these numbers into its age box as text (`agemodel.js::baconRowsText`) and reads that text back.
    converted = "\n".join(", ".join(number_to_string(float(value)) for value in row) for row in rows.T)
    return parse_age_model(converted)


def _numbers(values, name: str) -> np.ndarray:
    try:
        return np.asarray(values, dtype=float)
    except (TypeError, ValueError):
        raise TypeError(f"{name} must be numbers") from None


def _finite_inside(values: np.ndarray, inside: np.ndarray) -> np.ndarray:
    """``values``, refused when a value inside the model is not finite (an interpolation that overflows, as the methods refuse)."""
    if not np.isfinite(values[inside]).all():
        raise ValueError("an interpolated value overflows (the age model's values are too large for a float64)")
    return values


def _age_model(model) -> AgeModel:
    if not isinstance(model, AgeModel):
        raise TypeError(f"model must be an AgeModel, not {type(model).__name__}")
    return model


def ages_at(model: AgeModel, depths) -> pd.DataFrame:
    """The ages of ``depths`` through ``model``, by linear interpolation between neighbouring model rows (TECHNICAL_DOCUMENTATION §5).

    ``depths`` is a one-dimensional sequence of numbers in the model's depth unit. The result has one row per depth, in order (the
    index of a pandas Series is kept, otherwise 0, 1, ...), and the columns ``age`` and, when the model has a range, ``age_min``
    and ``age_max`` interpolated the same way. A depth outside [first, last] model depth (both ends included), or NaN, gives NaN:
    there is no extrapolation. Ages may decrease downwards and are interpolated as given.

    Raises ``TypeError`` when ``model`` is not an ``AgeModel`` or ``depths`` are not numbers; ``ValueError`` when ``depths`` is not
    one-dimensional or an interpolated value overflows.
    """
    model = _age_model(model)
    query = _numbers(depths, "depths")
    if query.ndim != 1:
        raise ValueError("depths must be one-dimensional")
    series = {"age": model.age}
    if model.age_min is not None:
        series |= {"age_min": model.age_min, "age_max": model.age_max}
    inside = np.isfinite(query) & (query >= model.depth[0]) & (query <= model.depth[-1])
    with np.errstate(over="ignore", invalid="ignore"):      # an overflow is refused below, not warned about
        columns = {name: _finite_inside(interpolate_age(query, model.depth, values), inside) for name, values in series.items()}
    index = depths.index if isinstance(depths, pd.Series) else None
    return pd.DataFrame(columns, index=index)


def depths_at(model: AgeModel, ages) -> np.ndarray:
    """The depths of ``ages`` through the inverted ``model`` (TECHNICAL_DOCUMENTATION §5), as an array of the shape of ``ages``.

    The model's (age, depth) pairs are sorted by age, equal ages keeping their depths in increasing order, and each age is
    interpolated linearly between the last pair whose age is at most that age (at most the second-to-last pair) and the next pair;
    when those two pairs have the same age, the first pair's depth is returned. Where ages decrease downwards the inverse is not a
    function of the age and the result is what this rule gives. An age outside [smallest, largest] model age, or NaN, gives NaN:
    there is no extrapolation. The model's range is not used.

    Raises ``TypeError`` when ``model`` is not an ``AgeModel`` or ``ages`` are not numbers; ``ValueError`` when an interpolated depth
    overflows.
    """
    model = _age_model(model)
    query = _numbers(ages, "ages")
    inside = np.isfinite(query) & (query >= model.age.min()) & (query <= model.age.max())
    with np.errstate(over="ignore", invalid="ignore"):      # an overflow is refused below, not warned about
        depths = np.asarray(interpolate_depth(query, model.depth, model.age), dtype=float)
    return _finite_inside(depths, inside)
