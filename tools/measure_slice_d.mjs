// M8.5.13: consolidated W7 timing and memory benchmark on Windows against the real bundled engine runtime.
//
//   node tools/measure_slice_d.mjs --out docs/validation/M8.5.13-slice-d-windows.json [--runs 6]
//
// Records every raw sample faithfully and evaluates all W7 targets from docs/roadmap.md without relaxing thresholds.
import assert from 'node:assert/strict';
import { execFileSync, spawn } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import { createEngineClient } from '../app/js/engineclient.js';
import { buildTableSnapshot } from '../app/js/tablesnapshot.js';
import {
  samplesRequest,
  labelsRequest,
  rebuildSamples,
  decodeLabels,
  composeLabels,
  ensureProjectTables,
} from '../app/js/enginesamples.js';
import {
  buildClassifierBase,
  decodeTrainResult,
  createEngineClassifiers,
} from '../app/js/engineclassifiers.js';
import { mapGridRequest, decodeMapGridResult } from '../app/js/enginemaps.js';
import { plotFitsRequest, decodePlotFitsResult } from '../app/js/enginefits.js';
import { parseTable } from '../app/js/log.js';
import {
  buildSamples,
  coresFromLongTable,
  crossValidate,
  fitModel,
  fitSampleTransform,
  intervalsFromTable,
  labelSamples,
  predictLabel,
  seededRandom,
  tidyIntervals,
  transformSample,
} from '../app/js/geo.js';

const require = createRequire(import.meta.url);
const { createEngineService } = require('../desktop/engine.js');
const { createEngineIpc } = require('../desktop/engine-ipc.js');

const root = fileURLToPath(new URL('../', import.meta.url));
const argv = process.argv.slice(2);
const option = (name, fallback) => {
  const i = argv.indexOf(`--${name}`);
  return i < 0 ? fallback : argv[i + 1];
};
const OUT = option('out', null);
const RUNS = Math.max(1, Number.parseInt(option('runs', '6'), 10) || 6);
const MiB = 1048576;

const round = (v, d = 2) => (v === null || v === undefined || !Number.isFinite(v) ? null : Math.round(v * 10 ** d) / 10 ** d);
const nearestRank = (values, p) => {
  const sorted = [...values].sort((a, b) => a - b);
  return sorted.length ? sorted[Math.min(sorted.length - 1, Math.ceil(p * sorted.length) - 1)] : null;
};
const median = (values) => nearestRank(values, 0.5);
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

function summarizeTiming(samplesMs, targetMs) {
  const rawMedian = median(samplesMs);
  const rawP95 = nearestRank(samplesMs, 0.95);
  const rawMax = Math.max(...samplesMs);
  return {
    samples_ms: samplesMs.map((v) => round(v, 2)),
    median_ms: round(rawMedian, 2),
    p95_ms: round(rawP95, 2),
    max_ms: round(rawMax, 2),
    target_ms: targetMs,
    pass: rawP95 <= targetMs,
  };
}

// ---- Sampler --------------------------------------------------------------------------------------------------------

function findSamplerPython() {
  const candidates = [];
  if (process.env.SEDCORETOOL_SAMPLER_PYTHON) candidates.push([process.env.SEDCORETOOL_SAMPLER_PYTHON]);
  if (process.platform === 'win32') {
    candidates.push(['py', '-3.12']);
    candidates.push(['C:\\Users\\Santiago\\anaconda3\\python.exe']);
  }
  candidates.push(['python3.12'], ['python3'], ['python']);
  for (const cmd of candidates) {
    try {
      const out = execFileSync(cmd[0], [...cmd.slice(1), '-c', 'import sys, psutil; print(sys.executable)'], {
        encoding: 'utf8',
        windowsHide: true,
        stdio: ['ignore', 'pipe', 'ignore'],
      }).trim();
      if (out) return out;
    } catch { /* try next candidate */ }
  }
  return null;
}

function startSampler(rootPid, intervalMs = 25) {
  const pythonExe = findSamplerPython();
  if (!pythonExe) throw new Error('Could not find a Python interpreter with psutil for tools/process_tree_sampler.py');
  const child = spawn(pythonExe, [path.join(root, 'tools', 'process_tree_sampler.py'), String(rootPid), String(intervalMs)], {
    windowsHide: true,
    stdio: ['ignore', 'pipe', 'ignore'],
  });
  const exited = new Promise((resolve) => child.once('close', resolve));
  const samples = [];
  let buffer = '';
  let resolveFirst;
  const firstSample = new Promise((resolve) => { resolveFirst = resolve; });
  child.stdout.on('data', (bytes) => {
    buffer += bytes;
    const lines = buffer.split(/\r?\n/);
    buffer = lines.pop() ?? '';
    for (const line of lines) {
      if (!line.trim()) continue;
      const [t, n, b] = line.split('|').map(Number);
      if (Number.isFinite(t) && Number.isFinite(b)) {
        samples.push({ t, processes: n, mib: b / MiB });
        if (samples.length === 1) resolveFirst?.();
      }
    }
  });
  return {
    pythonExe,
    samples,
    ready: () => Promise.race([firstSample, sleep(2000)]),
    async stop() {
      if (child.exitCode === null) child.kill();
      await Promise.race([exited, sleep(3000)]);
    },
    summary() {
      if (!samples.length) return { peak_mib: null, median_mib: null, samples_count: 0, achieved_interval_ms: null };
      const gaps = samples.slice(1).map((s, i) => s.t - samples[i].t);
      return {
        peak_mib: round(Math.max(...samples.map((s) => s.mib)), 1),
        median_mib: round(median(samples.map((s) => s.mib)), 1),
        samples_count: samples.length,
        achieved_interval_ms: gaps.length ? round(median(gaps), 2) : null,
        max_processes: Math.max(...samples.map((s) => s.processes)),
        cadence_max_gap_ms: gaps.length ? round(Math.max(...gaps), 2) : null,
      };
    },
  };
}

// ---- Demo & synthetic fixtures --------------------------------------------------------------------------------------

