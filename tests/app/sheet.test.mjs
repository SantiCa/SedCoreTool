import test from 'node:test';
import assert from 'node:assert/strict';
import { evalColumn, evalCells, parseFormula, cellName } from '../../app/js/sheet.js';

test('column formulas: names with symbols, functions, missing values', () => {
  const cols = { 'XRF Ba/Ti': [2, 4, null, 8], TOC_pct: [1, 2, 2, 0], depth: [0, 1, 2, 3] };
  assert.deepEqual(evalColumn('[XRF Ba/Ti] / TOC_pct', cols, 4), [2, 2, null, null]);
  assert.deepEqual(evalColumn('=log10([XRF Ba/Ti]) * 0 + depth ^ 2', cols, 4), [0, 1, null, 9]);
  assert.deepEqual(evalColumn('if(TOC_pct > 1, 1, 0)', cols, 4), [0, 1, 1, 0]);
  const z = evalColumn('zscore(depth)', cols, 4); assert.ok(Math.abs(z[0] + 1.1619) < 1e-3 && Math.abs(z[3] - 1.1619) < 1e-3);
  assert.deepEqual(evalColumn('movavg(depth, 3)', cols, 4), [0.5, 1, 2, 2.5]);
  assert.deepEqual(evalColumn('5', cols, 4), [5, 5, 5, 5]);
  assert.throws(() => evalColumn('nope + 1', cols, 4), /noCol/);
  assert.throws(() => parseFormula('(1 + 2'), /expected/);
});

test('cells: references, ranges, aggregates, columns, cycles', () => {
  const r = evalCells({ A1: '2', A2: '3', A3: '=SUM(A1:A2)*2', B1: '=MEAN(COL("x"))', B2: '=CORR(COL("x"), COL("y"))', C1: '=C2', C2: '=C1', D1: 'texto' },
    (name) => ({ x: [1, 2, 3], y: [2, 4, 6] })[name]);
  assert.equal(r.A3, 10); assert.equal(r.B1, 2); assert.ok(Math.abs(r.B2 - 1) < 1e-12);
  assert.ok(r.C1.error); assert.equal(r.D1, 'texto');
  assert.equal(cellName(0, 0), 'A1'); assert.equal(cellName(27, 4), 'AB5');
});

test('V0.35: formula references and linear filling', async () => {
  const { formulaRefs, fillLinear } = await import('../../app/js/sheet.js');
  assert.deepEqual(formulaRefs('[reflectance_L*] / a + log(b)').sort(), ['a', 'b', 'reflectance_L*']);
  assert.deepEqual(fillLinear([0, 1, 2, 3, 4], [null, 10, null, 30, null]), [null, 10, 20, 30, null]);
  assert.deepEqual(fillLinear([0, 1, 5], [0, null, 10], 2), [0, null, 10]);
});

/* Card M8.5.8f: quirks of Z9 and bounds of Z10. Each test failed on sheet.js before the card. */
const qcols = { a: [1, 2, null, 4, 5], b: [2, 2, 2, 2, 2], depth: [0, 1, 2, 3, 4] };
const errKey = (fn) => { try { fn(); } catch (e) { return e.key ?? `untranslated: ${e.message}`; } return 'no error'; };

test('Z9 (1): function names are looked up as own properties only', () => {
  for (const f of ['constructor(a)', '__proto__(a)', 'valueOf(a)', 'hasOwnProperty(a)']) assert.equal(errKey(() => evalColumn(f, qcols, 5)), 'unkFn', f);
});

test('Z9 (2): column names are looked up as own properties only', () => {
  for (const f of ['[toString]', '[__proto__]', 'constructor', 'hasOwnProperty + 1']) assert.equal(errKey(() => evalColumn(f, qcols, 5)), 'noCol', f);
});

test('Z9 (3): a lone dot is an invalid character', () => {
  for (const f of ['.', 'a + .', '. * 2']) assert.equal(errKey(() => parseFormula(f)), 'badChar', f);
});

