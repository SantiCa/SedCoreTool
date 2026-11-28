"""The formula language of computed columns: tokenizer, parser and evaluator over NumPy columns.

Contract: docs/roadmap-engine-contract.md §9.12 (lexical rules, syntax, values, functions, errors and the rules that differ from
Python's defaults). The reference is ``app/js/sheet.js`` (``parseFormula``, ``evalColumn``, ``formulaRefs``, ``fillLinear``) as fixed by
card M8.5.8f; the fixtures of ``tests/fixtures/core_columns`` record its results.

Formulas are hostile text. Nothing here evaluates Python code or looks up a Python object by a name taken from a formula: a function
name is a key of the fixed dictionary ``FUNCTIONS`` (checked with ``in``), and a column name is a key of the plain dictionary of columns
the caller builds. The parser counts its nesting explicitly and stops at ``MAX_DEPTH``; it recurses at most four Python frames per
nesting level, so a formula of 10,000 opening parentheses fails with ``tooDeep`` long before Python's recursion limit. Binary operator
chains are parsed with an explicit operator stack and the tree is evaluated with an explicit work stack, so a left-deep chain of 500
additions costs no recursion at all. Every bound of decision Z10 (bytes, tokens, depth, arguments) is checked, and the cost bounds of
decision Z18: one budget of ``MAX_OPERATIONS`` cell operations per formula (``movavg`` additions included) and at most
``MAX_LIVE_COLUMNS`` intermediate columns alive at once (contract §9.12 "Cost").

Numbers follow ECMAScript: sums and means are left folds from +0 in row order (``np.cumsum`` is a sequential fold; ``np.sum`` and
``math.fsum`` are not used), ``Math.min``/``Math.max`` prefer -0 and +0 as JavaScript does, ``Math.pow`` returns NaN or an infinity where
Python raises, ``round`` is ``Number(v.toFixed(t))`` on the exact binary value, and a division by zero follows IEEE-754.
"""

from __future__ import annotations

import math

import numpy as np

from .jstext import WHITESPACE, lower_ascii, string_to_number

MAX_FORMULA_BYTES = 4096
MAX_TOKENS = 1024
MAX_DEPTH = 64
MAX_ARGS = 64
MAX_OPERATIONS = 1e8                  # one formula's cost budget in cell operations (decision Z18)
MAX_LIVE_COLUMNS = 64                 # intermediate columns alive at once during one formula (decision Z18)
CHECK_EVERY = 64                      # work items (or movavg steps) between two calls of the caller's ``check``

# Cell kinds of a column. A number may be non-finite (an overflow kept inside computed columns); only a finite number is present.
NUM, MISSING, TEXT_EMPTY, TEXT_FULL = 0, 1, 2, 3

_WHITESPACE = frozenset(WHITESPACE)
_NUMBER_START = frozenset("0123456789.")
_DIGITS = frozenset("0123456789")
_LETTERS = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz")
_IDENTIFIER_START = _LETTERS | frozenset("_$")
_IDENTIFIER_PART = _IDENTIFIER_START | _DIGITS | frozenset(".")
_TWO_CHARACTER_OPERATORS = frozenset(("<=", ">=", "==", "!="))
_ONE_CHARACTER_OPERATORS = frozenset("-+*/^(),<>")
_PRECEDENCE = {"<": 0, ">": 0, "<=": 0, ">=": 0, "==": 0, "!=": 0, "+": 1, "-": 1, "*": 2, "/": 2}


class FormulaError(Exception):
    """An error of one formula: ``key`` is a key of the contract's Errors table, ``arg`` its argument text or None."""

    def __init__(self, key: str, arg: str | None = None):
        super().__init__(key)
        self.key = key
        self.arg = arg


class _Absent:
    """An argument not given, or ``if`` with a missing branch (JavaScript ``undefined``)."""

    __slots__ = ()

    def __repr__(self):
        return "ABSENT"


ABSENT = _Absent()


class Col:
    """A column: ``vals`` (float64) and ``kind`` (uint8, one of NUM, MISSING, TEXT_EMPTY, TEXT_FULL); ``vals`` is 0 where not NUM."""

    __slots__ = ("vals", "kind")

    def __init__(self, vals: np.ndarray, kind: np.ndarray):
        self.vals = vals
        self.kind = kind

    def __len__(self):
        return self.vals.shape[0]

    def present(self) -> np.ndarray:
        return (self.kind == NUM) & np.isfinite(self.vals)

    @classmethod
    def from_values(cls, values: np.ndarray, valid: np.ndarray) -> "Col":
        """A data column (contract §4 "Tables"): finite values, ``valid`` true where present."""
        valid = np.asarray(valid, dtype=bool)
        return cls(np.where(valid, values, 0.0).astype("<f8"), np.where(valid, NUM, MISSING).astype("u1"))

    @classmethod
    def missing(cls, rows: int) -> "Col":
        return cls(np.zeros(rows, dtype="<f8"), np.full(rows, MISSING, dtype="u1"))


# ---- ECMAScript number primitives ---------------------------------------------------------------------------------------------

