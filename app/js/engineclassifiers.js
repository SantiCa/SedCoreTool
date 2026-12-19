// @ts-check
// With the engine experiment on, Multiproxy training, CV, prediction, and single-core testing run in Python via
// `multiproxy.train/1`, `multiproxy.predict/1`, and `multiproxy.core_test/1` (card M8.5.11).
// Pure module: no DOM; shares resident `multiproxy_core` tables with `enginesamples.js` and keeps trained `model` and
// `transform` tables resident per `(clfId, targetLayerId)` for `multiproxy.predict/1`.
import { GEO_PARAMS } from './mlsettings.js';
import { labelsRequest, SAMPLES_LIMITS } from './enginesamples.js';
import { buildTableSnapshot, MAX_TABLE_DATA_BYTES, MAX_TABLE_ROWS } from './tablesnapshot.js';

const EC_MIN_SEED = -(2 ** 31);
const EC_MAX_SEED = 2 ** 32 - 1;
const ecFault = (/** @type {string} */ field) => Object.assign(new Error('INTERNAL'), { code: 'INTERNAL', field });
const ecAbortError = () => Object.assign(new Error('Analysis cancelled'), { name: 'AbortError' });
const ecEngineError = (/** @type {string} */ code, /** @type {string | null} */ field = null) => Object.assign(new Error(field ? `${code}: ${field}` : code), { name: 'EngineError', code, field });
const ecClampMinProb = (/** @type {unknown} */ v) => (typeof v === 'number' && Number.isFinite(v) ? Math.max(0, Math.min(1, v)) : 0);

/**
 * Sanitize classifier hyperparameters to only keys declared in `GEO_PARAMS[method]`.
 * @param {string} method @param {Record<string, any> | null | undefined} rawParams
 * @returns {Record<string, any>}
 */
export function sanitizeClassifierParams(method, rawParams) {
  const specs = /** @type {Record<string, any[][]>} */ (GEO_PARAMS)[method];
  if (!specs || !rawParams || typeof rawParams !== 'object' || Array.isArray(rawParams)) return {};
  /** @type {Record<string, any>} */
  const out = {};
  for (const spec of specs) {
    const [key, type] = spec;
    if (!Object.hasOwn(rawParams, key)) continue;
    const val = rawParams[key];
    if (val === undefined || val === null) continue;
    if (type === 'bool') {
      out[key] = Boolean(val);
    } else if (type === 'select') {
      if (typeof val === 'string' || typeof val === 'number') out[key] = String(val);
    } else if (type === 'int') {
      const n = Number(val);
      if (Number.isFinite(n)) out[key] = Math.round(n);
    } else if (type === 'float') {
      const n = Number(val);
      if (Number.isFinite(n)) out[key] = n;
    }
  }
  return out;
}

/**
 * Normalize seed to an integer within Python's `[-2^31, 2^32 - 1]` range.
 * @param {unknown} rawSeed
 * @returns {number}
 */
export function sanitizeSeed(rawSeed) {
  const n = Number(rawSeed);
  if (!Number.isFinite(n)) return 42;
  const iv = Math.trunc(n);
  if (iv >= EC_MIN_SEED && iv <= EC_MAX_SEED) return iv;
  return iv >>> 0;
}

/**
 * Build shared base inputs and strict `settingsBase` matching `multiproxy_train.py`'s `parse`.
 * @param {{
 *   cores: readonly any[],
 *   settings: any,
 *   ratios?: readonly {a: string, b: string}[],
 *   layers?: readonly any[],
 *   intervals?: readonly any[],
 *   rules?: readonly any[],
 *   targetLayerId?: any,
 *   useRules?: boolean,
 *   colIndices?: readonly number[],
 *   featNames?: readonly string[],
 *   heldCoreIds?: Iterable<any>,
 *   heldCores?: Iterable<any>,
 *   held?: Iterable<any>,
 * }} params
 */