function mergeIntervals(list) {
  const out = [];
  const key = (q) => `${q.core}|${q.layer}|${q.axis}|${q.cat}|${q.auto ? 1 : 0}`;
  for (const q of [...list].sort((a, b) => key(a).localeCompare(key(b)) || a.from - b.from)) {
    const p = out[out.length - 1];
    if (p && key(p) === key(q) && q.from <= p.to + 1e-9) p.to = Math.max(p.to, q.to);
    else out.push({ ...q });
  }
  return out;
}

function loadDemoProject() {
  const demoLongText = fs.readFileSync(path.join(root, 'examples', 'geochem_demo', 'demo_long.csv'), 'utf8');
  const intervalsText = fs.readFileSync(path.join(root, 'examples', 'geochem_demo', 'intervals.csv'), 'utf8');
  const tab = parseTable(demoLongText);
  const H = tab.headers;
  const ix = (n) => H.indexOf(n);
  const P = ['Ti/Al', 'Zr/Rb', 'Ba/Al', 'Mn/Al', 'Ca_pct', 'TOC_pct'];
  const cores = coresFromLongTable(tab, {
    core: ix('core'),
    lat: ix('lat'),
    lon: ix('lon'),
    depth: ix('depth_m'),
    age: ix('age_ka'),
    proxies: P.map(ix),
  });
  for (const c of cores) c.id = `demo-${c.name}`;
  const coreByName = new Map(cores.map((c) => [c.name, c]));

  const layers = [
    {
      id: 'events',
      name: 'Events',
      parent: null,
      cats: [
        { id: 'lowox', name: 'Low oxygenation', color: '#2b6f8f' },
        { id: 'detrital', name: 'Detrital input', color: '#c07a2c' },
        { id: 'current', name: 'Strong bottom current', color: '#7a4fb2' },
        { id: 'background', name: 'Background', color: '#cfc8b6' },
      ],
    },
  ];
  const findOrAddLayer = (name) => {
    let L = layers.find((l) => l.name.toLowerCase() === name.toLowerCase());
    if (!L) {
      L = { id: `layer-${name}`, name, parent: null, cats: [] };
      layers.push(L);
    }
    return L;
  };
  const findOrAddCat = (L, name) => {
    let cat = L.cats.find((c) => c.name.toLowerCase() === name.toLowerCase());
    if (!cat) {
      cat = { id: `${L.id}:${name}`, name, color: '#888888' };
      L.cats.push(cat);
    }
    return cat;
  };

  let uidSeq = 1;
  const nextUid = () => `iv-${uidSeq++}`;
  const it = parseTable(intervalsText);
  const jx = (n) => it.headers.indexOf(n);
  const rawIntervals = [];
  for (const r of intervalsFromTable(it, { core: jx('core'), from: jx('top_m'), to: jx('bottom_m'), layer: -1, values: [jx('Litologia'), jx('Turbidita')] })) {
    const core = coreByName.get(r.core);
    if (!core) continue;
    const L = findOrAddLayer(r.layer);
    const cat = findOrAddCat(L, r.value);
    const dup = rawIntervals.some((q) => q.core === core.id && q.layer === L.id && q.axis === 'depth' && q.cat === cat.id && Math.abs(q.from - r.from) < 1e-9 && Math.abs(q.to - r.to) < 1e-9);
    if (!dup) rawIntervals.push({ id: nextUid(), core: core.id, layer: L.id, axis: 'depth', from: r.from, to: r.to, cat: cat.id });
  }
  const lit = layers.find((l) => l.name === 'Litologia');
  const tb = layers.find((l) => l.name === 'Turbidita');
  if (lit && tb) tb.parent = lit.id;

  const want = {
    'DEMO-02': ['detrital_input', 'detrital'],
    'DEMO-12': ['detrital_input', 'detrital'],
    'DEMO-09': ['low_oxygenation', 'lowox'],
    'DEMO-14': ['low_oxygenation', 'lowox'],
    'DEMO-01': ['strong_bottom_current', 'current'],
    'DEMO-04': ['strong_bottom_current', 'current'],
  };
  const ev = layers[0];
  const hasCat = (id) => ev.cats.some((c) => c.id === id);
  const evIv = [];
  for (const r of tab.text) {
    const w = want[r[ix('core')]];
    if (!w) continue;
    const e = r[ix('event_true')];
    const a = +r[ix('age_ka')];
    const cat = e === w[0] ? w[1] : e === 'background' ? 'background' : null;
    if (cat && hasCat(cat)) {
      evIv.push({ id: nextUid(), core: `demo-${r[ix('core')]}`, layer: 'events', axis: 'age', from: a - 0.25, to: a + 0.25, cat });
    }
  }
  rawIntervals.push(...mergeIntervals(evIv));
  const intervals = tidyIntervals(rawIntervals, { newId: nextUid }).list;
  const rules = [
    {
      id: 'demo-rule-1',
      layer: 'events',
      cat: 'lowox',
      enabled: true,
      conds: [
        { feature: 'Ba/Al', op: 'z>', value: 1.5 },
        { feature: 'Mn/Al', op: 'z<', value: -0.5 },
      ],
    },
  ];
  const settings = {
    axis: 'age',
    step: 0.5,
    features: P,
    logs: P,
    scaling: 'global',
    maxGap: null,
    resample: 'interpolate',
    missing: 'drop',
  };
  return { cores, layers, intervals, rules, settings };
}

function makeSyntheticSamplesProject({ numCores = 20, numRows = 1000, numVars = 10, seed = 20261220 } = {}) {
  const rnd = seededRandom(seed);
  const features = Array.from({ length: numVars }, (_, j) => `v${j}`);
  const cores = [];
  for (let c = 0; c < numCores; c++) {
    const depth = new Array(numRows);
    const age = new Array(numRows);
    const proxies = Object.fromEntries(features.map((f) => [f, new Array(numRows)]));
    for (let i = 0; i < numRows; i++) {
      depth[i] = i * 0.05;
      age[i] = i * 0.5;
      for (let j = 0; j < numVars; j++) {
        proxies[features[j]][i] = 10 + Math.sin(i * 0.03 + j + c * 0.2) * 3 + rnd();
      }
    }
    cores.push({ id: `syn-${c}`, name: `SYN-${c + 1}`, depth, age, proxies });
  }
  return {
    cores,
    layers: [],
    intervals: [],
    settings: {
      axis: 'age',
      step: 0.5,
      features,
      logs: features.slice(0, Math.floor(numVars / 2)),
      scaling: 'global',
      maxGap: null,
      resample: 'interpolate',
      missing: 'drop',
    },
  };
}