def number_to_string(x: float) -> str:
    """ECMAScript ``Number::toString(x)``: the shortest digits that read back to ``x`` (Python's ``repr`` gives the same digits),
    written without an exponent for 1e-7 <= |x| < 1e21 and as ``1e+21``, ``1.5e-7`` otherwise."""
    if x != x:
        return "NaN"
    if x == 0:
        return "0"
    if x < 0:
        return "-" + number_to_string(-x)
    if x == math.inf:
        return "Infinity"
    mantissa, _, exponent_text = repr(x).partition("e")
    whole, _, fraction = mantissa.partition(".")
    digits = (whole + fraction).lstrip("0")
    exponent = (int(exponent_text) if exponent_text else 0) - len(fraction)
    trimmed = digits.rstrip("0")
    exponent += len(digits) - len(trimmed)
    k = len(trimmed)
    n = exponent + k
    if k <= n <= 21:
        return trimmed + "0" * (n - k)
    if 0 < n <= 21:
        return trimmed[:n] + "." + trimmed[n:]
    if -6 < n <= 0:
        return "0." + "0" * (-n) + trimmed
    e = n - 1
    sign = "+" if e >= 0 else "-"
    return (trimmed if k == 1 else trimmed[0] + "." + trimmed[1:]) + "e" + sign + str(abs(e))


def _odd_integer(y: float) -> bool:
    return math.isfinite(y) and abs(math.fmod(y, 2.0)) == 1.0


def js_pow(x: float, y: float) -> float:
    """ECMAScript ``Math.pow`` for finite operands (the only ones the element-wise rule passes)."""
    try:
        return math.pow(x, y)
    except OverflowError:
        return -math.inf if (x < 0 and _odd_integer(y)) else math.inf
    except ValueError:
        if x == 0:                                            # zero to a negative power
            return -math.inf if (math.copysign(1.0, x) < 0 and _odd_integer(y)) else math.inf
        return math.nan                                       # a negative base with a non-integer exponent


def js_log10(v: float) -> float:
    return math.log10(v) if v > 0 else (-math.inf if v == 0 else math.nan)


def js_log(v: float) -> float:
    return math.log(v) if v > 0 else (-math.inf if v == 0 else math.nan)


def js_exp(v: float) -> float:
    try:
        return math.exp(v)
    except OverflowError:
        return math.inf


def js_sqrt(v: float) -> float:
    return math.sqrt(v) if v >= 0 else math.nan              # math.sqrt(-0.0) is -0.0


def js_divide(a: float, b: float) -> float:
    """IEEE-754 division of two doubles (Python raises on a zero divisor)."""
    if b == 0:
        if a == 0 or a != a:
            return math.nan
        return math.copysign(math.inf, a) * math.copysign(1.0, b)
    return a / b


def js_min(x: float, y: float) -> float:
    if x < y:
        return x
    if y < x:
        return y
    return x if math.copysign(1.0, x) < 0 else y


def js_max(x: float, y: float) -> float:
    if x > y:
        return x
    if y > x:
        return y
    return y if math.copysign(1.0, x) < 0 else x


def to_fixed_number(v: float, digits: int) -> float:
    """``Number(v.toFixed(digits))`` for finite ``v`` and 0 <= digits <= 100: the integer N >= 0 closest to |v| x 10^digits on the
    exact binary value of v, a tie taking the larger N, divided by 10^digits and read back to the nearest double (Python's integer
    division is correctly rounded); the sign of v when v < 0 (so -0.4 gives -0 and -0 gives +0); v itself when |v| >= 1e21."""
    if abs(v) >= 1e21:
        return v
    p, q = abs(v).as_integer_ratio()
    scale = 10 ** digits
    n = (2 * p * scale + q) // (2 * q)
    r = n / scale
    return -r if v < 0 else r


_FAST_LIMIT = 2.0 ** 52          # below it a double's unit in the last place is at most 0.5, so 0.5 is a multiple of it
_SPLITTER = 134217729.0          # 2^27 + 1: Veltkamp's split of a double into two 26-bit halves


def _product_error(a: np.ndarray, b: np.ndarray, product: np.ndarray) -> np.ndarray:
    """The exact error ``a * b - product`` of a rounded product (Dekker's two-product without a fused multiply-add); exact while no
    partial product underflows, which can only happen when the product is far below 0.5."""
    t = _SPLITTER * a
    a_high = t - (t - a)
    a_low = a - a_high
    t = _SPLITTER * b
    b_high = t - (t - b)
    b_low = b - b_high
    return ((a_high * b_high - product) + a_high * b_low + a_low * b_high) + a_low * b_low


