// Card M8.5.8j: cell edits and computed columns of the Data tab (computedcolumns.js), moved out of app.js without a change of behaviour.
import test from 'node:test';
import assert from 'node:assert/strict';
import { applyCellEdits, applyComputedColumns, formulaErrorCores, formulaErrorOf } from '../../app/js/computedcolumns.js';
import { cleanSheetColumns } from '../../app/js/sheet.js';
import { mergeCoreData } from '../../app/js/coredata.js';

const errorKey = (e) => e.key;

function makeCore({ id = 'c1', depth = [0, 1, 2, 3], proxies = { a: [1, 2, 3, 4] }, edits } = {}) {
  return { id, depth, age: null, proxies: structuredClone(proxies), src: Object.fromEntries(Object.keys(proxies).map((k) => [k, 'imp'])), ...(edits ? { edits } : {}) };
}

test('applyCellEdits replaces edited cells by depth, keeps the original value and ignores unknown columns and rows', () => {
  const c = makeCore({ edits: { a: { 1: { v: 20, at: 'x' }, 3: { v: null, at: 'x' }, 9: { v: 7, at: 'x' } }, b: { 0: { v: 5, at: 'x' } } } });
  applyCellEdits(c);
  assert.deepEqual(c.proxies.a, [1, 20, 3, null]);
  assert.equal(c.edits.a[1].o, 2);
  assert.equal(c.edits.a[3].o, 4);
  assert.equal('o' in c.edits.a[9], false, 'an edit without a row is left as it is');
  assert.equal(c.proxies.b, undefined);
});

test('applyCellEdits matches rows by age for an age-only core', () => {
  const c = { id: 'c', depth: null, age: [10, 20], proxies: { a: [1, 2] }, src: {}, edits: { a: { 20: { v: 9 } } } };
  applyCellEdits(c);
  assert.deepEqual(c.proxies.a, [1, 9]);
  assert.equal(c.edits.a[20].o, 2);
});

test('edits apply before formulas, formulas run in order and a later one uses an earlier one', () => {
  const c = makeCore({ edits: { a: { 0: { v: 10 } } } });
  const columns = [{ name: 'b', formula: 'a * 2' }, { name: 'c', formula: 'b + depth' }];
  applyCellEdits(c);
  applyComputedColumns(c, columns, errorKey);
  assert.deepEqual(c.proxies.b, [20, 4, 6, 8]);
  assert.deepEqual(c.proxies.c, [20, 5, 8, 11]);
  assert.equal(c.src.b, 'calc');
  assert.equal(c.src.c, 'calc');
  assert.deepEqual(columns.map((col) => formulaErrorOf(c, col)), [null, null]);
});

test('a name used before its formula is an error of that column only; the others are computed', () => {
  const c = makeCore();
  const columns = [{ name: 'x', formula: 'y + 1' }, { name: 'y', formula: 'a + 1' }, { name: 'z', formula: 'log10(' }, { name: 'w', formula: 'a' }];
  applyComputedColumns(c, columns, errorKey);
  assert.equal(formulaErrorOf(c, columns[0]), 'noCol');
  assert.equal(c.proxies.x, undefined);
  assert.deepEqual(c.proxies.y, [2, 3, 4, 5]);
  assert.equal(formulaErrorOf(c, columns[2]), 'incomplete');
  assert.deepEqual(c.proxies.w, [1, 2, 3, 4]);
  assert.equal(formulaErrorOf(c, columns[3]), null);
});

test('interp fills referenced columns linearly between measured rows; interp false keeps the gaps', () => {
  const on = makeCore({ proxies: { a: [0, null, null, 3] } }), off = makeCore({ proxies: { a: [0, null, null, 3] } });
  applyComputedColumns(on, [{ name: 'b', formula: 'a' }], errorKey);
  applyComputedColumns(off, [{ name: 'b', formula: 'a', interp: false }], errorKey);
  assert.deepEqual(on.proxies.b, [0, 1, 2, 3]);
  assert.deepEqual(on.proxies.a, [0, null, null, 3], 'the source column itself is not changed');
  assert.deepEqual(off.proxies.b, [0, null, null, 3]);
});

test('the core filter: absent and "all" apply to every core, an identifier only to that core', () => {
  const columns = [{ name: 'every', formula: 'a' }, { name: 'all', formula: 'a', core: 'all' }, { name: 'one', formula: 'a', core: 'c2' }];
  const c1 = makeCore({ id: 'c1' }), c2 = makeCore({ id: 'c2' });
  applyComputedColumns(c1, columns, errorKey);
  assert.deepEqual(Object.keys(c1.proxies).sort(), ['a', 'all', 'every']);
  applyComputedColumns(c2, columns, errorKey);
  assert.deepEqual(Object.keys(c2.proxies).sort(), ['a', 'all', 'every', 'one']);
});

test('at most 256 computed columns apply to one core (decision Z10), counted after the core filter', () => {
  const columns = Array.from({ length: 258 }, (_, i) => ({ name: `k${i}`, formula: 'a', ...(i === 0 ? { core: 'other' } : {}) }));
  const c = makeCore();
  applyComputedColumns(c, columns, errorKey);
  assert.equal(formulaErrorOf(c, columns[256]), null, 'the column filtered out does not count');
  assert.equal(formulaErrorOf(c, columns[257]), 'tooManyCols');
  assert.equal(c.proxies.k257, undefined);
});

