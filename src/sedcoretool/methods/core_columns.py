"""Engine method ``core.columns/1``: the computed columns of one core, evaluated in order.

Contract: docs/roadmap-engine-contract.md §9.12. The reference results are the fixtures of ``tests/fixtures/core_columns``, made by the
JavaScript calculation this method replaces (``app.js::applyComputedColumns`` with ``sheet.js``); they are reproduced within decision Z11.
The formula language (tokenizer, parser, evaluator, ``fillLinear``) is ``kernels/formula.py``; this module validates the inputs, runs
the formulas in order with the environment and ``interp`` rules of the contract, and packs the results.

An error of a formula is never a refusal: the formula's output column is missing everywhere and its key and argument travel in three
result columns (decision of 28 November 2026, option (b)): ``error_key`` (``u8[formulas]``, 0 = no error, else the code of the key in
``ERROR_KEYS``), ``error_arg_offsets`` (``u32le[formulas + 1]``) and ``error_arg_bytes`` (``u8[bytes]``, the arguments' full UTF-8 texts
one after another; formula k's argument is ``error_arg_bytes[offsets[k]:offsets[k + 1]]``, and it is null exactly for the keys outside
``KEYS_WITH_ARGUMENT``). The summary holds only ``rows`` and the number of errors, so it never approaches its 8 KiB bound.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..kernels.formula import MAX_FORMULA_BYTES, Col, FormulaError, column_result, evaluate, fill_linear, formula_refs, parse_formula
from .errors import Cancelled
from .validation import MAX_TABLE_DATA_BYTES, fail, record, table

NAME = "core.columns/1"
INPUT_NAMES = ("settings", "data", "data_values", "data_valid")
MAX_FORMULAS = 256
MAX_FORMULA_NAME_BYTES = 256
MAX_COLUMN_NAME_BYTES = 4096

# Codes 1..16 of the error keys a method can give, in the order of the contract's Errors table; 0 is "no error". `tooLong` and
# `tooManyCols` are decided by the page and have no code.
ERROR_KEYS = ("noBracket", "noQuote", "badChar", "expected", "incomplete", "unexpected", "extra", "unkFn", "invalid", "colOnly",
              "noCol", "argKind", "tooManyTokens", "tooDeep", "tooManyArgs", "tooCostly")
ERROR_CODES = {key: code for code, key in enumerate(ERROR_KEYS, start=1)}
KEYS_WITH_ARGUMENT = frozenset(("badChar", "expected", "unexpected", "extra", "unkFn", "noCol", "argKind", "tooManyArgs", "tooCostly"))


@dataclass
class Formula:
    name: str
    interp: bool
    tree: tuple | None                # None when the formula does not parse
    error: FormulaError | None        # the parse error
    refs: tuple                       # formulaRefs: the column names in order of first mention (none when it does not parse)


@dataclass
class Snapshot:
    """Validated inputs: the parsed formulas, the data columns by name, the axis ``x`` and the columns ``depth`` and ``age``."""
    formulas: list
    columns: dict                     # settings.columns[j].name -> Col of c<j>
    x: Col
    depth: Col
    age: Col
    rows: int


@dataclass
class Result:
    """``dimensions`` = rows. ``columns`` holds the cells of the table ``columns`` (``columns_values`` f64 [formulas, rows] and
    ``columns_valid`` u8) and the three error columns; ``tables`` describes the table and ``summary`` is ``{"rows", "errors"}``."""
    dimensions: dict
    columns: dict
    tables: dict
    summary: dict


def _utf8_length(value: str, field: str) -> int:
    try:
        return len(value.encode("utf-8"))
    except UnicodeEncodeError:            # a lone surrogate: not text a client can send
        fail("INVALID_REQUEST", field)


def _settings(value) -> tuple[list, list]:
    record(value, ("version", "formulas", "columns"), "settings")
    if type(value["version"]) is not int or value["version"] != 1:
        fail("UNSUPPORTED_INPUT", "settings")
    formulas = value["formulas"]
    if not isinstance(formulas, list):
        fail("INVALID_REQUEST", "settings.formulas")
    if len(formulas) > MAX_FORMULAS:
        fail("LIMIT_EXCEEDED", "settings.formulas")
    if not formulas:
        fail("INVALID_REQUEST", "settings.formulas")
    for entry in formulas:
        if (not isinstance(entry, dict) or set(entry) != {"name", "formula", "interp"} or type(entry["name"]) is not str
                or type(entry["formula"]) is not str or type(entry["interp"]) is not bool
                or _utf8_length(entry["formula"], "settings.formulas") > MAX_FORMULA_BYTES):
            fail("INVALID_REQUEST", "settings.formulas")
        name = entry["name"]
        if not name or name == "__proto__" or _utf8_length(name, "settings.formulas.name") > MAX_FORMULA_NAME_BYTES:
            fail("INVALID_REQUEST", "settings.formulas.name")
    columns = value["columns"]
    if not isinstance(columns, list):
        fail("INVALID_REQUEST", "settings.columns")
    names = []
    seen = set()
    for entry in columns:
        if (not isinstance(entry, dict) or set(entry) != {"name"} or type(entry["name"]) is not str
                or _utf8_length(entry["name"], "settings.columns") > MAX_COLUMN_NAME_BYTES or entry["name"] in seen):
            fail("INVALID_REQUEST", "settings.columns")
        seen.add(entry["name"])
        names.append(entry["name"])
    return formulas, names


def _parsed(entry: dict) -> Formula:
    try:
        tree = parse_formula(entry["formula"])
    except FormulaError as error:
        return Formula(entry["name"], entry["interp"], None, error, ())
    return Formula(entry["name"], entry["interp"], tree, None, tuple(formula_refs(tree)))


def parse(inputs: dict, *, hashes: dict | None = None, memo: dict | None = None, derived: dict | None = None) -> Snapshot:
    """Validate ``inputs`` (contract §9.12) and return a ``Snapshot``; raises ``MethodError`` naming the field at fault. The formulas
    are parsed here (a parse error is the formula's result, not a refusal) because the names they mention decide whether the ``data``
    table must carry ``depth`` and ``age``."""
    if not isinstance(inputs, dict) or set(inputs) != set(INPUT_NAMES):
        fail("INVALID_REQUEST", "inputs")
    entries, column_names = _settings(inputs["settings"])
    formulas = [_parsed(entry) for entry in entries]
    data = table(inputs, "data")
    named = {name for formula in formulas for name in formula.refs}
    expected = ["x", *(f"c{j}" for j in range(len(column_names)))]
    expected += [name for name in ("depth", "age") if name in named]
    if list(data) != expected:
        fail("INVALID_REQUEST", "data.columns")
    rows = int(data["x"].values.shape[0])
    if len(formulas) * rows * 9 > MAX_TABLE_DATA_BYTES:
        fail("LIMIT_EXCEEDED", "settings.formulas")         # the output table would exceed contract §4 "Tables"
    as_column = {name: Col.from_values(column.values, column.valid) for name, column in data.items()}
    return Snapshot(formulas, {name: as_column[f"c{j}"] for j, name in enumerate(column_names)}, as_column["x"],
                    as_column.get("depth", Col.missing(rows)), as_column.get("age", Col.missing(rows)), rows)


def evaluate_formulas(snapshot: Snapshot, cancelled=lambda: False) -> list:
    """The result of each formula in order: a ``Col`` (cells as computed, non-finite numbers kept) or a ``FormulaError``. Raises
    ``Cancelled`` when ``cancelled()`` turns true (polled between formulas and inside long evaluations)."""
    s = snapshot

    def check():
        if cancelled():
            raise Cancelled()

    published = dict(s.columns)                               # P of the contract: data columns, then results by name
    results = []
    for formula in s.formulas:
        check()
        if formula.error is not None:
            results.append(formula.error)
            continue
        environment = dict(published)
        environment["depth"], environment["age"] = s.depth, s.age
        if formula.interp:
            for name in formula.refs:
                if name in published:
                    environment[name] = fill_linear(s.x, published[name])
        try:
            value = column_result(evaluate(formula.tree, environment, s.rows, check), s.rows)
        except FormulaError as error:
            results.append(error)
            continue
        published[formula.name] = value
        results.append(value)
    return results


def _error_columns(results: list) -> dict:
    keys = np.zeros(len(results), dtype="u1")
    offsets = np.zeros(len(results) + 1, dtype="<u4")
    pieces, end = [], 0
    for k, result in enumerate(results):
        if isinstance(result, FormulaError):
            keys[k] = ERROR_CODES[result.key]
            if result.key in KEYS_WITH_ARGUMENT:
                if result.arg is None:
                    raise AssertionError(f"error {result.key} without its argument")
                data = result.arg.encode("utf-8")
                pieces.append(data)
                end += len(data)
            elif result.arg is not None:
                raise AssertionError(f"error {result.key} with an argument")
        offsets[k + 1] = end
    return {"error_key": keys, "error_arg_offsets": offsets, "error_arg_bytes": np.frombuffer(b"".join(pieces), dtype="u1").copy()}


def run(snapshot: Snapshot, report=lambda stage, completed, total: None, cancelled=lambda: False, *, memo: dict | None = None) -> Result:
    """Evaluate the formulas in order and pack the output table and the error columns; no partial result exists."""
    if cancelled():
        raise Cancelled()
    results = evaluate_formulas(snapshot, cancelled)
    rows = snapshot.rows
    values = np.zeros((len(results), rows), dtype="<f8")
    valid = np.zeros((len(results), rows), dtype="u1")
    for k, result in enumerate(results):
        if isinstance(result, Col):
            present = result.present()
            values[k, present] = result.vals[present]
            valid[k] = present
    report("evaluating", 1, 1)
    description = {"version": 1, "rows": rows, "columns": [{"name": f"f{k}", "unit": ""} for k in range(len(results))]}
    errors = sum(1 for result in results if isinstance(result, FormulaError))
    columns = {"columns_values": values, "columns_valid": valid, **_error_columns(results)}
    return Result({"rows": rows}, columns, {"columns": description}, {"rows": rows, "errors": errors})


def decode_errors(columns: dict) -> list:
    """``[(index, key, argument or None)]`` of the failed formulas, from the three error columns of a result (used by tests and as the
    reference decoding for the client)."""
    keys, offsets, data = columns["error_key"], columns["error_arg_offsets"], bytes(columns["error_arg_bytes"])
    out = []
    for k, code in enumerate(keys.tolist()):
        if code:
            key = ERROR_KEYS[code - 1]
            arg = data[int(offsets[k]):int(offsets[k + 1])].decode("utf-8") if key in KEYS_WITH_ARGUMENT else None
            out.append((k, key, arg))
    return out