def to_fixed_vector(values: np.ndarray, digits: int) -> np.ndarray:
    """``to_fixed_number`` of every value, equal bit for bit, vectorised where it is safe.

    Where 10^digits is an exact double (digits <= 22) and y = |v| x 10^digits (rounded) is below 2^52, the exact product is
    y + e with e the exact error of the product and |e| at most half a unit in the last place of y. The fraction of y and 0.5 are
    both multiples of that unit, so N = floor(y) + 1 exactly when the fraction exceeds 0.5, or equals 0.5 and e >= 0 (a tie takes
    the larger N); N / 10^digits is one correctly rounded division of two exact doubles. Every other value (large, or more than
    22 digits) takes the exact integer path of ``to_fixed_number``."""
    out = np.empty(values.shape, dtype="<f8")
    exact = np.ones(values.shape, dtype=bool)
    if digits <= 22:
        scale = 10.0 ** digits
        with np.errstate(all="ignore"):
            magnitude = np.abs(values)
            y = magnitude * scale
            whole = np.floor(y)
            fraction = y - whole
            up = (fraction > 0.5) | ((fraction == 0.5) & (_product_error(magnitude, np.full(values.shape, scale), y) >= 0))
            rounded = (whole + up) / scale
            fast = y < _FAST_LIMIT
        out[fast] = np.where(values[fast] < 0, -rounded[fast], rounded[fast])
        exact = ~fast
    for i in np.flatnonzero(exact).tolist():
        out[i] = to_fixed_number(float(values[i]), digits)
    return out


def fold_sum(values: np.ndarray) -> float:
    """``values.reduce((s, x) => s + x, 0)``: a left fold from +0 in order (``np.cumsum`` adds sequentially)."""
    if values.size == 0:
        return 0.0
    with np.errstate(all="ignore"):                           # an overflow is +-Infinity, as in JavaScript
        return float(np.cumsum(np.concatenate((np.zeros(1), values)))[-1])


def _fold_min(values: np.ndarray) -> float:
    """``Math.min`` folded from +Infinity: the smallest value, -0 before +0."""
    if values.size == 0:
        return math.inf
    low = float(values.min())
    if low == 0:
        low = -0.0 if bool(np.any(np.signbit(values[values == 0]))) else 0.0
    return low


def _fold_max(values: np.ndarray) -> float:
    if values.size == 0:
        return -math.inf
    high = float(values.max())
    if high == 0:
        high = 0.0 if bool(np.any(~np.signbit(values[values == 0]))) else -0.0
    return high


# ---- tokenizer and parser -------------------------------------------------------------------------------------------------

def utf8_length(text: str) -> int:
    return len(text.encode("utf-8", "surrogatepass"))


def _run_end(text: str, i: int, characters: frozenset) -> int:
    size = len(text)
    while i < size and text[i] in characters:
        i += 1
    return i


def _number_end(text: str, i: int) -> int:
    """The end of the longest match of ``( digit+ [ "." digit* ] | "." digit+ ) [ ("e" | "E") [ "+" | "-" ] digit+ ]`` at ``i``
    (ASCII digits), or ``i`` when there is none."""
    end = _run_end(text, i, _DIGITS)
    if end > i:
        if end < len(text) and text[end] == ".":
            end = _run_end(text, end + 1, _DIGITS)
    elif i < len(text) and text[i] == ".":
        end = _run_end(text, i + 1, _DIGITS)
        if end == i + 1:
            return i
    else:
        return i
    if end < len(text) and text[end] in "eE":
        mark = end + 1
        if mark < len(text) and text[mark] in "+-":
            mark += 1
        digits_end = _run_end(text, mark, _DIGITS)
        if digits_end > mark:
            end = digits_end
    return end


def _identifier_end(text: str, i: int) -> int:
    """The end of ``letter-or-_-or-$ { letter | digit | "_" | "." | "$" } [ ":" letter+ digit+ ]`` starting at ``i``."""
    end = _run_end(text, i + 1, _IDENTIFIER_PART)
    if end < len(text) and text[end] == ":":
        letters_end = _run_end(text, end + 1, _LETTERS)
        if letters_end > end + 1:
            digits_end = _run_end(text, letters_end, _DIGITS)
            if digits_end > letters_end:
                end = digits_end
    return end


def tokenize(text: str) -> list:
    """Tokens ``(kind, value)``: kind ``num`` (a float), ``str``, ``name``, ``id`` or ``op`` (text). Raises ``FormulaError``."""
    out = []
    i, size = 0, len(text)
    while i < size:
        if len(out) > MAX_TOKENS:
            raise FormulaError("tooManyTokens")
        ch = text[i]
        if ch in _WHITESPACE:
            i += 1
            continue
        if ch in _NUMBER_START:
            end = _number_end(text, i)
            if end == i:
                raise FormulaError("badChar", ch)
            out.append(("num", string_to_number(text[i:end])))
            i = end
            continue
        if ch == "[":
            end = text.find("]", i)
            if end < 0:
                raise FormulaError("noBracket")
            out.append(("name", text[i + 1:end]))
            i = end + 1
            continue
        if ch == '"' or ch == "'":
            end = text.find(ch, i + 1)
            if end < 0:
                raise FormulaError("noQuote")
            out.append(("str", text[i + 1:end]))
            i = end + 1
            continue
        if ch in _IDENTIFIER_START:
            end = _identifier_end(text, i)
            out.append(("id", text[i:end]))
            i = end
            continue
        if text[i:i + 2] in _TWO_CHARACTER_OPERATORS:
            out.append(("op", text[i:i + 2]))
            i += 2
            continue
        if ch in _ONE_CHARACTER_OPERATORS:
            out.append(("op", ch))
            i += 1
            continue
        raise FormulaError("badChar", ch)
    if len(out) > MAX_TOKENS:
        raise FormulaError("tooManyTokens")
    return out


def _token_text(token) -> str:
    kind, value = token
    return number_to_string(value) if kind == "num" else value