export function buildClassifierBase({
  cores,
  settings,
  ratios = [],
  layers = [],
  intervals = [],
  rules = [],
  targetLayerId,
  useRules = true,
  colIndices = [],
  featNames,
  heldCoreIds,
  heldCores,
  held,
}) {
  const allLayers = Array.isArray(layers) ? [...layers] : [];
  const activeFeatureLayers = allLayers.filter((l) => l?.cats?.length && (intervals || []).some((q) => q && !q.auto && q.layer === l.id));
  const cFeat = activeFeatureLayers.reduce((sum, l) => sum + (l?.cats?.length || 0), 0);
  const fList = Array.isArray(settings?.features) ? settings.features : [];
  const validFeatNames = Array.isArray(featNames)
    && featNames.length === fList.length + cFeat
    && fList.every((/** @type {any} */ f, /** @type {number} */ i) => featNames[i] === f)
    ? featNames
    : undefined;

  const lReq = labelsRequest({
    cores,
    settings,
    ratios,
    layers: allLayers,
    featureLayers: activeFeatureLayers,
    intervals,
    rules,
    featNames: validFeatNames,
  });

  /** @type {Map<any, number>} */
  const layerIndexById = new Map();
  const layerList = allLayers.map((l, idx) => {
    if (l?.id !== undefined && !layerIndexById.has(l.id)) layerIndexById.set(l.id, idx);
    return {
      id: l?.id,
      name: l?.name ?? '',
      catIds: (l?.cats || []).map((/** @type {any} */ c) => c?.id),
      cats: Array.isArray(l?.cats) ? l.cats.length : 0,
      asFeature: lReq.settings.layers[idx]?.as_feature === true,
      asLabel: true,
    };
  });

  const targetLayerIdx = targetLayerId !== undefined ? (layerIndexById.get(targetLayerId) ?? -1) : -1;
  const catIds = targetLayerIdx >= 0 ? [...layerList[targetLayerIdx].catIds] : [];
  const totalFeatureCols = lReq.settings.feature_names.length;

  /** @type {number[]} */
  const cleanColIndices = [];
  const seenCols = new Set();
  for (const rawIdx of colIndices || []) {
    if (typeof rawIdx !== 'number' || !Number.isInteger(rawIdx) || rawIdx < 0 || rawIdx >= totalFeatureCols || seenCols.has(rawIdx)) continue;
    seenCols.add(rawIdx);
    cleanColIndices.push(rawIdx);
  }

  const rawHeld = heldCoreIds ?? heldCores ?? held ?? [];
  /** @type {number[]} */
  const mappedHeldCores = [];
  const seenHeld = new Set();
  for (const cid of rawHeld) {
    const idx = lReq.coreIndexes.get(cid);
    if (idx === undefined || seenHeld.has(idx)) continue;
    seenHeld.add(idx);
    mappedHeldCores.push(idx);
  }

  const settingsBase = {
    ...lReq.settings,
    target_layer: targetLayerIdx,
    col_indices: cleanColIndices,
    use_rules: useRules !== false,
    held_cores: mappedHeldCores,
  };

  return {
    coreTables: lReq.coreTables,
    coreIds: lReq.coreIds,
    coreIndexById: lReq.coreIndexes,
    intervalsRows: lReq.intervalsRows,
    intervalsColumns: lReq.intervalsColumns,
    layerList,
    layerIndexById,
    targetLayerIdx,
    catIds,
    ruleList: lReq.settings.rules,
    colIndices: cleanColIndices,
    heldCores: mappedHeldCores,
    featNames: lReq.settings.feature_names,
    nNum: lReq.settings.features.length,
    totalFeatureCols,
    settingsBase,
    predictLayers: lReq.settings.layers,
    predictCommonSettings: {
      version: lReq.settings.version,
      axis: lReq.settings.axis,
      step: lReq.settings.step,
      scaling: lReq.settings.scaling,
      missing: lReq.settings.missing,
      resample: lReq.settings.resample,
      max_gap: lReq.settings.max_gap,
      features: lReq.settings.features,
      ratios: lReq.settings.ratios,
      logs: lReq.settings.logs,
      cores: lReq.settings.cores,
      layers: lReq.settings.layers,
    },
  };
}

