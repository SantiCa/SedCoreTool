// Card M8.5.11: pure unit tests for app/js/engineclassifiers.js (`sanitizeClassifierParams`, `sanitizeSeed`,
// `buildClassifierBase`, `decodePreds`, `decodeTrainResult`, `createEngineClassifiers`).
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  sanitizeClassifierParams,
  sanitizeSeed,
  buildClassifierBase,
  decodePreds,
  decodeTrainResult,
  createEngineClassifiers,
} from '../../app/js/engineclassifiers.js';

function makeFakeCores() {
  return [
    {
      id: 'empty',
      name: 'Empty',
      depth: [],
      age: null,
      proxies: {},
    },
    {
      id: 'c1',
      name: 'Core 1',
      depth: [0, 1, 2, 3],
      age: [0, 10, 20, 30],
      proxies: { Ca: [1, 2, 10, 11], Fe: [5, 5, 1, 1] },
    },
    {
      id: 'c2',
      name: 'Core 2',
      depth: [0, 1, 2, 3],
      age: [2, 12, 22, 32],
      proxies: { Ca: [1.5, 2.5, 9.5, 10.5], Fe: [4.8, 4.9, 1.2, 1.1] },
    },
    {
      id: 'c_held',
      name: 'Held Core',
      depth: [0, 1],
      age: [5, 15],
      proxies: { Ca: [3, 8], Fe: [3, 2] },
    },
  ];
}

function makeFakeLayers() {
  return [
    { id: 'lith', name: 'Lithology', cats: [{ id: 'clay', name: 'Clay' }, { id: 'sand', name: 'Sand' }] },
    { id: 'events', name: 'Events', cats: [{ id: 'bg', name: 'Background' }, { id: 'lowox', name: 'LowOx' }] },
  ];
}

function makeFakeTrainResponse({ method = 'rf', nSamples = 10, classes = 2, nFeatures = 2, includeImportance = true } = {}) {
  const preds = {
    label: Array.from({ length: nSamples }, (_, i) => (i % 3 === 2 ? null : i % classes)),
    prob: Array.from({ length: nSamples }, (_, i) => (i % 3 === 2 ? 0.35 : 0.85)),
  };
  const model = method === 'kmeans'
    ? [
        { name: 'c0', unit: '', values: [0.1, 0.2, 0.3].slice(0, classes) },
        { name: 'c1', unit: '', values: [0.4, 0.5, 0.6].slice(0, classes) },
      ]
    : [
        { name: 'tree_id', unit: '', values: [0, 0, 0] },
        { name: 'feature', unit: '', values: [0, -2, -2] },
        { name: 'threshold', unit: '', values: [0.5, 0, 0] },
        { name: 'left', unit: '', values: [1, -1, -1] },
        { name: 'right', unit: '', values: [2, -1, -1] },
        { name: 'p0', unit: '', values: [0, 0.9, 0.1] },
        { name: 'p1', unit: '', values: [0, 0.1, 0.9] },
      ];
  const transform = [
    { name: 'mu', unit: '', values: Array.from({ length: nFeatures }, (_, i) => i + 1) },
    { name: 'sd', unit: '', values: Array.from({ length: nFeatures }, () => 2) },
    { name: 'is_num', unit: '', values: Array.from({ length: nFeatures }, () => 1) },
    { name: 'importance', unit: '', values: includeImportance && method === 'rf' ? Array.from({ length: nFeatures }, () => 1 / nFeatures) : Array.from({ length: nFeatures }, () => null) },
  ];
  const tables = {
    model,
    transform,
    preds: [
      { name: 'label', unit: '', values: preds.label },
      { name: 'prob', unit: '', values: preds.prob },
    ],
    metrics: method === 'kmeans'
      ? []
      : [
          { name: 'class_idx', unit: '', values: [0, 1] },
          { name: 'precision', unit: '', values: [0.8, 0.9] },
          { name: 'recall', unit: '', values: [0.75, 0.92] },
          { name: 'f1', unit: '', values: [0.774, 0.91] },
          { name: 'n', unit: '', values: [4, 6] },
        ],
    confusion: method === 'kmeans'
      ? []
      : [
          { name: 'c0', unit: '', values: [3, 1] },
          { name: 'c1', unit: '', values: [0, 6] },
        ],
    core_metrics: method === 'kmeans'
      ? []
      : [
          { name: 'core', unit: '', values: [0, 1] },
          { name: 'n', unit: '', values: [5, 5] },
          { name: 'n_eff', unit: '', values: [3.2, 4.1] },
        ],
  };
  const summary = method === 'kmeans'
    ? {
        method: 'kmeans',
        model_meta: { version: 1, method: 'kmeans', n_features: nFeatures, n_classes: classes },
        classes,
        n_train: nSamples,
        n_scored: 0,
        scheme: null,
        folds_total: 0,
        folds_used: 0,
        folds_skipped_few_classes: 0,
        folds_skipped_no_scored: 0,
        gap: 0,
        accuracy: null,
        balanced_accuracy: null,
        fold_balanced_mean: null,
        fold_balanced_sd: null,
        fold_balanced_n: 0,
        coverage_share: null,
        coverage_accuracy: null,
        min_prob: 0,
        n_eff_total: 0,
        event_recall: null,
        event_total: 0,
        event_recalled: 0,
        boundary_error_median: null,
        boundary_error_p90: null,
        boundary_matched: 0,
        boundary_total: 0,
        mlp_sizes: null,
        mlp_epochs: null,
      }
    : {
        method,
        model_meta: { version: 1, method, n_features: nFeatures, n_classes: classes, ...(method === 'rf' ? { n_trees: 1 } : {}) },
        classes,
        n_train: 8,
        n_scored: 10,
        scheme: 'leave-one-core-out',
        folds_total: 3,
        folds_used: 2,
        folds_skipped_few_classes: 1,
        folds_skipped_no_scored: 0,
        gap: 0,
        accuracy: 0.9,
        balanced_accuracy: 0.835,
        fold_balanced_mean: 0.84,
        fold_balanced_sd: 0.06,
        fold_balanced_n: 2,
        coverage_share: 0.8,
        coverage_accuracy: 0.95,
        min_prob: 0.5,
        n_eff_total: 7.3,
        event_recall: 0.75,
        event_total: 4,
        event_recalled: 3,
        boundary_error_median: 1.25,
        boundary_error_p90: 2.5,
        boundary_matched: 2,
        boundary_total: 3,
        mlp_sizes: method === 'mlp' ? [2, 16, 2] : null,
        mlp_epochs: method === 'mlp' ? 42 : null,
      };
  return { tables, summary };
}