function makeHeavyTrainProject({ numCores = 12, numRows = 300, numVars = 10, seed = 98765 } = {}) {
  const proj = makeSyntheticSamplesProject({ numCores, numRows, numVars, seed });
  const layers = [
    {
      id: 'events',
      name: 'Events',
      parent: null,
      cats: [
        { id: 'c0', name: 'Class 0', color: '#2b6f8f' },
        { id: 'c1', name: 'Class 1', color: '#c07a2c' },
      ],
    },
  ];
  const intervals = proj.cores.flatMap((c, ci) => [
    { id: `hi-${ci}-0`, core: c.id, layer: 'events', axis: 'age', from: 0, to: 70, cat: 'c0' },
    { id: `hi-${ci}-1`, core: c.id, layer: 'events', axis: 'age', from: 75, to: 149, cat: 'c1' },
  ]);
  return { ...proj, layers, intervals, rules: [] };
}

function makeMapPoints(count = 128, seed = 13579) {
  const rnd = seededRandom(seed);
  const bbox = [-8, 30, 38, 46];
  const points = new Array(count);
  for (let i = 0; i < count; i++) {
    const lon = bbox[0] + 1 + rnd() * (bbox[2] - bbox[0] - 2);
    const lat = bbox[1] + 1 + rnd() * (bbox[3] - bbox[1] - 2);
    const value = Math.sin(lon * 0.15) * Math.cos(lat * 0.2) * 2 + (rnd() - 0.5) * 0.5;
    points[i] = { lat, lon, value };
  }
  return { points, bbox };
}

function makePlotSeries(numSeries = 10, numPoints = 5000, seed = 24680) {
  const rnd = seededRandom(seed);
  const series = [];
  for (let s = 0; s < numSeries; s++) {
    const x = new Array(numPoints);
    const y = new Array(numPoints);
    const scale = 1 + s * 0.1;
    for (let i = 0; i < numPoints; i++) {
      const t = (i / (numPoints - 1)) * 10 - 5;
      x[i] = t;
      y[i] = scale * (0.01 * t ** 6 - 0.05 * t ** 4 + 0.3 * t ** 2 - 0.2 * t + 1) + (rnd() - 0.5) * 0.5;
    }
    series.push({ name: `S${s + 1}`, x, y, fit: 'poly', deg: 6 });
  }
  return { series };
}

// ---- Bridge & Engine lifecycle --------------------------------------------------------------------------------------

function createNodeBridge(service) {
  const ipc = createEngineIpc({ engine: service });
  const owner = 1;
  const progressListeners = new Set();
  const pendingReleases = new Set();
  const bridge = {
    status: async () => service.status(),
    onProgress: (cb) => {
      progressListeners.add(cb);
      return () => progressListeners.delete(cb);
    },
  };
  for (const name of ipc.OPERATIONS) {
    if (name === 'runMethod') {
      bridge.runMethod = (request) => ipc.call(owner, 'runMethod', request, (progress) => {
        const key = request?.requestKey;
        for (const cb of progressListeners) cb(key, progress);
      });
    } else if (name === 'release') {
      bridge.release = (tokens) => {
        const p = ipc.call(owner, 'release', tokens);
        pendingReleases.add(p);
        p.finally(() => pendingReleases.delete(p));
        return p;
      };
    } else {
      bridge[name] = (...args) => ipc.call(owner, name, ...args);
    }
  }
  return {
    bridge,
    ipc,
    async flushReleases() {
      while (pendingReleases.size) await Promise.all([...pendingReleases]);
    },
    releasePage() {
      ipc.releasePage(owner);
    },
  };
}

// ---- Benchmark runners ----------------------------------------------------------------------------------------------

async function runSamplesRequest(client, targetId, rev, { cores, settings, layers, intervals }, intervalsOwner) {
  const featureLayers = layers.filter((l) => l?.cats?.length && intervals.some((q) => q && !q.auto && q.layer === l.id));
  const req = samplesRequest({ cores, settings, layers: featureLayers, intervals });
  const coreSnapshots = await Promise.all(req.coreTables.map(async (ct) => ({
    core: ct.core,
    snapshot: await buildTableSnapshot(ct.columns),
  })));
  const ivSnapshot = req.intervalsColumns ? await buildTableSnapshot(req.intervalsColumns) : null;
  const inputs = {
    settings: req.settings,
    ...await ensureProjectTables(client, coreSnapshots, ivSnapshot, intervalsOwner, 'multiproxy_samples_intervals'),
  };
  const res = await client.run('multiproxy.samples/1', {
    scope: 'project',
    target: targetId,
    revision: rev,
    priority: 'interactive',
    inputs,
  });
  const samples = rebuildSamples(res.tables.samples, res.tables.stats, req.meta);
  return { res, samples };
}

