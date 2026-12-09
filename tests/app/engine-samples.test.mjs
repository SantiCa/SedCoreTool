// Card M8.5.10: pure unit tests for app/js/enginesamples.js (`rebuildSamples`, `decodeLabels`, `composeLabels`,
// `resampleSettingOnLoad`, `coreRowAges`, `buildCoreTableSnapshot`, `samplesRequest`, `labelsRequest`, `createEngineSamples`).
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  SAMPLES_LIMITS,
  RESAMPLE_MODES,
  resampleSettingOnLoad,
  coreRowAges,
  buildCoreTableSnapshot,
  samplesRequest,
  labelsRequest,
  rebuildSamples,
  decodeLabels,
  composeLabels,
  createEngineSamples,
} from '../../app/js/enginesamples.js';
import { buildSamples, colStats } from '../../app/js/geo.js';
import { readTableResult } from '../../app/js/tablesnapshot.js';

const columnsOf = (snapshot) => readTableResult(
  JSON.parse(new TextDecoder().decode(snapshot.buffers.meta.data)),
  snapshot.buffers.values.data,
  snapshot.buffers.valid.data,
);

function makeSampleCores() {
  return [
    {
      id: 'c1',
      name: 'Core 1',
      depth: [0, 1, 2, 3, 4],
      age: [0, 10, 20, 30, 40],
      proxies: {
        Ca: [10, 20, null, 40, 50],
        Fe: [2, 4, 6, 8, 10],
      },
    },
    {
      id: 'c2',
      name: 'Core 2',
      depth: [0, 1, 2, 3],
      age: [5, 15, 25, 35],
      proxies: {
        Ca: [15, 25, 35, 45],
        Fe: [1, 3, 5, 7],
      },
    },
  ];
}

function tablesFromBuildSamples(cores, cfg) {
  const expected = buildSamples(cores, cfg);
  const fCount = cfg.features.length;
  const logged = new Set(cfg.logs || []);
  const coreIds = cores.map((c) => c.id ?? c.name);
  const catCount = (cfg.layers || []).reduce((sum, l) => sum + l.cats.length, 0);

  const samplesTable = [
    { name: 'core', unit: '', values: expected.map((s) => coreIds.indexOf(s.core)) },
    { name: 'x', unit: '', values: expected.map((s) => s.x) },
    { name: 'depth', unit: '', values: expected.map((s) => s.depth) },
    { name: 'age', unit: '', values: expected.map((s) => s.age) },
    ...cfg.features.map((_, j) => ({ name: `raw${j}`, unit: '', values: expected.map((s) => s.raw[j]) })),
    ...cfg.features.flatMap((name, j) => (logged.has(name) ? [{ name: `t${j}`, unit: '', values: expected.map((s) => s.t[j]) }] : [])),
    ...Array.from({ length: catCount }, (_, m) => ({ name: `cat${m}`, unit: '', values: expected.map((s) => s.raw[fCount + m]) })),
  ];

  const perCoreStats = coreIds.map((cid, k) => {
    const rows = expected.filter((s) => s.core === cid);
    const { mu, sd } = colStats(rows, fCount);
    return { core: k, mu, sd };
  });
  const globalStats = colStats(expected, fCount);
  const statsRows = [...perCoreStats, { core: -1, mu: globalStats.mu, sd: globalStats.sd }];
  const statsTable = [
    { name: 'core', unit: '', values: statsRows.map((r) => r.core) },
    ...cfg.features.flatMap((_, j) => [
      { name: `mu${j}`, unit: '', values: statsRows.map((r) => r.mu[j]) },
      { name: `sd${j}`, unit: '', values: statsRows.map((r) => r.sd[j]) },
    ]),
  ];
  return { expected, samplesTable, statsTable, coreIds, catCount };
}

test('SAMPLES_LIMITS and RESAMPLE_MODES match python kernel constants', () => {
  assert.deepEqual(SAMPLES_LIMITS, {
    gridPoints: 1_000_000,
    features: 64,
    ratios: 64,
    layers: 128,
    categories: 128,
    rules: 256,
    ruleConds: 16,
    nameBytes: 256,
  });
  assert.deepEqual(RESAMPLE_MODES, ['interpolate', 'interval_mean', 'auto']);
});