function makeFakeClient(handler) {
  const ensureCalls = [];
  const forgetCalls = [];
  const runCalls = [];
  let restartCalls = 0;
  let seq = 0;
  const resident = new Map();

  return {
    ensureCalls,
    forgetCalls,
    runCalls,
    get restartCalls() { return restartCalls; },
    async ensureTable(owner, key, snapshot) {
      ensureCalls.push({ owner, key, identity: snapshot.identity, rows: snapshot.rows, cols: snapshot.columns.length });
      let slot = resident.get(owner);
      if (!slot) { slot = new Map(); resident.set(owner, slot); }
      const prev = slot.get(key);
      if (prev && prev.identity === snapshot.identity) return prev.tokens;
      const id = ++seq;
      const tokens = { identity: snapshot.identity, meta: `${key}:m:${id}`, values: `${key}:v:${id}`, valid: `${key}:b:${id}` };
      slot.set(key, { identity: snapshot.identity, tokens });
      return tokens;
    },
    async run(method, request, options) {
      runCalls.push({ method, request, hasSignal: !!options?.signal, hasProgress: typeof options?.onProgress === 'function' });
      return handler(method, request, options);
    },
    forget(owner) {
      forgetCalls.push(owner);
      resident.delete(owner);
    },
    async restart(opts) {
      restartCalls++;
      assert.equal(opts.automatic, true);
      resident.clear();
    },
  };
}

test('sanitizeClassifierParams and sanitizeSeed match Python validator bounds', () => {
  assert.deepEqual(
    sanitizeClassifierParams('rf', { trees: 50.4, unknownKey: 99, balanced: false, mtry: 'log2', bins: NaN, minLeaf: null }),
    { trees: 50, balanced: false, mtry: 'log2' },
  );
  assert.deepEqual(sanitizeClassifierParams('mlp', { hidden: 16, activation: 'tanh', lr: 0.005 }), {
    hidden: '16',
    activation: 'tanh',
    lr: 0.005,
  });
  assert.deepEqual(sanitizeClassifierParams('unknown', { a: 1 }), {});

  assert.equal(sanitizeSeed(42), 42);
  assert.equal(sanitizeSeed(-1), -1);
  assert.equal(sanitizeSeed(2 ** 32 - 1), 2 ** 32 - 1);
  assert.equal(sanitizeSeed(-(2 ** 31)), -(2 ** 31));
  const wrapped = sanitizeSeed(2 ** 32 + 7);
  assert.ok(wrapped >= -(2 ** 31) && wrapped <= 2 ** 32 - 1);
  assert.equal(sanitizeSeed(Number.NaN), 42);
});

