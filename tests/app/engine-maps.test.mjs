// Card M8.5.12: pure unit tests for app/js/enginemaps.js (`MAP_GRID_LIMITS`, `mapGridRequest`, `decodeMapGridResult`, `createEngineMaps`).
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  MAP_GRID_LIMITS,
  mapGridRequest,
  decodeMapGridResult,
  createEngineMaps,
} from '../../app/js/enginemaps.js';
import { buildTableSnapshot, readTableResult } from '../../app/js/tablesnapshot.js';

const columnsOf = (snapshot) => readTableResult(
  JSON.parse(new TextDecoder().decode(snapshot.buffers.meta.data)),
  snapshot.buffers.values.data,
  snapshot.buffers.valid.data,
);

test('MAP_GRID_LIMITS matches python kernel constants', () => {
  assert.deepEqual(MAP_GRID_LIMITS, {
    nx: 1000,
    ny: 1000,
    cells: 500_000,
    points: 50_000,
    globalSolvePoints: 2000,
  });
});

test('mapGridRequest encodes snake_case auto_vario, closed settings, and null valid=0 for invalid points', async () => {
  const pts = [
    { lat: 36.1, lon: -4.2, value: 1.5 },
    { lat: 36.5, lon: NaN, value: 2.0 },
    { lat: null, lon: -3.8, value: Infinity },
    { lat: 37.0, lon: -3.0, value: undefined },
  ];
  const req = mapGridRequest(pts, [-5, 35, -2, 38], 20, 15, {
    method: 'kriging',
    variogram: 'exponential',
    autoVario: false,
    nugget: 0.1,
    sill: 2.5,
    range: 120,
    hull: false,
  });

  assert.deepEqual(Object.keys(req.settings).sort(), [
    'auto_vario', 'bbox', 'hull', 'method', 'neighbours', 'nugget', 'nx', 'ny',
    'power', 'radius', 'range', 'rbf', 'shape', 'sill', 'smooth', 'variogram', 'version',
  ]);
  assert.equal(req.settings.version, 1);
  assert.equal(req.settings.auto_vario, false);
  assert.equal(req.settings.hull, false);
  assert.equal(req.settings.nx, 20);
  assert.equal(req.settings.ny, 15);
  assert.equal(req.validCount, 1);

  const snap = await buildTableSnapshot(req.pointsColumns);
  const cols = columnsOf(snap);
  assert.deepEqual(cols.map((c) => c.name), ['lat', 'lon', 'value']);
  assert.deepEqual(cols[0].values, [36.1, 36.5, null, 37.0]);
  assert.deepEqual(cols[1].values, [-4.2, null, -3.8, -3.0]);
  assert.deepEqual(cols[2].values, [1.5, 2.0, null, null]);
});

test('decodeMapGridResult decodes grid and variogram info and rejects malformed tables', () => {
  const decoded = decodeMapGridResult({
    tables: { grid: [{ name: 'value', unit: '', values: [1.2, null, 3.4, 5.6] }] },
    summary: {
      nx: 2,
      ny: 2,
      merged: 1,
      fallback: null,
      few: true,
      variogram: { model: 'spherical', nugget: 0.1, sill: 1.2, range: 250 },
    },
  }, 4);
  assert.deepEqual(decoded.grid, [1.2, null, 3.4, 5.6]);
  assert.equal(decoded.info.merged, 1);
  assert.equal(decoded.info.few, true);
  assert.deepEqual(decoded.info.variogram, { model: 'spherical', nugget: 0.1, sill: 1.2, range: 250 });

  assert.throws(() => decodeMapGridResult({ tables: { grid: [{ name: 'value', unit: '', values: [1] }] }, summary: {} }, 4), (e) => e.code === 'INTERNAL');
});