test('Z9 (4): a column where a number is expected gives argKind', () => {
  assert.equal(errKey(() => evalColumn('round(a, b)', qcols, 5)), 'argKind');
  assert.equal(errKey(() => evalColumn('movavg(a, b)', qcols, 5)), 'argKind');
});

test('Z9 (5): a number where a column is expected, and round digits out of range, give argKind', () => {
  for (const f of ['movavg(3)', 'diff(3)', 'cumsum(3)', 'corr(3, a)', 'corr(a, 3)', 'round(a, 101)', 'round(a, -1)']) assert.equal(errKey(() => evalColumn(f, qcols, 5)), 'argKind', f);
  assert.deepEqual(evalColumn('round(a / 3, 100)', qcols, 5).map((v) => v === null), [false, false, true, false, false]);   // 0..100 digits stay valid
});

test('Z9: any other thrown error is the key invalid, never a browser message', async () => {
  const { evalColumn: ev } = await import('../../app/js/sheet.js');
  const cols = { a: qcols.a, get boom() { throw new TypeError('browser text'); } };
  assert.equal(errKey(() => ev('boom + 1', cols, 5)), 'invalid');
  const r = evalCells({ A1: '=COL("x")' }, () => { throw new TypeError('browser text'); });
  assert.equal(r.A1.err.key, 'invalid');
});

test('Z9 (6): text results become missing values in computed columns', () => {
  assert.deepEqual(evalColumn('if(a > 2, "x", "y")', qcols, 5), [null, null, null, null, null]);
  assert.deepEqual(evalColumn('if(a > 2, a, "y")', qcols, 5), [null, null, null, 4, 5]);
  assert.deepEqual(evalColumn('"text"', qcols, 3), [null, null, null]);
});

test('Z9: behaviours kept on purpose', () => {
  assert.deepEqual(evalColumn('log(a)', qcols, 5), evalColumn('ln(a)', qcols, 5));
  assert.deepEqual(evalColumn('sum(a, b)', qcols, 5)[0], 22);
  assert.deepEqual(evalColumn('movavg(depth, 4)', qcols, 5), evalColumn('movavg(depth, 5)', qcols, 5));   // 2*floor(n/2)+1 rows (decision P16)
  assert.deepEqual(evalColumn('sum()', qcols, 2), [0, 0]);
});

test('Z10: formula length in UTF-8 bytes and number of tokens', () => {
  assert.doesNotThrow(() => parseFormula('1' + ' '.repeat(4095)));
  assert.equal(errKey(() => parseFormula('1' + ' '.repeat(4096))), 'tooLong');
  assert.doesNotThrow(() => parseFormula('[' + 'é'.repeat(2047) + ']'));   // exactly 4,096 bytes
  assert.equal(errKey(() => parseFormula('[' + 'é'.repeat(2048) + ']')), 'tooLong');   // 4,098 bytes but only 2,050 characters
  assert.doesNotThrow(() => parseFormula(Array(512).fill('1').join('+')));   // 512 numbers + 511 operators = 1,023 tokens
  assert.doesNotThrow(() => parseFormula('-' + Array(512).fill('1').join('+')));   // exactly 1,024 tokens
  assert.equal(errKey(() => parseFormula(Array(513).fill('1').join('+'))), 'tooManyTokens');   // 1,025 tokens
});

test('Z10: nesting depth and arguments per call', () => {
  assert.doesNotThrow(() => parseFormula('('.repeat(64) + '1' + ')'.repeat(64)));
  assert.equal(errKey(() => parseFormula('('.repeat(65) + '1' + ')'.repeat(65))), 'tooDeep');
  assert.equal(errKey(() => parseFormula('-'.repeat(65) + '1')), 'tooDeep');
  assert.equal(errKey(() => parseFormula('abs('.repeat(65) + '1' + ')'.repeat(65))), 'tooDeep');
  assert.equal(errKey(() => parseFormula(Array(66).fill('2').join('^'))), 'tooDeep');
  assert.doesNotThrow(() => parseFormula(`sum(${Array(64).fill('1').join(', ')})`));
  assert.equal(errKey(() => parseFormula(`sum(${Array(65).fill('1').join(', ')})`)), 'tooManyArgs');
  assert.equal(errKey(() => parseFormula('('.repeat(2000) + '1' + ')'.repeat(2000))), 'tooManyTokens');   // refused before any recursion
});

