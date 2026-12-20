// @ts-check
// With the engine experiment on, Multiproxy samples, statistics and interval/rule labels come from `multiproxy.samples/1` and
// `multiproxy.labels/1` (contract §9.9 & §9.13, card M8.5.10) instead of `geo.js::buildSamples` and `geo.js::labelSamples`.
// Resident core tables (`client.ensureTable(core, 'multiproxy_core', snapshot)`) stay cached across requests; target-only interval
// and rule edits reuse cached samples and only run `multiproxy.labels/1` (W4). Pure module: no DOM; the engine client is injected.
import { buildTableSnapshot, MAX_TABLE_COLUMNS } from './tablesnapshot.js';

/** Limits enforced by `multiproxy.samples/1` and `multiproxy.labels/1` (kernels/samples.py). */
export const SAMPLES_LIMITS = Object.freeze({
  gridPoints: 1_000_000,
  features: 64,
  ratios: 64,
  layers: 128,
  categories: 128,
  rules: 256,
  ruleConds: 16,
  nameBytes: 256,
});

/** Resampling modes supported by `multiproxy.samples/1` (decision W16). */
export const RESAMPLE_MODES = Object.freeze(['interpolate', 'interval_mean', 'auto']);

const ES_RESAMPLE_SET = new Set(RESAMPLE_MODES);
const ES_RULE_OPS = new Set(['z>', 'z<', '>', '<']);
const esUtf8Encoder = new TextEncoder();
const esUtf8Bytes = (/** @type {string} */ text) => esUtf8Encoder.encode(text).length;
const esPresentCell = (/** @type {unknown} */ v) => (typeof v === 'number' && Number.isFinite(v) ? v : null);
const esCoreId = (/** @type {any} */ core) => core?.id ?? core?.name;
const esResultFault = (/** @type {string} */ field) => Object.assign(new Error('INTERNAL'), { code: 'INTERNAL', field });

/**
 * Validate `geo.settings.resample` on project load (decision W8).
 * Absent or undefined opens as `'interpolate'` without reset; invalid values reset to `'interpolate'` with `reset: true`.
 * @param {any} raw
 * @returns {{ value: 'interpolate' | 'interval_mean' | 'auto', reset: boolean }}
 */
export function resampleSettingOnLoad(raw) {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return { value: 'interpolate', reset: false };
  if (!Object.hasOwn(raw, 'resample') || raw.resample === undefined) return { value: 'interpolate', reset: false };
  if (typeof raw.resample === 'string' && ES_RESAMPLE_SET.has(raw.resample)) {
    return { value: /** @type {'interpolate' | 'interval_mean' | 'auto'} */ (raw.resample), reset: false };
  }
  return { value: 'interpolate', reset: true };
}

/**
 * Row ages of `core` respecting W14: when the engine experiment is on and any core engine job is pending, returns `null` without
 * calling `fallbackCoreAges`; when ready under the engine, returns `core.age || null`; when the engine is off, delegates to
 * `fallbackCoreAges(core)`.
 * @param {any} core @param {boolean} engineOn @param {boolean} isPending @param {(core: any) => (number | null)[] | null} fallbackCoreAges
 * @returns {(number | null)[] | null}
 */
export function coreRowAges(core, engineOn, isPending, fallbackCoreAges) {
  if (!core) return null;
  if (engineOn) return isPending ? null : (core.age || null);
  return fallbackCoreAges(core);
}

/**
 * @param {any} core @param {readonly string[]} features @param {readonly {a: string, b: string}[]} ratios
 * @returns {{ core: any, hasAge: boolean, rows: number, columns: { name: string, unit: string, values: (number | null)[] }[] } | null}
 */
function esCoreTableSpec(core, features, ratios) {
  const rows = Array.isArray(core?.depth) && core.depth.length
    ? core.depth.length
    : Array.isArray(core?.age) && core.age.length
      ? core.age.length
      : 0;
  if (!rows) return null;
  const fixedCol = (/** @type {any[]} */ arr) => {
    /** @type {(number | null)[]} */
    const out = new Array(rows);
    for (let i = 0; i < rows; i++) out[i] = esPresentCell(arr[i]);
    return out;
  };
  /** @type {{ name: string, unit: string, values: (number | null)[] }[]} */
  const columns = [];
  if (Array.isArray(core.depth) && core.depth.length === rows) {
    columns.push({ name: 'depth', unit: '', values: fixedCol(core.depth) });
  }
  const hasAge = Array.isArray(core.age) && core.age.length === rows;
  if (hasAge) {
    columns.push({ name: 'age', unit: '', values: fixedCol(core.age) });
  }
  if (!columns.length) return null;
  const proxies = core.proxies && typeof core.proxies === 'object' ? core.proxies : {};
  /** @type {Set<string>} */
  const wanted = new Set();
  for (const name of features || []) if (typeof name === 'string' && name) wanted.add(name);
  for (const r of ratios || []) {
    if (typeof r?.a === 'string' && r.a) wanted.add(r.a);
    if (typeof r?.b === 'string' && r.b) wanted.add(r.b);
  }
  for (const name of wanted) {
    if (name === 'depth' || name === 'age') continue;
    if (Object.hasOwn(proxies, name) && Array.isArray(proxies[name])) {
      columns.push({ name, unit: '', values: fixedCol(proxies[name]) });
    }
  }
  return { core, hasAge, rows, columns };
}

/**
 * Build the `TableSnapshot` for one core (`core0..core<K-1>`), including `depth` (if present), `age` (if present), and any proxy
 * columns named by `features` or `ratios`. Returns `null` when the core has 0 rows.
 * @param {any} core @param {readonly string[]} features @param {readonly {a: string, b: string}[]} ratios
 * @returns {Promise<import('./tablesnapshot.js').TableSnapshot | null>}
 */