/**
 * Decode an engine `preds` table (`label`, `prob`) into `Array<{ label: string | null, prob: number }>`.
 * @param {readonly { name: string, unit: string, values: (number | null)[] }[] | undefined} predsTable
 * @param {readonly string[]} catIds
 * @returns {{ label: string | null, prob: number }[]}
 */
export function decodePreds(predsTable, catIds) {
  if (!Array.isArray(predsTable)) throw ecFault('tables.preds');
  const byName = new Map(predsTable.map((col) => [col.name, col.values]));
  const labelCol = byName.get('label');
  const probCol = byName.get('prob');
  if (!labelCol || !probCol || labelCol.length !== probCol.length) throw ecFault('tables.preds');
  const n = labelCol.length;
  /** @type {{ label: string | null, prob: number }[]} */
  const out = new Array(n);
  for (let i = 0; i < n; i++) {
    const idx = labelCol[i];
    const p = probCol[i];
    const label = idx != null && Number.isInteger(idx) && idx >= 0 && idx < catIds.length ? catIds[idx] : null;
    const prob = typeof p === 'number' && Number.isFinite(p) ? p : 0;
    out[i] = { label, prob };
  }
  return out;
}

/**
 * Decode a `multiproxy.train/1` response into JS `{ model, cv, preds, modelColumns, transformColumns }`.
 * @param {{ tables?: Record<string, { name: string, unit: string, values: (number | null)[] }[]>, summary?: Record<string, any> }} result
 * @param {{
 *   method?: string,
 *   cols?: readonly number[],
 *   nNum?: number,
 *   colNames?: readonly string[],
 *   isNum?: readonly boolean[],
 *   scaling?: string,
 *   axis?: string,
 *   targetLayerId?: any,
 *   catIds?: readonly string[],
 *   coreIds?: readonly any[],
 * }} meta
 */
