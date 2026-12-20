// Card M8.5.12: pure unit tests for app/js/enginefits.js (`PLOT_FITS_LIMITS`, `formatFitEquation`,
// `makeEngineFitEvaluator`, `plotFitsRequest`, `decodePlotFitsResult`, `createEngineFits`).
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  PLOT_FITS_LIMITS,
  formatFitEquation,
  makeEngineFitEvaluator,
  plotFitsRequest,
  decodePlotFitsResult,
  createEngineFits,
} from '../../app/js/enginefits.js';
import { fitCurve } from '../../app/js/plot.js';
import { buildTableSnapshot } from '../../app/js/tablesnapshot.js';

test('PLOT_FITS_LIMITS matches python kernel constants', () => {
  assert.equal(PLOT_FITS_LIMITS.series, 128);
  assert.equal(PLOT_FITS_LIMITS.movavgRows, 300_000);
  assert.equal(PLOT_FITS_LIMITS.minDeg, 1);
  assert.equal(PLOT_FITS_LIMITS.maxDeg, 6);
});

test('formatFitEquation matches plot.js equation strings across all fit kinds', () => {
  const x = [1, 2, 3, 4, 5, 6, 7];
  const yLin = x.map((v) => 12.345 - 2.5 * v);
  assert.equal(formatFitEquation('linear', fitCurve(x, yLin, 'linear').coef), fitCurve(x, yLin, 'linear').eq);

  const yPoly = x.map((v) => 0.5 + 1.2 * v - 0.3 * v * v + 0.04 * v * v * v);
  assert.equal(formatFitEquation('poly', fitCurve(x, yPoly, 'poly', { deg: 3 }).coef), fitCurve(x, yPoly, 'poly', { deg: 3 }).eq);

  const yExp = x.map((v) => 2.5 * Math.exp(0.18 * v));
  assert.equal(formatFitEquation('exp', fitCurve(x, yExp, 'exp').coef), fitCurve(x, yExp, 'exp').eq);

  const yPow = x.map((v) => 1.8 * (v ** 1.4));
  assert.equal(formatFitEquation('power', fitCurve(x, yPow, 'power').coef), fitCurve(x, yPow, 'power').eq);

  const yLog = x.map((v) => 5.0 - 2.2 * Math.log(v));
  assert.equal(formatFitEquation('log', fitCurve(x, yLog, 'log').coef), fitCurve(x, yLog, 'log').eq);

  assert.equal(formatFitEquation('movavg', [], 4), fitCurve(x, yLin, 'movavg', { window: 4 }).eq);
  assert.equal(formatFitEquation('movavg', [], 5), fitCurve(x, yLin, 'movavg', { window: 5 }).eq);
  assert.equal(formatFitEquation('none', []), '');
});

test('makeEngineFitEvaluator evaluates scaled-domain polynomials accurately on ill-conditioned years 1950..2020', () => {
  // Exact cubic in u = (2*t - (1950 + 2020)) / (2020 - 1950) = (t - 1985) / 35:
  // p(u) = 4.2 + 1.5*u - 0.8*u^2 + 0.3*u^3
  const d0 = 1950, d1 = 2020;
  const scaledCoef = [4.2, 1.5, -0.8, 0.3];
  const fn = makeEngineFitEvaluator({
    ok: true,
    kind: 'poly',
    domain: [d0, d1],
    scaledCoef,
    coef: [0, 0, 0, 0],
  });
  assert.equal(typeof fn, 'function');
  for (let t = 1950; t <= 2020; t += 5) {
    const u = (2 * t - (d0 + d1)) / (d1 - d0);
    const expected = 4.2 + 1.5 * u - 0.8 * u * u + 0.3 * u * u * u;
    assert.ok(Math.abs(fn(t) - expected) < 1e-12, `year ${t}: ${fn(t)} vs ${expected}`);
  }

  const fnExp = makeEngineFitEvaluator({ ok: true, kind: 'exp', coef: [2.0, 0.5] });
  assert.ok(Math.abs(fnExp(3) - 2.0 * Math.exp(1.5)) < 1e-12);

  const fnPow = makeEngineFitEvaluator({ ok: true, kind: 'power', coef: [3.0, 2.0] });
  assert.ok(Math.abs(fnPow(4) - 48.0) < 1e-12);

  const fnLog = makeEngineFitEvaluator({ ok: true, kind: 'log', coef: [1.0, 2.0] });
  assert.ok(Math.abs(fnLog(Math.E) - 3.0) < 1e-12);

  const maPts = [[1, 2], [2, 3]];
  assert.equal(makeEngineFitEvaluator({ ok: true, kind: 'movavg', pts: maPts }), maPts);
});