class _Parser:
    """Recursive descent over the tokens with the explicit nesting counter of the contract. In five places the parser compares a
    token's text whatever its kind (``_text``): there a string or bracketed name ``"-"``, ``"^"``, ``"("``, ``","`` or ``")"`` acts as
    that operator, as ``sheet.js`` does. A number token's value is a float and never equals an operator's text."""

    def __init__(self, tokens: list):
        self.tokens = tokens
        self.p = 0
        self.depth = 0

    def _text(self):
        return self.tokens[self.p][1] if self.p < len(self.tokens) else None

    def _enter(self):
        self.depth += 1
        if self.depth > MAX_DEPTH:
            raise FormulaError("tooDeep")

    def _close(self):
        if self._text() != ")":
            raise FormulaError("expected", ")")
        self.p += 1

    def formula(self):
        node = self.comparison()
        if self.p < len(self.tokens):
            raise FormulaError("extra", _token_text(self.tokens[self.p]))
        return node

    def comparison(self):
        """``comparison``, ``additive`` and ``term`` (all left-associative) with an operator stack; only operator tokens count."""
        operands, operators = [self.unary()], []
        tokens = self.tokens
        while self.p < len(tokens) and tokens[self.p][0] == "op" and tokens[self.p][1] in _PRECEDENCE:
            op = tokens[self.p][1]
            self.p += 1
            while operators and _PRECEDENCE[operators[-1]] >= _PRECEDENCE[op]:
                right, left = operands.pop(), operands.pop()
                operands.append(("bin", operators.pop(), left, right))
            operators.append(op)
            operands.append(self.unary())
        while operators:
            right, left = operands.pop(), operands.pop()
            operands.append(("bin", operators.pop(), left, right))
        return operands[0]

    def unary(self):
        count = 0
        while self._text() == "-":                            # token text: a string "-" or a name [-] counts
            self.p += 1
            self._enter()
            count += 1
        node = self.power()
        for _ in range(count):
            node = ("neg", node)
        self.depth -= count
        return node

    def power(self):
        operands = [self.primary()]
        while self._text() == "^":                            # token text
            self.p += 1
            self._enter()
            operands.append(self.primary())
        self.depth -= len(operands) - 1
        node = operands.pop()
        while operands:
            node = ("bin", "^", operands.pop(), node)          # right-associative
        return node

    def primary(self):
        if self.p >= len(self.tokens):
            raise FormulaError("incomplete")
        kind, value = self.tokens[self.p]
        if kind == "num":
            self.p += 1
            return ("num", value)
        if kind == "str":
            self.p += 1
            return ("str", value)
        if kind == "name":
            self.p += 1
            return ("ref", value)
        if kind == "op" and value == "(":
            self.p += 1
            self._enter()
            node = self.comparison()
            self._close()
            self.depth -= 1
            return node
        if kind == "op" and value == "-":                    # only reached after "^"
            self.p += 1
            self._enter()
            node = ("neg", self.power())
            self.depth -= 1
            return node
        if kind == "id":
            self.p += 1
            if self._text() != "(":                           # token text
                return ("ref", value)
            self.p += 1
            self._enter()
            name, args = lower_ascii(value), []
            if self._text() != ")":                           # token text
                args.append(self.comparison())
                while self._text() == ",":                    # token text
                    self.p += 1
                    if len(args) >= MAX_ARGS:
                        raise FormulaError("tooManyArgs", name)
                    args.append(self.comparison())
            self._close()                                     # token text
            self.depth -= 1
            return ("call", name, tuple(args))
        raise FormulaError("unexpected", value)


def parse_formula(text: str):
    """The tree of a formula: tuples ``("num", float)``, ``("str", text)``, ``("ref", name)``, ``("neg", node)``,
    ``("bin", op, left, right)`` and ``("call", lower-case name, (args...))``. Raises ``FormulaError``."""
    if utf8_length(text) > MAX_FORMULA_BYTES:
        raise FormulaError("tooLong")
    start = 0
    while start < len(text) and text[start] in _WHITESPACE:
        start += 1
    if start < len(text) and text[start] == "=":
        text = text[start + 1:]
    parser = _Parser(tokenize(text))
    node = parser.formula()
    return node


def formula_refs(node) -> list:
    """The column names of a tree in order of first mention (``formulaRefs``: pre-order, left to right)."""
    seen, out, work = set(), [], [node]
    while work:
        current = work.pop()
        tag = current[0]
        if tag == "ref":
            if current[1] not in seen:
                seen.add(current[1])
                out.append(current[1])
        elif tag == "neg":
            work.append(current[1])
        elif tag == "bin":
            work.append(current[3])
            work.append(current[2])
        elif tag == "call":
            work.extend(reversed(current[2]))
    return out


# ---- values -------------------------------------------------------------------------------------------------------------------

def _present(value) -> bool:
    return type(value) is float and math.isfinite(value)


def _truthy(value) -> bool:
    """ECMAScript ToBoolean of a scalar."""
    if type(value) is float:
        return value == value and value != 0
    if type(value) is str:
        return value != ""
    return False