test('resampleSettingOnLoad implements W8 validation without resetting absent settings', () => {
  assert.deepEqual(resampleSettingOnLoad(undefined), { value: 'interpolate', reset: false });
  assert.deepEqual(resampleSettingOnLoad({ axis: 'age' }), { value: 'interpolate', reset: false });
  assert.deepEqual(resampleSettingOnLoad({ resample: undefined }), { value: 'interpolate', reset: false });
  for (const mode of RESAMPLE_MODES) {
    assert.deepEqual(resampleSettingOnLoad({ resample: mode }), { value: mode, reset: false });
  }
  assert.deepEqual(resampleSettingOnLoad({ resample: 'bogus' }), { value: 'interpolate', reset: true });
  assert.deepEqual(resampleSettingOnLoad({ resample: null }), { value: 'interpolate', reset: true });
  assert.deepEqual(resampleSettingOnLoad({ resample: 42 }), { value: 'interpolate', reset: true });
});

test('coreRowAges enforces W14 guard without invoking JS fallback when engine is active', () => {
  let fallbackCalls = 0;
  const fallback = (c) => { fallbackCalls++; return c.depth.map((d) => d * 2); };
  const core = { depth: [1, 2], age: [10, 20] };

  assert.equal(coreRowAges(null, true, false, fallback), null);
  assert.equal(coreRowAges(core, true, true, fallback), null);
  assert.equal(fallbackCalls, 0);

  assert.deepEqual(coreRowAges(core, true, false, fallback), [10, 20]);
  assert.equal(coreRowAges({ depth: [1, 2], age: null }, true, false, fallback), null);
  assert.equal(fallbackCalls, 0);

  assert.deepEqual(coreRowAges(core, false, false, fallback), [2, 4]);
  assert.equal(fallbackCalls, 1);
});

test('buildCoreTableSnapshot builds core snapshot with finite numbers and skips empty cores', async () => {
  assert.equal(await buildCoreTableSnapshot({ id: 'empty', depth: [], age: null, proxies: {} }, ['Ca'], []), null);
  assert.equal(await buildCoreTableSnapshot({ id: 'none', depth: null, age: null, proxies: {} }, ['Ca'], []), null);

  const core = {
    id: 'c1',
    depth: [0, 1, 2],
    age: [0, 10, NaN],
    proxies: { Ca: [1, Infinity, 3], Fe: [2, 4, 6], Unused: [9, 9, 9] },
  };
  const snap = await buildCoreTableSnapshot(core, ['Ca'], [{ a: 'Ca', b: 'Fe' }]);
  assert.ok(snap);
  const cols = columnsOf(snap);
  assert.deepEqual(cols.map((c) => c.name), ['depth', 'age', 'Ca', 'Fe']);
  assert.deepEqual(cols[0].values, [0, 1, 2]);
  assert.deepEqual(cols[1].values, [0, 10, null]);
  assert.deepEqual(cols[2].values, [1, null, 3]);
  assert.deepEqual(cols[3].values, [2, 4, 6]);
});