export async function buildCoreTableSnapshot(core, features = [], ratios = []) {
  const spec = esCoreTableSpec(core, features, ratios);
  if (!spec) return null;
  return buildTableSnapshot(spec.columns);
}

/**
 * @param {readonly any[]} cores @param {readonly string[]} features @param {readonly {a: string, b: string}[]} ratios
 */
function esCollectCores(cores, features, ratios) {
  /** @type {{ core: any, hasAge: boolean, rows: number, columns: { name: string, unit: string, values: (number | null)[] }[] }[]} */
  const coreTables = [];
  /** @type {Map<any, number>} */
  const coreIndexes = new Map();
  /** @type {any[]} */
  const coreIds = [];
  /** @type {{ table_index: number, has_age: boolean }[]} */
  const coreMeta = [];
  for (const core of cores || []) {
    const spec = esCoreTableSpec(core, features, ratios);
    if (!spec) continue;
    const idx = coreTables.length;
    const cid = esCoreId(core);
    coreTables.push(spec);
    if (cid !== undefined && !coreIndexes.has(cid)) coreIndexes.set(cid, idx);
    coreIds.push(cid);
    coreMeta.push({ table_index: idx, has_age: spec.hasAge });
  }
  return { coreTables, coreIndexes, coreIds, coreMeta };
}

/**
 * Build interval table rows `[core_idx, layer_idx, cat_idx, axis_code, from, to]` for `multiproxy.samples/1` or `multiproxy.labels/1`.
 * @param {readonly any[]} intervals @param {Map<any, number>} coreIndexes @param {readonly any[]} layers
 * @returns {number[][]}
 */
function esBuildIntervalRows(intervals, coreIndexes, layers) {
  /** @type {Map<any, { idx: number, catIdx: Map<any, number> }>} */
  const layerMap = new Map();
  (layers || []).forEach((layer, idx) => {
    const catIdx = new Map();
    (layer?.cats || []).forEach((/** @type {any} */ c, /** @type {number} */ ci) => {
      if (c?.id !== undefined && !catIdx.has(c.id)) catIdx.set(c.id, ci);
    });
    if (layer?.id !== undefined && !layerMap.has(layer.id)) layerMap.set(layer.id, { idx, catIdx });
  });
  /** @type {number[][]} */
  const rows = [];
  for (const q of intervals || []) {
    if (!q || q.auto) continue;
    const coreIdx = coreIndexes.get(q.core);
    if (coreIdx === undefined) continue;
    const lEntry = layerMap.get(q.layer);
    if (!lEntry) continue;
    const catIdx = lEntry.catIdx.get(q.cat ?? q.label);
    if (catIdx === undefined) continue;
    const axisCode = q.axis === 'depth' ? 0 : q.axis === 'age' ? 1 : -1;
    if (axisCode < 0) continue;
    if (typeof q.from !== 'number' || typeof q.to !== 'number' || !Number.isFinite(q.from) || !Number.isFinite(q.to) || q.from >= q.to) continue;
    rows.push([coreIdx, lEntry.idx, catIdx, axisCode, q.from, q.to]);
  }
  return rows;
}

/** @param {number[][]} rows @returns {{ name: string, unit: string, values: number[] }[]} */
function esIntervalColumns(rows) {
  const names = ['core', 'layer', 'cat', 'axis', 'from', 'to'];
  return names.map((name, colIdx) => ({ name, unit: '', values: rows.map((r) => r[colIdx]) }));
}

/**
 * Common settings fields shared by `multiproxy.samples/1` and `multiproxy.labels/1`.
 * @param {any} settings @param {readonly {a: string, b: string}[]} ratios @param {{ table_index: number, has_age: boolean }[]} coreMeta
 */
function esCommonSettings(settings, ratios, coreMeta) {
  const features = Array.isArray(settings?.features) ? [...settings.features] : [];
  const featureSet = new Set(features);
  const logs = [];
  const seenLogs = new Set();
  for (const name of settings?.logs || []) {
    if (typeof name === 'string' && featureSet.has(name) && !seenLogs.has(name)) {
      seenLogs.add(name);
      logs.push(name);
    }
  }
  const cleanRatios = (ratios || []).map((r) => ({ a: String(r?.a ?? ''), b: String(r?.b ?? '') }));
  const resample = typeof settings?.resample === 'string' && ES_RESAMPLE_SET.has(settings.resample) ? settings.resample : 'interpolate';
  return {
    version: /** @type {1} */ (1),
    axis: settings?.axis === 'depth' ? 'depth' : 'age',
    step: settings?.step,
    scaling: settings?.scaling === 'core' || settings?.scaling === 'none' ? settings.scaling : 'global',
    missing: settings?.missing === 'mean' ? 'mean' : 'drop',
    resample,
    max_gap: settings?.maxGap ?? null,
    features,
    ratios: cleanRatios,
    logs,
    cores: coreMeta,
  };
}

/**
 * Build the request payload and decoding metadata for `multiproxy.samples/1`.
 * `layers` is the list of feature layers (layers contributing 0/1 columns to the sample matrix).
 * @param {{ cores: readonly any[], settings: any, ratios?: readonly {a: string, b: string}[], layers?: readonly any[], intervals?: readonly any[] }} params
 */