test('createEngineMaps caches across presentation-only changes, keeps geo/all slots independent, handles errors and releaseAll', async () => {
  const calls = [];
  const notices = [];
  let forgets = 0;
  let restarts = 0;
  let mode = 'ok';
  let unblockFirst = null;
  let changes = [];

  const client = {
    async ensureTable(_owner, key, snapshot) {
      return { identity: snapshot.identity, meta: `${key}:m`, values: `${key}:v`, valid: `${key}:ok` };
    },
    async run(method, req, { signal } = {}) {
      calls.push({ method, target: req.target, settings: req.inputs.settings, signal });
      if (mode === 'blockOnce' && calls.length === 1) {
        await new Promise((resolve, reject) => {
          unblockFirst = resolve;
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
        throw Object.assign(new Error('INTERNAL'), { code: 'INTERNAL', field: 'settings.method' });
      }
      const { nx, ny } = req.inputs.settings;
      const base = req.inputs.settings.method === 'kriging' ? 10 : 1;
      return {
        tables: { grid: [{ name: 'value', unit: '', values: Array.from({ length: nx * ny }, (_, i) => base + i) }] },
        summary: {
          nx,
          ny,
          merged: 0,
          fallback: null,
          few: req.inputs.settings.method === 'kriging',
          variogram: req.inputs.settings.method === 'kriging' ? { model: 'spherical', nugget: 0, sill: 1, range: 200 } : null,
        },
      };
    },
    forget() { forgets++; },
    async restart() { restarts++; },
  };

  const maps = createEngineMaps({
    client,
    onChange: (slot) => changes.push(slot),
    onNotice: (k) => notices.push(k),
  });

  const pts = [
    { lat: 36.0, lon: -5.0, value: 1 },
    { lat: 36.5, lon: -4.0, value: 2 },
    { lat: 37.0, lon: -3.0, value: 3 },
  ];
  const bbox = [-6, 35, -2, 38];

  // 1. Initial request is pending, then ready after settle
  const r1 = maps.request('geo', pts, bbox, 4, 3, { method: 'idw', power: 2, ramp: 'div', contours: false, mask: 'sea' });
  assert.equal(r1.status, 'pending');
  assert.equal(maps.stateOf('geo')?.status, 'pending');
  await maps.settle('geo');
  const r1Ready = maps.stateOf('geo');
  assert.equal(r1Ready?.status, 'ready');
  assert.equal(r1Ready?.grid.length, 12);
  assert.equal(calls.length, 1);
  assert.deepEqual(changes, ['geo']);

  // 2. Presentation-only change hits cache immediately (0 new calls)
  const r1Styled = maps.request('geo', pts, bbox, 4, 3, {
    method: 'idw', power: 2, ramp: 'viridis', reverse: true, scale: 'auto', vmin: -5, vmax: 5,
    steps: 6, opacity: 0.4, contours: true, levels: 10, labels: false, mask: 'both',
  });
  assert.equal(r1Styled.status, 'ready');
  assert.equal(calls.length, 1);

  // 3. Independent 'all' slot computes without disturbing 'geo'
  const rAll = maps.request('all', pts, bbox, 3, 2, { method: 'kriging', autoVario: true });
  assert.equal(rAll.status, 'pending');
  assert.equal(maps.stateOf('geo')?.status, 'ready');
  await maps.settle();
  assert.equal(maps.stateOf('all')?.status, 'ready');
  assert.equal(maps.stateOf('all')?.grid[0], 10);
  assert.equal(maps.stateOf('geo')?.grid[0], 1);
  assert.equal(calls.length, 2);

  // 4. Retries on INVALID_BUFFER and ENGINE_UNAVAILABLE
  mode = 'invalidOnce';
  maps.request('geo', pts, bbox, 4, 3, { method: 'idw', power: 3 });
  await maps.settle('geo');
  assert.equal(maps.stateOf('geo')?.status, 'ready');
  assert.ok(forgets >= 1);

  mode = 'unavailableOnce';
  maps.request('geo', pts, bbox, 4, 3, { method: 'idw', power: 4 });
  await maps.settle('geo');
  assert.equal(maps.stateOf('geo')?.status, 'ready');
  assert.equal(restarts, 1);
  assert.deepEqual(notices, ['engine.restarted']);

  // 5. Superseding aborts older job
  calls.length = 0;
  mode = 'blockOnce';
  maps.request('geo', pts, bbox, 4, 3, { method: 'idw', power: 1.5 });
  for (let i = 0; i < 100 && !calls.length; i++) await new Promise((r) => setTimeout(r, 5));
  const sig0 = calls[0].signal;
  assert.equal(sig0.aborted, false);
  mode = 'ok';
  maps.request('geo', pts, bbox, 4, 3, { method: 'idw', power: 2.5 });
  assert.equal(sig0.aborted, true);
  unblockFirst?.();
  await maps.settle('geo');
  assert.equal(maps.stateOf('geo')?.status, 'ready');

  // 6. Error state surfaces without fallback and caches until inputs change
  mode = 'fail';
  const beforeFailCalls = calls.length;
  maps.request('geo', pts, bbox, 4, 3, { method: 'rbf', shape: 100 });
  await maps.settle('geo');
  assert.deepEqual(maps.stateOf('geo'), { status: 'error', error: { code: 'INTERNAL', field: 'settings.method' } });
  const repeatFail = maps.request('geo', pts, bbox, 4, 3, { method: 'rbf', shape: 100 });
  assert.equal(repeatFail.status, 'error');
  assert.equal(calls.length, beforeFailCalls + 1);

  // 7. releaseAll clears all slots and forgets tables
  const forgetsBefore = forgets;
  maps.releaseAll();
  assert.equal(maps.stateOf('geo'), null);
  assert.equal(maps.stateOf('all'), null);
  assert.ok(forgets > forgetsBefore);
});