async function benchSamplesCase(name, project, bridgeCtx) {
  const { bridge, flushReleases } = bridgeCtx;
  const targetId = crypto.randomUUID();
  let rev = 1;
  const scenarios = {};

  // Scenario 1: first (fresh client / empty cache on every pass)
  {
    const runFirst = async () => {
      const client = createEngineClient(bridge);
      const ivOwner = {};
      const t0 = performance.now();
      const out = await runSamplesRequest(client, targetId, rev++, project, ivOwner);
      const ms = performance.now() - t0;
      assert.ok(out.samples.length > 0, `${name} first returned samples`);
      client.releaseAll();
      await flushReleases();
      return ms;
    };
    await runFirst(); // warmup
    const samplesMs = [];
    for (let r = 0; r < RUNS; r++) samplesMs.push(await runFirst());
    scenarios.first = summarizeTiming(samplesMs, 300);
  }

  // Resident client for changed_step, one_core_changed, unchanged
  const client = createEngineClient(bridge);
  const ivOwner = {};
  await runSamplesRequest(client, targetId, rev++, project, ivOwner); // prime resident tables

  // Scenario 2: changed_step (step 0.5 -> 1.0)
  {
    const step1Settings = { ...project.settings, step: 1.0 };
    const runChangedStep = async () => {
      await runSamplesRequest(client, targetId, rev++, project, ivOwner); // ensure step=0.5 before changing
      const t0 = performance.now();
      const out = await runSamplesRequest(client, targetId, rev++, { ...project, settings: step1Settings }, ivOwner);
      const ms = performance.now() - t0;
      assert.ok(out.samples.length > 0);
      return ms;
    };
    await runChangedStep(); // warmup
    const samplesMs = [];
    for (let r = 0; r < RUNS; r++) samplesMs.push(await runChangedStep());
    scenarios.changed_step = summarizeTiming(samplesMs, 300);
  }

  // Scenario 3: one_core_changed (bump one cell of one core)
  {
    await runSamplesRequest(client, targetId, rev++, project, ivOwner); // restore step=0.5
    const firstCore = project.cores[0];
    const proxyName = project.settings.features[0];
    const origVal = firstCore.proxies[proxyName][0];
    const runOneCoreChanged = async (delta) => {
      firstCore.proxies[proxyName][0] = origVal + delta;
      const t0 = performance.now();
      const out = await runSamplesRequest(client, targetId, rev++, project, ivOwner);
      const ms = performance.now() - t0;
      assert.ok(out.samples.length > 0);
      return ms;
    };
    try {
      await runOneCoreChanged(1e-4); // warmup
      const samplesMs = [];
      for (let r = 0; r < RUNS; r++) samplesMs.push(await runOneCoreChanged((r + 2) * 1e-4));
      scenarios.one_core_changed = summarizeTiming(samplesMs, 300);
    } finally {
      firstCore.proxies[proxyName][0] = origVal;
    }
  }

  // Scenario 4: unchanged (repeat request at step=0.5 with all cores resident)
  {
    await runSamplesRequest(client, targetId, rev++, project, ivOwner); // prime unchanged cores
    const runUnchanged = async () => {
      const t0 = performance.now();
      const out = await runSamplesRequest(client, targetId, rev++, project, ivOwner);
      const ms = performance.now() - t0;
      assert.ok(out.samples.length > 0);
      return ms;
    };
    await runUnchanged(); // warmup
    const samplesMs = [];
    for (let r = 0; r < RUNS; r++) samplesMs.push(await runUnchanged());
    scenarios.unchanged = summarizeTiming(samplesMs, 300);
  }

  client.releaseAll();
  await flushReleases();
  return scenarios;
}

async function benchLabelsCase(demo, bridgeCtx) {
  const { bridge, flushReleases } = bridgeCtx;
  const client = createEngineClient(bridge);
  const ivOwner = {};
  const targetId = crypto.randomUUID();
  let rev = 1;
  const featureLayers = demo.layers.filter((l) => l?.cats?.length && demo.intervals.some((q) => q && !q.auto && q.layer === l.id));
  const featNames = [
    ...demo.settings.features,
    ...featureLayers.flatMap((l) => (l.cats || []).map((c) => `${l.name}: ${c.name}`)),
  ];

  const runOnce = async () => {
    const t0 = performance.now();
    const req = labelsRequest({
      cores: demo.cores,
      settings: demo.settings,
      layers: demo.layers,
      featureLayers,
      intervals: demo.intervals,
      rules: demo.rules,
      featNames,
    });
    const coreSnapshots = await Promise.all(req.coreTables.map(async (ct) => ({
      core: ct.core,
      snapshot: await buildTableSnapshot(ct.columns),
    })));
    const ivSnapshot = req.intervalsColumns ? await buildTableSnapshot(req.intervalsColumns) : null;
    const inputs = { settings: req.settings };
    const coreTokens = [];
    for (const ct of coreSnapshots) {
      coreTokens.push(await client.ensureTable(ct.core, 'multiproxy_core', ct.snapshot));
    }
    coreTokens.forEach((tok, idx) => {
      inputs[`core${idx}`] = tok.meta;
      inputs[`core${idx}_values`] = tok.values;
      inputs[`core${idx}_valid`] = tok.valid;
    });
    if (ivSnapshot) {
      const ivTok = await client.ensureTable(ivOwner, 'multiproxy_labels_intervals', ivSnapshot);
      inputs.intervals = ivTok.meta;
      inputs.intervals_values = ivTok.values;
      inputs.intervals_valid = ivTok.valid;
    }
    const res = await client.run('multiproxy.labels/1', {
      scope: 'project',
      target: targetId,
      revision: rev++,
      priority: 'interactive',
      inputs,
    });
    const decoded = decodeLabels(res.tables.labels, res.summary, req.meta);
    const nSamples = res.dimensions.samples;
    const composed = composeLabels(decoded.labelsByLayer.get('events'), nSamples, true);
    const ms = performance.now() - t0;
    assert.ok(composed.length === nSamples && nSamples > 0);
    return ms;
  };

  await runOnce(); // warmup (makes tables resident)
  const samplesMs = [];
  for (let r = 0; r < RUNS; r++) samplesMs.push(await runOnce());

  client.releaseAll();
  await flushReleases();
  return summarizeTiming(samplesMs, 300);
}

function demoClassifierCols(demo) {
  const featureLayers = demo.layers.filter((l) => l?.cats?.length && demo.intervals.some((q) => q && !q.auto && q.layer === l.id));
  const featNames = [
    ...demo.settings.features,
    ...featureLayers.flatMap((l) => (l.cats || []).map((c) => `${l.name}: ${c.name}`)),
  ];
  const colIndices = [];
  for (let j = 0; j < demo.settings.features.length; j++) colIndices.push(j);
  let offset = demo.settings.features.length;
  for (const l of featureLayers) {
    if (l.id !== 'events') {
      for (let k = 0; k < l.cats.length; k++) colIndices.push(offset + k);
    }
    offset += l.cats.length;
  }
  assert.equal(colIndices.length, 9, `expected 9 demo classifier features, got ${colIndices.length}`);
  return { featureLayers, featNames, colIndices };
}

