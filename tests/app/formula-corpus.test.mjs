// Card M8.5.8f: regression corpus of well-formed formulas. tests/fixtures/formula-corpus.json was written from sheet.js BEFORE the fixes
// of Z9/Z10 (three generated cores with missing values, column formulas and free-sheet cells); every cell must stay identical (Object.is) except
// the Z11 tolerance of ln/log/log10/exp/pow/^ (2 ulp) and of the statistics (1e-12 relative), see tests/app/z11.mjs.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { evalColumn, evalCells } from '../../app/js/sheet.js';
import { formulaClass } from '../../tools/make_core_columns_fixtures.mjs';
import { withinClass } from './z11.mjs';

const corpus = JSON.parse(readFileSync(new URL('../fixtures/formula-corpus.json', import.meta.url), 'utf8'));

/** Fixture encoding: JSON number, null, "-0", {text}, {error: key}. */
const decode = (v) => (v === '-0' ? -0 : v && typeof v === 'object' && 'text' in v ? v.text : v);
/** Z11 class of a column formula: its columns are exact inputs; a fragile result (round or comparison of an inexact value) is exact. */
const columnClass = (formula) => { const c = formulaClass(formula, () => 'exact'); return c.fragile ? 'exact' : c.tolerance; };
const CELL_ULP2 = /\b(LOG10|LN|LOG|EXP|POW)\(|\^/, CELL_REL = /\b(MEAN|AVERAGE|STD|STDEV|ZSCORE|MOVAVG|CORR)\(/;
/** Z11 class of a free-sheet cell: its own functions, then the worst class of the cells it names; ROUND of an inexact value is fragile, so exact. */
function cellClass(ref, cells, memo = new Map()) {
  if (memo.has(ref)) return memo.get(ref);
  const text = String(cells[ref] ?? ''); let cls = 'exact';
  if (text.startsWith('=') && !/^=ROUND\(/i.test(text)) {
    const own = CELL_REL.test(text.toUpperCase()) ? 'rel' : CELL_ULP2.test(text.toUpperCase()) ? 'ulp2' : 'exact';
    const named = [...text.toUpperCase().matchAll(/\b([A-Z]+\d+)\b/g)].map((m) => cellClass(m[1], cells, memo));
    cls = own === 'rel' || named.some((k) => k !== 'exact') ? 'rel' : own;
  }
  memo.set(ref, cls); return cls;
}
const encodeCell = (v) => (v && typeof v === 'object' && 'error' in v ? { error: v.err?.key ?? String(v.error) } : v);

test('corpus: about 70 well-formed column formulas give exactly the stored results on three cores', () => {
  assert.ok(corpus.formulas.length >= 60);
  for (const [coreName, core] of Object.entries(corpus.cores)) {
    for (const formula of corpus.formulas) {
      const expected = corpus.results[coreName][formula];
      let actual;
      try { actual = evalColumn(formula, core.columns, core.n); } catch (e) { actual = { error: e.key ?? String(e.message) }; }
      if (!Array.isArray(expected)) { assert.deepEqual(actual, expected, `${coreName}: ${formula}`); continue; }
      assert.ok(Array.isArray(actual), `${coreName}: ${formula} gave ${JSON.stringify(actual)}`);
      assert.equal(actual.length, expected.length, `${coreName}: ${formula} length`);
      const cls = columnClass(formula);
      expected.forEach((e, i) => assert.ok(withinClass(actual[i], decode(e), cls), `${coreName}: ${formula} row ${i}: ${actual[i]} !== ${JSON.stringify(e)} (class ${cls})`));
    }
  }
});

test('corpus: free-sheet cells give exactly the stored results', () => {
  const cols = corpus.cores[corpus.cellCore].columns;
  const r = evalCells(corpus.cells, (name) => cols[name]);
  for (const [ref, expected] of Object.entries(corpus.cellResults)) {
    const actual = encodeCell(r[ref]);
    if (expected && typeof expected === 'object' && 'error' in expected) assert.deepEqual(actual, expected, ref);
    else assert.ok(withinClass(actual, decode(expected), cellClass(ref, corpus.cells)), `${ref}: ${JSON.stringify(actual)} !== ${JSON.stringify(expected)}`);
  }
});