test('samplesRequest and labelsRequest filter invalid intervals, stale logs, and empty cores', () => {
  const cores = [
    { id: 'empty', depth: [], age: null, proxies: {} },
    ...makeSampleCores(),
  ];
  const layers = [
    { id: 'lith', name: 'Lithology', cats: [{ id: 'clay', name: 'Clay' }, { id: 'sand', name: 'Sand' }] },
    { id: 'events', name: 'Events', cats: [{ id: 'lowox', name: 'LowOx' }] },
  ];
  const intervals = [
    { core: 'c1', layer: 'lith', cat: 'clay', axis: 'age', from: 5, to: 15 },
    { core: 'c1', layer: 'lith', cat: 'sand', axis: 'depth', from: 1, to: 2, auto: true }, // filtered: auto
    { core: 'empty', layer: 'lith', cat: 'clay', axis: 'age', from: 0, to: 5 }, // filtered: empty core
    { core: 'c1', layer: 'lith', cat: 'missing_cat', axis: 'age', from: 0, to: 5 }, // filtered: unknown cat
    { core: 'c1', layer: 'lith', cat: 'clay', axis: 'age', from: 20, to: 20 }, // filtered: from >= to
    { core: 'c2', layer: 'events', cat: 'lowox', axis: 'age', from: 10, to: 20 }, // target-only interval
  ];
  const settings = {
    axis: 'age',
    step: 5,
    scaling: 'global',
    missing: 'drop',
    resample: 'auto',
    maxGap: null,
    features: ['Ca', 'Fe'],
    logs: ['Ca', 'RemovedFeature'],
  };
  const sReq = samplesRequest({ cores, settings, ratios: [], layers: [layers[0]], intervals });
  assert.deepEqual(sReq.coreIds, ['c1', 'c2']);
  assert.deepEqual(sReq.settings.logs, ['Ca']);
  assert.equal(sReq.settings.resample, 'auto');
  assert.deepEqual(sReq.settings.layers, [{ cats: 2 }]);
  assert.deepEqual(sReq.intervalsRows, [[0, 0, 0, 1, 5, 15]]);

  const rules = [
    { layer: 'events', cat: 'lowox', enabled: true, conds: [{ feature: 'MissingVar', op: 'z>', value: 1.5 }] },
    { layer: 'events', cat: 'unknown', enabled: true, conds: [{ feature: 'Ca', op: '>', value: 10 }] }, // skipped
  ];
  const lReq = labelsRequest({ cores, settings, ratios: [], layers, featureLayers: [layers[0]], intervals, rules });
  assert.deepEqual(lReq.settings.layers, [
    { cats: 2, as_feature: true, as_label: true },
    { cats: 1, as_feature: false, as_label: true },
  ]);
  assert.deepEqual(lReq.settings.feature_names, ['Ca', 'Fe', 'Lithology: Clay', 'Lithology: Sand']);
  assert.deepEqual(lReq.intervalsRows, [[0, 0, 0, 1, 5, 15], [1, 1, 0, 1, 10, 20]]);
  assert.deepEqual(lReq.settings.rules, [{ layer: 1, cat: 0, enabled: true, conds: [{ feature: 'MissingVar', op: 'z>', value: 1.5 }] }]);
  assert.deepEqual(lReq.meta.ruleIndexMap, [0]);
});

test('rebuildSamples matches geo.js::buildSamples across scaling, missing, logs, and layer columns', () => {
  const cores = makeSampleCores();
  const layers = [
    { id: 'lith', name: 'Lithology', cats: [{ id: 'clay', name: 'Clay' }, { id: 'sand', name: 'Sand' }] },
  ];
  const intervals = [
    { core: 'c1', layer: 'lith', cat: 'clay', axis: 'age', from: 0, to: 22 },
    { core: 'c2', layer: 'lith', cat: 'sand', axis: 'age', from: 10, to: 30 },
  ];

  for (const scaling of ['global', 'core', 'none']) {
    for (const missing of ['drop', 'mean']) {
      for (const useLayers of [[], layers]) {
        const cfg = {
          axis: 'age',
          step: 5,
          features: ['Ca', 'Fe'],
          ratios: [],
          logs: ['Ca'],
          scaling,
          missing,
          maxGap: null,
          layers: useLayers,
          intervals,
        };
        const { expected, samplesTable, statsTable, coreIds, catCount } = tablesFromBuildSamples(cores, cfg);
        const rebuilt = rebuildSamples(samplesTable, statsTable, {
          coreIds,
          features: cfg.features,
          logs: cfg.logs,
          scaling,
          categoryCount: catCount,
        });
        assert.deepEqual(rebuilt, expected, `mismatch for scaling=${scaling}, missing=${missing}, layers=${useLayers.length}`);
      }
    }
  }

  // 0 samples
  assert.deepEqual(rebuildSamples(
    [{ name: 'core', unit: '', values: [] }, { name: 'x', unit: '', values: [] }, { name: 'depth', unit: '', values: [] }, { name: 'age', unit: '', values: [] }],
    [{ name: 'core', unit: '', values: [-1] }],
    { coreIds: [], features: [], logs: [], scaling: 'global', categoryCount: 0 },
  ), []);
});