test('the error text comes from the function passed in', () => {
  const columns = [{ name: 'x', formula: 'nope' }];
  const c = makeCore();
  applyComputedColumns(c, columns, (e) => `text:${e.key}:${e.args.v}`);
  assert.equal(formulaErrorOf(c, columns[0]), 'text:noCol:nope');
});

test('as afterMerge of mergeCoreData, edits and formulas run on the freshly merged table', () => {
  const core = { units: 'm', sections: [], records: [], ageModel: { text: '', model: null }, imp: { depth: [1, 2], age: null, proxies: { Fe: [10, 20] } },
    user: {}, depth: null, age: null, proxies: {}, src: {}, ageText: '', edits: { Fe: { 2: { v: 30 } } } };
  const columns = [{ name: 'Fe2', formula: 'Fe * 2' }];
  mergeCoreData(core, { afterMerge: (c) => { applyCellEdits(c); applyComputedColumns(c, columns, errorKey); } });
  assert.deepEqual(core.proxies.Fe, [10, 30]);
  assert.deepEqual(core.proxies.Fe2, [20, 60]);
  assert.equal(core.edits.Fe[2].o, 20);
  assert.equal(core.src.Fe2, 'calc');
});

// ---- decision P22 (card M8.5.8p4): errors per core, at run time, never in the saved sheet -------------------------------------------

test("P22: a formula failing in one core and computing in a later one keeps the failing core's error", () => {
  // [b] exists only in the second core: the first fails with noCol, the second computes. Before P22 the success cleared the error.
  const columns = [{ name: 'x', formula: '[b] * 2' }];
  const first = makeCore({ id: 'k1' }), second = makeCore({ id: 'k2', proxies: { a: [1, 2, 3, 4], b: [1, 1, 1, 1] } });
  first.name = 'K-1'; second.name = 'K-2';
  applyComputedColumns(first, columns, errorKey);
  applyComputedColumns(second, columns, errorKey);
  assert.equal(formulaErrorOf(first, columns[0]), 'noCol');
  assert.equal(formulaErrorOf(second, columns[0]), null);
  assert.deepEqual(second.proxies.x, [2, 2, 2, 2]);
  assert.deepEqual(formulaErrorCores([first, second], columns[0]), { shown: [{ name: 'K-1', error: 'noCol' }], more: 0 });
});

test('P22: two cores with different errors are both listed, in core order; after five the rest are counted', () => {
  const columns = [{ name: 'x', formula: '[b] / [c]' }];
  const text = (e) => `${e.key}:${e.args?.v}`;
  const noB = makeCore({ id: 'k1' }), noC = makeCore({ id: 'k2', proxies: { b: [1, 2, 3, 4] } });
  noB.name = 'A'; noC.name = 'B';
  applyComputedColumns(noB, columns, text);
  applyComputedColumns(noC, columns, text);
  assert.deepEqual(formulaErrorCores([noB, noC], columns[0]), { shown: [{ name: 'A', error: 'noCol:b' }, { name: 'B', error: 'noCol:c' }], more: 0 });
  const many = Array.from({ length: 7 }, (_, i) => Object.assign(makeCore({ id: `m${i}` }), { name: `M${i}` }));
  for (const c of many) applyComputedColumns(c, columns, text);
  const listed = formulaErrorCores(many, columns[0]);
  assert.deepEqual(listed.shown.map((x) => x.name), ['M0', 'M1', 'M2', 'M3', 'M4']);
  assert.equal(listed.more, 2);
});

test("P22: a fixed formula clears that core's error at the next run; a column for another core leaves no entry", () => {
  const columns = [{ name: 'x', formula: '[nope]' }, { name: 'y', formula: '[nope]', core: 'other' }];
  const c = makeCore();
  applyComputedColumns(c, columns, errorKey);
  assert.equal(formulaErrorOf(c, columns[0]), 'noCol');
  assert.equal(formulaErrorOf(c, columns[1]), null, 'not applied to this core');
  columns[0].formula = '[a]';
  applyComputedColumns(c, columns, errorKey);
  assert.equal(formulaErrorOf(c, columns[0]), null);
});

test("P22: the sheet's columns hold no error after a run, so the saved project has none; an old saved error is dropped on load", () => {
  const columns = [{ name: 'x', formula: '[nope]' }, { name: 'y', formula: '[a] + 1' }];
  const c = makeCore();
  applyComputedColumns(c, columns, errorKey);
  assert.equal(formulaErrorOf(c, columns[0]), 'noCol');
  assert.ok(columns.every((col) => !Object.hasOwn(col, 'error')), 'nothing written on the columns');
  assert.ok(!JSON.stringify({ sheet: { columns, cells: {} } }).includes('error'), 'the saved sheet');
  const loaded = cleanSheetColumns([{ name: 'x', formula: '[nope]', error: 'Unknown column «nope»' }]);
  assert.deepEqual(loaded.columns, [{ name: 'x', formula: '[nope]' }], 'a project saved before P22 still opens; its error text is ignored');
});