test('plotFitsRequest collects xy and strat series in plot iteration order and sets table: null for empty pairs', async () => {
  const xyReq = plotFitsRequest('xy', {
    series: [
      { name: 'A', x: [1, 2, 3], y: [4, null, 6], fit: 'linear', deg: 2, window: 5 },
      { name: 'Empty', x: [null, 2], y: [1, null], fit: 'poly', deg: 3, window: 5 },
      { name: 'B', x: [10, 20], y: [30, 40], fit: 'movavg', deg: 2, window: 7 },
    ],
  });
  assert.deepEqual(xyReq.settings, {
    version: 1,
    series: [
      { table: 0, fit: 'linear', deg: 2, window: 5, compute_r: true },
      { table: null, fit: 'poly', deg: 3, window: 5, compute_r: true },
      { table: 1, fit: 'movavg', deg: 2, window: 7, compute_r: true },
    ],
  });
  assert.equal(xyReq.tables.length, 2);
  await buildTableSnapshot(xyReq.tables[0].columns);

  const stratReq = plotFitsRequest('strat', {
    panels: [
      { label: 'Ti', fit: 'poly', deg: 4, window: 5, series: [{ name: 'C1', x: [0, 1], y: [5, 6] }] },
      { label: 'TOC', fit: 'none', series: [{ name: 'C1', x: [], y: [] }, { name: 'C2', x: [0, 1], y: [2, 3] }] },
    ],
  });
  assert.deepEqual(stratReq.settings.series, [
    { table: 0, fit: 'poly', deg: 4, window: 5, compute_r: false },
    { table: null, fit: 'none', deg: 2, window: 5, compute_r: false },
    { table: 1, fit: 'none', deg: 2, window: 5, compute_r: false },
  ]);
  assert.deepEqual(stratReq.seriesMeta.map((m) => m.name), ['Ti · C1', 'TOC · C1', 'TOC · C2']);
});

test('decodePlotFitsResult decodes stats, scaled poly fits, and movavg points', () => {
  const mkZeros = (n) => new Array(n).fill(0);
  const mkNulls = (n) => new Array(n).fill(null);
  const result = {
    tables: {
      stats: [
        { name: 'n', unit: '', values: [3, 4] },
        { name: 'mean', unit: '', values: [2, 5] },
        { name: 'sd', unit: '', values: [1, 2] },
        { name: 'min', unit: '', values: [1, 2] },
        { name: 'median', unit: '', values: [2, 5] },
        { name: 'max', unit: '', values: [3, 8] },
        { name: 'r', unit: '', values: [0.99, null] },
      ],
      fits: [
        { name: 'ok', unit: '', values: [1, 1] },
        { name: 'kind_code', unit: '', values: [1, 6] },
        { name: 'n', unit: '', values: [3, 4] },
        { name: 'r2', unit: '', values: [0.98, null] },
        { name: 'n_coef', unit: '', values: [2, 0] },
        { name: 'domain0', unit: '', values: [1950, 0] },
        { name: 'domain1', unit: '', values: [2020, 0] },
        { name: 'c0', unit: '', values: [1, 3] },
        { name: 'c1', unit: '', values: [2, null] },
        { name: 'c2', unit: '', values: mkNulls(2) },
        { name: 'c3', unit: '', values: mkNulls(2) },
        { name: 'c4', unit: '', values: mkNulls(2) },
        { name: 'c5', unit: '', values: mkNulls(2) },
        { name: 'c6', unit: '', values: mkNulls(2) },
        { name: 's0', unit: '', values: [10, null] },
        { name: 's1', unit: '', values: [5, null] },
        { name: 's2', unit: '', values: mkZeros(2) },
        { name: 's3', unit: '', values: mkZeros(2) },
        { name: 's4', unit: '', values: mkZeros(2) },
        { name: 's5', unit: '', values: mkZeros(2) },
        { name: 's6', unit: '', values: mkZeros(2) },
      ],
      movavg: [
        { name: 'series_idx', unit: '', values: [1, 1] },
        { name: 'x', unit: '', values: [0, 1] },
        { name: 'y', unit: '', values: [2.5, 4.5] },
      ],
    },
  };
  const decoded = decodePlotFitsResult(result, [{ name: 'A' }, { name: 'B' }]);
  assert.equal(decoded.stats[0].r, 0.99);
  assert.equal(decoded.fits[0].eq, 'y = 1 + 2x');
  assert.ok(Math.abs(decoded.fits[0].fn(1985) - 10) < 1e-12);
  assert.ok(Math.abs(decoded.fits[0].fn(2020) - 15) < 1e-12);
  assert.equal(decoded.fits[1].eq, 'movavg(3)');
  assert.deepEqual(decoded.fits[1].pts, [[0, 2.5], [1, 4.5]]);
});