test('Z10: computed columns per core', async () => {
  const { checkComputedCount } = await import('../../app/js/sheet.js');
  assert.doesNotThrow(() => checkComputedCount(256));
  assert.equal(errKey(() => checkComputedCount(257)), 'tooManyCols');
});

/** The error key and argument of a failing column formula. */
const failure = (formula, columns, n) => { try { evalColumn(formula, columns, n); } catch (e) { return [e.key, e.args.v]; } return null; };

test('Z18: movavgAdditions is the sum of the window lengths for every n of at least 1 (decision P15)', async () => {
  const { movavgAdditions } = await import('../../app/js/sheet.js');
  const slices = (rows, n) => { const h = Math.floor(n / 2); let s = 0; for (let i = 0; i < rows; i++) s += Math.min(rows, i + h + 1) - Math.max(0, i - h); return s; };
  for (const rows of [1, 2, 3, 7, 20, 61]) {
    for (const n of [1, 1.5, 2, 3, 5, 12, 39, 40, 41, 121, 122, 500, 2.5, 1e9]) assert.equal(movavgAdditions(new Array(rows).fill(1), n), slices(rows, n), `rows ${rows}, n ${n}`);
    for (const n of [0, -0, 0.5, -1, -40, NaN, Infinity, -Infinity, '7', 'abc', null]) assert.equal(errKey(() => movavgAdditions(new Array(rows).fill(1), n)), 'argKind', `rows ${rows}, n ${n}`);
  }
  assert.equal(movavgAdditions([1, 2, 3]), 7, 'n absent means 3');
  assert.equal(errKey(() => movavgAdditions(3, 1)), 'argKind');
  assert.equal(errKey(() => movavgAdditions([1], [1])), 'argKind');
});

test('Z18: one budget of 10^8 cell operations per formula, movavg counted from its slice lengths', () => {
  const n = 10000, x = Array.from({ length: n }, (_, i) => i % 7 === 3 ? null : i);
  // movavg(x, 19996) adds 10,000 x 19,997 - 9,998 x 9,999 = 99,999,998 cells; 19996 + 0 * 1 spends 2 more: exactly 10^8.
  assert.equal(evalColumn('movavg(x, 19996 + 0 * 1)', { x }, n).length, n);
  assert.deepEqual(failure('movavg(x, 19996 + 0 * (1 + 1))', { x }, n), ['tooCostly', 'movavg'], '10^8 + 1, refused before it runs');
  assert.deepEqual(failure('0 * 1 + movavg(x, 1e9)', { x }, n), ['tooCostly', 'movavg'], 'n beyond the rows adds every window over all rows');
  assert.deepEqual(failure('movavg(x, 1e9) + 0', { x }, n), ['tooCostly', '+'], 'the operator at which the budget runs out');
  // Decision P15: a negative or an infinite n is an argument error, not a cost.
  assert.deepEqual(failure('movavg(x, -15000)', { x }, n), ['argKind', 'movavg']);
  assert.deepEqual(failure('movavg(x, 1e400)', { x }, n), ['argKind', 'movavg']);
  // Element-wise operations and functions alone: 499 additions of a 200,000-row column and sum reading it spend exactly 10^8.
  const r = 200000, z = new Array(r).fill(1), chain = `[z]${'+[z]'.repeat(499)}`;
  assert.equal(evalColumn(`sum(${chain})`, { z }, r)[0], 1e8);
  assert.deepEqual(failure(`sum(${chain}, 1)`, { z }, r), ['tooCostly', 'sum'], 'one more cell read');
});