test('buildClassifierBase maps cores, held_cores, col_indices, rules, and intervals strictly', () => {
  const cores = makeFakeCores();
  const layers = makeFakeLayers();
  const intervals = [
    { core: 'c1', layer: 'lith', cat: 'clay', axis: 'age', from: 0, to: 15 },
    { core: 'c1', layer: 'events', cat: 'bg', axis: 'age', from: 0, to: 15 },
    { core: 'c2', layer: 'events', cat: 'lowox', axis: 'age', from: 15, to: 30 },
    { core: 'empty', layer: 'events', cat: 'bg', axis: 'age', from: 0, to: 5 },
  ];
  const rules = [
    { layer: 'events', cat: 'lowox', enabled: true, conds: [{ feature: 'Ca', op: 'z>', value: 1.0 }] },
    { layer: 'events', cat: 'missing_cat', enabled: true, conds: [{ feature: 'Ca', op: '>', value: 1.0 }] },
  ];
  const settings = {
    axis: 'age',
    step: 5,
    scaling: 'global',
    missing: 'drop',
    resample: 'auto',
    maxGap: null,
    features: ['Ca', 'Fe'],
    logs: ['Ca', 'Stale'],
  };

  const base = buildClassifierBase({
    cores,
    settings,
    ratios: [],
    layers,
    intervals,
    rules,
    targetLayerId: 'events',
    useRules: false,
    colIndices: [0, 2, 0, 99, -1, 1],
    featNames: ['Ca', 'Fe', 'Lithology: Clay', 'Lithology: Sand'],
    heldCoreIds: new Set(['c_held', 'empty', 'unknown', 'c_held']),
  });

  assert.deepEqual(base.coreIds, ['c1', 'c2', 'c_held']);
  assert.deepEqual(base.settingsBase.cores, [
    { table_index: 0, has_age: true },
    { table_index: 1, has_age: true },
    { table_index: 2, has_age: true },
  ]);
  assert.equal(base.targetLayerIdx, 1);
  assert.deepEqual(base.catIds, ['bg', 'lowox']);
  assert.deepEqual(base.colIndices, [0, 2, 1]);
  assert.deepEqual(base.heldCores, [2]);
  assert.equal(base.settingsBase.use_rules, false);
  assert.deepEqual(base.settingsBase.logs, ['Ca']);
  assert.equal(base.ruleList.length, 1);
  assert.equal(base.intervalsRows.length, 3);
});

test('decodeTrainResult decodes rf, kmeans, and mlp outputs including Y6 metrics and skipped folds', () => {
  const rfRes = makeFakeTrainResponse({ method: 'rf', nSamples: 6, classes: 2, nFeatures: 2 });
  const rf = decodeTrainResult(rfRes, {
    method: 'rf',
    cols: [0, 1],
    nNum: 2,
    colNames: ['Ca', 'Fe'],
    isNum: [true, true],
    scaling: 'global',
    axis: 'age',
    targetLayerId: 'events',
    catIds: ['bg', 'lowox'],
    coreIds: ['c1', 'c2'],
  });
  assert.equal(rf.model.kind, 'rf');
  assert.equal(rf.model.engineRef, true);
  assert.deepEqual(rf.model.importance, [0.5, 0.5]);
  assert.deepEqual(rf.model.classes, ['bg', 'lowox']);
  assert.equal(rf.preds.length, 6);
  assert.deepEqual(rf.preds[0], { label: 'bg', prob: 0.85 });
  assert.deepEqual(rf.preds[2], { label: null, prob: 0.35 });
  assert.equal(rf.cv.scheme, 'leave-one-core-out');
  assert.equal(rf.cv.foldsTotal, 3);
  assert.equal(rf.cv.foldsUsed, 2);
  assert.equal(rf.cv.foldsSkippedFewClasses, 1);
  assert.equal(rf.cv.foldsSkippedNoScored, 0);
  assert.equal(rf.cv.nEffTotal, 7.3);
  assert.equal(rf.cv.eventRecall, 0.75);
  assert.equal(rf.cv.eventTotal, 4);
  assert.equal(rf.cv.eventRecalled, 3);
  assert.equal(rf.cv.boundaryErrorMedian, 1.25);
  assert.equal(rf.cv.boundaryErrorP90, 2.5);
  assert.equal(rf.cv.boundaryMatched, 2);
  assert.equal(rf.cv.boundaryTotal, 3);
  assert.deepEqual(rf.cv.nEffByCore, [
    { coreIndex: 0, core: 'c1', n: 5, nEff: 3.2 },
    { coreIndex: 1, core: 'c2', n: 5, nEff: 4.1 },
  ]);
  assert.deepEqual(rf.cv.cm, [[3, 1], [0, 6]]);

  const kmRes = makeFakeTrainResponse({ method: 'kmeans', nSamples: 4, classes: 3, nFeatures: 2 });
  const km = decodeTrainResult(kmRes, {
    method: 'kmeans',
    cols: [0, 1],
    nNum: 2,
    colNames: ['Ca', 'Fe'],
    scaling: 'global',
    axis: 'age',
    targetLayerId: 'events',
    catIds: ['bg', 'lowox'],
  });
  assert.equal(km.cv, null);
  assert.deepEqual(km.model.classes, ['G1', 'G2', 'G3']);
  assert.equal(km.model.importance, null);
  assert.equal(km.preds[0].label, 'G1');
  assert.equal(km.preds[1].label, 'G2');

  const mlpRes = makeFakeTrainResponse({ method: 'mlp', nSamples: 4, classes: 2, nFeatures: 2 });
  const mlp = decodeTrainResult(mlpRes, {
    method: 'mlp',
    cols: [0, 1],
    nNum: 2,
    colNames: ['Ca', 'Fe'],
    scaling: 'global',
    axis: 'age',
    targetLayerId: 'events',
    catIds: ['bg', 'lowox'],
  });
  assert.deepEqual(mlp.model.sizes, [2, 16, 2]);
  assert.equal(mlp.model.epochs, 42);
  assert.equal(mlp.model.importance, null);
});