export function samplesRequest({ cores, settings, ratios = [], layers = [], intervals = [] }) {
  const features = Array.isArray(settings?.features) ? settings.features : [];
  const { coreTables, coreIndexes, coreIds, coreMeta } = esCollectCores(cores, features, ratios);
  const common = esCommonSettings(settings, ratios, coreMeta);
  const featureLayers = Array.isArray(layers) ? [...layers] : [];
  const layerSpecs = featureLayers.map((l) => ({ cats: Array.isArray(l?.cats) ? l.cats.length : 0 }));
  const intervalsRows = esBuildIntervalRows(intervals, coreIndexes, featureLayers);
  const categoryCount = layerSpecs.reduce((sum, l) => sum + l.cats, 0);
  const sampleColumnCount = 4 + common.features.length + common.logs.length + categoryCount;
  const statsColumnCount = 1 + 2 * common.features.length;
  return {
    settings: { ...common, layers: layerSpecs },
    coreIndexes,
    coreIds,
    coreTables,
    intervalsRows,
    intervalsColumns: intervalsRows.length ? esIntervalColumns(intervalsRows) : null,
    meta: {
      coreIds,
      features: common.features,
      logs: common.logs,
      scaling: common.scaling,
      categoryCount,
    },
    limits: {
      sampleColumnCount,
      statsColumnCount,
      layerCount: featureLayers.length,
      categoryCount,
    },
  };
}

/**
 * Build the request payload and decoding metadata for `multiproxy.labels/1`.
 * `layers` is all layers of the project; `featureLayers` (optional) specifies which layers are active feature layers.
 * @param {{ cores: readonly any[], settings: any, ratios?: readonly {a: string, b: string}[], layers?: readonly any[],
 *   featureLayers?: readonly any[], intervals?: readonly any[], rules?: readonly any[], featNames?: readonly string[] }} params
 */
export function labelsRequest({ cores, settings, ratios = [], layers = [], featureLayers, intervals = [], rules = [], featNames }) {
  const features = Array.isArray(settings?.features) ? settings.features : [];
  const { coreTables, coreIndexes, coreIds, coreMeta } = esCollectCores(cores, features, ratios);
  const common = esCommonSettings(settings, ratios, coreMeta);
  const allLayers = Array.isArray(layers) ? [...layers] : [];
  const activeFeatureLayers = featureLayers
    ? [...featureLayers]
    : allLayers.filter((l) => l?.cats?.length && (intervals || []).some((q) => q && !q.auto && q.layer === l.id));
  const featureLayerSet = new Set(activeFeatureLayers.map((l) => l?.id));

  /** @type {Map<any, { idx: number, catIdx: Map<any, number> }>} */
  const layerLookup = new Map();
  const layerSpecs = allLayers.map((l, idx) => {
    const cats = Array.isArray(l?.cats) ? l.cats : [];
    const catIdx = new Map();
    cats.forEach((/** @type {any} */ c, /** @type {number} */ ci) => {
      if (c?.id !== undefined && !catIdx.has(c.id)) catIdx.set(c.id, ci);
    });
    if (l?.id !== undefined && !layerLookup.has(l.id)) layerLookup.set(l.id, { idx, catIdx });
    return {
      cats: cats.length,
      as_feature: featureLayerSet.has(l?.id),
      as_label: true,
    };
  });

  const targetLayers = allLayers.map((l) => ({
    id: l.id,
    catIds: (l.cats || []).map((/** @type {any} */ c) => c.id),
  }));

  const resolvedFeatNames = featNames
    ? [...featNames]
    : [
      ...common.features,
      ...activeFeatureLayers.flatMap((l) => (l.cats || []).map((/** @type {any} */ c) => `${l.name}: ${c.name}`)),
    ];

  /** @type {{ layer: number, cat: number, enabled: boolean, conds: { feature: string, op: string, value: number }[] }[]} */
  const sentRules = [];
  /** @type {number[]} */
  const ruleIndexMap = [];
  (rules || []).forEach((r, origIdx) => {
    if (!r) return;
    const lEntry = layerLookup.get(r.layer);
    if (!lEntry) return;
    const catIdx = lEntry.catIdx.get(r.cat);
    if (catIdx === undefined) return;
    const rawConds = Array.isArray(r.conds) ? r.conds : [];
    if (rawConds.length > SAMPLES_LIMITS.ruleConds) return;
    /** @type {{ feature: string, op: string, value: number }[]} */
    const conds = [];
    let bad = false;
    for (const c of rawConds) {
      if (!c || typeof c.feature !== 'string' || !c.feature || esUtf8Bytes(c.feature) > SAMPLES_LIMITS.nameBytes) { bad = true; break; }
      if (typeof c.op !== 'string' || !ES_RULE_OPS.has(c.op)) { bad = true; break; }
      const val = Number(c.value);
      if (typeof c.value !== 'number' || !Number.isFinite(val)) { bad = true; break; }
      conds.push({ feature: c.feature, op: c.op, value: val });
    }
    if (bad) return;
    sentRules.push({ layer: lEntry.idx, cat: catIdx, enabled: r.enabled !== false, conds });
    ruleIndexMap.push(origIdx);
  });

  const intervalsRows = esBuildIntervalRows(intervals, coreIndexes, allLayers);
  const labelSettings = {
    ...common,
    layers: layerSpecs,
    feature_names: resolvedFeatNames,
    rules: sentRules,
  };
  return {
    settings: labelSettings,
    coreIndexes,
    coreIds,
    coreTables,
    intervalsRows,
    intervalsColumns: intervalsRows.length ? esIntervalColumns(intervalsRows) : null,
    meta: {
      targetLayers,
      ruleIndexMap,
      featNames: resolvedFeatNames,
    },
  };
}

/**
 * Rebuild JS sample objects `{ core, x, depth, age, raw, t, zc, f }` from `multiproxy.samples/1` decoded `samples` and `stats`
 * tables (W15), executing exact `(t - mu) / sd` in JavaScript.
 * @param {readonly { name: string, unit: string, values: (number | null)[] }[]} samplesTable
 * @param {readonly { name: string, unit: string, values: (number | null)[] }[]} statsTable
 * @param {{ coreIds: readonly any[], features: readonly string[], logs?: readonly string[], scaling?: string, categoryCount?: number }} meta
 * @returns {{ core: any, x: number, depth: number | null, age: number | null, raw: (number | null)[], t: (number | null)[], zc: number[], f: number[] }[]}
 */