test('Z18: at most 64 intermediate columns alive at once', () => {
  const n = 4, x = [1, 2, 3, 4], live = (k) => `sum(${Array(k).fill('[x]+0').join(',')})`;
  assert.equal(evalColumn(live(64), { x }, n)[0], 640, '64 computed arguments waiting for sum');
  assert.deepEqual(failure(`[x]*1+${live(64)}`, { x }, n), ['tooCostly', '+'], 'the 65th is made by +');
  assert.deepEqual(failure(`abs([x])*1+${live(64)}`, { x }, n), ['tooCostly', '+']);
  assert.equal(evalColumn(`[x]+${live(64)}`, { x }, n)[0], 641, 'a column name is not an intermediate column');
  assert.equal(evalColumn(`sum(${Array(64).fill('[x]').join(',')}) + [x]*1`, { x }, n)[0], 641, 'consumed columns are released');
  assert.deepEqual(failure(`sum([x]*1, ${live(64)})`, { x }, n), ['tooCostly', '+']);
});

test('Z13: cleanSheetColumns keeps well-formed saved computed columns and counts the others', async () => {
  const { cleanSheetColumns } = await import('../../app/js/sheet.js');
  const good = [{ name: 'r', formula: 'a / b' }, { name: 'é'.repeat(128), formula: '', core: 'all', interp: false, error: 'stale' }];
  const proto = JSON.parse('{"name": "__proto__", "formula": "a"}');
  const bad = [proto, null, 'x', [], { name: '', formula: 'a' }, { name: 3, formula: 'a' }, { name: 'n', formula: 3 }, { name: 'n' },
    { name: 'n', formula: 'a', core: 7 }, { name: 'n', formula: 'a', core: null }, { name: 'n', formula: 'a', interp: 'yes' },
    { name: 'é'.repeat(128) + 'x', formula: 'a' }];
  const r = cleanSheetColumns([good[0], ...bad, good[1]]);
  assert.equal(r.dropped, bad.length);
  assert.deepEqual(r.columns, [{ name: 'r', formula: 'a / b' }, { name: 'é'.repeat(128), formula: '', core: 'all', interp: false }]);   // error is never trusted
  assert.ok(r.columns.every((c) => Object.getPrototypeOf(c) === Object.prototype));
  assert.deepEqual(cleanSheetColumns(undefined), { columns: [], dropped: 0 });
  assert.deepEqual(cleanSheetColumns({ name: 'r', formula: 'a' }), { columns: [], dropped: 1 });
});

/* Card M8.5.8p3: decisions P13-P21. Every expectation is written by hand; each test failed on sheet.js before the card. */
const p3 = { a: [1, 2, 3, null, 5, 6, 7], b: [5, null, 7, 8, 9, null, 1], e: [null, null, null, null, null, null, null] };
const near = (actual, expected, tolerance = 1e-12) => assert.ok(Math.abs(actual - expected) <= tolerance * Math.max(1, Math.abs(expected)), `${actual} is not ${expected}`);

test('P13: only an operator token acts as an operator; a string or a bracketed name with the same text is an operand', () => {
  assert.deepEqual([failure('2 "^" 3', {}, 1), failure('[-]5', {}, 1), failure('"-" 3', {}, 1)], [['extra', '^'], ['extra', 5], ['extra', 3]]);
  assert.deepEqual([failure('sum(1 "," 2)', {}, 1), failure('(1 ")"', {}, 1), failure('sum(1 [,] 2)', {}, 1)], [['expected', ')'], ['expected', ')'], ['expected', ')']]);
  assert.deepEqual(failure('sum"(" 1)', {}, 1), ['extra', '(']);
  assert.deepEqual(failure('2 ^ [-]', {}, 1), ['noCol', '-']);
  assert.deepEqual(evalColumn('[-]', { '-': [4, 5, 6] }, 3), [4, 5, 6], 'a column may be named like an operator');
  assert.deepEqual(evalColumn('2 ^ -[-]', { '-': [1, 2, 3] }, 3), [0.5, 0.25, 0.125]);
  assert.deepEqual(evalColumn('sum(1, 2)', {}, 1), [3]);
});