test('decodeLabels and composeLabels preserve interval priority, useRules toggle, and missing_var_counts', () => {
  const labelsTable = [
    { name: 'iv0', unit: '', values: [0, null, null, 1] },
    { name: 'rule0', unit: '', values: [1, 1, null, 0] },
  ];
  const { labelsByLayer, missingVarCounts } = decodeLabels(
    labelsTable,
    { missing_var_counts: [0, 2] },
    { targetLayers: [{ id: 'events', catIds: ['lowox', 'detrital'] }], ruleIndexMap: [0, 3] },
  );
  assert.equal(missingVarCounts.get(3), 2);
  assert.equal(missingVarCounts.has(0), false);

  const entry = labelsByLayer.get('events');
  assert.deepEqual(composeLabels(entry, 4, true), [
    { label: 'lowox', source: 'interval' },
    { label: 'detrital', source: 'rule' },
    { label: null, source: null },
    { label: 'detrital', source: 'interval' },
  ]);
  assert.deepEqual(composeLabels(entry, 4, false), [
    { label: 'lowox', source: 'interval' },
    { label: null, source: null },
    { label: null, source: null },
    { label: 'detrital', source: 'interval' },
  ]);
  assert.deepEqual(composeLabels(null, 2, true), [
    { label: null, source: null },
    { label: null, source: null },
  ]);
});