async function benchPredictCase(demo, bridgeCtx) {
  const { bridge, flushReleases } = bridgeCtx;
  const client = createEngineClient(bridge);
  const classifiers = createEngineClassifiers({ client });
  const { featNames, colIndices } = demoClassifierCols(demo);

  const trained = await classifiers.trainTarget({
    clfId: 'bench-predict',
    targetLayerId: 'events',
    cores: demo.cores,
    settings: demo.settings,
    layers: demo.layers,
    intervals: demo.intervals,
    rules: demo.rules,
    colIndices,
    featNames,
    method: 'rf',
    params: { trees: 100 },
    seed: 42,
    minProb: 0.5,
    useRules: true,
  });

  const runOnce = async () => {
    const t0 = performance.now();
    const res = await classifiers.predictTarget({
      ownerKey: trained.ownerKey,
      cores: demo.cores,
      settings: demo.settings,
      layers: demo.layers,
      intervals: demo.intervals,
      colIndices,
      minProb: 0.5,
    });
    const ms = performance.now() - t0;
    assert.ok(res.preds.length > 0);
    return ms;
  };

  await runOnce(); // warmup
  const samplesMs = [];
  for (let r = 0; r < RUNS; r++) samplesMs.push(await runOnce());

  classifiers.releaseAll();
  client.releaseAll();
  await flushReleases();
  return summarizeTiming(samplesMs, 300);
}

async function benchMapGridCase(bridgeCtx) {
  const { bridge, flushReleases } = bridgeCtx;
  const client = createEngineClient(bridge);
  const pointsOwner = {};
  const targetId = crypto.randomUUID();
  let rev = 1;
  const { points, bbox } = makeMapPoints(128, 13579);
  const methods = ['idw', 'nearest', 'tin', 'mincurv', 'rbf', 'kriging', 'movavg'];
  const grids = [
    { key: '90x90', nx: 90, ny: 90, target_ms: 150 },
    { key: '400x400', nx: 400, ny: 400, target_ms: 500 },
  ];
  const results = {};

  for (const gridSpec of grids) {
    results[gridSpec.key] = {};
    for (const method of methods) {
      const runOnce = async () => {
        const t0 = performance.now();
        const req = mapGridRequest(points, bbox, gridSpec.nx, gridSpec.ny, { method });
        const snap = await buildTableSnapshot(req.pointsColumns);
        const tokens = await client.ensureTable(pointsOwner, 'map_points', snap);
        const res = await client.run('multiproxy.map_grid/1', {
          scope: 'project',
          target: targetId,
          revision: rev++,
          priority: 'interactive',
          inputs: {
            settings: req.settings,
            points: tokens.meta,
            points_values: tokens.values,
            points_valid: tokens.valid,
          },
        });
        const decoded = decodeMapGridResult(res, gridSpec.nx * gridSpec.ny);
        const ms = performance.now() - t0;
        assert.equal(decoded.grid.length, gridSpec.nx * gridSpec.ny);
        return ms;
      };
      await runOnce(); // warmup
      const samplesMs = [];
      for (let r = 0; r < RUNS; r++) samplesMs.push(await runOnce());
      results[gridSpec.key][method] = summarizeTiming(samplesMs, gridSpec.target_ms);
    }
  }

  client.releaseAll();
  await flushReleases();
  return results;
}

async function benchPlotFitsCase(bridgeCtx) {
  const { bridge, flushReleases } = bridgeCtx;
  const client = createEngineClient(bridge);
  const seriesOwners = Array.from({ length: 10 }, () => ({}));
  const targetId = crypto.randomUUID();
  let rev = 1;
  const spec = makePlotSeries(10, 5000, 24680);

  const runOnce = async () => {
    const t0 = performance.now();
    const req = plotFitsRequest('xy', spec);
    const snapshots = await Promise.all(req.tables.map((tbl) => buildTableSnapshot(tbl.columns)));
    const inputs = { settings: req.settings };
    for (let k = 0; k < snapshots.length; k++) {
      const tok = await client.ensureTable(seriesOwners[k], `plot_fits_${k}`, snapshots[k]);
      inputs[`series${k}`] = tok.meta;
      inputs[`series${k}_values`] = tok.values;
      inputs[`series${k}_valid`] = tok.valid;
    }
    const res = await client.run('plot.fits/1', {
      scope: 'project',
      target: targetId,
      revision: rev++,
      priority: 'interactive',
      inputs,
    });
    const decoded = decodePlotFitsResult(res, req.seriesMeta);
    const ms = performance.now() - t0;
    assert.equal(decoded.fits.length, 10);
    assert.ok(decoded.fits.every((f) => f && Number.isFinite(f.r2)));
    return ms;
  };

  await runOnce(); // warmup
  const samplesMs = [];
  for (let r = 0; r < RUNS; r++) samplesMs.push(await runOnce());

  client.releaseAll();
  await flushReleases();
  return summarizeTiming(samplesMs, 150);
}

