// Card M8.5.8p1: the age-model text and Bacon-table rules decided as P2-P9 (docs/roadmap.md "Decisions for card M8.5.8p").
// Every input and expected result below is written by hand (not taken from a regeneration); tests/test_age_model_rules.py holds the
// same cases for the Python methods.
import test from 'node:test';
import assert from 'node:assert/strict';
import { parseAgeModelDetailed, baconToAgeText } from '../../app/js/core.js';
import { baconBoxText } from '../../app/js/agemodel.js';
import { parseTable } from '../../app/js/log.js';

const model = (text) => parseAgeModelDetailed(text).model;
const BACON = { center: 'median', depthUnit: 'cm', ageDiv: 1000 };

test('P2: a lone CR ends a line in the age-model reader', () => {
  const m = model('10,1\r20,2\r30,3');
  assert.deepEqual([m.depth, m.age], [[10, 20, 30], [1, 2, 3]]);
  const h = model('depth,age\r1,2\r\n3,4\n5,6\r');
  assert.deepEqual([h.depth, h.age], [[1, 3, 5], [2, 4, 6]]);
  assert.equal(model('1 2 3 4'), null, 'U+2028 stays whitespace inside a line: one line of four cells, no second row');
});

test('P2: a lone CR ends a line in the Bacon reader', () => {
  assert.deepEqual(baconToAgeText('depth min max median mean\r0 10 30 20 21\r5 40 90 60 62\r', BACON), ['0, 0.02, 0.01, 0.03', '5, 0.06, 0.04, 0.09']);
});

test('P2: a lone CR ends a line in the record reader', () => {
  const t = parseTable('a,b\r1,2\r3,4');
  assert.deepEqual(t.headers, ['a', 'b']);
  assert.equal(t.rows.length, 2);
});

test('P3: an absent and an empty range cell are the same row', () => {
  const { model: m, issue } = parseAgeModelDetailed('5,10\n5,10,\n6,11');
  assert.equal(issue, null);
  assert.deepEqual([m.depth, m.age, m.min], [[5, 6], [10, 11], undefined]);
});

test('P4: a first line holding Infinity is data, not a header', () => {
  const m = model('Infinity,5,1,9\n1,2,1,3\n3,4,3,5');
  assert.deepEqual([m.depth, m.age, m.min, m.max], [[1, 3], [2, 4], [1, 3], [3, 5]]);
});

test('P5: the age is not a range column, and a missing depth or age is the first free column', () => {
  let m = model('depth,age_min,age,age_max\n1,2,3,4\n3,4,5,6');
  assert.deepEqual([m.depth, m.age, m.min, m.max], [[1, 3], [3, 5], [2, 4], [4, 6]]);
  m = model('depth,min.95%,max.95%,best,accrate\n1,10,30,20,5\n3,12,40,25,6');
  assert.deepEqual([m.depth, m.age, m.min, m.max], [[1, 3], [20, 25], [10, 12], [30, 40]]);
  m = model('Age, Tiefe\n1,2\n3,4');
  assert.deepEqual([m.depth, m.age], [[2, 4], [1, 3]]);
  m = model('x, depth_cm\n5,1\n6,2');
  assert.deepEqual([m.depth, m.age], [[1, 2], [5, 6]]);
});

test('P6: Spanish and spaced range names, with accents in either case', () => {
  let m = model('profundidad;edad;mínimo;máximo\n1,5;2,25;2;2,5\n3,5;4,75;4;5');
  assert.deepEqual([m.depth, m.age, m.min, m.max], [[1.5, 3.5], [2.25, 4.75], [2, 4], [2.5, 5]]);
  m = model('depth,age,MÍN,MÁX\n1,2,1,3\n4,5,4,6');
  assert.deepEqual([m.age, m.min, m.max], [[2, 5], [1, 4], [3, 6]]);
  m = model('depth,age min,age,age max\n1,1,2,3\n4,4,5,6');
  assert.deepEqual([m.age, m.min, m.max], [[2, 5], [1, 4], [3, 6]]);
  m = model('prof;edad;edad mín;edad máx\n1;2;1;3\n4;5;4;6');
  assert.deepEqual([m.age, m.min, m.max], [[2, 5], [1, 4], [3, 6]]);
});

test('P7: a Bacon table with decimal commas is split like an age-model line', () => {
  const table = 'depth;min;max;median;mean\n10,5;1200,3;1300,1;1250,2;1251,0\n11,5;1300,4;1400,2;1350,3;1351,1\n';
  assert.deepEqual(baconToAgeText(table, BACON), ['10.5, 1.2502, 1.2003, 1.3001', '11.5, 1.3503, 1.3004, 1.4002']);
});

test('P7: an empty cell is not a number, so its row is dropped', () => {
  const table = 'depth,min,max,median,mean\n,10,30,20,21\n5,40,90,60,62\n10,100,200,150,149\n';
  assert.deepEqual(baconToAgeText(table, BACON), ['5, 0.06, 0.04, 0.09', '10, 0.15, 0.1, 0.2']);
});

test('P8: comment lines of a Bacon table are skipped, the header may follow them', () => {
  const table = '# Bacon output\n  # another\ndepth min max median mean\n0 10 30 20 21\n5 40 90 60 62\n';
  assert.deepEqual(baconToAgeText(table, BACON), ['0, 0.02, 0.01, 0.03', '5, 0.06, 0.04, 0.09']);
});

test('P9: a conversion that overflows is refused with UNSUPPORTED_INPUT on table_text, and nothing is written', async () => {
  const table = 'depth min max median mean\n1e308 1 2 1.5 1.5\n5 1 2 1.5 1.5\n';
  const refusal = (e) => e.code === 'UNSUPPORTED_INPUT' && e.field === 'table_text' && e.message === 'UNSUPPORTED_INPUT';
  assert.throws(() => baconToAgeText(table, { ...BACON, depthUnit: 'mm' }), refusal);
  const source = { name: 'f', depthUnit: 'mm', ageUnit: 'ka', center: 'median' };
  await assert.rejects(baconBoxText(table, source, (key) => key), refusal);
  // fewer than two usable rows is "not a Bacon table", as before (the engine reads the same way)
  assert.equal(baconToAgeText('depth min max median mean\n1e308 1 2 1.5 1.5\n5 NA 2 1.5 1.5\n', { ...BACON, depthUnit: 'mm' }), null);
});