test('createEngineFits caches across presentation changes, retries, supersedes, and releases all', async () => {
  const calls = [];
  const notices = [];
  let forgets = 0;
  let restarts = 0;
  let changes = 0;
  let mode = 'ok';
  let unblock = null;

  const client = {
    async ensureTable(_owner, key, snapshot) {
      return { identity: snapshot.identity, meta: `${key}:m`, values: `${key}:v`, valid: `${key}:ok` };
    },
    async run(method, req, { signal } = {}) {
      calls.push({ method, settings: req.inputs.settings, signal });
      if (mode === 'blockOnce' && calls.length === 1) {
        await new Promise((resolve, reject) => {
          unblock = resolve;
          signal?.addEventListener('abort', () => reject(Object.assign(new Error('aborted'), { name: 'AbortError' })), { once: true });
        });
      }
      if (mode === 'invalidOnce') {
        mode = 'ok';
        throw Object.assign(new Error('INVALID_BUFFER'), { code: 'INVALID_BUFFER' });
      }
      if (mode === 'unavailableOnce') {
        mode = 'ok';
        throw Object.assign(new Error('ENGINE_UNAVAILABLE'), { code: 'ENGINE_UNAVAILABLE' });
      }
      if (mode === 'fail') {
        throw Object.assign(new Error('INTERNAL'), { code: 'INTERNAL', field: 'settings.series' });
      }
      const n = req.inputs.settings.series.length;
      const zeros = new Array(n).fill(0);
      return {
        tables: {
          stats: [
            { name: 'n', unit: '', values: new Array(n).fill(4) },
            { name: 'mean', unit: '', values: new Array(n).fill(2.5) },
            { name: 'sd', unit: '', values: new Array(n).fill(1.0) },
            { name: 'min', unit: '', values: new Array(n).fill(1.0) },
            { name: 'median', unit: '', values: new Array(n).fill(2.5) },
            { name: 'max', unit: '', values: new Array(n).fill(4.0) },
            { name: 'r', unit: '', values: new Array(n).fill(0.95) },
          ],
          fits: [
            { name: 'ok', unit: '', values: new Array(n).fill(1) },
            { name: 'kind_code', unit: '', values: new Array(n).fill(1) },
            { name: 'n', unit: '', values: new Array(n).fill(4) },
            { name: 'r2', unit: '', values: new Array(n).fill(0.9) },
            { name: 'n_coef', unit: '', values: new Array(n).fill(2) },
            { name: 'domain0', unit: '', values: new Array(n).fill(1) },
            { name: 'domain1', unit: '', values: new Array(n).fill(4) },
            { name: 'c0', unit: '', values: new Array(n).fill(0) },
            { name: 'c1', unit: '', values: new Array(n).fill(1) },
            ...['c2', 'c3', 'c4', 'c5', 'c6', 's2', 's3', 's4', 's5', 's6'].map((name) => ({ name, unit: '', values: [...zeros] })),
            { name: 's0', unit: '', values: new Array(n).fill(2.5) },
            { name: 's1', unit: '', values: new Array(n).fill(1.5) },
          ],
          movavg: [
            { name: 'series_idx', unit: '', values: [] },
            { name: 'x', unit: '', values: [] },
            { name: 'y', unit: '', values: [] },
          ],
        },
        summary: { series: n, fits: n, movavg_points: 0 },
      };
    },
    forget() { forgets++; },
    async restart() { restarts++; },
  };

  const fits = createEngineFits({
    client,
    onChange: () => { changes++; },
    onNotice: (k) => notices.push(k),
  });

  const baseSpec = {
    title: 'Plot 1',
    width: 800,
    height: 500,
    legend: true,
    grid: true,
    x: { label: 'X', min: 0, max: 5, log: false, invert: false },
    y: { label: 'Y', min: null, max: null, log: false, invert: false },
    series: [{ name: 'S1', x: [1, 2, 3, 4], y: [1, 2, 3, 4], type: 'line', color: '#1f6fb2', fit: 'linear', deg: 2, window: 5 }],
  };

  assert.equal(fits.request('xy', baseSpec).status, 'pending');
  await fits.settle();
  assert.equal(fits.stateOf()?.status, 'ready');
  assert.equal(calls.length, 1);
  assert.equal(changes, 1);

  // Presentation-only change hits cache immediately (0 new calls)
  const styledSpec = {
    ...baseSpec,
    title: 'Renamed Title',
    width: 1200,
    height: 700,
    legend: false,
    grid: false,
    decimate: true,
    x: { label: 'Age', min: -1, max: 10, log: true, invert: true },
    series: [{ ...baseSpec.series[0], color: '#c0392b', type: 'scatter', symbol: 'square' }],
  };
  assert.equal(fits.request('xy', styledSpec).status, 'ready');
  assert.equal(calls.length, 1);

  // Retries on INVALID_BUFFER and ENGINE_UNAVAILABLE
  mode = 'invalidOnce';
  fits.request('xy', { ...baseSpec, series: [{ ...baseSpec.series[0], fit: 'poly', deg: 2 }] });
  await fits.settle();
  assert.equal(fits.stateOf()?.status, 'ready');
  assert.ok(forgets >= 1);

  mode = 'unavailableOnce';
  fits.request('xy', { ...baseSpec, series: [{ ...baseSpec.series[0], fit: 'poly', deg: 3 }] });
  await fits.settle();
  assert.equal(fits.stateOf()?.status, 'ready');
  assert.equal(restarts, 1);
  assert.deepEqual(notices, ['engine.restarted']);

  // Superseding aborts older job
  calls.length = 0;
  mode = 'blockOnce';
  fits.request('xy', { ...baseSpec, series: [{ ...baseSpec.series[0], fit: 'exp' }] });
  for (let i = 0; i < 100 && !calls.length; i++) await new Promise((r) => setTimeout(r, 5));
  const sig0 = calls[0].signal;
  assert.equal(sig0.aborted, false);
  mode = 'ok';
  fits.request('xy', { ...baseSpec, series: [{ ...baseSpec.series[0], fit: 'log' }] });
  assert.equal(sig0.aborted, true);
  unblock?.();
  await fits.settle();
  assert.equal(fits.stateOf()?.status, 'ready');

  // Error surfaces without fallback
  mode = 'fail';
  fits.request('xy', { ...baseSpec, series: [{ ...baseSpec.series[0], fit: 'power' }] });
  await fits.settle();
  assert.deepEqual(fits.stateOf(), { status: 'error', error: { code: 'INTERNAL', field: 'settings.series' } });

  const forgetsBefore = forgets;
  fits.releaseAll();
  assert.equal(fits.stateOf(), null);
  assert.ok(forgets > forgetsBefore);
});