test('P14: mean, average, std, stdev and median pool every argument, as sum does', () => {
  const cols = { a: [1, 2, 3], b: [5, null, 7] };   // the values 1, 2, 3, 5, 7: mean 3.6, sum of squared deviations 23.2
  assert.deepEqual([evalColumn('mean(a, b)', cols, 1)[0], evalColumn('average(a, b)', cols, 1)[0]], [3.6, 3.6]);
  near(evalColumn('std(a, b)', cols, 1)[0], Math.sqrt(23.2 / 4)); near(evalColumn('stdev(a, b)', cols, 1)[0], Math.sqrt(5.8));
  assert.deepEqual([evalColumn('median(a, b)', cols, 1)[0], evalColumn('median(a, b, 4)', cols, 1)[0]], [3, 3.5]);
  assert.deepEqual(evalColumn('mean(1, "x", 3)', cols, 1), [2]);
  near(evalColumn('stdev(1, 3)', cols, 1)[0], Math.sqrt(2));
  assert.deepEqual([evalColumn('mean()', cols, 1)[0], evalColumn('median()', cols, 1)[0], evalColumn('std(1)', cols, 1)[0]], [null, null, null]);
  assert.equal(evalColumn('mean(a)', cols, 1)[0], 2);
  const r = evalCells({ A1: '1', A2: '2', A3: '=MEAN(A1, A2)', A4: '=MEDIAN(A1, A2, 10)', A5: '=STD(A1:A2, 3)' }, () => null);
  assert.equal(r.A3, 1.5); assert.equal(r.A4, 2); near(r.A5, 1);
});

test('P15: the digits of round() and the n of movavg() must be present numbers; movavg needs n >= 1', () => {
  for (const f of ['round(1.2345, "2")', 'round(1.2345, "")', 'round(1.2345, mean("x"))', 'round(1.2345, 1e400)', 'round(1.2345, sqrt(-1))', 'round(1.2345, -1)', 'round(1.2345, 101)', 'round(1.2345, a)']) {
    assert.deepEqual(failure(f, p3, 7), ['argKind', 'round'], f);
  }
  assert.deepEqual([evalColumn('round(1.2345, 2)', p3, 1)[0], evalColumn('round(1.2345)', p3, 1)[0], evalColumn('round(2.5, 0.9)', p3, 1)[0], evalColumn('round(2.5, 100.9)', p3, 1)[0]], [1.23, 1, 3, 2.5]);
  assert.equal(evalColumn('round(1.2345, if(0, 1))', p3, 1)[0], 1, 'an absent argument keeps its default');
  const seven = { a: [1, 2, 3, 4, 5, 6, 7] };
  for (const f of ['movavg(a, "5")', 'movavg(a, 0)', 'movavg(a, 0.5)', 'movavg(a, -3)', 'movavg(a, mean("x"))', 'movavg(a, 1e400)', 'movavg(a, sqrt(-1))', 'movavg(a, a)']) {
    assert.deepEqual(failure(f, seven, 7), ['argKind', 'movavg'], f);
  }
  assert.deepEqual(failure('movavg(3, 1)', seven, 7), ['argKind', 'movavg']);
  assert.deepEqual(evalColumn('movavg(a, 1)', seven, 7), seven.a); assert.deepEqual(evalColumn('movavg(a, 1.9)', seven, 7), seven.a);
  assert.deepEqual(evalColumn('movavg(a)', seven, 7), [1.5, 2, 3, 4, 5, 6, 6.5], 'n absent means 3');
});

test('P16: an even n gives the window of the next odd n (kept, documented)', () => {
  const seven = { a: [1, 2, 3, 4, 5, 6, 7] };
  assert.deepEqual(evalColumn('movavg(a, 4)', seven, 7), [2, 2.5, 3, 4, 5, 5.5, 6]);
  assert.deepEqual(evalColumn('movavg(a, 4)', seven, 7), evalColumn('movavg(a, 5)', seven, 7));
});