export function decodeTrainResult(result, meta) {
  const summary = result?.summary;
  const tables = result?.tables;
  if (!summary || typeof summary !== 'object') throw ecFault('summary');
  if (!tables || typeof tables !== 'object') throw ecFault('tables');
  const modelColumns = tables.model;
  const transformColumns = tables.transform;
  if (!Array.isArray(modelColumns) || !modelColumns.length) throw ecFault('tables.model');
  if (!Array.isArray(transformColumns) || !transformColumns.length) throw ecFault('tables.transform');

  const method = String(summary.method || meta.method || '');
  const kOut = Number.isInteger(summary.classes) ? summary.classes : (meta.catIds?.length ?? 0);
  const catIds = method === 'kmeans'
    ? Array.from({ length: kOut }, (_, i) => `G${i + 1}`)
    : [...(meta.catIds || [])];

  const preds = decodePreds(tables.preds, catIds);

  const byTfmCol = new Map(transformColumns.map((col) => [col.name, col.values]));
  const impCol = byTfmCol.get('importance');
  let importance = null;
  if (method === 'rf' && impCol && impCol.every((v) => typeof v === 'number' && Number.isFinite(v))) {
    importance = impCol.map((v) => /** @type {number} */ (v));
  }

  const cols = [...(meta.cols || [])];
  const nNum = meta.nNum ?? 0;
  const colNames = [...(meta.colNames || [])];
  const isNum = meta.isNum ? [...meta.isNum] : cols.map((j) => j < nNum);

  const model = {
    kind: method,
    engineRef: true,
    modelMeta: summary.model_meta,
    cols,
    nNum,
    colNames,
    isNum,
    scaling: meta.scaling || 'global',
    axis: meta.axis || 'age',
    target: meta.targetLayerId,
    features: colNames,
    n: summary.n_train,
    classes: catIds,
    importance,
    sizes: summary.mlp_sizes ?? null,
    epochs: summary.mlp_epochs ?? null,
  };

  let cv = null;
  if (method !== 'kmeans') {
    const metricsTable = tables.metrics;
    const confusionTable = tables.confusion;
    const coreMetricsTable = tables.core_metrics;
    if (!Array.isArray(metricsTable)) throw ecFault('tables.metrics');
    if (!Array.isArray(confusionTable)) throw ecFault('tables.confusion');
    if (!Array.isArray(coreMetricsTable)) throw ecFault('tables.core_metrics');

    const byMetCol = new Map(metricsTable.map((col) => [col.name, col.values]));
    const precCol = byMetCol.get('precision');
    const recCol = byMetCol.get('recall');
    const f1Col = byMetCol.get('f1');
    const nCol = byMetCol.get('n');
    if (!precCol || !recCol || !f1Col || !nCol) throw ecFault('tables.metrics');

    const perClass = catIds.map((c, i) => ({
      label: c,
      precision: precCol[i] ?? null,
      recall: recCol[i] ?? null,
      f1: f1Col[i] ?? null,
      n: nCol[i] ?? 0,
    }));

    if (confusionTable.length !== catIds.length) throw ecFault('tables.confusion');
    const cm = confusionTable.map((col) => col.values.map((v) => (typeof v === 'number' && Number.isFinite(v) ? v : 0)));

    const byCoreCol = new Map(coreMetricsTable.map((col) => [col.name, col.values]));
    const coreIdxCol = byCoreCol.get('core');
    const coreNCol = byCoreCol.get('n');
    const coreNEffCol = byCoreCol.get('n_eff');
    if (!coreIdxCol || !coreNCol || !coreNEffCol) throw ecFault('tables.core_metrics');
    const coreIds = meta.coreIds || [];
    const nEffByCore = coreIdxCol.map((ci, i) => ({
      coreIndex: ci,
      core: ci != null && Number.isInteger(ci) && ci >= 0 && ci < coreIds.length ? coreIds[ci] : ci,
      n: coreNCol[i] ?? 0,
      nEff: coreNEffCol[i] ?? 0,
    }));

    cv = {
      scheme: summary.scheme,
      folds: summary.folds_total,
      foldsTotal: summary.folds_total,
      foldsUsed: summary.folds_used,
      foldsSkippedFewClasses: summary.folds_skipped_few_classes,
      foldsSkippedNoScored: summary.folds_skipped_no_scored,
      gap: summary.gap,
      rescaled: true,
      classes: catIds,
      cm,
      total: summary.n_scored,
      nScored: summary.n_scored,
      accuracy: summary.accuracy ?? null,
      balancedAccuracy: summary.balanced_accuracy ?? null,
      perClass,
      foldBalanced: {
        mean: summary.fold_balanced_mean ?? null,
        sd: summary.fold_balanced_sd ?? null,
        n: summary.fold_balanced_n ?? 0,
      },
      coverage: summary.coverage_share != null
        ? {
            minProb: summary.min_prob,
            share: summary.coverage_share,
            accuracy: summary.coverage_accuracy ?? null,
          }
        : null,
      nEffTotal: summary.n_eff_total ?? 0,
      nEffByCore,
      eventRecall: summary.event_recall ?? null,
      eventTotal: summary.event_total ?? 0,
      eventRecalled: summary.event_recalled ?? 0,
      boundaryErrorMedian: summary.boundary_error_median ?? null,
      boundaryErrorP90: summary.boundary_error_p90 ?? null,
      boundaryMatched: summary.boundary_matched ?? 0,
      boundaryTotal: summary.boundary_total ?? 0,
    };
  }

  return { model, cv, preds, modelColumns, transformColumns };
}

