// Card M8.5.9a: load-time validation of Multiproxy sample settings (W8), 1M grid bound (W13),
// and leak-free core classification testing (W23).
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  MAX_SAMPLE_GRID_POINTS,
  buildSamples,
  countSampleGridPoints,
  fitModel,
  sampleSettingsOnLoad,
  testCoreClassification,
} from '../../app/js/geo.js';

test('sampleSettingsOnLoad: malformed step and maxGap reset to defaults with reset entries; valid values stay unchanged', () => {
  for (const step of [0, -1, -0.5, NaN, Infinity, -Infinity, 'a', null, {}]) {
    const r = sampleSettingsOnLoad({ step });
    assert.equal(r.value.step, 1, String(step));
    assert.deepEqual(r.reset, ['step']);
  }
  for (const maxGap of ['x', -1, -0.001, NaN, Infinity, true, {}]) {
    const r = sampleSettingsOnLoad({ maxGap });
    assert.equal(r.value.maxGap, null, String(maxGap));
    assert.deepEqual(r.reset, ['maxGap']);
  }
  for (const maxGap of [0, 5.5, null]) {
    const r = sampleSettingsOnLoad({ maxGap });
    assert.equal(r.value.maxGap, maxGap);
    assert.deepEqual(r.reset, []);
  }
  const badEnums = sampleSettingsOnLoad({ axis: 'time', scaling: 'robust', missing: 'zero' });
  assert.equal(badEnums.value.axis, 'age');
  assert.equal(badEnums.value.scaling, 'global');
  assert.equal(badEnums.value.missing, 'drop');
  assert.deepEqual(badEnums.reset.sort(), ['axis', 'missing', 'scaling']);

  // Older files with absent settings or unknown extra keys open unchanged with no reset.
  assert.deepEqual(sampleSettingsOnLoad(undefined), {
    value: { axis: 'age', step: 1, scaling: 'global', maxGap: null, missing: 'drop' },
    reset: [],
  });
  const kept = sampleSettingsOnLoad({ axis: 'depth', step: 0.25, scaling: 'core', missing: 'mean', extra: 7 });
  assert.equal(kept.value.extra, 7);
  assert.deepEqual(kept.reset, []);

  assert.deepEqual(sampleSettingsOnLoad('bad').reset, ['settings']);
  assert.deepEqual(sampleSettingsOnLoad([]).reset, ['settings']);
});

test('buildSamples: accepts up to 1,000,000 grid points across all cores and refuses 1,000,001 before building', () => {
  const coreSpan = (id, to) => ({ id, name: id, depth: [0, to], age: [0, to], proxies: { A: [1, 2] } });
  const cfg = { axis: 'depth', step: 1, features: ['A'], ratios: [], logs: [], scaling: 'global', maxGap: 0 };

  assert.equal(countSampleGridPoints([coreSpan('C1', 999_999)], cfg), MAX_SAMPLE_GRID_POINTS);
  const okSingle = buildSamples([coreSpan('C1', 999_999)], cfg);
  assert.equal(okSingle.reason, undefined);
  assert.equal(okSingle.length, 2);

  assert.equal(countSampleGridPoints([coreSpan('C1', 1_000_000)], cfg), MAX_SAMPLE_GRID_POINTS + 1);
  const overSingle = buildSamples([coreSpan('C1', 1_000_000)], cfg);
  assert.equal(overSingle.length, 0);
  assert.equal(overSingle.reason, 'tooManySamples');
  assert.equal(overSingle.gridPoints, MAX_SAMPLE_GRID_POINTS + 1);

  const okMulti = buildSamples([coreSpan('C1', 499_999), coreSpan('C2', 499_999)], cfg);
  assert.equal(okMulti.reason, undefined);
  assert.equal(okMulti.length, 4);

  const overMulti = buildSamples([coreSpan('C1', 499_999), coreSpan('C2', 500_000)], cfg);
  assert.equal(overMulti.length, 0);
  assert.equal(overMulti.reason, 'tooManySamples');
  assert.equal(overMulti.gridPoints, MAX_SAMPLE_GRID_POINTS + 1);

  for (const step of [0, -1, NaN]) {
    const bad = buildSamples([coreSpan('C1', 10)], { ...cfg, step });
    assert.equal(bad.length, 0);
    assert.equal(bad.reason, 'invalidStep');
  }
});

test('testCoreClassification: hides reserved cores labels and uses blocks when only reserved other core is labelled', () => {
  const mkCore = (id) => ({ id, name: id, depth: [0, 1, 2, 3, 4, 5, 6, 7, 8, 9], age: [0, 1, 2, 3, 4, 5, 6, 7, 8, 9], proxies: { A: [0, 1, 2, 3, 4, 10, 11, 12, 13, 14] } });
  const samples = buildSamples([mkCore('A'), mkCore('R')], { axis: 'depth', step: 1, features: ['A'], ratios: [], logs: [], scaling: 'global' });
  // Unmasked labels (simulating untrained state where labelsFor() includes reserved core R).
  const labels = samples.map((s) => ({
    label: s.x < 5 ? 'lo' : 'hi',
    source: 'interval',
  }));
  const seenTrainingValues = [];
  const spyFit = (method, X, y, params, seed) => {
    seenTrainingValues.push(X.map((row) => row[0]));
    return fitModel(method, X, y, params, seed);
  };
  const res = testCoreClassification(samples, labels, {
    coreId: 'A',
    cols: [0],
    nNum: 1,
    scaling: 'global',
    method: 'knn',
    params: { k: 3, weights: 'distance' },
    held: new Set(['R']),
    fit: spyFit,
  });
  assert.equal(res.scheme, 'blocks');
  assert.ok(seenTrainingValues.length > 0);
  // Every training split has <= 8 samples (subset of core A's 10 samples), never core R's 10 samples.
  for (const vals of seenTrainingValues) assert.ok(vals.length < 10);
});