test('createEngineSamples caches samples across rule/target-only edits, supersedes, retries, and releases', async () => {
  const cores = makeSampleCores();
  const layers = [
    { id: 'lith', name: 'Lith', cats: [{ id: 'clay', name: 'Clay' }] },
    { id: 'events', name: 'Events', cats: [{ id: 'lowox', name: 'LowOx' }, { id: 'detrital', name: 'Detrital' }] },
  ];
  const baseParams = () => ({
    cores,
    settings: { axis: 'age', step: 10, scaling: 'global', missing: 'drop', resample: 'interpolate', maxGap: null, features: ['Ca', 'Fe'], logs: ['Ca'] },
    ratios: [],
    layers,
    intervals: [
      { core: 'c1', layer: 'lith', cat: 'clay', axis: 'age', from: 0, to: 25 },
    ],
    rules: [{ layer: 'events', cat: 'detrital', enabled: true, conds: [{ feature: 'Missing', op: 'z>', value: 1 }] }],
  });

  const calls = [];
  const notices = [];
  let forgets = 0;
  let restarts = 0;
  let mode = 'ok';
  let invalidOnce = true;
  let unavailableOnce = true;
  let blockFirstSample = null;

  const client = {
    async ensureTable(_owner, key, snapshot) {
      return { identity: snapshot.identity, meta: `${key}:m`, values: `${key}:v`, valid: `${key}:ok` };
    },
    async run(method, req, { signal } = {}) {
      calls.push({ method, revision: req.revision, signal });
      if (mode === 'blockFirstSample' && method === 'multiproxy.samples/1' && calls.length === 1) {
        await new Promise((resolve, reject) => {
          blockFirstSample = resolve;
          signal?.addEventListener('abort', () => reject(Object.assign(new Error('aborted'), { name: 'AbortError' })), { once: true });
        });
      }
      if (mode === 'invalidOnce' && invalidOnce) {
        invalidOnce = false;
        throw Object.assign(new Error('INVALID_BUFFER'), { code: 'INVALID_BUFFER' });
      }
      if (mode === 'unavailableOnce' && unavailableOnce) {
        unavailableOnce = false;
        throw Object.assign(new Error('ENGINE_UNAVAILABLE'), { code: 'ENGINE_UNAVAILABLE' });
      }
      if (mode === 'alwaysFail') {
        throw Object.assign(new Error('INTERNAL'), { code: 'INTERNAL', field: 'settings' });
      }
      if (method === 'multiproxy.samples/1') {
        const cfg = { ...req.inputs.settings, maxGap: null, layers: [layers[0]], intervals: baseParams().intervals };
        const { samplesTable, statsTable } = tablesFromBuildSamples(cores, cfg);
        return { tables: { samples: samplesTable, stats: statsTable }, summary: { samples: samplesTable[0].values.length } };
      }
      return {
        tables: {
          labels: [
            { name: 'iv0', unit: '', values: [0, null, null, null, null, null, null, null] },
            { name: 'rule0', unit: '', values: [null, null, null, null, null, null, null, null] },
            { name: 'iv1', unit: '', values: [0, 0, null, null, null, null, null, null] },
            { name: 'rule1', unit: '', values: [null, null, 1, null, null, null, null, null] },
          ],
        },
        summary: { samples: 8, rules: req.inputs.settings.rules.length, missing_var_counts: [1] },
      };
    },
    forget() { forgets++; },
    async restart() { restarts++; },
  };

  let publishes = 0;
  const engine = createEngineSamples({
    client,
    onPublish: () => { publishes++; },
    onNotice: (k) => notices.push(k),
  });

  // 1. Initial request -> pending, then ready on second synchronous request
  const p1 = engine.request(baseParams());
  assert.equal(p1.state, 'pending');
  await engine.all();
  const r1 = engine.request(baseParams());
  assert.equal(r1.state, 'ready', JSON.stringify(r1));
  assert.equal(r1.samples.length, 8);
  assert.equal(r1.ruleMissingVars.get(0), 1);
  assert.deepEqual(calls.map((c) => c.method), ['multiproxy.samples/1', 'multiproxy.labels/1']);
  assert.equal(publishes, 1);

  // 2. Identical inputs -> synchronous cache hit (0 new calls)
  const r1Again = engine.request(baseParams());
  assert.equal(r1Again.state, 'ready');
  assert.equal(calls.length, 2);

  // 3. Rule-only change -> skips multiproxy.samples/1, only runs multiproxy.labels/1!
  const pRules = baseParams();
  pRules.rules = [{ layer: 'events', cat: 'detrital', enabled: true, conds: [{ feature: 'StillMissing', op: 'z>', value: 2 }] }];
  const r2Pending = engine.request(pRules);
  assert.equal(r2Pending.state, 'pending');
  await engine.all();
  const r2Ready = engine.request(pRules);
  assert.equal(r2Ready.state, 'ready');
  assert.deepEqual(calls.slice(2).map((c) => c.method), ['multiproxy.labels/1']);

  // 4. Retries on INVALID_BUFFER and ENGINE_UNAVAILABLE
  calls.length = 0;
  mode = 'invalidOnce';
  const pRetry1 = baseParams();
  pRetry1.settings.step = 5;
  engine.request(pRetry1);
  await engine.all();
  assert.ok(forgets > 0);
  assert.equal(engine.stateOf().state, 'ready');

  mode = 'unavailableOnce';
  const pRetry2 = baseParams();
  pRetry2.settings.step = 4;
  engine.request(pRetry2);
  await engine.all();
  assert.equal(restarts, 1);
  assert.deepEqual(notices, ['engine.restarted']);
  assert.equal(engine.stateOf().state, 'ready');

  // 5. Superseding via AbortController
  calls.length = 0;
  mode = 'blockFirstSample';
  const pOld = baseParams();
  pOld.settings.step = 2;
  engine.request(pOld);
  for (let i = 0; i < 400 && !calls.length; i++) await new Promise((r) => setTimeout(r, 5));
  const firstSignal = calls[0].signal;
  assert.equal(firstSignal.aborted, false);
  mode = 'ok';
  const pNew = baseParams();
  pNew.settings.step = 3;
  engine.request(pNew);
  assert.equal(firstSignal.aborted, true);
  blockFirstSample?.();
  await engine.all();
  assert.equal(engine.stateOf().state, 'ready');

  // 6. Error surfacing & retryFailed without JS fallback
  mode = 'alwaysFail';
  const pErr = baseParams();
  pErr.settings.step = 6;
  engine.request(pErr);
  await engine.all();
  const errRes = engine.request(pErr);
  assert.deepEqual(errRes, { state: 'error', code: 'INTERNAL', field: 'settings' });
  mode = 'ok';
  await engine.retryFailed();
  assert.equal(engine.request(pErr).state, 'ready');

  // 7. releaseAll clears cache and state
  const forgetsBefore = forgets;
  engine.releaseAll();
  assert.equal(engine.stateOf(), null);
  assert.ok(forgets > forgetsBefore);
});