function runJsTrainOnce(demo, featureLayers, featNames, colIndices) {
  const t0 = performance.now();
  const samples = buildSamples(demo.cores, {
    ...demo.settings,
    layers: featureLayers,
    intervals: demo.intervals,
  });
  const labels = labelSamples(samples, {
    intervals: demo.intervals,
    rules: demo.rules,
    useRules: true,
    features: featNames,
    axis: demo.settings.axis,
    cores: demo.cores,
    layer: 'events',
  });
  const nNum = demo.settings.features.length;
  const idx = labels.map((l, i) => (l.label ? i : -1)).filter((i) => i >= 0);
  const transform = fitSampleTransform(idx.map((i) => samples[i]), nNum, demo.settings.scaling);
  const X = idx.map((i) => transformSample(samples[i], colIndices, nNum, transform));
  const y = idx.map((i) => labels[i].label);
  const model = fitModel('rf', X, y, { trees: 100 }, 42);
  const view = samples.map((s) => ({
    core: s.core,
    x: s.x,
    f: colIndices.map((j) => s.f[j]),
    t: colIndices.map((j) => s.t[j]),
  }));
  const rescale = colIndices.map((j) => j < nNum);
  const cv = crossValidate(view, labels.map((l) => l.label), 'rf', { trees: 100 }, 42, {
    scored: (i) => labels[i].source !== 'rule',
    minProb: 0.5,
    rescale,
  });
  const preds = samples.map((s) => predictLabel(model, transformSample(s, colIndices, nNum, transform), 0.5));
  const ms = performance.now() - t0;
  assert.ok(cv && preds.length === samples.length);
  return ms;
}

async function benchTrainCase(demo, bridgeCtx) {
  const { bridge, flushReleases } = bridgeCtx;
  const { featureLayers, featNames, colIndices } = demoClassifierCols(demo);
  const client = createEngineClient(bridge);
  const classifiers = createEngineClassifiers({ client });

  // 7a + 7b: Engine median vs JS median + progress event cadence
  const runEngineOnce = async () => {
    const events = [];
    const t0 = performance.now();
    const res = await classifiers.trainTarget(
      {
        clfId: 'bench-train',
        targetLayerId: 'events',
        cores: demo.cores,
        settings: demo.settings,
        layers: demo.layers,
        intervals: demo.intervals,
        rules: demo.rules,
        colIndices,
        featNames,
        method: 'rf',
        params: { trees: 100 },
        seed: 42,
        minProb: 0.5,
        useRules: true,
      },
      {
        onProgress: (ev) => events.push({ t: performance.now(), ...ev }),
      },
    );
    const ms = performance.now() - t0;
    assert.ok(res.cv && res.preds.length > 0);
    const gaps = [];
    if (events.length) {
      gaps.push(events[0].t - t0);
      for (let i = 1; i < events.length; i++) gaps.push(events[i].t - events[i - 1].t);
      gaps.push(t0 + ms - events[events.length - 1].t);
    } else {
      gaps.push(ms);
    }
    return {
      ms,
      progressCount: events.length,
      maxGapMs: Math.max(...gaps),
      interEventMaxGapMs: events.length > 1 ? Math.max(...events.slice(1).map((e, i) => e.t - events[i].t)) : 0,
    };
  };

  // Warmup both
  runJsTrainOnce(demo, featureLayers, featNames, colIndices);
  await runEngineOnce();

  const jsSamples = [];
  const onSamples = [];
  const progressCounts = [];
  const maxGaps = [];
  const interEventGaps = [];
  for (let r = 0; r < RUNS; r++) {
    jsSamples.push(runJsTrainOnce(demo, featureLayers, featNames, colIndices));
    const on = await runEngineOnce();
    onSamples.push(on.ms);
    progressCounts.push(on.progressCount);
    maxGaps.push(on.maxGapMs);
    interEventGaps.push(on.interEventMaxGapMs);
  }

  const rawMedJs = median(jsSamples);
  const rawMedOn = median(onSamples);
  const limitMs = Math.max(1.5 * rawMedJs, rawMedJs + 2000);
  const minProgressCount = Math.min(...progressCounts);
  const maxProgressGapMs = Math.max(...maxGaps);

  const trainTiming = {
    samples_on_ms: onSamples.map((v) => round(v, 2)),
    samples_js_ms: jsSamples.map((v) => round(v, 2)),
    median_on_ms: round(rawMedOn, 2),
    median_js_ms: round(rawMedJs, 2),
    p95_on_ms: round(nearestRank(onSamples, 0.95), 2),
    p95_js_ms: round(nearestRank(jsSamples, 0.95), 2),
    target_ms: round(limitMs, 2),
    pass: rawMedOn <= limitMs,
  };

  const progress = {
    counts: progressCounts,
    min_progress_count: minProgressCount,
    max_gap_per_run_ms: maxGaps.map((v) => round(v, 2)),
    inter_event_max_gap_ms: round(Math.max(...interEventGaps), 2),
    max_progress_gap_ms: round(maxProgressGapMs, 2),
    target_ms: 1000,
    pass: minProgressCount >= 1 && maxProgressGapMs <= 1000,
  };

  // 7c: Cancellation latency on heavier RF train
  const heavy = makeHeavyTrainProject({ numCores: 12, numRows: 300, numVars: 10, seed: 98765 });
  const heavyCols = Array.from({ length: 10 }, (_, i) => i);
  const runCancelOnce = async () => {
    const ac = new AbortController();
    let tAbort = null;
    let firstSeen = false;
    const job = classifiers.trainTarget(
      {
        clfId: 'bench-cancel',
        targetLayerId: 'events',
        cores: heavy.cores,
        settings: heavy.settings,
        layers: heavy.layers,
        intervals: heavy.intervals,
        rules: heavy.rules,
        colIndices: heavyCols,
        featNames: heavy.settings.features,
        method: 'rf',
        params: { trees: 200, maxDepth: 8 },
        seed: 42,
        minProb: 0.5,
        useRules: false,
      },
      {
        signal: ac.signal,
        onProgress: () => {
          if (!firstSeen) {
            firstSeen = true;
            tAbort = performance.now();
            ac.abort();
          }
        },
      },
    );
    let aborted = false;
    try {
      await job;
    } catch (err) {
      if (err?.name === 'AbortError') aborted = true;
      else throw err;
    }
    const ackMs = tAbort === null ? null : performance.now() - tAbort;
    assert.ok(aborted && firstSeen && ackMs !== null, 'heavy train must emit progress and abort with AbortError');
    return ackMs;
  };

  const cancelAckMs = await runCancelOnce();
  const cancel = {
    cancel_ack_ms: round(cancelAckMs, 2),
    target_ms: 250,
    pass: cancelAckMs <= 250,
  };

  // 7d: Concurrency (Y10): interactive multiproxy.samples/1 while heavy multiproxy.train/1 runs in batch lane
  const samplesClient = createEngineClient(bridge);
  const ivOwner = {};
  const samplesTargetId = crypto.randomUUID();
  let samplesRev = 1;
  await runSamplesRequest(samplesClient, samplesTargetId, samplesRev++, demo, ivOwner); // warm samples client

  let batchStartedResolve;
  const batchStarted = new Promise((resolve) => { batchStartedResolve = resolve; });
  let batchFinished = false;
  const batchPromise = classifiers.trainTarget(
    {
      clfId: 'bench-concurrent',
      targetLayerId: 'events',
      cores: heavy.cores,
      settings: heavy.settings,
      layers: heavy.layers,
      intervals: heavy.intervals,
      rules: heavy.rules,
      colIndices: heavyCols,
      featNames: heavy.settings.features,
      method: 'rf',
      params: { trees: 200, maxDepth: 8 },
      seed: 42,
      minProb: 0.5,
      useRules: false,
    },
    {
      onProgress: () => { batchStartedResolve?.(); },
    },
  ).then((r) => { batchFinished = true; return r; });

  await batchStarted;
  const concurrentSamplesMs = [];
  for (let r = 0; r < RUNS; r++) {
    const t0 = performance.now();
    const out = await runSamplesRequest(samplesClient, samplesTargetId, samplesRev++, demo, ivOwner);
    concurrentSamplesMs.push(performance.now() - t0);
    assert.ok(out.samples.length > 0);
  }
  const batchFinishedDuringSamples = batchFinished;
  const batchResult = await batchPromise;
  assert.ok(batchResult.cv && batchResult.preds.length > 0);

  const concurrency = {
    ...summarizeTiming(concurrentSamplesMs, 300),
    concurrent_samples_p95_ms: round(nearestRank(concurrentSamplesMs, 0.95), 2),
    batch_completed_before_samples_finished: batchFinishedDuringSamples,
  };

  samplesClient.releaseAll();
  classifiers.releaseAll();
  client.releaseAll();
  await flushReleases();

  return { trainTiming, progress, cancel, concurrency };
}