def _cells(value, rows: int):
    """(values, present) of a column, or of a scalar repeated on every row."""
    if isinstance(value, Col):
        return value.vals, value.present()
    if _present(value):
        return np.full(rows, value), np.ones(rows, dtype=bool)
    return np.zeros(rows), np.zeros(rows, dtype=bool)


def _cells_with_kind(value, rows: int):
    """(values, kind) of a column, or of any scalar repeated on every row (a non-finite number stays a number)."""
    if isinstance(value, Col):
        return value.vals, value.kind
    if type(value) is float:
        return np.full(rows, value), np.full(rows, NUM, dtype="u1")
    if type(value) is str:
        return np.zeros(rows), np.full(rows, TEXT_FULL if value else TEXT_EMPTY, dtype="u1")
    return np.zeros(rows), np.full(rows, MISSING, dtype="u1")


def _column(rows: int, index: np.ndarray, values: np.ndarray, *, finite_only: bool) -> Col:
    """A column whose rows ``index`` hold ``values`` (dropped where not finite when ``finite_only``) and every other row missing."""
    if finite_only:
        keep = np.isfinite(values)
        index, values = index[keep], values[keep]
    vals = np.zeros(rows)
    kind = np.full(rows, MISSING, dtype="u1")
    vals[index] = values
    kind[index] = NUM
    return Col(vals, kind)


def _values(*args) -> np.ndarray:
    """The present values of the arguments in order (``vals``: each column in row order, a present scalar as one value)."""
    parts = []
    for value in args:
        if isinstance(value, Col):
            parts.append(value.vals[value.present()])
        elif _present(value):
            parts.append(np.array([value]))
    return np.concatenate(parts) if parts else np.zeros(0)


def _elementwise(scalar):
    def vector(x: np.ndarray, y: np.ndarray) -> np.ndarray:
        return np.array([scalar(a, b) for a, b in zip(x.tolist(), y.tolist())], dtype="<f8")
    return vector


def _per_cell(scalar):
    def vector(x: np.ndarray) -> np.ndarray:
        return np.array([scalar(a) for a in x.tolist()], dtype="<f8")
    return vector


def _zip(a, b, scalar, vector, rows: int):
    """The element-wise rule: two scalars give ``scalar(a, b)`` when both are present (None for a missing result), else missing; with
    a column, cell i is ``vector`` of the present pairs, kept only when finite."""
    if not isinstance(a, Col) and not isinstance(b, Col):
        return scalar(a, b) if _present(a) and _present(b) else None
    av, ap = _cells(a, rows)
    bv, bp = _cells(b, rows)
    index = np.flatnonzero(ap & bp)
    with np.errstate(all="ignore"):
        result = vector(av[index], bv[index])
    return _column(rows, index, result, finite_only=True)


def _map1(a, scalar, vector, rows: int):
    """The one-argument rule: a present scalar gives ``scalar(x)`` (kept even when not finite), any other scalar missing; a column
    gives ``vector`` of its present cells, kept only when finite."""
    if isinstance(a, Col):
        index = np.flatnonzero(a.present())
        with np.errstate(all="ignore"):
            result = vector(a.vals[index])
        return _column(rows, index, result, finite_only=True)
    return scalar(a) if _present(a) else None


def _divide_scalar(x: float, y: float):
    return None if y == 0 else x / y