test('testCoreClassification: scaling in others scheme depends only on training cores, never the tested core', () => {
  const coreA = { id: 'A', name: 'A', depth: [0, 1, 2, 3], age: [0, 1, 2, 3], proxies: { A: [1, 2, 10, 11] } };
  const coreB = { id: 'B', name: 'B', depth: [0, 1, 2, 3], age: [0, 1, 2, 3], proxies: { A: [1.5, 2.5, 10.5, 11.5] } };
  const coreT1 = { id: 'T', name: 'T', depth: [0, 1, 2, 3], age: [0, 1, 2, 3], proxies: { A: [2, 3, 12, 13] } };
  const coreT2 = { id: 'T', name: 'T', depth: [0, 1, 2, 3], age: [0, 1, 2, 3], proxies: { A: [2, 3, 12, 1e6] } };

  const cfg = { axis: 'depth', step: 1, features: ['A'], ratios: [], logs: [], scaling: 'global' };
  const s1 = buildSamples([coreA, coreB, coreT1], cfg);
  const s2 = buildSamples([coreA, coreB, coreT2], cfg);
  // Precondition: precomputed global s.f DOES shift when core T changes.
  assert.notEqual(s1[0].f[0], s2[0].f[0]);

  const makeLabels = (samples) => samples.map((s) => (s.core === 'T' ? { label: null, source: null } : { label: s.x < 2 ? 'lo' : 'hi', source: 'interval' }));
  let capturedX1 = null, capturedX2 = null;
  const r1 = testCoreClassification(s1, makeLabels(s1), {
    coreId: 'T', cols: [0], nNum: 1, scaling: 'global', method: 'knn', params: { k: 3 },
    fit: (m, X, y, p, seed) => { capturedX1 = X; return fitModel(m, X, y, p, seed); },
  });
  const r2 = testCoreClassification(s2, makeLabels(s2), {
    coreId: 'T', cols: [0], nNum: 1, scaling: 'global', method: 'knn', params: { k: 3 },
    fit: (m, X, y, p, seed) => { capturedX2 = X; return fitModel(m, X, y, p, seed); },
  });
  assert.equal(r1.scheme, 'others');
  assert.equal(r2.scheme, 'others');
  assert.deepEqual(capturedX1, capturedX2);

  // With scaling='none' and missing values imputed by training mean, changing T still leaves training X identical.
  const coreAMiss = { id: 'A', name: 'A', depth: [0, 1, 2, 3], age: [0, 1, 2, 3], proxies: { A: [1, null, 10, 11], B: [1, 1, 1, 1] } };
  const coreB2 = { id: 'B', name: 'B', depth: [0, 1, 2, 3], age: [0, 1, 2, 3], proxies: { A: [1.5, 2.5, 10.5, 11.5], B: [1, 1, 1, 1] } };
  const coreT1b = { id: 'T', name: 'T', depth: [0, 1, 2, 3], age: [0, 1, 2, 3], proxies: { A: [2, 3, 12, 13], B: [1, 1, 1, 1] } };
  const coreT2b = { id: 'T', name: 'T', depth: [0, 1, 2, 3], age: [0, 1, 2, 3], proxies: { A: [2, 3, 12, 1e6], B: [1, 1, 1, 1] } };
  const cfgNone = { axis: 'depth', step: 1, features: ['A', 'B'], ratios: [], logs: [], scaling: 'none', missing: 'mean', maxGap: 0.5 };
  const n1 = buildSamples([coreAMiss, coreB2, coreT1b], cfgNone);
  const n2 = buildSamples([coreAMiss, coreB2, coreT2b], cfgNone);
  assert.equal(n1[1].t[0], null);
  assert.notEqual(n1[1].f[0], n2[1].f[0]);
  let impX1 = null, impX2 = null;
  testCoreClassification(n1, makeLabels(n1), {
    coreId: 'T', cols: [0, 1], nNum: 2, scaling: 'none', method: 'knn', params: { k: 3 },
    fit: (m, X, y, p, seed) => { impX1 = X; return fitModel(m, X, y, p, seed); },
  });
  testCoreClassification(n2, makeLabels(n2), {
    coreId: 'T', cols: [0, 1], nNum: 2, scaling: 'none', method: 'knn', params: { k: 3 },
    fit: (m, X, y, p, seed) => { impX2 = X; return fitModel(m, X, y, p, seed); },
  });
  assert.deepEqual(impX1, impX2);
});