export function rebuildSamples(samplesTable, statsTable, meta) {
  if (!Array.isArray(samplesTable)) throw esResultFault('tables.samples');
  if (!Array.isArray(statsTable)) throw esResultFault('tables.stats');
  const bySampleCol = new Map(samplesTable.map((col) => [col.name, col.values]));
  const byStatsCol = new Map(statsTable.map((col) => [col.name, col.values]));
  const coreCol = bySampleCol.get('core');
  const xCol = bySampleCol.get('x');
  const depthCol = bySampleCol.get('depth');
  const ageCol = bySampleCol.get('age');
  if (!coreCol || !xCol || !depthCol || !ageCol) throw esResultFault('tables.samples');

  const n = coreCol.length;
  if (xCol.length !== n || depthCol.length !== n || ageCol.length !== n) throw esResultFault('tables.samples');
  if (n === 0) return [];

  const features = meta.features || [];
  const fCount = features.length;
  const loggedSet = new Set(meta.logs || []);
  const scaling = meta.scaling || 'global';
  const catCount = meta.categoryCount || 0;
  const coreIds = meta.coreIds || [];

  const rawCols = features.map((_, j) => {
    const col = bySampleCol.get(`raw${j}`);
    if (!col || col.length !== n) throw esResultFault('tables.samples');
    return col;
  });
  const tCols = features.map((name, j) => {
    if (!loggedSet.has(name)) return rawCols[j];
    const col = bySampleCol.get(`t${j}`);
    if (!col || col.length !== n) throw esResultFault('tables.samples');
    return col;
  });
  const catCols = Array.from({ length: catCount }, (_, m) => {
    const col = bySampleCol.get(`cat${m}`);
    if (!col || col.length !== n) throw esResultFault('tables.samples');
    return col;
  });

  const statsCoreCol = byStatsCol.get('core');
  if (!statsCoreCol) throw esResultFault('tables.stats');
  const nStats = statsCoreCol.length;
  /** @type {Map<number, number>} */
  const statsRowOf = new Map();
  for (let r = 0; r < nStats; r++) {
    const cid = statsCoreCol[r];
    if (typeof cid !== 'number' || !Number.isInteger(cid)) throw esResultFault('tables.stats');
    statsRowOf.set(cid, r);
  }
  const globalRow = statsRowOf.get(-1);
  if (globalRow === undefined && fCount > 0) throw esResultFault('tables.stats');

  const muCols = features.map((_, j) => {
    const col = byStatsCol.get(`mu${j}`);
    if (!col || col.length !== nStats) throw esResultFault('tables.stats');
    return col;
  });
  const sdCols = features.map((_, j) => {
    const col = byStatsCol.get(`sd${j}`);
    if (!col || col.length !== nStats) throw esResultFault('tables.stats');
    return col;
  });

  /** @type {number[]} */
  const muGlobal = new Array(fCount);
  /** @type {number[]} */
  const sdGlobal = new Array(fCount);
  for (let j = 0; j < fCount; j++) {
    const gRow = /** @type {number} */ (globalRow);
    const mg = muCols[j][gRow];
    const sg = sdCols[j][gRow];
    if (typeof mg !== 'number' || typeof sg !== 'number') throw esResultFault('tables.stats');
    muGlobal[j] = mg;
    sdGlobal[j] = sg;
  }

  /** @type {Map<number, { mu: number[], sd: number[] }>} */
  const coreStatsCache = new Map();
  const getCoreStats = (/** @type {number} */ coreIdx) => {
    let cached = coreStatsCache.get(coreIdx);
    if (cached) return cached;
    const row = statsRowOf.get(coreIdx);
    if (row === undefined) throw esResultFault('tables.stats');
    const mu = new Array(fCount);
    const sd = new Array(fCount);
    for (let j = 0; j < fCount; j++) {
      const m = muCols[j][row];
      const s = sdCols[j][row];
      if (typeof m !== 'number' || typeof s !== 'number') throw esResultFault('tables.stats');
      mu[j] = m;
      sd[j] = s;
    }
    cached = { mu, sd };
    coreStatsCache.set(coreIdx, cached);
    return cached;
  };

  const out = new Array(n);
  for (let i = 0; i < n; i++) {
    const coreIdx = coreCol[i];
    const xVal = xCol[i];
    if (typeof coreIdx !== 'number' || !Number.isInteger(coreIdx) || coreIdx < 0 || coreIdx >= coreIds.length) throw esResultFault('tables.samples');
    if (typeof xVal !== 'number' || !Number.isFinite(xVal)) throw esResultFault('tables.samples');
    const { mu: muC, sd: sdC } = getCoreStats(coreIdx);

    /** @type {(number | null)[]} */
    const raw = new Array(fCount + catCount);
    /** @type {(number | null)[]} */
    const t = new Array(fCount + catCount);
    /** @type {number[]} */
    const zc = new Array(fCount + catCount);
    /** @type {number[]} */
    const f = new Array(fCount + catCount);

    for (let j = 0; j < fCount; j++) {
      const rv = rawCols[j][i];
      const tv = tCols[j][i];
      raw[j] = rv;
      t[j] = tv;
      const zVal = tv == null ? 0 : (tv - muC[j]) / sdC[j];
      zc[j] = zVal;
      if (scaling === 'core') {
        f[j] = zVal;
      } else if (scaling === 'none') {
        f[j] = tv == null ? muGlobal[j] : tv;
      } else {
        f[j] = tv == null ? 0 : (tv - muGlobal[j]) / sdGlobal[j];
      }
    }
    for (let m = 0; m < catCount; m++) {
      const cVal = catCols[m][i] ? 1 : 0;
      const pos = fCount + m;
      raw[pos] = cVal;
      t[pos] = cVal;
      zc[pos] = cVal;
      f[pos] = cVal;
    }

    out[i] = {
      core: coreIds[coreIdx],
      x: xVal,
      depth: depthCol[i],
      age: ageCol[i],
      raw,
      t,
      zc,
      f,
    };
  }
  return out;
}