def _divide_vector(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    return np.where(y == 0, np.nan, x / np.where(y == 0, 1.0, y))


def _min_vector(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    return np.where(x < y, x, np.where(y < x, y, np.where(np.signbit(x), x, y)))


def _max_vector(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    return np.where(x > y, x, np.where(y > x, y, np.where(np.signbit(x), y, x)))


_POW_VECTOR = _elementwise(js_pow)

OPERATORS = {
    "+": (lambda x, y: x + y, lambda x, y: x + y),
    "-": (lambda x, y: x - y, lambda x, y: x - y),
    "*": (lambda x, y: x * y, lambda x, y: x * y),
    "/": (_divide_scalar, _divide_vector),
    "^": (js_pow, _POW_VECTOR),
    "<": (lambda x, y: float(x < y), lambda x, y: (x < y).astype("<f8")),
    ">": (lambda x, y: float(x > y), lambda x, y: (x > y).astype("<f8")),
    "<=": (lambda x, y: float(x <= y), lambda x, y: (x <= y).astype("<f8")),
    ">=": (lambda x, y: float(x >= y), lambda x, y: (x >= y).astype("<f8")),
    "==": (lambda x, y: float(x == y), lambda x, y: (x == y).astype("<f8")),
    "!=": (lambda x, y: float(x != y), lambda x, y: (x != y).astype("<f8")),
}


# ---- functions (contract §9.12, table "Function") ------------------------------------------------------------------------------

def _arg(args: list, index: int):
    return args[index] if index < len(args) else ABSENT


def _need_column(name: str, value):
    if not isinstance(value, Col):
        raise FormulaError("argKind", name)
    return value


def _need_scalar(name: str, value):
    if isinstance(value, Col):
        raise FormulaError("argKind", name)
    return value


def _to_number(value) -> float:
    """ECMAScript ToNumber of a scalar argument: a number, a text by §9.11, missing as 0."""
    if type(value) is float:
        return value
    if type(value) is str:
        return string_to_number(value)
    return 0.0


def _mean(values: np.ndarray):
    return fold_sum(values) / values.size if values.size else None


def _std(values: np.ndarray):
    if values.size < 2:
        return None
    m = _mean(values)
    with np.errstate(all="ignore"):
        d = values - m
        total = fold_sum(d * d)
    return float(np.sqrt(np.float64(total / (values.size - 1))))


def _unary_function(scalar):
    vector = _per_cell(scalar)
    return lambda args, rows, check: _map1(_arg(args, 0), scalar, vector, rows)


def _round(args, rows, check):
    x, digits = _arg(args, 0), _arg(args, 1)
    if digits is ABSENT:
        digits = 0.0
    _need_scalar("round", digits)
    k = _to_number(digits)
    t = 0.0 if k != k else (k if math.isinf(k) else float(math.trunc(k)))
    if not 0 <= t <= 100:
        raise FormulaError("argKind", "round")
    places = int(t)
    return _map1(x, lambda v: to_fixed_number(v, places), lambda v: to_fixed_vector(v, places), rows)


def _binary_function(scalar, vector):
    return lambda args, rows, check: _zip(_arg(args, 0), _arg(args, 1), scalar, vector, rows)


def _mean_function(args, rows, check):
    return _mean(_values(_arg(args, 0)))


def _std_function(args, rows, check):
    return _std(_values(_arg(args, 0)))


def _median(args, rows, check):
    values = np.sort(_values(_arg(args, 0)), kind="stable")   # -0 and +0 compare equal and keep their order
    n = values.size
    if not n:
        return None
    if n % 2:
        return float(values[(n - 1) // 2])
    return (float(values[n // 2 - 1]) + float(values[n // 2])) / 2


def _sum(args, rows, check):
    return fold_sum(_values(*args))


def _count(args, rows, check):
    return float(_values(*args).size)


def _extreme(two_columns, fold):
    def function(args, rows, check):
        if len(args) == 2 and isinstance(args[0], Col) and isinstance(args[1], Col):
            return _zip(args[0], args[1], *two_columns, rows)
        values = _values(*args)
        return fold(values) if values.size else None
    return function


def _zscore(args, rows, check):
    x = _arg(args, 0)
    values = _values(x)
    m, s = _mean(values), _std(values)
    if s is not None and s == s and s != 0:
        scalar = lambda v: js_divide(v - m, s)                 # noqa: E731
        vector = lambda v: (v - m) / s                         # noqa: E731
    else:
        scalar = lambda v: 0.0                                 # noqa: E731
        vector = lambda v: np.zeros(v.size)                    # noqa: E731
    return _map1(x, scalar, vector, rows)


def _norm01(args, rows, check):
    x = _arg(args, 0)
    values = _values(x)
    low, high = _fold_min(values), _fold_max(values)
    if high > low:
        scalar = lambda q: (q - low) / (high - low)            # noqa: E731
        vector = lambda q: (q - low) / (high - low)            # noqa: E731
    else:
        scalar = lambda q: 0.0                                 # noqa: E731
        vector = lambda q: np.zeros(q.size)                    # noqa: E731
    return _map1(x, scalar, vector, rows)


def movavg_additions(args, rows: int) -> float:
    """The additions of ``movavg``: the sum over the cells of the length of ECMAScript ``x.slice(max(0, i - h), i + h + 1)``, in
    closed form and in doubles as ``sheet.js::movavgAdditions`` (contract §9.12 "Cost"). Checks the argument kinds first."""
    _need_column("movavg", _arg(args, 0))
    n = _arg(args, 1)
    n = 3.0 if n is ABSENT else _to_number(_need_scalar("movavg", n))
    h = float(np.floor(np.float64(n) / 2.0))
    count = float(rows)
    if h >= 0:                                                 # also -0
        r = min(h, count - 1.0)
        return count * (2.0 * r + 1.0) - r * (r + 1.0)
    windows, length = -h - 1.0, count + 2.0 * h + 1.0          # a negative end counts from the end: rows i < -h - 1
    return windows * length if windows > 0 and length > 0 else 0.0


def _movavg(args, rows, check):
    """Cell i is the mean of the present cells of ECMAScript ``x.slice(max(0, i - h), i + h + 1)``, each window summed from +0 in row
    order. Windows are summed with one vector addition per offset, so every window adds its cells in ascending row order; a cell that
    is not present adds +0, which changes no sum that starts at +0 (such a sum is never -0)."""
    x = _need_column("movavg", _arg(args, 0))
    n = _arg(args, 1)
    n = 3.0 if n is ABSENT else _to_number(_need_scalar("movavg", n))
    h = float(np.floor(np.float64(n) / 2.0))                   # the cost was charged by ``evaluate`` (``movavg_additions``)
    present = x.present()
    addends = np.where(present, x.vals, 0.0)
    counts_of = present.astype(np.int64)
    sums, counts = np.zeros(rows), np.zeros(rows, dtype=np.int64)
    with np.errstate(all="ignore"):                            # an overflow is +-Infinity, as in JavaScript
        if h >= 0:                                             # also -0
            reach = int(min(h, rows - 1))
            for step, offset in enumerate(range(-reach, reach + 1)):
                if step % CHECK_EVERY == 0:
                    check()
                lo, hi = max(0, -offset), min(rows, rows - offset)
                sums[lo:hi] += addends[lo + offset:hi + offset]
                counts[lo:hi] += counts_of[lo + offset:hi + offset]
        elif math.isfinite(h) and rows + 2 * h + 1 > 0 and -h - 1 > 0:
            # A negative end counts from the end of the column: only rows i < -h - 1 have a window, [i - h, rows + i + h + 1).
            # Their number times their length (``movavg_additions``) can reach rows² / 8 and is charged to the formula's budget.
            start, length, windows = int(-h), int(rows + 2 * h + 1), int(-h - 1)
            for j in range(length):
                if j % CHECK_EVERY == 0:
                    check()
                sums[:windows] += addends[start + j:start + j + windows]
                counts[:windows] += counts_of[start + j:start + j + windows]
        index = np.flatnonzero(counts > 0)
        means = sums[index] / counts[index]
    return _column(rows, index, means, finite_only=False)      # not filtered: an overflow stays for later formulas


def _diff(args, rows, check):
    x = _need_column("diff", _arg(args, 0))
    present = x.present()
    index = np.flatnonzero(present[1:] & present[:-1]) + 1
    with np.errstate(all="ignore"):
        values = x.vals[index] - x.vals[index - 1]
    return _column(rows, index, values, finite_only=False)


def _cumsum(args, rows, check):
    x = _need_column("cumsum", _arg(args, 0))
    index = np.flatnonzero(x.present())
    with np.errstate(all="ignore"):
        running = np.cumsum(np.concatenate((np.zeros(1), x.vals[index])))[1:]
    return _column(rows, index, running, finite_only=False)


def _if(args, rows, check):
    c, a, b = _arg(args, 0), _arg(args, 1), _arg(args, 2)
    if not isinstance(c, Col):
        return a if _truthy(c) else b
    truthy = np.where(c.kind == NUM, (c.vals != 0) & (c.vals == c.vals), c.kind == TEXT_FULL)
    av, ak = _cells_with_kind(a, rows)
    bv, bk = _cells_with_kind(b, rows)
    vals = np.where(truthy, av, bv).astype("<f8")
    kind = np.where(truthy, ak, bk).astype("u1")
    missing = c.kind == MISSING
    vals[missing] = 0.0
    kind[missing] = MISSING
    return Col(vals, kind)


def _corr(args, rows, check):
    a = _need_column("corr", _arg(args, 0))
    b = _need_column("corr", _arg(args, 1))
    both = a.present() & b.present()
    xs, ys = a.vals[both], b.vals[both]
    if xs.size < 3:
        return None
    ma, mb = _mean(xs), _mean(ys)
    with np.errstate(all="ignore"):
        dx, dy = xs - ma, ys - mb
        sab, saa, sbb = fold_sum(dx * dy), fold_sum(dx * dx), fold_sum(dy * dy)
    if not (_truthy(saa) and _truthy(sbb)):
        return None
    return js_divide(sab, float(np.sqrt(np.float64(saa * sbb))))


FUNCTIONS = {
    "log10": _unary_function(js_log10),
    "ln": _unary_function(js_log),
    "log": _unary_function(js_log),
    "exp": _unary_function(js_exp),
    "sqrt": _unary_function(js_sqrt),
    "abs": _unary_function(abs),
    "round": _round,
    "pow": _binary_function(js_pow, _POW_VECTOR),
    "min2": _binary_function(js_min, _min_vector),
    "max2": _binary_function(js_max, _max_vector),
    "mean": _mean_function,
    "average": _mean_function,
    "std": _std_function,
    "stdev": _std_function,
    "median": _median,
    "sum": _sum,
    "count": _count,
    "min": _extreme((js_min, _min_vector), _fold_min),
    "max": _extreme((js_max, _max_vector), _fold_max),
    "zscore": _zscore,
    "norm01": _norm01,
    "movavg": _movavg,
    "diff": _diff,
    "cumsum": _cumsum,
    "if": _if,
    "corr": _corr,
}
"""The functions of the language, by lower-case name. The only lookup of a formula's function name is ``name in FUNCTIONS``."""


# ---- evaluation ---------------------------------------------------------------------------------------------------------------

def _negate(value, rows: int):
    return _map1(value, lambda v: -v, lambda v: -v, rows)


class _Cost:
    """Decision Z18 for one formula: the cell operations spent and the intermediate columns alive (contract §9.12 "Cost")."""

    __slots__ = ("spent", "alive")

    def __init__(self):
        self.spent = 0.0
        self.alive = 0

    def charge(self, cost: float, at: str):
        """Charges ``cost`` before the operation ``at`` runs; beyond the budget the formula fails with ``tooCostly``."""
        self.spent += cost
        if self.spent > MAX_OPERATIONS:
            raise FormulaError("tooCostly", at)

    def settle(self, released: list, result, at: str):
        """The operands' intermediate columns are released and ``result``, when a column, becomes alive."""
        self.alive -= sum(released)
        if isinstance(result, Col):
            self.alive += 1
            if self.alive > MAX_LIVE_COLUMNS:
                raise FormulaError("tooCostly", at)


def _cell_count(value, rows: int) -> int:
    """Cells a value holds for the budget: a column ``rows``, anything else 1."""
    return rows if isinstance(value, Col) else 1


def evaluate(node, columns: dict, rows: int, check=lambda: None):
    """The value of a tree over ``columns`` (name -> ``Col``, every column of ``rows`` cells): a float, a text, None (missing),
    ``ABSENT`` or a ``Col``. Depth first, left to right, with an explicit work stack; the first error raises ``FormulaError``.
    ``check()`` is called every ``CHECK_EVERY`` work items and inside long ``movavg`` loops (it may raise to cancel). Each operation
    is charged to the formula's budget before it runs, and each result that is a column stays alive until it is consumed
    (``_Cost``). ``intermediate`` holds, beside each value, whether it is an intermediate column (a column made by an operator or a
    function, not a column of ``columns``)."""
    work, values, intermediate, done, cost = [(node, False)], [], [], 0, _Cost()
    while work:
        current, ready = work.pop()
        done += 1
        if done % CHECK_EVERY == 0:
            check()
        tag = current[0]
        if tag == "num" or tag == "str":
            values.append(current[1])
            intermediate.append(False)
        elif tag == "ref":
            name = current[1]
            if name not in columns:
                raise FormulaError("noCol", name)
            values.append(columns[name])
            intermediate.append(False)
        elif tag == "neg":
            if ready:
                operand = values.pop()
                cost.charge(_cell_count(operand, rows), "-")
                result = _negate(operand, rows)
                cost.settle([intermediate.pop()], result, "-")
                values.append(result)
                intermediate.append(isinstance(result, Col))
            else:
                work.append((current, True))
                work.append((current[1], False))
        elif tag == "bin":
            if ready:
                right, left = values.pop(), values.pop()
                operator = current[1]
                cost.charge(rows if isinstance(left, Col) or isinstance(right, Col) else 1, operator)
                scalar, vector = OPERATORS[operator]
                result = _zip(left, right, scalar, vector, rows)
                cost.settle([intermediate.pop(), intermediate.pop()], result, operator)
                values.append(result)
                intermediate.append(isinstance(result, Col))
            else:
                work.append((current, True))
                work.append((current[3], False))
                work.append((current[2], False))
        else:
            name, args = current[1], current[2]
            if name == "col":                                 # free cells only: evaluate the column (and core) argument, then fail
                if ready:
                    raise FormulaError("colOnly")
                if not args:
                    raise FormulaError("invalid")
                work.append((current, True))
                if len(args) > 1:
                    work.append((args[1], False))
                work.append((args[0], False))
            elif ready:
                given = values[len(values) - len(args):]
                released = intermediate[len(intermediate) - len(args):]
                del values[len(values) - len(args):]
                del intermediate[len(intermediate) - len(args):]
                spent = movavg_additions(given, rows) if name == "movavg" else max(1, sum(_cell_count(v, rows) for v in given))
                cost.charge(spent, name)
                result = FUNCTIONS[name](given, rows, check)
                cost.settle(released, result, name)
                values.append(result)
                intermediate.append(isinstance(result, Col))
            else:
                if name not in FUNCTIONS:
                    raise FormulaError("unkFn", name)
                work.append((current, True))
                work.extend((arg, False) for arg in reversed(args))
    return values[0]


def column_result(value, rows: int) -> Col:
    """``evalColumn``'s result: a present scalar fills every row and any other scalar leaves every row missing; a column keeps its
    numbers (non-finite ones too) and a text cell becomes missing."""
    if isinstance(value, Col):
        number = value.kind == NUM
        return Col(np.where(number, value.vals, 0.0).astype("<f8"), np.where(number, NUM, MISSING).astype("u1"))
    if _present(value):
        return Col(np.full(rows, value, dtype="<f8"), np.full(rows, NUM, dtype="u1"))
    return Col.missing(rows)


def fill_linear(x: Col, v: Col) -> Col:
    """``fillLinear(x, v)`` without a gap limit: each missing cell of v whose x is present, between two anchors (cells where v is
    not missing and x is present; a non-finite number is an anchor) of different x, becomes
    ``v[prev] + ((v[i] - v[prev]) * (x[k] - x[prev])) / (x[i] - x[prev])``. No extrapolation; x is used in row order."""
    out = Col(v.vals.copy(), v.kind.copy())
    x_present = x.kind == NUM
    anchor = (v.kind != MISSING) & x_present
    anchors = np.flatnonzero(anchor)
    if anchors.size < 2:
        return out
    k = np.flatnonzero(~anchor & x_present)
    position = np.searchsorted(anchors, k)
    inside = (position > 0) & (position < anchors.size)
    k, position = k[inside], position[inside]
    following, previous = anchors[position], anchors[position - 1]
    distinct = x.vals[following] != x.vals[previous]
    k, following, previous = k[distinct], following[distinct], previous[distinct]
    with np.errstate(all="ignore"):
        filled = v.vals[previous] + ((v.vals[following] - v.vals[previous]) * (x.vals[k] - x.vals[previous])) / \
            (x.vals[following] - x.vals[previous])
    out.vals[k] = filled
    out.kind[k] = NUM
    return out