test('P17: a value that is not a finite number is missing at every step', () => {
  const big = { a: [1e308, 1e308, 1e308] }, one = (f, c = {}, n = 1) => evalColumn(f, c, n);
  for (const f of ['exp(1000)', 'sqrt(-1)', 'ln(-1)', 'log10(0)', '0 ^ -1', '1e400', '-1e400', 'sum(1e308, 1e308)', 'mean(1e308, 1e308)', '1e308 * 10', 'median(1e308, 1e308)', '1e308 + 1e308']) {
    assert.deepEqual(one(f), [null], f);
  }
  assert.deepEqual(one('movavg(a, 3)', big, 3), [null, null, null], 'every window sum overflows');
  assert.deepEqual(one('cumsum(a)', big, 3), [1e308, null, null]);
  assert.deepEqual(one('diff(a)', { a: [1e308, -1e308, 0] }, 3), [null, null, 1e308]);
  assert.deepEqual(one('if(movavg(a, 3), 1, 2)', big, 3), [null, null, null], 'later formulas see missing cells, not an infinity');
  assert.deepEqual(one('if(a > 0, 1e400, 2)', big, 3), [null, null, null]);
  assert.deepEqual(one('if(1, 1e400, 2)'), [null]);
  const free = evalCells({ A1: '=exp(1000)', A2: '=1e400', A3: '=SUM(1e308, 1e308)', A4: '=1/3' }, () => null);
  assert.deepEqual([free.A1, free.A2, free.A3], [null, null, null]); near(free.A4, 1 / 3);
});

test('P18: a scalar condition of if() must be a present number, otherwise the result is missing', () => {
  const none = { e: [null, null, null] };
  for (const f of ['if("a", 1, 2)', 'if("", 1, 2)', 'if(mean("x"), 1, 2)', 'if(1e400, 1, 2)', 'if(sqrt(-1), 1, 2)', 'if(exp(1000), 1, 2)', 'if(median(e), 1, 2)', 'if(if(1), 1, 2)']) {
    assert.deepEqual(evalColumn(f, none, 3), [null, null, null], f);
  }
  assert.deepEqual([evalColumn('if(0, 1, 2)', none, 1)[0], evalColumn('if(-0, 1, 2)', none, 1)[0], evalColumn('if(3, 1, 2)', none, 1)[0], evalColumn('if(-0.5, 1, 2)', none, 1)[0]], [2, 2, 1, 1]);
  assert.deepEqual(evalColumn('if(1)', none, 2), [null, null]);
  assert.deepEqual(evalColumn('if([a], 10, 20)', { a: [1, 0, null] }, 3), [10, 20, null], 'a column condition is unchanged');
  assert.deepEqual(evalColumn('if(mean(a), a, 0)', { a: [1, 0, null] }, 3), [1, 0, null]);
});

test('P19 and P20: round(-0.4) stays -0 inside the formula and log is the natural logarithm', () => {
  assert.ok(Object.is(evalColumn('round(-0.4)', {}, 1)[0], -0)); assert.ok(Object.is(evalColumn('round(-0)', {}, 1)[0], 0));
  assert.equal(evalColumn('log(100)', {}, 1)[0], Math.log(100)); assert.equal(evalColumn('log(100)', {}, 1)[0], evalColumn('ln(100)', {}, 1)[0]);
  assert.equal(evalColumn('sum()', {}, 1)[0], 0);
});

test('P21: a bad character outside the basic plane is reported whole', () => {
  assert.deepEqual([failure('1 + \u{1F600}', {}, 1), failure('a\u{1F600}b', {}, 1)], [['badChar', '\u{1F600}'], ['badChar', '\u{1F600}']]);
  assert.deepEqual(failure('a + \ud83d', {}, 1), ['badChar', '\ud83d'], 'a lone surrogate is reported as it is');
});