/**
 * Decode `multiproxy.labels/1` output `labels` table and `summary` into per-layer `{ iv, rule, catIds }` and `missingVarCounts`.
 * @param {readonly { name: string, unit: string, values: (number | null)[] }[]} labelsTable
 * @param {Record<string, any> | undefined} summary
 * @param {{ targetLayers: readonly { id: any, catIds: readonly any[] }[], ruleIndexMap: readonly number[] }} meta
 * @returns {{ labelsByLayer: Map<any, { iv: (number | null)[], rule: (number | null)[], catIds: readonly any[] }>, missingVarCounts: Map<number, number> }}
 */
export function decodeLabels(labelsTable, summary, meta) {
  if (!Array.isArray(labelsTable)) throw esResultFault('tables.labels');
  const targetLayers = meta.targetLayers || [];
  if (labelsTable.length !== 2 * targetLayers.length) throw esResultFault('tables.labels');
  /** @type {Map<any, { iv: (number | null)[], rule: (number | null)[], catIds: readonly any[] }>} */
  const labelsByLayer = new Map();
  for (let m = 0; m < targetLayers.length; m++) {
    const ivCol = labelsTable[2 * m];
    const ruleCol = labelsTable[2 * m + 1];
    if (ivCol?.name !== `iv${m}` || ruleCol?.name !== `rule${m}`) throw esResultFault('tables.labels');
    labelsByLayer.set(targetLayers[m].id, {
      iv: ivCol.values,
      rule: ruleCol.values,
      catIds: targetLayers[m].catIds,
    });
  }
  /** @type {Map<number, number>} */
  const missingVarCounts = new Map();
  const counts = Array.isArray(summary?.missing_var_counts) ? summary.missing_var_counts : [];
  const ruleIndexMap = meta.ruleIndexMap || [];
  for (let sIdx = 0; sIdx < counts.length; sIdx++) {
    const origIdx = ruleIndexMap[sIdx];
    const n = counts[sIdx];
    if (origIdx !== undefined && typeof n === 'number' && n > 0) missingVarCounts.set(origIdx, n);
  }
  return { labelsByLayer, missingVarCounts };
}

/**
 * Materialize `{ label, source }[]` for one layer from decoded engine label indices, matching `geo.js::labelSamples`.
 * Intervals always override rules; when `useRules` is `false`, rule labels are hidden.
 * @param {{ iv: readonly (number | null)[], rule: readonly (number | null)[], catIds: readonly any[] } | null | undefined} layerEntry
 * @param {number} nSamples
 * @param {boolean} [useRules]
 * @returns {{ label: any, source: 'interval' | 'rule' | null }[]}
 */
export function composeLabels(layerEntry, nSamples, useRules = true) {
  /** @type {{ label: any, source: 'interval' | 'rule' | null }[]} */
  const out = new Array(nSamples);
  if (!layerEntry) {
    for (let i = 0; i < nSamples; i++) out[i] = { label: null, source: null };
    return out;
  }
  const { iv, rule, catIds } = layerEntry;
  for (let i = 0; i < nSamples; i++) {
    const ivIdx = iv[i];
    if (ivIdx != null && catIds[ivIdx] !== undefined) {
      out[i] = { label: catIds[ivIdx], source: 'interval' };
      continue;
    }
    if (useRules) {
      const rIdx = rule[i];
      if (rIdx != null && catIds[rIdx] !== undefined) {
        out[i] = { label: catIds[rIdx], source: 'rule' };
        continue;
      }
    }
    out[i] = { label: null, source: null };
  }
  return out;
}

/** @param {readonly { core: any, columns: { name: string, unit: string, values: (number | null)[] }[] }[]} a @param {readonly { core: any, columns: { name: string, unit: string, values: (number | null)[] }[] }[]} b */
function esSameCoreTables(a, b) {
  if (a.length !== b.length) return false;
  for (let k = 0; k < a.length; k++) {
    if (a[k].core !== b[k].core) return false;
    const ca = a[k].columns, cb = b[k].columns;
    if (ca.length !== cb.length) return false;
    for (let c = 0; c < ca.length; c++) {
      if (ca[c].name !== cb[c].name) return false;
      const va = ca[c].values, vb = cb[c].values;
      if (va.length !== vb.length) return false;
      for (let i = 0; i < va.length; i++) if (!Object.is(va[i], vb[i])) return false;
    }
  }
  return true;
}

/** @param {readonly number[][]} a @param {readonly number[][]} b */
function esSameMatrix(a, b) {
  if (a.length !== b.length) return false;
  for (let i = 0; i < a.length; i++) {
    const ra = a[i], rb = b[i];
    if (ra.length !== rb.length) return false;
    for (let j = 0; j < ra.length; j++) if (!Object.is(ra[j], rb[j])) return false;
  }
  return true;
}

/** @param {readonly any[]} rules @param {readonly string[]} featNames */
function esLocalMissingVarCounts(rules, featNames) {
  const featSet = new Set(featNames || []);
  /** @type {Map<number, number>} */
  const out = new Map();
  (rules || []).forEach((r, ri) => {
    const count = (r?.conds || []).filter((/** @type {any} */ c) => !featSet.has(c?.feature)).length;
    if (count > 0) out.set(ri, count);
  });
  return out;
}