// ---- Main -----------------------------------------------------------------------------------------------------------

async function main() {
  const started = new Date().toISOString();
  const pkg = JSON.parse(fs.readFileSync(path.join(root, 'desktop', 'package.json'), 'utf8'));
  const manifest = JSON.parse(fs.readFileSync(path.join(root, 'desktop', 'runtime', 'win32-x64', 'manifest.json'), 'utf8'));
  const commit = execFileSync('git', ['rev-parse', '--short', 'HEAD'], { cwd: root, encoding: 'utf8' }).trim();

  const sampler = startSampler(process.pid, 25);
  await sampler.ready();

  const service = createEngineService({
    enabled: true,
    packaged: true,
    sourceDirectory: path.join(root, 'desktop', 'python'),
    runtimeDirectory: path.join(root, 'desktop', 'runtime'),
    lockPath: path.join(root, 'desktop', 'runtime-lock.json'),
    version: pkg.version,
  });

  let report;
  try {
    await service.start();
    const status = service.status();
    assert.equal(status.state, 'ready', `engine failed to start: ${JSON.stringify(status)}`);
    assert.equal(status.runtime, 'bundled-verified', `unexpected runtime: ${status.runtime}`);

    const bridgeCtx = createNodeBridge(service);
    const demo = loadDemoProject();
    const synthetic = makeSyntheticSamplesProject({ numCores: 20, numRows: 1000, numVars: 10 });

    console.log('Running W7 Case 1: multiproxy.samples/1 (demo)...');
    const demoSamples = await benchSamplesCase('demo', demo, bridgeCtx);

    console.log('Running W7 Case 2: multiproxy.samples/1 (20x1000x10)...');
    const synSamples = await benchSamplesCase('synthetic_20x1000x10', synthetic, bridgeCtx);

    console.log('Running W7 Case 3: multiproxy.labels/1 (demo)...');
    const demoLabels = await benchLabelsCase(demo, bridgeCtx);

    console.log('Running W7 Case 4: multiproxy.predict/1 (demo RF 100 trees)...');
    const demoPredict = await benchPredictCase(demo, bridgeCtx);

    console.log('Running W7 Case 5: multiproxy.map_grid/1 (128 pts, 7 methods, 90x90 & 400x400)...');
    const mapGrid = await benchMapGridCase(bridgeCtx);

    console.log('Running W7 Case 6: plot.fits/1 (10x5000, poly deg 6)...');
    const plotFits = await benchPlotFitsCase(bridgeCtx);

    console.log('Running W7 Case 7: multiproxy.train/1 (demo RF 100 trees LOCO vs JS, cadence, cancel, Y10)...');
    const train = await benchTrainCase(demo, bridgeCtx);

    bridgeCtx.releasePage();
    await bridgeCtx.flushReleases();
    await service.stop();
    await sampler.stop();

    const memory = sampler.summary();
    const finished = new Date().toISOString();

    const map90Pass = Object.values(mapGrid['90x90']).every((v) => v.pass);
    const map400Pass = Object.values(mapGrid['400x400']).every((v) => v.pass);
    const allPass = [
      ...Object.values(demoSamples).map((v) => v.pass),
      ...Object.values(synSamples).map((v) => v.pass),
      demoLabels.pass,
      demoPredict.pass,
      map90Pass,
      map400Pass,
      plotFits.pass,
      train.trainTiming.pass,
      train.progress.pass,
      train.cancel.pass,
      train.concurrency.pass,
    ].every(Boolean);

    report = {
      card: 'M8.5.13',
      runs: RUNS,
      host: {
        os: `${process.platform} ${os.release()} (${process.arch})`,
        cpu: os.cpus()[0]?.model?.trim() || 'unknown',
        logical_cpus: os.cpus().length,
        memory_gib: round(os.totalmem() / 1024 ** 3, 2),
        node: process.version,
        runtime: {
          mode: status.runtime,
          python_version: manifest.python_version,
          application_version: manifest.application_version,
          packages: manifest.packages,
        },
        commit,
        started,
        finished,
      },
      memory,
      results: {
        samples_demo: demoSamples,
        samples_synthetic_20x1000x10: synSamples,
        labels_demo: demoLabels,
        predict_demo_rf100: demoPredict,
        map_grid_128pts: mapGrid,
        plot_fits_10x5000_deg6: plotFits,
        train_demo_rf100_loco: train.trainTiming,
        train_progress_cadence: train.progress,
        train_cancel_latency: train.cancel,
        train_concurrent_samples_y10: train.concurrency,
      },
      verdicts: {
        samples_demo_pass: Object.values(demoSamples).every((v) => v.pass),
        samples_synthetic_pass: Object.values(synSamples).every((v) => v.pass),
        labels_demo_pass: demoLabels.pass,
        predict_demo_pass: demoPredict.pass,
        map_grid_90x90_pass: map90Pass,
        map_grid_400x400_pass: map400Pass,
        plot_fits_pass: plotFits.pass,
        train_vs_js_pass: train.trainTiming.pass,
        train_progress_pass: train.progress.pass,
        train_cancel_pass: train.cancel.pass,
        train_concurrency_y10_pass: train.concurrency.pass,
        all_pass: allPass,
        not_measured: [
          'macOS and Linux (verified via GitHub CI)',
          'clean Windows machine',
          'cold cache after reboot',
          'saturated CPU',
        ],
      },
    };
  } finally {
    await service.stop().catch(() => {});
    await sampler.stop().catch(() => {});
  }

  if (OUT) {
    const outPath = path.resolve(OUT);
    fs.mkdirSync(path.dirname(outPath), { recursive: true });
    fs.writeFileSync(outPath, JSON.stringify(report, null, 2) + '\n', 'utf8');
    console.log(`\nReport written to ${OUT}`);
  }

  // Print crisp summary table
  const rows = [];
  for (const [sc, v] of Object.entries(report.results.samples_demo)) {
    rows.push({ case: `samples/1 demo (${sc})`, median: `${v.median_ms} ms`, p95: `${v.p95_ms} ms`, target: `<= ${v.target_ms} ms`, pass: v.pass ? 'PASS' : 'FAIL' });
  }
  for (const [sc, v] of Object.entries(report.results.samples_synthetic_20x1000x10)) {
    rows.push({ case: `samples/1 20x1000x10 (${sc})`, median: `${v.median_ms} ms`, p95: `${v.p95_ms} ms`, target: `<= ${v.target_ms} ms`, pass: v.pass ? 'PASS' : 'FAIL' });
  }
  rows.push({ case: 'labels/1 demo (rule)', median: `${report.results.labels_demo.median_ms} ms`, p95: `${report.results.labels_demo.p95_ms} ms`, target: `<= ${report.results.labels_demo.target_ms} ms`, pass: report.results.labels_demo.pass ? 'PASS' : 'FAIL' });
  rows.push({ case: 'predict/1 demo (RF 100)', median: `${report.results.predict_demo_rf100.median_ms} ms`, p95: `${report.results.predict_demo_rf100.p95_ms} ms`, target: `<= ${report.results.predict_demo_rf100.target_ms} ms`, pass: report.results.predict_demo_rf100.pass ? 'PASS' : 'FAIL' });
  for (const gridKey of ['90x90', '400x400']) {
    for (const [m, v] of Object.entries(report.results.map_grid_128pts[gridKey])) {
      rows.push({ case: `map_grid/1 ${gridKey} (${m})`, median: `${v.median_ms} ms`, p95: `${v.p95_ms} ms`, target: `<= ${v.target_ms} ms`, pass: v.pass ? 'PASS' : 'FAIL' });
    }
  }
  rows.push({ case: 'plot.fits/1 (10x5000 deg 6)', median: `${report.results.plot_fits_10x5000_deg6.median_ms} ms`, p95: `${report.results.plot_fits_10x5000_deg6.p95_ms} ms`, target: `<= ${report.results.plot_fits_10x5000_deg6.target_ms} ms`, pass: report.results.plot_fits_10x5000_deg6.pass ? 'PASS' : 'FAIL' });
  rows.push({ case: 'train/1 demo RF100 vs JS', median: `${report.results.train_demo_rf100_loco.median_on_ms} ms (JS ${report.results.train_demo_rf100_loco.median_js_ms})`, p95: `${report.results.train_demo_rf100_loco.p95_on_ms} ms`, target: `<= ${report.results.train_demo_rf100_loco.target_ms} ms`, pass: report.results.train_demo_rf100_loco.pass ? 'PASS' : 'FAIL' });
  rows.push({ case: 'train/1 progress cadence', median: `min=${report.results.train_progress_cadence.min_progress_count} ev`, p95: `gap=${report.results.train_progress_cadence.max_progress_gap_ms} ms`, target: `<= 1000 ms`, pass: report.results.train_progress_cadence.pass ? 'PASS' : 'FAIL' });
  rows.push({ case: 'train/1 cancel latency', median: `${report.results.train_cancel_latency.cancel_ack_ms} ms`, p95: `${report.results.train_cancel_latency.cancel_ack_ms} ms`, target: `<= 250 ms`, pass: report.results.train_cancel_latency.pass ? 'PASS' : 'FAIL' });
  rows.push({ case: 'samples/1 concurrent (Y10)', median: `${report.results.train_concurrent_samples_y10.median_ms} ms`, p95: `${report.results.train_concurrent_samples_y10.p95_ms} ms`, target: `<= 300 ms`, pass: report.results.train_concurrent_samples_y10.pass ? 'PASS' : 'FAIL' });

  console.table(rows);
  console.log(`Memory: peak=${report.memory.peak_mib} MiB, median=${report.memory.median_mib} MiB, samples=${report.memory.samples_count}, interval=${report.memory.achieved_interval_ms} ms`);
  console.log(`Overall all_pass: ${report.verdicts.all_pass}`);
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