/**
 * Project-scope orchestrator for `multiproxy.train/1`, `multiproxy.predict/1`, and `multiproxy.core_test/1`.
 * Shares `multiproxy_core` tables with `enginesamples.js` and keeps trained `model` and `transform` tables resident
 * per `(clfId, targetLayerId)`. Never falls back to JavaScript classifiers.
 * @param {{client: {
 *   ensureTable: (owner: object, key: string, snapshot: import('./tablesnapshot.js').TableSnapshot, options?: {signal?: AbortSignal}) => Promise<{identity: string, meta: string, values: string, valid: string}>,
 *   run: (method: string, request: {scope: string, target: string, revision: number, priority?: 'interactive' | 'batch', inputs: Record<string, any>}, options?: {signal?: AbortSignal, onProgress?: (progress: {stage: string, completed: number, total: number}) => void}) => Promise<{tables: Record<string, {name: string, unit: string, values: (number | null)[]}[]>, columns?: Record<string, {data: ArrayLike<number>}>, summary: Record<string, any>}>,
 *   forget?: (owner: object) => void,
 *   restart?: (options: {automatic: boolean}) => Promise<void>,
 * }, onNotice?: (key: 'engine.restarted') => void}} deps
 */
export function createEngineClassifiers({ client, onNotice }) {
  const intervalsOwner = {};
  const defaultTargetId = crypto.randomUUID();
  let revision = 0;
  /** @type {Map<string, { owner: object, targetId: string, modelMeta: any, modelSnap: import('./tablesnapshot.js').TableSnapshot, transformSnap: import('./tablesnapshot.js').TableSnapshot, colIndices: number[], catIds: string[], method: string, lastSampleSig: string | null, lastMinProb: number }>} */
  const modelOwners = new Map();
  /** @type {Set<AbortController>} */
  const activeControllers = new Set();

  /** @param {AbortSignal | undefined} externalSignal @returns {{ controller: AbortController, cleanup: () => void }} */
  function linkAbort(externalSignal) {
    const controller = new AbortController();
    activeControllers.add(controller);
    const onAbort = () => controller.abort();
    if (externalSignal) {
      if (externalSignal.aborted) controller.abort();
      else externalSignal.addEventListener('abort', onAbort, { once: true });
    }
    const cleanup = () => {
      activeControllers.delete(controller);
      externalSignal?.removeEventListener('abort', onAbort);
    };
    return { controller, cleanup };
  }

  /**
   * @param {readonly any[]} coreTables
   * @param {{ name: string, unit: string, values: number[] }[] | null} intervalsColumns
   * @param {number} intervalsRowCount
   */
  async function buildSnapshots(coreTables, intervalsColumns, intervalsRowCount) {
    if (intervalsRowCount > MAX_TABLE_ROWS || intervalsRowCount * 6 * 9 > MAX_TABLE_DATA_BYTES) {
      throw ecEngineError('LIMIT_EXCEEDED', 'intervals');
    }
    const coreSnapshots = await Promise.all(coreTables.map(async (ct) => ({
      core: ct.core,
      snapshot: await buildTableSnapshot(ct.columns),
    })));
    const ivSnapshot = intervalsColumns ? await buildTableSnapshot(intervalsColumns) : null;
    return { coreSnapshots, ivSnapshot };
  }

  /**
   * @param {string} method
   * @param {string} target
   * @param {'interactive' | 'batch'} priority
   * @param {Record<string, any>} settings
   * @param {{ core: any, snapshot: import('./tablesnapshot.js').TableSnapshot }[]} coreSnapshots
   * @param {import('./tablesnapshot.js').TableSnapshot | null} ivSnapshot
   * @param {{ owner: object, modelSnap: import('./tablesnapshot.js').TableSnapshot, transformSnap: import('./tablesnapshot.js').TableSnapshot } | null} modelState
   * @param {AbortSignal} signal
   * @param {((progress: {stage: string, completed: number, total: number}) => void) | undefined} onProgress
   */
  async function runWithRetry(method, target, priority, settings, coreSnapshots, ivSnapshot, modelState, signal, onProgress) {
    const rev = ++revision;
    let restarted = false;
    for (let attempt = 0; ; attempt++) {
      if (signal.aborted) throw ecAbortError();
      try {
        /** @type {Record<string, any>} */
        const inputs = { settings };
        for (let idx = 0; idx < coreSnapshots.length; idx++) {
          const ct = coreSnapshots[idx];
          const tokens = await client.ensureTable(ct.core, 'multiproxy_core', ct.snapshot, { signal });
          inputs[`core${idx}`] = tokens.meta;
          inputs[`core${idx}_values`] = tokens.values;
          inputs[`core${idx}_valid`] = tokens.valid;
        }
        if (ivSnapshot) {
          const ivTokens = await client.ensureTable(intervalsOwner, 'multiproxy_intervals', ivSnapshot, { signal });
          inputs.intervals = ivTokens.meta;
          inputs.intervals_values = ivTokens.values;
          inputs.intervals_valid = ivTokens.valid;
        }
        if (modelState) {
          const mTokens = await client.ensureTable(modelState.owner, 'multiproxy_model', modelState.modelSnap, { signal });
          inputs.model = mTokens.meta;
          inputs.model_values = mTokens.values;
          inputs.model_valid = mTokens.valid;
          const tTokens = await client.ensureTable(modelState.owner, 'multiproxy_transform', modelState.transformSnap, { signal });
          inputs.transform = tTokens.meta;
          inputs.transform_values = tTokens.values;
          inputs.transform_valid = tTokens.valid;
        }
        return await client.run(method, {
          scope: 'project',
          target,
          revision: rev,
          priority,
          inputs,
        }, { signal, onProgress });
      } catch (error) {
        const code = /** @type {any} */ (error)?.code;
        if (attempt === 0 && code === 'INVALID_BUFFER' && !signal.aborted) {
          for (const ct of coreSnapshots) client.forget?.(ct.core);
          client.forget?.(intervalsOwner);
          if (modelState) client.forget?.(modelState.owner);
          continue;
        }
        if (code === 'ENGINE_UNAVAILABLE' && !restarted && !signal.aborted && client.restart) {
          restarted = true;
          try { await client.restart({ automatic: true }); } catch { throw error; }
          onNotice?.('engine.restarted');
          continue;
        }
        throw error;
      }
    }
  }

  /**
   * Train one classifier target via `multiproxy.train/1` and cache resident model/transform snapshots.
   * @param {{
   *   clfId: string,
   *   targetLayerId: any,
   *   cores: readonly any[],
   *   settings: any,
   *   ratios?: readonly {a: string, b: string}[],
   *   layers?: readonly any[],
   *   intervals?: readonly any[],
   *   rules?: readonly any[],
   *   heldCoreIds?: Iterable<any>,
   *   colIndices: readonly number[],
   *   featNames?: readonly string[],
   *   method: string,
   *   params?: Record<string, any>,
   *   seed?: number,
   *   minProb?: number,
   *   useRules?: boolean,
   *   sampleSig?: string | null,
   * }} args
   * @param {{ signal?: AbortSignal, onProgress?: (progress: {stage: string, completed: number, total: number}) => void }} [options]
   */
  async function trainTarget(args, { signal: externalSignal, onProgress } = {}) {
    const { controller, cleanup } = linkAbort(externalSignal);
    const signal = controller.signal;
    try {
      const base = buildClassifierBase({
        cores: args.cores,
        settings: args.settings,
        ratios: args.ratios,
        layers: args.layers,
        intervals: args.intervals,
        rules: args.rules,
        targetLayerId: args.targetLayerId,
        useRules: args.useRules,
        colIndices: args.colIndices,
        featNames: args.featNames,
        heldCoreIds: args.heldCoreIds,
      });
      if (base.targetLayerIdx < 0) throw ecEngineError('INVALID_REQUEST', 'settings.target_layer');
      if (!base.colIndices.length) throw ecEngineError('INVALID_REQUEST', 'settings.col_indices');
      if ((base.layerList[base.targetLayerIdx]?.cats ?? 0) > SAMPLES_LIMITS.categories) {
        throw ecEngineError('LIMIT_EXCEEDED', 'settings.layers');
      }

      const minProb = ecClampMinProb(args.minProb);
      const trainSettings = {
        ...base.settingsBase,
        method: args.method,
        params: sanitizeClassifierParams(args.method, args.params),
        seed: sanitizeSeed(args.seed),
        min_prob: minProb,
      };
      const { coreSnapshots, ivSnapshot } = await buildSnapshots(base.coreTables, base.intervalsColumns, base.intervalsRows.length);
      if (signal.aborted) throw ecAbortError();

      const ownerKey = `${args.clfId}:${String(args.targetLayerId)}`;
      const existing = modelOwners.get(ownerKey);
      const targetId = existing?.targetId || crypto.randomUUID();
      const res = await runWithRetry('multiproxy.train/1', targetId, 'batch', trainSettings, coreSnapshots, ivSnapshot, null, signal, onProgress);
      if (signal.aborted) throw ecAbortError();

      const colNames = base.colIndices.map((j) => base.featNames[j]);
      const isNum = base.colIndices.map((j) => j < base.nNum);
      const decoded = decodeTrainResult(res, {
        method: args.method,
        cols: base.colIndices,
        nNum: base.nNum,
        colNames,
        isNum,
        scaling: base.settingsBase.scaling,
        axis: base.settingsBase.axis,
        targetLayerId: args.targetLayerId,
        catIds: base.catIds,
        coreIds: base.coreIds,
      });

      const modelSnap = await buildTableSnapshot(decoded.modelColumns);
      const transformSnap = await buildTableSnapshot(decoded.transformColumns);
      if (signal.aborted) throw ecAbortError();

      const owner = existing?.owner || {};
      await client.ensureTable(owner, 'multiproxy_model', modelSnap, { signal });
      await client.ensureTable(owner, 'multiproxy_transform', transformSnap, { signal });
      modelOwners.set(ownerKey, {
        owner,
        targetId,
        modelMeta: decoded.model.modelMeta,
        modelSnap,
        transformSnap,
        colIndices: base.colIndices,
        catIds: decoded.model.classes,
        method: decoded.model.kind,
        lastSampleSig: args.sampleSig ?? null,
        lastMinProb: minProb,
      });

      return {
        model: decoded.model,
        cv: decoded.cv,
        preds: decoded.preds,
        ownerKey,
        minProb,
        sampleSig: args.sampleSig ?? null,
      };
    } finally {
      cleanup();
    }
  }

  /**
   * Predict on current samples using resident `model` & `transform` tables via `multiproxy.predict/1`.
   * @param {{
   *   ownerKey: string,
   *   cores: readonly any[],
   *   settings: any,
   *   ratios?: readonly {a: string, b: string}[],
   *   layers?: readonly any[],
   *   intervals?: readonly any[],
   *   colIndices?: readonly number[],
   *   minProb?: number,
   *   sampleSig?: string | null,
   * }} args
   * @param {{ signal?: AbortSignal }} [options]
   */
  async function predictTarget(args, { signal: externalSignal } = {}) {
    const rec = modelOwners.get(args.ownerKey);
    if (!rec) throw ecEngineError('INVALID_REQUEST', 'model');
    const { controller, cleanup } = linkAbort(externalSignal);
    const signal = controller.signal;
    try {
      const base = buildClassifierBase({
        cores: args.cores,
        settings: args.settings,
        ratios: args.ratios,
        layers: args.layers,
        intervals: args.intervals,
        colIndices: args.colIndices ?? rec.colIndices,
      });
      if (!base.colIndices.length) throw ecEngineError('INVALID_REQUEST', 'settings.col_indices');
      const minProb = ecClampMinProb(args.minProb);
      const predictSettings = {
        ...base.predictCommonSettings,
        model_meta: rec.modelMeta,
        col_indices: base.colIndices,
        min_prob: minProb,
      };
      const { coreSnapshots, ivSnapshot } = await buildSnapshots(base.coreTables, base.intervalsColumns, base.intervalsRows.length);
      if (signal.aborted) throw ecAbortError();

      const res = await runWithRetry(
        'multiproxy.predict/1',
        rec.targetId,
        'interactive',
        predictSettings,
        coreSnapshots,
        ivSnapshot,
        { owner: rec.owner, modelSnap: rec.modelSnap, transformSnap: rec.transformSnap },
        signal,
        undefined,
      );
      if (signal.aborted) throw ecAbortError();

      const preds = decodePreds(res.tables?.preds, rec.catIds);
      rec.lastSampleSig = args.sampleSig ?? null;
      rec.lastMinProb = minProb;
      return { preds, sampleSig: rec.lastSampleSig, minProb };
    } finally {
      cleanup();
    }
  }

  /**
   * Run leak-free single-core classification test via `multiproxy.core_test/1`.
   * @param {{
   *   coreId: any,
   *   cores: readonly any[],
   *   settings: any,
   *   ratios?: readonly {a: string, b: string}[],
   *   layers?: readonly any[],
   *   intervals?: readonly any[],
   *   rules?: readonly any[],
   *   targetLayerId: any,
   *   useRules?: boolean,
   *   colIndices: readonly number[],
   *   featNames?: readonly string[],
   *   heldCoreIds?: Iterable<any>,
   *   method: string,
   *   params?: Record<string, any>,
   *   seed?: number,
   *   minProb?: number,
   * }} args
   * @param {{ signal?: AbortSignal, onProgress?: (progress: {stage: string, completed: number, total: number}) => void }} [options]
   */
  async function testCore(args, { signal: externalSignal, onProgress } = {}) {
    const { controller, cleanup } = linkAbort(externalSignal);
    const signal = controller.signal;
    try {
      const base = buildClassifierBase({
        cores: args.cores,
        settings: args.settings,
        ratios: args.ratios,
        layers: args.layers,
        intervals: args.intervals,
        rules: args.rules,
        targetLayerId: args.targetLayerId,
        useRules: args.useRules,
        colIndices: args.colIndices,
        featNames: args.featNames,
        heldCoreIds: args.heldCoreIds,
      });
      if (base.targetLayerIdx < 0) throw ecEngineError('INVALID_REQUEST', 'settings.target_layer');
      if (!base.colIndices.length) throw ecEngineError('INVALID_REQUEST', 'settings.col_indices');
      const testCoreIdx = base.coreIndexById.get(args.coreId);
      if (testCoreIdx === undefined) throw ecEngineError('UNSUPPORTED_INPUT', 'settings.test_core');

      const minProb = ecClampMinProb(args.minProb);
      const testSettings = {
        ...base.settingsBase,
        method: args.method,
        params: sanitizeClassifierParams(args.method, args.params),
        seed: sanitizeSeed(args.seed),
        min_prob: minProb,
        test_core: testCoreIdx,
      };
      const { coreSnapshots, ivSnapshot } = await buildSnapshots(base.coreTables, base.intervalsColumns, base.intervalsRows.length);
      if (signal.aborted) throw ecAbortError();

      const res = await runWithRetry('multiproxy.core_test/1', defaultTargetId, 'batch', testSettings, coreSnapshots, ivSnapshot, null, signal, onProgress);
      if (signal.aborted) throw ecAbortError();

      const preds = decodePreds(res.tables?.preds, base.catIds);
      const summary = res.summary || {};
      return {
        core: args.coreId,
        preds,
        scheme: summary.scheme,
        n: summary.n ?? 0,
        ok: summary.ok ?? 0,
      };
    } finally {
      cleanup();
    }
  }

  /**
   * Forget resident model/transform tables for all targets of `clfId`.
   * @param {string} clfId
   */
  function forgetClassifier(clfId) {
    const prefix = `${clfId}:`;
    for (const [key, rec] of [...modelOwners.entries()]) {
      if (key.startsWith(prefix)) {
        client.forget?.(rec.owner);
        modelOwners.delete(key);
      }
    }
  }

  /** Abort active classifier requests and release all owned resident tables. */
  function releaseAll() {
    for (const controller of [...activeControllers]) controller.abort();
    activeControllers.clear();
    for (const rec of modelOwners.values()) client.forget?.(rec.owner);
    modelOwners.clear();
    client.forget?.(intervalsOwner);
  }

  return {
    trainTarget,
    predictTarget,
    testCore,
    forgetClassifier,
    releaseAll,
  };
}