/**
 * Upload core and optional interval snapshots with bounded concurrency (2 tables -> at most 6 pending buffer requests,
 * staying well under `desktop/engine.js`'s 32-pending-request cap while keeping `CHUNKS_IN_FLIGHT = 2` saturated).
 * @param {{ ensureTable: (owner: object, key: string, snapshot: import('./tablesnapshot.js').TableSnapshot, options?: {signal?: AbortSignal}) => Promise<{identity: string, meta: string, values: string, valid: string}> }} client
 * @param {readonly { core: any, snapshot: import('./tablesnapshot.js').TableSnapshot }[]} coreSnapshots
 * @param {import('./tablesnapshot.js').TableSnapshot | null} ivSnapshot
 * @param {object} intervalsOwner
 * @param {string} intervalsKey
 * @param {AbortSignal} [signal]
 * @returns {Promise<Record<string, string>>}
 */
export async function ensureProjectTables(client, coreSnapshots, ivSnapshot, intervalsOwner, intervalsKey, signal) {
  const uploadTasks = coreSnapshots.map((ct) => () => client.ensureTable(ct.core, 'multiproxy_core', ct.snapshot, { signal }));
  if (ivSnapshot) uploadTasks.push(() => client.ensureTable(intervalsOwner, intervalsKey, ivSnapshot, { signal }));
  /** @type {PromiseSettledResult<{identity: string, meta: string, values: string, valid: string}>[]} */
  const settled = new Array(uploadTasks.length);
  let nextTask = 0;
  const workerCount = Math.min(2, uploadTasks.length);
  await Promise.all(Array.from({ length: workerCount }, async () => {
    while (nextTask < uploadTasks.length) {
      const i = nextTask++;
      try { settled[i] = { status: 'fulfilled', value: await uploadTasks[i]() }; }
      catch (reason) { settled[i] = { status: 'rejected', reason }; }
    }
  }));
  const firstErr = settled.find((item) => item.status === 'rejected');
  if (firstErr) throw /** @type {PromiseRejectedResult} */ (firstErr).reason;
  /** @type {Record<string, string>} */
  const tokens = {};
  coreSnapshots.forEach((_, idx) => {
    const t = /** @type {PromiseFulfilledResult<{identity: string, meta: string, values: string, valid: string}>} */ (settled[idx]).value;
    tokens[`core${idx}`] = t.meta;
    tokens[`core${idx}_values`] = t.values;
    tokens[`core${idx}_valid`] = t.valid;
  });
  if (ivSnapshot) {
    const ivTokens = /** @type {PromiseFulfilledResult<{identity: string, meta: string, values: string, valid: string}>} */ (settled[coreSnapshots.length]).value;
    tokens.intervals = ivTokens.meta;
    tokens.intervals_values = ivTokens.values;
    tokens.intervals_valid = ivTokens.valid;
  }
  return tokens;
}

/**
 * Project-scope orchestrator for `multiproxy.samples/1` and `multiproxy.labels/1`.
 * Keeps per-core tables resident via `client.ensureTable(core, 'multiproxy_core', snapshot)`, caches samples separately from labels
 * so rule/target-only interval changes skip `multiproxy.samples/1`, supersedes older requests via `AbortController`, and retries
 * once on `INVALID_BUFFER` and once after automatic restart on `ENGINE_UNAVAILABLE`.
 * @param {{client: {
 *   ensureTable: (owner: object, key: string, snapshot: import('./tablesnapshot.js').TableSnapshot, options?: {signal?: AbortSignal}) => Promise<{identity: string, meta: string, values: string, valid: string}>,
 *   run: (method: string, request: {scope: string, target: string, revision: number, priority?: 'interactive' | 'batch', inputs: Record<string, any>}, options?: {signal?: AbortSignal}) => Promise<{tables: Record<string, {name: string, unit: string, values: (number | null)[]}[]>, columns?: Record<string, {data: ArrayLike<number>}>, summary: Record<string, any>}>,
 *   forget?: (owner: object) => void,
 *   restart?: (options: {automatic: boolean}) => Promise<void>,
 * }, onPublish?: () => void, onNotice?: (key: 'engine.restarted') => void}} deps
 */
