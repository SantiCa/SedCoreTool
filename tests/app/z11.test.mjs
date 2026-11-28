import test from 'node:test';
import assert from 'node:assert/strict';
import { ulpDistance, withinClass } from './z11.mjs';

const step = (x, n) => { const v = new DataView(new ArrayBuffer(8)); v.setFloat64(0, x); v.setBigInt64(0, v.getBigInt64(0) + BigInt(n)); return v.getFloat64(0); };

test('z11: ulp distance counts representable doubles, across zero and sign', () => {
  assert.equal(ulpDistance(1, 1), 0n);
  assert.equal(ulpDistance(1, step(1, 3)), 3n);
  assert.equal(ulpDistance(2.639057329615259, 2.6390573296152584), 1n);
  assert.equal(ulpDistance(0, -0), 0n);
  assert.equal(ulpDistance(5e-324, -5e-324), 2n);
  assert.equal(ulpDistance(-1, step(-1, 2)), 2n);
});

test('z11: ulp2 accepts 2 units in the last place and rejects 3', () => {
  for (const x of [1, -1, 2.639057329615259, 1e-300, 1e300, 0]) {
    assert.ok(withinClass(step(x, 1), x, 'ulp2'));
    if (x !== 0) assert.ok(withinClass(step(x, -2), x, 'ulp2'));
    assert.ok(!withinClass(step(x, 3), x, 'ulp2'), String(x));
    if (x !== 0) assert.ok(!withinClass(step(x, -3), x, 'ulp2'), String(x));
  }
});

test('z11: exact accepts only Object.is', () => {
  assert.ok(withinClass(1.5, 1.5, 'exact'));
  assert.ok(!withinClass(step(1.5, 1), 1.5, 'exact'));
  assert.ok(!withinClass(-0, 0, 'exact') && !withinClass(0, -0, 'exact'));
  assert.ok(withinClass(null, null, 'exact') && withinClass('t', 't', 'exact'));
});

test('z11: a missing value never matches a number, in any class', () => {
  for (const cls of ['exact', 'ulp2', 'rel']) { assert.ok(!withinClass(null, 1, cls)); assert.ok(!withinClass(1, null, cls)); assert.ok(!withinClass(NaN, 1, cls)); assert.ok(!withinClass({ text: 'a' }, 1, cls)); }
});

test('z11: rel is |delta| <= 1e-12 * max(1, |reference|)', () => {
  assert.ok(withinClass(1e6 + 0.9e-6, 1e6, 'rel'));
  assert.ok(!withinClass(1e6 + 2e-6, 1e6, 'rel'));
  assert.ok(withinClass(0.9e-12, 0, 'rel'));
  assert.ok(!withinClass(2e-12, 0, 'rel'));
  assert.ok(withinClass(0, -0, 'rel'));
});
