// Card M8.5.8j: cell edits and computed columns of the Data tab (computedcolumns.js), moved out of app.js without a change of behaviour.
import test from 'node:test';
import assert from 'node:assert/strict';
import { applyCellEdits, applyComputedColumns } from '../../app/js/computedcolumns.js';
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
  assert.deepEqual(columns.map((col) => col.error), [null, null]);
});

test('a name used before its formula is an error of that column only; the others are computed', () => {
  const c = makeCore();
  const columns = [{ name: 'x', formula: 'y + 1' }, { name: 'y', formula: 'a + 1' }, { name: 'z', formula: 'log10(' }, { name: 'w', formula: 'a' }];
  applyComputedColumns(c, columns, errorKey);
  assert.equal(columns[0].error, 'noCol');
  assert.equal(c.proxies.x, undefined);
  assert.deepEqual(c.proxies.y, [2, 3, 4, 5]);
  assert.equal(columns[2].error, 'incomplete');
  assert.deepEqual(c.proxies.w, [1, 2, 3, 4]);
  assert.equal(columns[3].error, null);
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
  assert.equal(columns[256].error, null, 'the column filtered out does not count');
  assert.equal(columns[257].error, 'tooManyCols');
  assert.equal(c.proxies.k257, undefined);
});

test('the error text comes from the function passed in', () => {
  const columns = [{ name: 'x', formula: 'nope' }];
  applyComputedColumns(makeCore(), columns, (e) => `text:${e.key}:${e.args.v}`);
  assert.equal(columns[0].error, 'text:noCol:nope');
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