export function createEngineSamples({ client, onPublish, onNotice }) {
  const targetId = crypto.randomUUID();
  const intervalsOwner = {};
  let revision = 0;
  /** @type {any} */
  let currentJob = null;
  /** @type {{ state: 'pending' } | { state: 'ready', summary: Record<string, any> } | { state: 'error', code: string, field: string | null } | null} */
  let currentState = null;
  /** @type {{ settingsText: string, coreTables: any[], intervalsRows: number[][], samples: any[], featNames: string[], nNum: number, layerCols: Map<any, number[]>, summary: Record<string, any> } | null} */
  let cachedSamples = null;
  /** @type {{ settingsText: string, coreTables: any[], intervalsRows: number[][], labelsByLayer: Map<any, any>, ruleMissingVars: Map<number, number>, summary: Record<string, any> } | null} */
  let cachedLabels = null;

  /** @param {any} params */
  function buildSpecs(params) {
    const cores = params?.cores || [];
    const settings = params?.settings || {};
    const ratios = params?.ratios || [];
    const allLayers = params?.layers || [];
    const intervals = params?.intervals || [];
    const rules = params?.rules || [];

    const featureLayers = allLayers.filter((/** @type {any} */ l) => l?.cats?.length && intervals.some((/** @type {any} */ q) => q && !q.auto && q.layer === l.id));
    const sReq = samplesRequest({ cores, settings, ratios, layers: featureLayers, intervals });
    const featNames = [
      ...sReq.settings.features,
      ...featureLayers.flatMap((/** @type {any} */ l) => (l.cats || []).map((/** @type {any} */ c) => `${l.name}: ${c.name}`)),
    ];
    const lReq = labelsRequest({ cores, settings, ratios, layers: allLayers, featureLayers, intervals, rules, featNames });

    /** @type {Map<any, number[]>} */
    const layerCols = new Map();
    let j = sReq.settings.features.length;
    for (const l of featureLayers) {
      layerCols.set(l.id, (l.cats || []).map((/** @type {any} */ _, /** @type {number} */ k) => j + k));
      j += (l.cats || []).length;
    }

    return {
      sReq,
      lReq,
      rules,
      featNames,
      nNum: sReq.settings.features.length,
      layerCols,
      sSettingsText: JSON.stringify(sReq.settings),
      lSettingsText: JSON.stringify(lReq.settings),
    };
  }

  /** @param {ReturnType<typeof buildSpecs>} specs */
  function preflightFailure(specs) {
    const { sReq, lReq } = specs;
    const step = sReq.settings.step;
    if (typeof step !== 'number' || !Number.isFinite(step) || step <= 0) {
      return { code: 'INVALID_REQUEST', field: 'settings.step' };
    }
    if (sReq.settings.features.length > SAMPLES_LIMITS.features) {
      return { code: 'LIMIT_EXCEEDED', field: 'settings.features' };
    }
    if (sReq.settings.ratios.length > SAMPLES_LIMITS.ratios) {
      return { code: 'LIMIT_EXCEEDED', field: 'settings.ratios' };
    }
    if (lReq.settings.layers.length > SAMPLES_LIMITS.layers) {
      return { code: 'LIMIT_EXCEEDED', field: 'settings.layers' };
    }
    if (sReq.limits.categoryCount > SAMPLES_LIMITS.categories || lReq.settings.layers.reduce((s, l) => s + l.cats, 0) > SAMPLES_LIMITS.categories) {
      return { code: 'LIMIT_EXCEEDED', field: 'settings.layers' };
    }
    if (sReq.limits.sampleColumnCount > MAX_TABLE_COLUMNS) {
      const field = 4 + sReq.settings.features.length + sReq.settings.logs.length > MAX_TABLE_COLUMNS ? 'settings.features' : 'settings.layers';
      return { code: 'LIMIT_EXCEEDED', field };
    }
    if (2 * lReq.meta.targetLayers.length > MAX_TABLE_COLUMNS) {
      return { code: 'LIMIT_EXCEEDED', field: 'settings.layers' };
    }
    return null;
  }

  /** @param {any} job */
  const isCurrent = (job) => currentJob === job && !job.controller.signal.aborted;

  /**
   * @param {string} method @param {Record<string, any>} settings @param {readonly any[]} coreTables
   * @param {{ name: string, unit: string, values: number[] }[] | null} intervalsColumns @param {string} intervalsKey
   * @param {number} rev @param {AbortSignal} signal @param {{ restarted: boolean }} restartState
   */
  async function runProjectMethod(method, settings, coreTables, intervalsColumns, intervalsKey, rev, signal, restartState) {
    const coreSnapshots = await Promise.all(coreTables.map(async (ct) => ({
      core: ct.core,
      snapshot: await buildTableSnapshot(ct.columns),
    })));
    const ivSnapshot = intervalsColumns ? await buildTableSnapshot(intervalsColumns) : null;
    if (signal.aborted) throw Object.assign(new Error('Analysis cancelled'), { name: 'AbortError' });

    for (let attempt = 0; ; attempt++) {
      try {
        /** @type {Record<string, any>} */
        const inputs = { settings, ...await ensureProjectTables(client, coreSnapshots, ivSnapshot, intervalsOwner, intervalsKey, signal) };
        return await client.run(method, {
          scope: 'project',
          target: targetId,
          revision: rev,
          priority: 'interactive',
          inputs,
        }, { signal });
      } catch (error) {
        const code = /** @type {any} */ (error)?.code;
        if (attempt === 0 && code === 'INVALID_BUFFER' && !signal.aborted) {
          for (const ct of coreSnapshots) client.forget?.(ct.core);
          client.forget?.(intervalsOwner);
          continue;
        }
        if (code === 'ENGINE_UNAVAILABLE' && !restartState.restarted && !signal.aborted && client.restart) {
          restartState.restarted = true;
          try { await client.restart({ automatic: true }); } catch { throw error; }
          onNotice?.('engine.restarted');
          continue;
        }
        throw error;
      }
    }
  }

  /** @param {ReturnType<typeof buildSpecs>} specs @param {boolean} needSamples */
  function start(specs, needSamples) {
    currentJob?.controller.abort();
    const rev = ++revision;
    const controller = new AbortController();
    currentState = { state: 'pending' };
    const job = {
      revision: rev,
      specs,
      controller,
      settled: false,
      state: /** @type {'pending' | 'ready' | 'error'} */ ('pending'),
      failure: /** @type {{ code: string, field: string | null } | null} */ (null),
      done: Promise.resolve(),
    };
    job.done = (async () => {
      let published = false;
      const restartState = { restarted: false };
      try {
        const { sReq, lReq, rules, featNames, nNum, layerCols, sSettingsText, lSettingsText } = specs;
        let samples;
        let sSummary;
        if (needSamples || !cachedSamples) {
          const sRes = await runProjectMethod(
            'multiproxy.samples/1',
            sReq.settings,
            sReq.coreTables,
            sReq.intervalsColumns,
            'multiproxy_samples_intervals',
            rev,
            controller.signal,
            restartState,
          );
          if (!isCurrent(job)) return;
          samples = rebuildSamples(sRes.tables?.samples, sRes.tables?.stats, sReq.meta);
          sSummary = sRes.summary || {};
          cachedSamples = {
            settingsText: sSettingsText,
            coreTables: sReq.coreTables,
            intervalsRows: sReq.intervalsRows,
            samples,
            featNames,
            nNum,
            layerCols,
            summary: sSummary,
          };
        } else {
          samples = cachedSamples.samples;
          sSummary = cachedSamples.summary;
        }

        const hasTargets = lReq.meta.targetLayers.length >= 1;
        const hasLabelWork = lReq.settings.rules.length > 0 || lReq.intervalsRows.length > 0;
        let labelsByLayer;
        let ruleMissingVars;
        let lSummary = {};
        if (!hasTargets || !hasLabelWork || samples.length === 0) {
          labelsByLayer = new Map();
          ruleMissingVars = esLocalMissingVarCounts(rules, featNames);
        } else {
          const lRes = await runProjectMethod(
            'multiproxy.labels/1',
            lReq.settings,
            lReq.coreTables,
            lReq.intervalsColumns,
            'multiproxy_labels_intervals',
            rev,
            controller.signal,
            restartState,
          );
          if (!isCurrent(job)) return;
          const decoded = decodeLabels(lRes.tables?.labels, lRes.summary, lReq.meta);
          labelsByLayer = decoded.labelsByLayer;
          ruleMissingVars = decoded.missingVarCounts;
          lSummary = lRes.summary || {};
        }

        const combinedSummary = { ...sSummary, ...lSummary };
        cachedLabels = {
          settingsText: lSettingsText,
          coreTables: lReq.coreTables,
          intervalsRows: lReq.intervalsRows,
          labelsByLayer,
          ruleMissingVars,
          summary: combinedSummary,
        };
        job.state = 'ready';
        currentState = { state: 'ready', summary: combinedSummary };
        published = true;
      } catch (error) {
        const failure = /** @type {any} */ (error);
        if (failure?.name === 'AbortError' || !isCurrent(job)) return;
        job.state = 'error';
        job.failure = {
          code: typeof failure?.code === 'string' ? failure.code : 'INTERNAL',
          field: typeof failure?.field === 'string' ? failure.field : null,
        };
        currentState = { state: 'error', ...job.failure };
        published = true;
      } finally {
        job.settled = true;
        if (published) onPublish?.();
      }
    })();
    currentJob = job;
    return job;
  }

  /**
   * Request samples and labels for the current project parameters.
   * Returns synchronously with the cached ready result when inputs match, `{ state: 'pending' }` while computing, or
   * `{ state: 'error', code, field }` if the last matching request or preflight validation failed.
   * @param {{ cores: readonly any[], settings: any, ratios?: readonly {a: string, b: string}[], layers?: readonly any[], intervals?: readonly any[], rules?: readonly any[] }} params
   */
  function request(params) {
    const specs = buildSpecs(params);
    const bad = preflightFailure(specs);
    if (bad) {
      currentJob?.controller.abort();
      currentJob = null;
      currentState = { state: 'error', ...bad };
      return { state: 'error', ...bad };
    }
    const samplesMatch = !!cachedSamples
      && cachedSamples.settingsText === specs.sSettingsText
      && esSameMatrix(cachedSamples.intervalsRows, specs.sReq.intervalsRows)
      && esSameCoreTables(cachedSamples.coreTables, specs.sReq.coreTables);
    const labelsMatch = samplesMatch
      && !!cachedLabels
      && cachedLabels.settingsText === specs.lSettingsText
      && esSameMatrix(cachedLabels.intervalsRows, specs.lReq.intervalsRows)
      && esSameCoreTables(cachedLabels.coreTables, specs.lReq.coreTables);

    if (samplesMatch && labelsMatch && cachedSamples && cachedLabels) {
      currentState = { state: 'ready', summary: cachedLabels.summary };
      return {
        state: 'ready',
        samples: cachedSamples.samples,
        labelsByLayer: cachedLabels.labelsByLayer,
        ruleMissingVars: cachedLabels.ruleMissingVars,
        featNames: cachedSamples.featNames,
        nNum: cachedSamples.nNum,
        layerCols: cachedSamples.layerCols,
        summary: cachedLabels.summary,
      };
    }

    if (currentJob && currentJob.specs.sSettingsText === specs.sSettingsText && currentJob.specs.lSettingsText === specs.lSettingsText
      && esSameMatrix(currentJob.specs.sReq.intervalsRows, specs.sReq.intervalsRows)
      && esSameMatrix(currentJob.specs.lReq.intervalsRows, specs.lReq.intervalsRows)
      && esSameCoreTables(currentJob.specs.sReq.coreTables, specs.sReq.coreTables)) {
      if (currentJob.state === 'error' && currentJob.failure) {
        currentState = { state: 'error', ...currentJob.failure };
        return { state: 'error', ...currentJob.failure };
      }
      if (currentJob.state === 'pending') {
        currentState = { state: 'pending' };
        return { state: 'pending' };
      }
    }

    start(specs, !samplesMatch);
    return { state: 'pending' };
  }

  /** Wait until any in-flight request settles (re-checking if superseded while awaiting). */
  async function all() {
    for (let round = 0; round < 50; round++) {
      const job = currentJob;
      if (!job) return;
      await job.done;
      if (currentJob === job && job.settled) return;
    }
  }

  /** Re-run the last failed request, if any. */
  async function retryFailed() {
    if (!currentJob || currentJob.state !== 'error') return;
    const specs = currentJob.specs;
    const samplesMatch = !!cachedSamples
      && cachedSamples.settingsText === specs.sSettingsText
      && esSameMatrix(cachedSamples.intervalsRows, specs.sReq.intervalsRows)
      && esSameCoreTables(cachedSamples.coreTables, specs.sReq.coreTables);
    await start(specs, !samplesMatch).done;
  }

  /** Cancel any in-flight job and clear cached results (project closed or replaced). */
  function releaseAll() {
    currentJob?.controller.abort();
    currentJob = null;
    currentState = null;
    cachedSamples = null;
    cachedLabels = null;
    client.forget?.(intervalsOwner);
  }

  /** Forget a core's resident table from the engine client. @param {any} core */
  function forgetCore(core) {
    if (!core) return;
    client.forget?.(core);
  }

  return {
    request,
    stateOf: () => currentState,
    all,
    retryFailed,
    releaseAll,
    forgetCore,
  };
}