test('createEngineClassifiers caches model/transform, predicts, tests core, retries once, and cancels', async () => {
  const cores = makeFakeCores().slice(1, 3);
  const layers = makeFakeLayers();
  const intervals = [
    { core: 'c1', layer: 'events', cat: 'bg', axis: 'age', from: 0, to: 15 },
    { core: 'c1', layer: 'events', cat: 'lowox', axis: 'age', from: 15, to: 30 },
    { core: 'c2', layer: 'events', cat: 'bg', axis: 'age', from: 0, to: 15 },
    { core: 'c2', layer: 'events', cat: 'lowox', axis: 'age', from: 15, to: 30 },
  ];
  const settings = { axis: 'age', step: 5, scaling: 'global', missing: 'drop', resample: 'interpolate', maxGap: null, features: ['Ca', 'Fe'], logs: [] };
  const notices = [];
  let failMode = null;
  let progressSeen = [];

  const client = makeFakeClient(async (method, request, options) => {
    if (options?.signal?.aborted) throw Object.assign(new Error('Aborted'), { name: 'AbortError' });
    if (failMode === 'INVALID_BUFFER') {
      failMode = null;
      throw Object.assign(new Error('INVALID_BUFFER'), { name: 'EngineError', code: 'INVALID_BUFFER', field: 'model' });
    }
    if (failMode === 'ENGINE_UNAVAILABLE') {
      failMode = null;
      throw Object.assign(new Error('ENGINE_UNAVAILABLE'), { name: 'EngineError', code: 'ENGINE_UNAVAILABLE', field: null });
    }
    if (failMode === 'FATAL') {
      throw Object.assign(new Error('UNSUPPORTED_INPUT'), { name: 'EngineError', code: 'UNSUPPORTED_INPUT', field: 'labels' });
    }
    if (method === 'multiproxy.train/1') {
      assert.equal(request.priority, 'batch');
      options?.onProgress?.({ stage: 'fit', completed: 1, total: 1 });
      options?.onProgress?.({ stage: 'cv', completed: 1, total: 2 });
      return makeFakeTrainResponse({ method: 'rf', nSamples: 8, classes: 2, nFeatures: 2 });
    }
    if (method === 'multiproxy.predict/1') {
      assert.equal(request.priority, 'interactive');
      assert.equal('rules' in request.inputs.settings, false);
      assert.equal('method' in request.inputs.settings, false);
      assert.ok(request.inputs.model && request.inputs.transform);
      const minProb = request.inputs.settings.min_prob;
      return {
        tables: {
          preds: [
            { name: 'label', unit: '', values: minProb > 0.7 ? [null, 1] : [0, 1] },
            { name: 'prob', unit: '', values: [0.6, 0.9] },
          ],
        },
        summary: { samples: 2, classes: 2, method: 'rf' },
      };
    }
    if (method === 'multiproxy.core_test/1') {
      assert.equal(request.priority, 'batch');
      assert.equal(request.inputs.settings.test_core, 1);
      return {
        tables: {
          preds: [
            { name: 'label', unit: '', values: [null, 0, 1] },
            { name: 'prob', unit: '', values: [null, 0.8, 0.95] },
          ],
        },
        summary: { scheme: 'others', n: 2, ok: 2, classes: 2, n_train: 4, method: 'rf' },
      };
    }
    throw new Error(`Unexpected method: ${method}`);
  });

  const ec = createEngineClassifiers({ client, onNotice: (key) => notices.push(key) });

  const trained = await ec.trainTarget({
    clfId: 'clf1',
    targetLayerId: 'events',
    cores,
    settings,
    layers,
    intervals,
    colIndices: [0, 1],
    method: 'rf',
    params: { trees: 20, unknown: 1 },
    seed: 42,
    minProb: 0.5,
  }, { onProgress: (p) => progressSeen.push(p) });

  assert.equal(trained.model.kind, 'rf');
  assert.equal(trained.ownerKey, 'clf1:events');
  assert.equal(progressSeen.length, 2);
  assert.ok(client.ensureCalls.some((c) => c.key === 'multiproxy_model'));
  assert.ok(client.ensureCalls.some((c) => c.key === 'multiproxy_transform'));
  const ensureCountAfterTrain = client.ensureCalls.length;

  // predictTarget reuses cached core, model, and transform tables without re-uploading
  const pred1 = await ec.predictTarget({
    ownerKey: trained.ownerKey,
    cores,
    settings,
    layers,
    intervals,
    minProb: 0.8,
  });
  assert.equal(client.ensureCalls.length, ensureCountAfterTrain + 5); // 2 cores + 1 intervals + 1 model + 1 transform hit cache (ensureTable called, no new tokens)
  assert.deepEqual(pred1.preds, [{ label: null, prob: 0.6 }, { label: 'lowox', prob: 0.9 }]);

  // Retry once on INVALID_BUFFER
  failMode = 'INVALID_BUFFER';
  const pred2 = await ec.predictTarget({
    ownerKey: trained.ownerKey,
    cores,
    settings,
    layers,
    intervals,
    minProb: 0.4,
  });
  assert.deepEqual(pred2.preds, [{ label: 'bg', prob: 0.6 }, { label: 'lowox', prob: 0.9 }]);
  assert.ok(client.forgetCalls.length >= 3);

  // Retry once after automatic restart on ENGINE_UNAVAILABLE
  failMode = 'ENGINE_UNAVAILABLE';
  const ct = await ec.testCore({
    coreId: 'c2',
    cores,
    settings,
    layers,
    intervals,
    targetLayerId: 'events',
    colIndices: [0, 1],
    method: 'rf',
    params: { trees: 20 },
    seed: 42,
    minProb: 0.5,
  });
  assert.equal(client.restartCalls, 1);
  assert.deepEqual(notices, ['engine.restarted']);
  assert.equal(ct.core, 'c2');
  assert.equal(ct.scheme, 'others');
  assert.equal(ct.n, 2);
  assert.equal(ct.ok, 2);

  // AbortSignal cancels before running
  const ac = new AbortController();
  ac.abort();
  await assert.rejects(() => ec.trainTarget({
    clfId: 'clf1',
    targetLayerId: 'events',
    cores,
    settings,
    layers,
    intervals,
    colIndices: [0, 1],
    method: 'rf',
  }, { signal: ac.signal }), { name: 'AbortError' });

  // Visible error propagation without fallback
  failMode = 'FATAL';
  await assert.rejects(() => ec.trainTarget({
    clfId: 'clf1',
    targetLayerId: 'events',
    cores,
    settings,
    layers,
    intervals,
    colIndices: [0, 1],
    method: 'rf',
  }), { code: 'UNSUPPORTED_INPUT', field: 'labels' });

  // forgetClassifier and releaseAll clean up resident owners
  ec.forgetClassifier('clf1');
  await assert.rejects(() => ec.predictTarget({
    ownerKey: 'clf1:events',
    cores,
    settings,
    layers,
    intervals,
  }), { code: 'INVALID_REQUEST', field: 'model' });
  ec.releaseAll();
});

test('decodePreds throws INTERNAL on malformed tables', () => {
  assert.throws(() => decodePreds(null, ['a']), { code: 'INTERNAL', field: 'tables.preds' });
  assert.throws(() => decodePreds([{ name: 'label', unit: '', values: [0] }], ['a']), { code: 'INTERNAL', field: 'tables.preds' });
});
