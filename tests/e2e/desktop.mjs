// V0.48: actual Electron, app://, worker, preload IPC and save-on-close across process restarts.
// Needs desktop/npm ci + prepare-web and puppeteer-core at the repository root.
import assert from 'node:assert/strict';
import { execFileSync, spawn } from 'node:child_process';
import { mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import { requireFresh } from './preflight.mjs';
import { verifyInterruptedSaves } from './interrupted-saves.mjs';
import { startDesktopDiagnosticCheck, crashDesktopDiagnosticCheck, finishDesktopDiagnosticCheck } from './desktop-diagnostics.mjs';
const { default: puppeteer } = await import(process.env.PUPPETEER_MODULE || 'puppeteer-core');
const root = fileURLToPath(new URL('../../', import.meta.url));
requireFresh(root);                                   // card M8.4.23: an old program copy or engine runtime stops the test here
const requireDesktop = createRequire(path.join(root, 'desktop/package.json'));
const executable = requireDesktop('electron');
const profile = mkdtempSync(path.join(tmpdir(), 'sedcoretool-desktop-test-'));
const errors = [];
const signature = () => window.ichantool.S.sections.map((s) => `${s.objects.size}:${s.labels.reduce((a, v) => a + !!v, 0)}`).join(',');

async function start() {
  const env = { ...process.env, SEDCORETOOL_TEST_PROFILE: profile };
  delete env.ELECTRON_RUN_AS_NODE;
  const child = spawn(executable, [path.join(root, 'tests/e2e/desktop-bootstrap.cjs'), '--headless', '--no-sandbox', '--remote-debugging-port=0'], { env, windowsHide: true, stdio: ['ignore', 'pipe', 'pipe'] });
  let log = '';
  const exited = new Promise((resolve) => child.once('exit', resolve));
  const endpoint = await new Promise((resolve, reject) => {
    const timeout = setTimeout(() => reject(new Error('Electron startup timed out: ' + log.slice(-1500))), 60000);
    child.once('error', reject);
    child.once('exit', (code) => { clearTimeout(timeout); reject(new Error(`Electron exited (${code}): ${log.slice(-1500)}`)); });
    child.stderr.on('data', (bytes) => {
      log += bytes;
      const hit = log.match(/DevTools listening on (ws:\/\/[^\s]+)/);
      if (hit) { clearTimeout(timeout); resolve(hit[1]); }
    });
    child.stdout.on('data', (bytes) => { log += bytes; });
  }).catch((error) => { child.kill(); throw error; });
  const browser = await puppeteer.connect({ browserWSEndpoint: endpoint, defaultViewport: null });
  const target = await browser.waitForTarget((t) => t.url().startsWith('app://corantool/app/index.html'), { timeout: 60000 });
  const page = await target.page();
  page.on('pageerror', (e) => errors.push(e.message));
  page.on('dialog', (dialog) => dialog.accept().catch((e) => {
    // Electron may finish its deferred save and close before CDP can accept beforeunload.
    if (dialog.type() !== 'beforeunload') errors.push(e.message);
  }));
  await page.waitForFunction(() => !!window.ichantool, { timeout: 60000 });
  return { child, exited, browser, page };
}

async function close(run) {
  // Close the real BrowserWindow. beforeunload must finish pending saves before the process exits.
  await run.page.close({ runBeforeUnload: true });
  let timer;
  try {
    const code = await Promise.race([run.exited, new Promise((_, reject) => { timer = setTimeout(() => reject(new Error('Electron did not finish saving and close')), 30000); })]);
    assert.equal(code, 0, 'Electron exit code');
  } finally { clearTimeout(timer); run.browser.disconnect(); }
}

const BRIDGE_OPERATIONS = ['analyzeSection', 'appendBuffer', 'beginBuffer', 'cancel', 'commitBuffer', 'deriveBuffer', 'onProgress', 'readBuffer', 'release', 'restart', 'runMethod', 'status'];   // plus the boolean `enabled`
const fixture = JSON.parse(readFileSync(new URL('../fixtures/section-intervals/basic-four-intervals.json', import.meta.url), 'utf8'));

/** Runs in the page: uploads a reference fixture through window.corantoolDesktop.engine, analyses it and reads one result column. */
async function bridgeRoundTrip(fixture) {
  const engine = window.corantoolDesktop.engine, outcome = { operations: Object.keys(engine).filter((key) => typeof engine[key] === 'function').sort(), enabled: engine.enabled };
  const sha = async (bytes) => [...new Uint8Array(await crypto.subtle.digest('SHA-256', bytes))].map((b) => b.toString(16).padStart(2, '0')).join('');
  const expand = (buffer) => (buffer.runs ? buffer.runs.flatMap(([value, count]) => Array(count).fill(value)) : buffer.data);
  const TYPES = { u8: Uint8Array, i32le: Int32Array, u32le: Uint32Array };
  const put = async (bytes, dtype, shape) => {
    const begun = await engine.beginBuffer({ dtype, shape, byte_length: bytes.length, sha256: await sha(bytes) });
    if (begun.error) { outcome.begin = begun; return null; }
    for (let offset = 0; offset < bytes.length; offset += 500) {
      const reply = await engine.appendBuffer(begun.token, offset, bytes.slice(offset, offset + 500));
      if (reply.error) throw new Error('append: ' + JSON.stringify(reply));
    }
    const done = await engine.commitBuffer(begun.token);
    if (done.error) throw new Error('commit: ' + JSON.stringify(done));
    return begun.token;
  };
  const raw = fixture.inputs, tokens = {};
  for (const name of ['labels', 'exclude', 'stack_offsets']) {
    tokens[name] = await put(new Uint8Array(TYPES[raw[name].dtype].from(expand(raw[name])).buffer), raw[name].dtype, raw[name].shape);
    if (tokens[name] === null) return outcome;
  }
  if (raw.stack_members) tokens.stack_members = await put(new Uint8Array(Uint32Array.from(expand(raw.stack_members)).buffer), 'u32le', raw.stack_members.shape);
  let settingsHash;
  for (const name of ['objects', 'classes', 'settings', 'age_model', 'manual_indices']) {
    const bytes = new TextEncoder().encode(JSON.stringify(raw[name]));
    tokens[name] = await put(bytes, 'utf8json', [bytes.length]);
    if (name === 'settings') settingsHash = await sha(bytes);
  }
  const result = await engine.analyzeSection({ requestKey: crypto.randomUUID(), method: 'section.intervals/1', project: crypto.randomUUID(), section: crypto.randomUUID(),
    revision: 1, settings_hash: settingsHash, inputs: tokens });
  if (result.error) throw new Error('analyze: ' + JSON.stringify(result));
  outcome.dimensions = result.dimensions;
  // One packed buffer holds every column; row_start is the first (offset 0 of the layout) of 4-byte items.
  const column = result.outputs.result, part = result.layout.row_start, read = await engine.readBuffer(column.token, 0, column.byte_length);
  outcome.rowStart = Array.from(new Uint32Array(read.bytes.buffer.slice(read.bytes.byteOffset + part.offset, read.bytes.byteOffset + part.offset + part.byte_length)));
  await engine.release([column.token, ...Object.values(tokens)]);
  outcome.afterRelease = await engine.readBuffer(column.token, 0, 1);
  outcome.forged = await engine.readBuffer(crypto.randomUUID(), 0, 1);
  return outcome;
}

/** Runs in the page: brings every section up to date and compares its bins with the JavaScript reference (exact for counts, indices and nulls, 1e-9 for floats). */
async function compareWithReference() {
  const I = window.ichantool;
  await I.analyzeSections(I.S.sections);
  const outcome = { sections: I.S.sections.length, states: I.S.sections.map((s) => s.analysis?.state ?? null), bins: 0, mismatches: [] };
  I.S.sections.forEach((s, i) => {
    const reference = I.referenceBins(s);
    if (reference.length !== s.bins.length) { outcome.mismatches.push(`section ${i}: ${s.bins.length} bins, expected ${reference.length}`); return; }
    reference.forEach((expected, j) => {
      outcome.bins++;
      const actual = s.bins[j], keys = new Set([...Object.keys(expected), ...Object.keys(actual)]);
      for (const key of keys) {
        const a = actual[key], e = expected[key], close = (x, y) => (typeof x === 'number' && typeof y === 'number' ? Math.abs(x - y) <= 1e-9 : x === y);
        const same = Array.isArray(e) ? Array.isArray(a) && a.length === e.length && e.every((value, k) => close(a[k], value)) : close(a, e);
        if (!same) outcome.mismatches.push(`section ${i} bin ${j} ${key}: ${JSON.stringify(a)} vs ${JSON.stringify(e)}`);
      }
    });
  });
  return outcome;
}

/**
 * Runs in the page (card M8.5.8a): adds `count` generated cores (depth-only imported data and an age model each; nothing is read from a
 * file), refreshes them back to back as opening a project does, waits for their ages and compares each with the JavaScript reference
 * (1e-9, missing values exact). The generated cores are removed again so that the rest of the test sees the example project unchanged.
 */
async function manyCoreAges(count) {
  const I = window.ichantool, { makeCore } = await import('app://corantool/app/js/app.js');
  const cores = [];
  for (let k = 0; k < count; k++) {
    const depth = Array.from({ length: 40 }, (_, i) => k * 0.01 + i * 0.25);                  // 0 to about 10 m; the model ends at 8 m
    const core = makeCore({ name: `M8.5.8a ${k}`, units: 'm', imp: { depth, age: depth.map(() => null), proxies: {} },
      age: { text: `0,${k}\n4,${100 + k}\n8,${250 + 2 * k}`, units: 'ka' } });
    I.S.cores.push(core); cores.push(core);
  }
  try {
    for (const core of cores) I.refreshCoreData(core);
    await I.settleCoreAges(cores);
    const states = {}, mismatches = [];
    cores.forEach((core, k) => {
      const a = core.ageAnalysis, key = a ? (a.state === 'error' ? `error ${a.code}` : a.state) : 'none';
      states[key] = (states[key] || 0) + 1;
      const actual = core.age, expected = I.referenceCoreAges(core);
      if (!Array.isArray(actual) || !Array.isArray(expected) || actual.length !== expected.length) { mismatches.push(`core ${k}: length ${actual?.length} vs ${expected?.length}`); return; }
      for (let i = 0; i < actual.length; i++) {
        const x = actual[i], e = expected[i];
        if ((x == null) !== (e == null) || (x != null && Math.abs(x - e) > 1e-9)) mismatches.push(`core ${k} row ${i}: ${x} vs ${e}`);
      }
    });
    return { states, missing: cores.reduce((n, c) => n + (c.age || []).filter((v) => v == null).length, 0), mismatches: mismatches.slice(0, 10) };
  } finally {
    I.S.cores.splice(I.S.cores.indexOf(cores[0]), count);
  }
}

/** Card M8.5.8m: a generated Bacon age-depth table (`*_ages.txt` layout; depth in cm, ages in cal yr BP), nothing read from a file. */
const generatedBacon = () => 'depth min max median mean\n' + Array.from({ length: 41 }, (_, i) => {
  const median = 120 + i * 37.123456789;
  return [i * 2.5, (median - 50 - i * 0.731).toFixed(4), (median + 60 + i * 0.917).toFixed(4), median.toFixed(6), (median + 3.3333).toFixed(5)].join(' ');
}).join('\n') + '\n';

/**
 * Runs in the page (card M8.5.8m): the age box of the open core next to the text JavaScript writes for its stored Bacon table
 * (`agemodel.js::baconAgeText` with the same labels), once the engine work of the core has settled.
 */
async function baconBoxState(name) {
  const I = window.ichantool, core = I.S.cores.find((c) => c.id === I.S.curCore);
  const [{ baconAgeText }, { t }, { AGE_YEARS }] = await Promise.all([import('app://corantool/app/js/agemodel.js'), import('app://corantool/app/js/i18n.js'), import('app://corantool/app/js/core.js')]);
  await I.settleCoreAges([core]);
  const units = I.S.sections[0]?.units || core.units || 'cm', a = document.getElementById('ageUnits').value, center = I.S.age.center || 'median';
  const want = baconAgeText(I.S.age.bacon, { center, depthUnit: units, ageDiv: AGE_YEARS[a] || 1000 },
    { head: t('age.baconHead', { f: name, c: t('age.c.' + center), u: units, a }), cols: t('age.cols') });
  return { box: document.getElementById('ageText').value, kept: core.ageModel.text, want: want?.text ?? null, center, state: core.ageModelAnalysis?.state ?? null };
}

/** Runs in the page (card M8.5.8m): the open core's row ages, once its sections are analysed, against the JavaScript merge with the model
 * parsed in JavaScript (1e-9). */
async function coreAgesAgainstJavaScript() {
  const I = window.ichantool, core = I.S.cores.find((c) => c.id === I.S.curCore), { parseAgeModel } = await import('app://corantool/app/js/core.js');
  await I.analyzeSections(I.S.sections);
  I.refreshCoreData(core);
  await I.settleCoreAges([core]);
  const expected = I.referenceCoreAges({ ...core, ageModel: { ...core.ageModel, model: parseAgeModel(core.ageModel.text) } }), actual = core.age, mismatches = [];
  if (!Array.isArray(actual) || !Array.isArray(expected) || actual.length !== expected.length) mismatches.push(`length ${actual?.length} vs ${expected?.length}`);
  else actual.forEach((x, i) => { const e = expected[i]; if ((x == null) !== (e == null) || (x != null && Math.abs(x - e) > 1e-9)) mismatches.push(`row ${i}: ${x} vs ${e}`); });
  return { rows: actual?.length ?? 0, present: (actual || []).filter((v) => v != null).length, text: core.ageModel.text, model: !!core.ageModel.model, mismatches: mismatches.slice(0, 10) };
}

let run;
try {
  run = await start();
  const p = run.page;
  if (process.env.SEDCORETOOL_ENGINE_EXPERIMENT === '1') {
    await p.waitForFunction(async () => ['ready', 'unavailable'].includes((await window.corantoolDesktop.engine.status()).state))
      .catch(async () => { throw new Error('Engine startup did not settle: ' + JSON.stringify(await p.evaluate(() => window.corantoolDesktop.engine.status()))); });
    const engine = await p.evaluate(() => window.corantoolDesktop.engine.status());
    assert.equal(engine.state, 'ready', 'experimental engine must start from the selected runtime');
    assert.equal(engine.protocol, 1);
    assert.deepEqual(engine.methods, ['buffer.digest/1', 'section.intervals/1', 'core.ages/1', 'core.depths/1', 'core.age_model/1', 'core.bacon/1', 'core.columns/1', 'multiproxy.samples/1', 'multiproxy.labels/1', 'multiproxy.train/1', 'multiproxy.core_test/1', 'multiproxy.predict/1', 'multiproxy.map_grid/1', 'plot.fits/1'], 'the engine advertises its diagnostic and scientific methods');
    assert.equal(engine.runtime, process.env.SEDCORETOOL_ENGINE_PYTHON ? 'unverified-development' : 'bundled-verified');
    const outcome = await p.evaluate(bridgeRoundTrip, fixture);
    assert.deepEqual(outcome.operations, BRIDGE_OPERATIONS, 'the page sees exactly the documented engine bridge');
    assert.deepEqual(outcome.dimensions, fixture.expected.dimensions, 'a real analysis ran through the preload bridge');
    assert.deepEqual(outcome.rowStart, fixture.expected.columns.row_start.data);
    assert.deepEqual(outcome.afterRelease, { error: { code: 'INVALID_BUFFER', field: 'token' } }, 'released tokens are gone');
    assert.deepEqual(outcome.forged, { error: { code: 'INVALID_BUFFER', field: 'token' } }, 'a guessed token is refused');
  } else {
    assert.equal((await p.evaluate(() => window.corantoolDesktop.engine.status())).state, 'disabled');
    const outcome = await p.evaluate(bridgeRoundTrip, fixture);
    assert.deepEqual(outcome.operations, BRIDGE_OPERATIONS);
    assert.deepEqual(outcome.begin, { error: { code: 'ENGINE_UNAVAILABLE' } }, 'with the experiment off the bridge reports the engine as unavailable');
  }
  const desktop = await p.evaluate(async () => ({
    origin: location.origin,
    trainer: await window.corantoolDesktop.trainer.status(),
    ort: (await fetch('vendor/ort/ort.wasm.min.js')).ok,
    csp: !!document.querySelector('meta[http-equiv="Content-Security-Policy"]'),
    rejected: await Promise.all([
      'app://corantool/..%2fweb-sibling/secret.txt',
      'app://corantool/..%5cweb-sibling%5csecret.txt',
      'app://corantool/..%2fmain.js',
      'app://corantool/C:%5cWindows%5cwin.ini',
      'app://corantool/%E0%A4%A',
    ].map(async (u) => (await fetch(u)).status)),
  }));
  assert.equal(desktop.origin, 'app://corantool');
  assert.ok(!desktop.trainer.busy, 'trainer is idle');
  assert.ok(desktop.ort, 'bundled ONNX runtime');
  assert.ok(desktop.csp, 'CSP present');
  assert.deepEqual(desktop.rejected, [403, 403, 403, 403, 403], 'desktop protocol rejects outside and malformed paths');
  // Card M8.4.34: no script from a remote origin (the page's own policy names two CDNs for the browser build; the desktop adds one that does not), no
  // navigation outside the app origin, and links that are not web or mail addresses open nothing.
  const violation = await p.evaluate(() => new Promise((resolve) => {
    document.addEventListener('securitypolicyviolation', (event) => resolve({ directive: event.effectiveDirective, uri: event.blockedURI }), { once: true });
    const el = document.createElement('script'); el.src = 'https://cdn.jsdelivr.net/npm/is-odd@3.0.1/index.js'; document.head.append(el);
    setTimeout(() => resolve(null), 10000);
  }));
  assert.ok(violation && /^script-src/.test(violation.directive) && violation.uri.startsWith('https://cdn.jsdelivr.net/'), 'a script from a CDN is blocked by the desktop policy: ' + JSON.stringify(violation));
  const windowsBefore = run.browser.targets().filter((x) => x.type() === 'page').length;
  await p.evaluate(() => { window.open('file:///C:/Windows/win.ini'); window.open('javascript:window.__injected = 1'); window.open('data:text/html,<p>x</p>'); window.open('app://other/app/index.html'); });
  await p.evaluate(() => { try { location.href = 'https://example.org/'; } catch { /* refused */ } });
  await new Promise((r) => setTimeout(r, 1500));
  assert.equal(await p.evaluate(() => location.origin), 'app://corantool', 'the page did not navigate away');
  assert.equal(await p.evaluate(() => window.__injected ?? null), null, 'a javascript: link ran nothing');
  assert.equal(run.browser.targets().filter((x) => x.type() === 'page').length, windowsBefore, 'no window opened for file:, javascript:, data: or another app host');
  console.log('Desktop hardening: remote script blocked, navigation away refused, file/javascript/data links open nothing.');
  // Card Q14: the top bar keeps its height when its hidden buttons and a long save state appear (on GitHub a "Retry save" button made a mode
  // button wrap onto two lines, and the image under the pointer moved by 19 rows while a stroke was drawn).
  for (const [width, height] of [[1600, 1000], [1200, 800]]) {
    await p.setViewport({ width, height });
    for (let language = 0; language < 2; language++) {
      const heights = await p.evaluate(async () => {
        const header = document.querySelector('header.top'), ids = ['saveRetry', 'diagIndicator', 'bkReactivateTop'], state = document.getElementById('saveState');
        const measure = () => header.getBoundingClientRect().height, before = measure(), text = state.textContent;
        for (const id of ids) document.getElementById(id).hidden = false;
        state.textContent = 'W'.repeat(60);
        await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
        const crowded = measure();
        for (const id of ids) document.getElementById(id).hidden = true;
        state.textContent = text;
        return { before, crowded, language: document.documentElement.lang };
      });
      assert.equal(heights.crowded, heights.before, `the top bar keeps its height at ${width} px with every button shown: ${JSON.stringify(heights)}`);
      await p.click('#langBtn');
    }
  }
  await p.setViewport(null);
  console.log('Top bar: same height with every hidden button and a long save state, 1600 and 1200 px, both languages.');
  let backupWindow = 0;
  const backupBrowser = { newPage: async () => {
    const url = `app://corantool/app/index.html?backup-test=${++backupWindow}`;
    await p.evaluate((url) => { window.open(url, '_blank'); }, url);
    const target = await run.browser.waitForTarget((target) => target.url() === url);
    const page = await target.page();
    await page.waitForFunction(() => document.readyState === 'complete' && window.ichantool);
    await page.evaluate(() => window.ichantool.ready);
    return page;
  } };
  // These native windows already navigated; a second navigation invokes Electron's close-on-unload guard.
  await verifyInterruptedSaves(backupBrowser, 'app://corantool/app/index.html', { navigate: false });
  await startDesktopDiagnosticCheck(p, profile);
  // Optional real-model/network checks use a local pinned ONNX file and a fixed public map extent.
  // CI remains independent of external services and a large model download.
  if (process.env.SEDCORETOOL_VISION_MODEL) {
    await p.addScriptTag({ url: 'app://corantool/app/vendor/ort/ort.wasm.min.js' });
    await p.evaluate(() => { const input = document.createElement('input'); input.type = 'file'; input.id = 'smokeModel'; document.body.append(input); });
    await (await p.$('#smokeModel')).uploadFile(process.env.SEDCORETOOL_VISION_MODEL);
    const vision = await p.evaluate(async () => {
      const m = await import('app://corantool/app/js/vision.js');
      const bytes = await document.getElementById('smokeModel').files[0].arrayBuffer();
      const sha = Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', bytes)), (v) => v.toString(16).padStart(2, '0')).join('');
      if (sha !== m.VISION_MODEL.sha256) throw new Error('DINOv2 SHA-256 mismatch');
      window.ort.env.wasm.wasmPaths = 'app://corantool/app/vendor/ort/'; window.ort.env.wasm.numThreads = 1;
      const session = await window.ort.InferenceSession.create(bytes, { executionProviders: ['wasm'] });
      const rgba = new Uint8ClampedArray(32 * 32 * 4);
      for (let i = 0; i < rgba.length; i++) rgba[i] = i % 4 === 3 ? 255 : (i * 17) % 256;
      const input = m.traceInput(rgba, 32, 32, m.traceWindow([3, 4, 25, 27]));
      const output = await session.run({ [session.inputNames[0]]: new window.ort.Tensor('float32', input, [1, 3, 224, 224]) });
      const embedding = m.pickEmbedding(output, session.outputNames);
      await session.release();
      return { sha, dim: embedding.length, finite: embedding.every(Number.isFinite), norm: Math.hypot(...embedding) };
    });
    assert.equal(vision.dim, 384); assert.ok(vision.finite); assert.ok(Math.abs(vision.norm - 1) < 0.001);
    console.log('DINOv2 real-model smoke ok:', JSON.stringify(vision));
  }
  if (process.env.SEDCORETOOL_NETWORK_SMOKE === '1') {
    const maps = await p.evaluate(async () => {
      const services = ['World_Imagery', 'World_Topo_Map', 'World_Shaded_Relief', 'World_Physical_Map', 'World_Street_Map', 'Ocean/World_Ocean_Base'];
      return Promise.all(services.map(async (service) => {
        const url = `https://server.arcgisonline.com/ArcGIS/rest/services/${service}/MapServer/export?bbox=0,35,5,40&bboxSR=4326&imageSR=4326&size=256,256&format=jpg&f=image`;
        const response = await fetch(url); if (!response.ok) throw new Error(service + ': HTTP ' + response.status);
        const image = await createImageBitmap(await response.blob());
        return { service, width: image.width, height: image.height };
      }));
    });
    for (const map of maps) { assert.equal(map.width, 256); assert.equal(map.height, 256); }
    console.log('Esri network smoke ok:', JSON.stringify(maps));
  }
  await p.evaluate(() => document.getElementById('openTest').click());
  await p.waitForFunction(() => window.ichantool.S.sections.length === 6 && window.ichantool.S.sections.every((s) => s.objects.size > 0), { timeout: 90000 });
  await p.waitForFunction(() => document.getElementById('saveState').dataset.state === 'saved', { timeout: 30000 });
  const before = await p.evaluate(signature);
  assert.equal(await p.evaluate(() => 'left_out' in window.ichantool.exportedProject()), false, 'card M8.4.33: a project without tiled sections is packaged as before');
  const engineOn = process.env.SEDCORETOOL_ENGINE_EXPERIMENT === '1';
  const parity = await p.evaluate(compareWithReference);
  assert.deepEqual(parity.mismatches, [], 'the interface shows the JavaScript reference');
  assert.ok(parity.bins > 100, `enough intervals compared (${parity.bins})`);
  assert.deepEqual(parity.states, Array(6).fill(engineOn ? 'ready' : null), engineOn ? 'every section was analysed by the engine' : 'without the experiment the JavaScript calculation runs');
  // Card M8.5.8: row ages of the core's merged table come from `core.ages/1` with the engine on and match the JS reference within 1e-9.
  const ageParity = await p.evaluate(async () => {
    const I = window.ichantool, core = I.S.cores.find((c) => c.id === I.S.curCore) || I.S.cores[0];
    I.refreshCoreData(core);
    await I.settleCoreAges([core]);
    const actual = core.age, expected = I.referenceCoreAges(core);
    const mismatches = [];
    if (!Array.isArray(actual) || !Array.isArray(expected) || actual.length !== expected.length) {
      mismatches.push(`length ${actual?.length} vs ${expected?.length}`);
    } else {
      for (let i = 0; i < actual.length; i++) {
        const a = actual[i], e = expected[i];
        if ((a == null) !== (e == null) || (a != null && Math.abs(a - e) > 1e-9)) mismatches.push(`row ${i}: ${a} vs ${e}`);
      }
    }
    return { rows: actual?.length ?? 0, state: core.ageAnalysis?.state ?? null, mismatches: mismatches.slice(0, 10) };
  });
  assert.deepEqual(ageParity.mismatches, [], 'M8.5.8: core row ages match the JavaScript reference within 1e-9');
  assert.ok(ageParity.rows > 100, `M8.5.8: enough core rows compared (${ageParity.rows})`);
  assert.equal(ageParity.state, engineOn ? 'ready' : null, engineOn ? 'M8.5.8: core ages came from the engine' : 'M8.5.8: without the experiment core ages stay in JavaScript');
  // Card M8.5.8l: a generated core with age-axis records (nothing read from a file): with the engine on their depths come from
  // `core.depths/1`; the merged table equals the JavaScript merge bit for bit in depths and values (decision Z4), ages within 1e-9.
  const depthParity = await p.evaluate(async () => {
    const I = window.ichantool, { makeCore } = await import('app://corantool/app/js/app.js');
    const ages = Array.from({ length: 60 }, (_, i) => (i === 7 ? null : i * 4.37 - 3));             // some above and below the model
    const core = makeCore({ name: 'M8.5.8l', units: 'm', age: { text: '0,0\n2.5,61.3\n4,100\n8,251.7', units: 'ka' },
      imp: { depth: [0.5, 1, 6], age: [null, null, null], proxies: { Ca: [1, 2, 3] } },
      records: [{ axis: 'age', series: [{ name: 'd18O', x: ages, y: ages.map((a, i) => (a == null ? null : Math.sin(i))) },
        { name: 'TOC', x: [12.5, 300], y: [0.4, 0.9] }] }, { axis: 'depth', series: [{ name: 'MS', x: [0.25, 3.75], y: [11, 12] }] }] });
    I.S.cores.push(core);
    try {
      I.refreshCoreData(core);
      const pendingKeys = Object.keys(core.proxies);
      await I.settleCoreAges([core]);
      const expected = I.referenceCoreTable(core), mismatches = [];
      if (JSON.stringify(Object.keys(core.proxies)) !== JSON.stringify(Object.keys(expected.proxies))) mismatches.push(`columns ${Object.keys(core.proxies)} vs ${Object.keys(expected.proxies)}`);
      const same = (a, b, what) => { if (a?.length !== b?.length) { mismatches.push(`${what} length ${a?.length} vs ${b?.length}`); return; } a.forEach((v, i) => { if (!Object.is(v, b[i])) mismatches.push(`${what}[${i}]: ${v} vs ${b[i]}`); }); };
      same(core.depth, expected.depth, 'depth');
      for (const name of Object.keys(expected.proxies)) same(core.proxies[name], expected.proxies[name], name);
      (expected.age || []).forEach((e, i) => { const a = core.age?.[i]; if ((a == null) !== (e == null) || (a != null && Math.abs(a - e) > 1e-9)) mismatches.push(`age[${i}]: ${a} vs ${e}`); });
      return { rows: core.depth?.length ?? 0, state: core.depthAnalysis?.state ?? null, pendingKeys, mismatches: mismatches.slice(0, 10) };
    } finally {
      I.S.cores.splice(I.S.cores.indexOf(core), 1);
    }
  });
  console.log('M8.5.8l: core with age-axis records:', JSON.stringify(depthParity));
  assert.deepEqual(depthParity.mismatches, [], 'M8.5.8l: the merged table with age-axis records equals the JavaScript merge (depths bit for bit)');
  assert.ok(depthParity.rows > 50, `M8.5.8l: enough rows compared (${depthParity.rows})`);
  assert.equal(depthParity.state, engineOn ? 'ready' : null, engineOn ? 'M8.5.8l: record depths came from the engine' : 'M8.5.8l: without the experiment record depths stay in JavaScript');
  if (engineOn) assert.deepEqual(depthParity.pendingKeys, ['MS', 'Ca'], 'M8.5.8l: while pending, the age-axis series are absent from the merged table');
  // Card M8.5.8n: a generated core (nothing read from a file) with an age model and five computed columns, one failing and one naming
  // `age`. With the engine on the columns come from `core.columns/1` once the core's ages are published; values equal the JavaScript
  // evaluation of the same merged table within decision Z11 (exact classes bit for bit), the error texts are the same, and the Data tab's
  // CSV equals the CSV written from the JavaScript values (the button is clicked twice; `saveFile` is captured through `window.claude`).
  const columnParity = await p.evaluate(async () => {
    const I = window.ichantool, { makeCore } = await import('app://corantool/app/js/app.js');
    const { applyComputedColumns, formulaErrorOf } = await import('app://corantool/app/js/computedcolumns.js'), { fxText } = await import('app://corantool/app/js/i18n.js');
    const depth = Array.from({ length: 40 }, (_, i) => i * 0.1), core = makeCore({ name: 'M8.5.8n', units: 'm', age: { text: '0,0\n4,40', units: 'ka' },
      imp: { depth, age: depth.map(() => null), proxies: { Ca: depth.map((d, i) => (i % 5 === 2 ? null : 1 + Math.sin(i) ** 2 * 10)), Fe: depth.map((d, i) => (i % 7 === 3 ? null : i * 0.37 - 4)) } } });
    const sheet = () => [
      { name: 'CaFe', formula: '[Ca] * 2 + [Fe]', core: core.id }, { name: 'ageSum', formula: '[age] * 1000 + cumsum([Fe])', core: core.id, interp: false },
      { name: 'logCa', formula: 'log10([Ca])', core: core.id }, { name: 'smooth', formula: 'movavg([Ca], 3)', core: core.id },
      { name: 'broken', formula: '[Ca] / nosuch(1)', core: core.id }];
    const classes = { CaFe: 'exact', ageSum: 'exact', logCa: 'ulp2', smooth: 'rel' };
    const view = new DataView(new ArrayBuffer(8)), bits = (x) => { view.setFloat64(0, x); const b = view.getBigInt64(0); return b < 0n ? -(b & 0x7fffffffffffffffn) : b; };
    const within = (a, e, cls) => Object.is(a, e) || (typeof a === 'number' && typeof e === 'number' && (cls === 'ulp2' ? (bits(a) - bits(e) <= 2n && bits(e) - bits(a) <= 2n) : cls === 'rel' && Math.abs(a - e) <= 1e-12 * Math.max(1, Math.abs(e))));
    const keepColumns = I.S.sheet.columns, keepCore = document.getElementById('dCore').value, captured = [];
    window.claude = { use: async () => ({ save: async ({ data }) => { captured.push(await data.text()); } }) };
    I.S.sheet.columns = sheet(); I.S.cores.push(core);
    try {
      I.refreshCoreData(core);
      const pending = core.columnsAnalysis?.state ?? null;
      await I.settleCoreAges([core]);
      // The JavaScript evaluation of the same merged table (its row ages included).
      const ref = { ...core, proxies: {}, src: {} }, refColumns = sheet();
      for (const [name, src] of Object.entries(core.src)) if (src !== 'calc') { ref.proxies[name] = core.proxies[name]; ref.src[name] = src; }
      applyComputedColumns(ref, refColumns, fxText);
      const mismatches = [];
      if (JSON.stringify(Object.keys(core.proxies)) !== JSON.stringify(Object.keys(ref.proxies))) mismatches.push(`columns ${Object.keys(core.proxies)} vs ${Object.keys(ref.proxies)}`);
      for (const [name, cls] of Object.entries(classes)) ref.proxies[name].forEach((e, i) => { const a = core.proxies[name]?.[i]; if (!within(a, Number.isFinite(e) ? e : null, cls)) mismatches.push(`${name}[${i}]: ${a} vs ${e}`); });
      const errors = I.S.sheet.columns.map((c) => formulaErrorOf(core, c)), refErrors = refColumns.map((c) => formulaErrorOf(ref, c));   // per core (decision P22)
      const savedError = JSON.stringify(I.S.sheet.columns).includes('"error"');
      // The Data tab's CSV of this core, then again with the JavaScript values in place of the computed columns.
      I.setMode('data');
      const select = document.getElementById('dCore');
      select.value = core.id; select.dispatchEvent(new Event('change'));
      await I.settleCoreAges([core]);
      const csv = async () => { const n = captured.length; document.getElementById('dCsv').click(); for (let k = 0; k < 400 && captured.length === n; k++) await new Promise((r) => setTimeout(r, 25)); return (captured[n] ?? '').split(/\r?\n/).filter((line) => line && !line.startsWith('#')).join('\n'); };   // provenance and edit notes left out
      const engineCsv = await csv();
      for (const name of Object.keys(classes)) core.proxies[name] = ref.proxies[name];
      const javascriptCsv = await csv();
      return { pending, state: core.columnsAnalysis?.state ?? null, ages: core.ageAnalysis?.state ?? null, rows: core.depth?.length ?? 0, errors, refErrors, savedError, mismatches: mismatches.slice(0, 10),
        csvLines: engineCsv.split('\n').length, sameCsv: engineCsv === javascriptCsv, hasColumns: ['CaFe', 'ageSum', 'logCa', 'smooth'].every((k) => engineCsv.split('\n')[0]?.includes(k)) };
    } finally {
      I.S.sheet.columns = keepColumns; I.S.cores.splice(I.S.cores.indexOf(core), 1); delete window.claude;
      const select = document.getElementById('dCore'); select.value = keepCore; I.setMode('section');
    }
  });
  console.log('M8.5.8n: computed columns:', JSON.stringify(columnParity));
  assert.deepEqual(columnParity.mismatches, [], 'M8.5.8n: computed columns equal the JavaScript evaluation within Z11');
  assert.equal(columnParity.rows, 40, 'M8.5.8n: the generated core has its rows');
  assert.deepEqual(columnParity.errors, columnParity.refErrors, 'M8.5.8n: the same error texts engine on and off');
  assert.deepEqual(columnParity.errors.map((e) => e !== null), [false, false, false, false, true], 'M8.5.8n: exactly the failing formula has an error');
  assert.equal(columnParity.savedError, false, 'P22: the sheet columns that are saved hold no error text');
  assert.ok(columnParity.hasColumns && columnParity.csvLines > 40, 'M8.5.8n: the Data-tab CSV holds the computed columns');
  assert.ok(columnParity.sameCsv, 'M8.5.8n: the Data-tab CSV equals the CSV of the JavaScript values');
  assert.deepEqual([columnParity.pending, columnParity.state, columnParity.ages], engineOn ? ['pending', 'ready', 'ready'] : [null, null, null],
    engineOn ? 'M8.5.8n: the columns waited for the ages, then came from the engine' : 'M8.5.8n: without the experiment the computed columns stay in JavaScript');
  // Card M8.5.8a: twenty cores asking for engine ages at once wait in the page instead of being refused with `BUSY`.
  const many = await p.evaluate(manyCoreAges, 20);
  console.log('M8.5.8a: 20 generated cores:', JSON.stringify(many));
  assert.deepEqual(many.mismatches, [], 'M8.5.8a: the ages of 20 cores equal the JavaScript reference within 1e-9, missing values exactly');
  assert.deepEqual(many.states, engineOn ? { ready: 20 } : { none: 20 }, 'M8.5.8a: every generated core has its ages');
  assert.ok(many.missing > 0, 'M8.5.8a: rows below the age model stay missing');
  // Card M8.5.10: Multiproxy demo (`multiproxy.samples/1`, `multiproxy.labels/1`), `#geoResample`, rule missing-var notice, and `addImported` sync.
  const multiproxyParity = await p.evaluate(async (isEngineOn) => {
    const I = window.ichantool;
    const { buildSamples, labelSamples } = await import('app://corantool/app/js/geo.js');
    const { addImported, geoMarkDirty } = await import('app://corantool/app/js/multiproxy.js');
    const keepMode = document.querySelector('.mode button.active')?.dataset.mode || 'section';
    const keepCur = I.S.curCore;
    try {
      I.setMode('geo');
      await I.loadGeoDemo();
      await I.settleCoreAges();
      await I.settleEngineSamples();
      I.renderGeo();
      const initialSamples = I.geoRT.samples.length;

      const rsSelect = document.getElementById('geoResample');
      const rsDisabled = !!rsSelect?.disabled;
      const g = I.S.geo, st = g.settings;
      const featLayers = g.layers.filter((l) => l.cats.length && g.intervals.some((q) => q.layer === l.id && !q.auto));
      const refSamples = buildSamples(I.S.cores, { axis: st.axis, step: st.step, features: st.features, ratios: g.ratios, logs: st.logs, scaling: st.scaling, maxGap: st.maxGap, layers: featLayers, intervals: g.intervals, missing: st.missing });
      const refLabels = labelSamples(refSamples, { intervals: g.intervals, rules: g.rules, useRules: true, features: I.geoRT.featNames, axis: st.axis, cores: I.S.cores, layer: st.target });

      const mismatches = [];
      if (I.geoRT.samples.length !== refSamples.length) mismatches.push(`len ${I.geoRT.samples.length} vs ${refSamples.length}`);
      const near = (a, b) => (a == null && b == null) || (typeof a === 'number' && typeof b === 'number' && Math.abs(a - b) <= 1e-11 * Math.max(1, Math.abs(b)));
      for (let i = 0; i < Math.min(I.geoRT.samples.length, refSamples.length); i++) {
        const a = I.geoRT.samples[i], e = refSamples[i];
        if (a.core !== e.core || !near(a.x, e.x) || !near(a.depth, e.depth) || !near(a.age, e.age)) { mismatches.push(`coord[${i}]`); break; }
        for (const k of ['raw', 'zc', 'f']) {
          if (a[k].length !== e[k].length || a[k].some((v, j) => !near(v, e[k][j]))) { mismatches.push(`${k}[${i}]`); break; }
        }
        const la = I.geoRT.labels[i], le = refLabels[i];
        if (la?.label !== le?.label || la?.source !== le?.source) { mismatches.push(`label[${i}]: ${JSON.stringify(la)} vs ${JSON.stringify(le)}`); break; }
      }

      let modeCounts = {};
      if (isEngineOn && rsSelect) {
        for (const m of ['interval_mean', 'auto', 'interpolate']) {
          rsSelect.value = m;
          rsSelect.dispatchEvent(new Event('change', { bubbles: true }));
          I.renderGeo();
          await I.settleEngineSamples();
          I.renderGeo();
          modeCounts[m] = I.geoRT.samples.length;
        }
      }

      // Rule with missing variable triggers `.note.warn` badge
      const badRule = { id: 'e2e-missing-rule', layer: g.activeLayer, cat: g.activeCat, enabled: true, conds: [{ feature: 'NoSuchVar', op: 'z>', value: 1 }] };
      g.rules.push(badRule);
      geoMarkDirty();
      I.renderGeo();
      await I.settleEngineSamples();
      I.renderGeo();
      const missingBadge = document.querySelector('#geoRules .rule .note.warn')?.textContent || '';
      g.rules = g.rules.filter((r) => r.id !== 'e2e-missing-rule');
      geoMarkDirty();
      I.renderGeo();
      await I.settleEngineSamples();
      I.renderGeo();

      // `addImported` updates `#ageText` and `#ageStatus` when imported core is the open core
      const { makeCore } = await import('app://corantool/app/js/app.js');
      const impCore = makeCore({ name: 'M8.5.10-imp', imp: { depth: [0, 1, 2], age: [null, null, null], proxies: { Ca: [1, 2, 3] } }, age: { text: '0,0\n1,10' } });
      I.S.cores.push(impCore);
      let ageBoxVal = '', ageStatusVal = '';
      try {
        I.S.curCore = impCore.id;
        await addImported({ name: impCore.name, depth: [0, 1, 2], age: [null, null, null], proxies: { Ca: [4, 5, 6] }, ageText: '0,0\n2,40' }, 'import');
        await I.settleCoreAges([impCore]);
        ageBoxVal = document.getElementById('ageText').value;
        ageStatusVal = document.getElementById('ageStatus').textContent;
      } finally {
        I.S.cores.splice(I.S.cores.indexOf(impCore), 1);
      }

      return { samples: initialSamples, rsDisabled, modeCounts, missingBadge, ageBoxVal, ageStatusVal, mismatches: mismatches.slice(0, 10) };
    } finally {
      I.S.curCore = keepCur;
      I.setMode(keepMode);
    }
  }, engineOn);
  console.log('M8.5.10: multiproxy demo:', JSON.stringify(multiproxyParity));
  assert.deepEqual(multiproxyParity.mismatches, [], 'M8.5.10: samples and labels match JS reference');
  assert.ok(multiproxyParity.samples > 50, `M8.5.10: demo produced samples (${multiproxyParity.samples})`);
  assert.equal(multiproxyParity.rsDisabled, !engineOn, 'M8.5.10: #geoResample disabled when engine off, enabled when engine on');
  if (engineOn) {
    assert.ok(multiproxyParity.modeCounts.interval_mean > 50 && multiproxyParity.modeCounts.auto > 50, 'M8.5.10: interval_mean and auto resampling produced samples');
  }
  assert.ok(multiproxyParity.missingBadge.length > 0, 'M8.5.10: rule with absent variable shows missing-var warning badge');
  assert.equal(multiproxyParity.ageBoxVal, '0,0\n2,40', 'M8.5.10: addImported refreshes #ageText for open core');
  assert.ok(!multiproxyParity.ageStatusVal.includes('—') && multiproxyParity.ageStatusVal.length > 0, 'M8.5.10: addImported refreshes #ageStatus for open core');

  // Card M8.5.11: Multiproxy training (`multiproxy.train/1`), Y6 metrics, `multiproxy.predict/1` on minProb change, `multiproxy.core_test/1`, and Cancel.
  const clfParity = await p.evaluate(async (isEngineOn) => {
    const I = window.ichantool;
    const keepMode = document.querySelector('.mode button.active')?.dataset.mode || 'section';
    const keepCur = I.S.curCore;
    try {
      I.setMode('geo');
      await I.loadGeoDemo();
      await I.settleCoreAges();
      await I.settleEngineSamples();
      I.renderGeo();

      const c = I.S.geo.classifiers[0];
      const run0 = I.geoRT.runs.get(c.id)?.byTarget.get('events');
      const modelOk = !!I.geoRT.model && !!I.geoRT.cv && I.geoRT.preds.length === I.geoRT.samples.length;
      const engineRef = !!I.geoRT.model?.engineRef;
      const acc = I.geoRT.cv?.balancedAccuracy ?? 0;
      const y6Present = I.geoRT.cv?.nEffTotal != null && I.geoRT.cv?.eventRecall != null;

      I.S.geo.view.tab = 'model';
      I.renderGeo();
      const modelHtml = document.getElementById('geoModelOut').innerHTML;
      const hasY6Text = modelHtml.includes(I.t('cv.y6', { neff: '', recall: '', recalled: '', total: '', boundary: '' }).split(':')[0]);
      const hasEngineOnlyNote = modelHtml.includes(I.t('cv.y6EngineOnly'));

      // Changing minProb triggers predict/1 (or JS predictRun) without retraining
      const minProbInput = document.querySelector('#clfList [data-c="minProb"]');
      const countLabeled = () => I.geoRT.preds.filter((pr) => pr?.label != null).length;
      const labeledAt05 = countLabeled();
      minProbInput.value = '0.99';
      minProbInput.dispatchEvent(new Event('change', { bubbles: true }));
      if (isEngineOn && run0?.predPending) await run0.predPending;
      const labeledAt99 = countLabeled();
      const minProbInput2 = document.querySelector('#clfList [data-c="minProb"]');
      minProbInput2.value = '0.5';
      minProbInput2.dispatchEvent(new Event('change', { bubbles: true }));
      if (isEngineOn && run0?.predPending) await run0.predPending;
      const labeledRestored = countLabeled();

      // Core test on demo-DEMO-09 (high accuracy) and holdout isolation (no leaked holdout)
      I.S.geo.view.tab = 'logs';
      I.S.geo.view.core = 'demo-DEMO-09';
      I.renderGeo();
      I.geoRT.test = null;
      document.getElementById('geoTestBtn').click();
      for (let i = 0; i < 400 && !I.geoRT.test; i++) await new Promise((r) => setTimeout(r, 25));
      const testNormal = I.geoRT.test ? { core: I.geoRT.test.core, n: I.geoRT.test.n, ok: I.geoRT.test.ok, scheme: I.geoRT.test.scheme } : null;

      const demo09 = I.S.cores.find((k) => k.id === 'demo-DEMO-09');
      demo09.holdout = true;
      I.geoRT.test = null;
      document.getElementById('geoTestBtn').click();
      for (let i = 0; i < 400 && !I.geoRT.test; i++) await new Promise((r) => setTimeout(r, 25));
      const testHeld = I.geoRT.test ? { core: I.geoRT.test.core, n: I.geoRT.test.n, ok: I.geoRT.test.ok } : null;
      demo09.holdout = false;

      // Cancel mid-training leaves previous model intact and UI clean
      const prevModel = I.geoRT.model;
      const prevMethod = c.method;
      const prevMlp = c.params.mlp ? { ...c.params.mlp } : {};
      c.method = 'mlp';
      c.params.mlp = { ...c.params.mlp, epochs: 500 };
      const pTrain = I.geoTrain(true);
      let cancelClicked = false;
      for (let i = 0; i < 400; i++) {
        const cancelBtn = document.querySelector('.tprog:not([hidden]) [data-tcancel]');
        if (cancelBtn) { cancelBtn.click(); cancelClicked = true; break; }
        await new Promise((r) => setTimeout(r, 5));
      }
      await pTrain;
      const modelKeptAfterCancel = I.geoRT.model === prevModel;
      const trainBtnDisabledAfterCancel = document.getElementById('geoTrainBtn').disabled;
      const progHiddenAfterCancel = document.querySelector('.tprog').hidden;
      c.method = prevMethod;
      c.params.mlp = prevMlp;

      return {
        modelOk, engineRef, acc, y6Present, hasY6Text, hasEngineOnlyNote,
        labeledAt05, labeledAt99, labeledRestored,
        testNormal, testHeld,
        cancelClicked, modelKeptAfterCancel, trainBtnDisabledAfterCancel, progHiddenAfterCancel,
      };
    } finally {
      I.S.curCore = keepCur;
      I.setMode(keepMode);
    }
  }, engineOn);
  console.log('M8.5.11: multiproxy classifiers:', JSON.stringify(clfParity));
  assert.ok(clfParity.modelOk, 'M8.5.11: geoTrain populated model, cv, and preds');
  assert.equal(clfParity.engineRef, engineOn, 'M8.5.11: model.engineRef reflects engine mode');
  assert.ok(clfParity.acc >= 0.7, `M8.5.11: demo balanced accuracy is high (${clfParity.acc})`);
  if (engineOn) {
    assert.ok(clfParity.y6Present && clfParity.hasY6Text, 'M8.5.11: Model tab displays Y6 metrics with engine on');
  } else {
    assert.ok(!clfParity.y6Present && clfParity.hasEngineOnlyNote, 'M8.5.11: Model tab displays Y6 engine-only note with engine off');
  }
  assert.ok(clfParity.labeledAt99 < clfParity.labeledAt05 && clfParity.labeledRestored === clfParity.labeledAt05,
    `M8.5.11: minProb change updates predictions (${clfParity.labeledAt05} -> ${clfParity.labeledAt99} -> ${clfParity.labeledRestored})`);
  assert.ok(clfParity.testNormal && clfParity.testNormal.n > 0 && clfParity.testNormal.ok / clfParity.testNormal.n >= 0.7,
    `M8.5.11: geoTestCore populated with high accuracy (${JSON.stringify(clfParity.testNormal)})`);
  assert.equal(clfParity.testHeld?.n, 0, 'M8.5.11: holdout core labels are never leaked or scored');
  assert.ok(clfParity.cancelClicked && clfParity.modelKeptAfterCancel && !clfParity.trainBtnDisabledAfterCancel && clfParity.progHiddenAfterCancel,
    'M8.5.11: Cancel stops training cleanly and preserves previous model');

  // Card M8.5.12: Multiproxy value-map gridding (`multiproxy.map_grid/1`) and Data tab fits/stats (`plot.fits/1`).
  const mapsAndFits = await p.evaluate(async (isEngineOn) => {
    const I = window.ichantool;
    const keepMode = document.querySelector('.mode button.active')?.dataset.mode || 'section';
    const keepCur = I.S.curCore;
    const keepGeoTab = I.S.geo.view.tab;
    const keepMap = JSON.parse(JSON.stringify(I.S.geo.map));
    const keepDView = document.getElementById('dView').value;
    const keepPlotsLen = I.S.plots.length;
    const keepPlotCur = I.S.plotCur;
    try {
      // 1. Multiproxy value map with geochem_demo (hull on/off, IDW and kriging)
      I.setMode('geo');
      I.S.geo.view.tab = 'map';
      I.S.geo.map.mode = 'value';
      I.S.geo.map.feature = I.geoRT.featNames[0] || 'Ti/Al';
      I.S.geo.map.idw = true;
      I.S.geo.map.interp = { ...(I.S.geo.map.interp || {}), on: true, method: 'idw', hull: true };
      I.renderGeo();
      if (isEngineOn) await I.settleEngineMaps('geo');
      const mapState = () => ({
        gridCells: document.querySelectorAll('#geoMapSvg svg g.grid rect, #geoMapSvg svg g.grid path').length,
        info: document.querySelector('#gmInterp .ipinfo')?.textContent || '',
        warn: document.querySelector('#gmInterp .ipinfo')?.classList.contains('warn') || false,
        engineStatus: I.engineMaps?.stateOf('geo')?.status ?? null,
      });
      const idwHullOn = mapState();

      I.S.geo.map.interp.hull = false;
      I.renderGeo();
      if (isEngineOn) await I.settleEngineMaps('geo');
      const idwHullOff = mapState();

      I.S.geo.map.interp.method = 'kriging';
      I.S.geo.map.interp.hull = true;
      I.renderGeo();
      if (isEngineOn) await I.settleEngineMaps('geo');
      const kriging = mapState();

      // 2. Data tab XY plot with polynomial (deg 3) and linear fit
      I.setMode('data');
      document.getElementById('dView').value = 'plot';
      const demoCore = I.S.cores.find((c) => c.id === 'demo-DEMO-01') || I.S.cores[0];
      const varName = Object.keys(demoCore.proxies || {})[0] || 'Ti/Al';
      const xAxis = demoCore.age ? 'age' : 'depth';
      I.S.plots.push({
        name: 'M8.5.12 XY Check',
        layout: 'xy',
        cores: [demoCore.id],
        v: xAxis,
        ys: [
          { col: varName, type: 'linesym', y2: false, fit: 'poly', deg: 3, window: 5, log: false, inv: false, color: '#1f6fb2' },
          { col: varName, type: 'scatter', y2: false, fit: 'linear', deg: 2, window: 5, log: false, inv: false, color: '#c0392b' },
        ],
        title: 'M8.5.12',
        width: 700,
        height: 440,
        panelWidth: 150,
        legend: true,
        grid: true,
        xmin: null, xmax: null, ymin: null, ymax: null, xlog: false, ylog: false, xinv: false, yinv: false, y2label: '',
      });
      I.S.plotCur = I.S.plots.length - 1;
      document.getElementById('dView').dispatchEvent(new Event('change'));
      if (isEngineOn) await I.settleEngineFits();
      const plOut = document.getElementById('plOut');
      const plotText = plOut?.innerText || '';
      const fitCurves = plOut ? plOut.querySelectorAll('svg path[stroke-dasharray="6 3"]').length : 0;
      const statsRows = plOut ? plOut.querySelectorAll('table.mtab')[1]?.querySelectorAll('tbody tr').length || 0 : 0;
      const plotWarn = !!plOut?.querySelector('.warn');
      const fitStatus = I.engineFits?.stateOf()?.status ?? null;

      return { idwHullOn, idwHullOff, kriging, fitCurves, statsRows, plotText, plotWarn, fitStatus };
    } finally {
      document.getElementById('dView').value = keepDView;
      I.S.geo.map = keepMap;
      I.S.plots.length = keepPlotsLen;
      I.S.plotCur = keepPlotCur;
      I.S.geo.view.tab = keepGeoTab;
      I.S.curCore = keepCur;
      I.setMode(keepMode);
    }
  }, engineOn);
  console.log('M8.5.12: maps and fits:', JSON.stringify({
    idwHullOn: mapsAndFits.idwHullOn,
    idwHullOff: mapsAndFits.idwHullOff,
    kriging: mapsAndFits.kriging,
    fitCurves: mapsAndFits.fitCurves,
    statsRows: mapsAndFits.statsRows,
    plotWarn: mapsAndFits.plotWarn,
    fitStatus: mapsAndFits.fitStatus,
  }));
  assert.ok(mapsAndFits.idwHullOn.gridCells > 0 && !mapsAndFits.idwHullOn.warn, 'M8.5.12: IDW hull-on renders grid cells without error');
  assert.ok(mapsAndFits.idwHullOff.gridCells > mapsAndFits.idwHullOn.gridCells && !mapsAndFits.idwHullOff.warn, 'M8.5.12: IDW hull-off covers more cells than hull-on');
  assert.ok(mapsAndFits.kriging.gridCells > 0 && !mapsAndFits.kriging.warn && mapsAndFits.kriging.info.length > 0, 'M8.5.12: kriging renders grid cells and variogram info');
  assert.equal(mapsAndFits.fitCurves, 2, 'M8.5.12: XY plot renders both polynomial and linear fit curves');
  assert.equal(mapsAndFits.statsRows, 2, 'M8.5.12: XY plot renders stats rows for both series');
  assert.ok(mapsAndFits.plotText.includes('R²') && mapsAndFits.plotText.includes('r (X, Y)'), 'M8.5.12: XY plot shows R² and r columns');
  assert.equal(mapsAndFits.plotWarn, false, 'M8.5.12: XY plot shows no engine error');
  if (engineOn) {
    assert.equal(mapsAndFits.kriging.engineStatus, 'ready', 'M8.5.12: engineMaps settled cleanly');
    assert.equal(mapsAndFits.fitStatus, 'ready', 'M8.5.12: engineFits settled cleanly');
  }

  // An edit immediately followed by close exercises the desktop's deferred beforeunload save.
  const deleted = await p.evaluate(() => {
    const I = window.ichantool, s = I.S.sections[I.S.cur], id = s.objects.keys().next().value;
    I.S.selected = id;
    document.body.dispatchEvent(new KeyboardEvent('keydown', { key: 'Delete', bubbles: true }));
    return !s.objects.has(id);
  });
  assert.ok(deleted, 'trace deleted before closing');
  const edited = await p.evaluate(signature);
  assert.notEqual(edited, before);
  const afterEdit = await p.evaluate(compareWithReference);
  assert.deepEqual(afterEdit.mismatches, [], 'after a deletion the new result matches the reference too');
  // Undo and redo go through the same analysis path (M8.3.7 left them unchecked): every result must match the reference again.
  await p.evaluate(() => document.getElementById('undoBtn').click());
  assert.equal(await p.evaluate(signature), before, 'undo restores the trace');
  const afterUndo = await p.evaluate(compareWithReference);
  assert.deepEqual(afterUndo.mismatches, [], 'after undo the result matches the reference');
  assert.ok(afterUndo.bins > 100, 'undo leaves the intervals in place');
  await p.evaluate(() => document.getElementById('redoBtn').click());
  assert.equal(await p.evaluate(signature), edited, 'redo removes the trace again');
  const afterRedo = await p.evaluate(compareWithReference);
  assert.deepEqual(afterRedo.mismatches, [], 'after redo the result matches the reference');
  if (engineOn) {
    // The deletion, its undo and its redo reached the engine as changed rows (M8.4.4); a refused change would show as a fallback.
    const stats = await p.evaluate(() => window.ichantool.engineStats());
    assert.ok(stats.derivations >= 3, `edit, undo and redo were sent as changed rows: ${JSON.stringify(stats)}`);
    assert.equal(stats.deriveFallbacks, 0, `the engine never refused a change: ${JSON.stringify(stats)}`);
  } else {
    assert.equal(await p.evaluate(() => window.ichantool.engineStats()), null, 'without the experiment there is no engine statistic');
  }
  if (engineOn) {
    // M8.4.7: a coordinator that dies is replaced once by itself, and after that by the user's Retry; never by the JavaScript calculation.
    const coordinator = () => {
      const out = process.platform === 'win32'
        ? execFileSync('powershell.exe', ['-NoProfile', '-NonInteractive', '-Command', `(Get-CimInstance Win32_Process -Filter "ParentProcessId=${run.child.pid}" | Where-Object { $_.CommandLine -like '*server.py*' } | Select-Object -First 1).ProcessId`], { encoding: 'utf8', windowsHide: true })
        : execFileSync('pgrep', ['-P', String(run.child.pid), '-f', 'server.py'], { encoding: 'utf8' });
      const pid = Number(out.trim().split(/\s+/)[0]);
      assert.ok(pid > 0, `the engine's coordinator is a child of the program (${out})`);
      return pid;
    };
    const reanalyse = (binCm) => p.evaluate(async (value) => {
      const I = window.ichantool; I.S.settings.binCm = value; await I.analyzeSections(I.S.sections);
      return I.S.sections.map((s) => (s.analysis?.state === 'error' ? s.analysis.code : s.analysis?.state));
    }, binCm);
    const binCm = await p.evaluate(() => window.ichantool.S.settings.binCm);
    process.kill(coordinator(), 'SIGKILL');
    await new Promise((resolve) => setTimeout(resolve, 500));
    assert.deepEqual(await reanalyse(binCm + 0.31), Array(6).fill('ready'), 'the first loss is repaired by an automatic restart');
    assert.deepEqual((await p.evaluate(compareWithReference)).mismatches, [], 'and the restarted engine gives the reference result');
    process.kill(coordinator(), 'SIGKILL');
    await new Promise((resolve) => setTimeout(resolve, 500));
    assert.deepEqual(await reanalyse(binCm + 0.62), Array(6).fill('ENGINE_UNAVAILABLE'), 'the second loss is not repaired by itself: an error, no JavaScript result');
    await p.evaluate(() => document.getElementById('modeSection').click());
    await p.waitForSelector('#engineRetry', { timeout: 10000 });
    await p.evaluate(() => document.getElementById('engineRetry').click());
    await p.waitForFunction(() => window.ichantool.S.sections.every((s) => s.analysis?.state === 'ready'), { timeout: 60000 });
    assert.deepEqual((await p.evaluate(compareWithReference)).mismatches, [], 'Retry starts a new session and every section matches the reference again');
    assert.deepEqual(await reanalyse(binCm), Array(6).fill('ready'));
    // Card M8.4.8: a coordinator killed while the changed rows of an undo are on their way (about 100 ms after the click the page sends them).
    // Whether the kill lands before, during or after the transfer, the undo stays in the project and the program recovers by Retry.
    await p.evaluate(() => document.getElementById('undoBtn').click());
    await new Promise((resolve) => setTimeout(resolve, 110));
    process.kill(coordinator(), 'SIGKILL');
    await p.waitForFunction(() => window.ichantool.S.sections.every((s) => s.analysis?.state !== 'pending'), { timeout: 60000 });
    assert.equal(await p.evaluate(signature), before, 'the undo is in the project whatever the engine did');
    await reanalyse(binCm + 0.13);                                              // a changed setting makes every section ask the engine, so the loss is noticed
    if (await p.evaluate(() => window.ichantool.S.sections.some((s) => s.analysis?.state === 'error'))) {
      await p.evaluate(() => document.getElementById('modeSection').click());
      await p.waitForSelector('#engineRetry', { timeout: 10000 });
      await p.evaluate(() => document.getElementById('engineRetry').click());
    }
    await p.waitForFunction(() => window.ichantool.S.sections.every((s) => s.analysis?.state === 'ready'), { timeout: 60000 });
    assert.deepEqual(await reanalyse(binCm), Array(6).fill('ready'));
    assert.deepEqual((await p.evaluate(compareWithReference)).mismatches, [], 'after the failure the result is the reference');
    await p.evaluate(() => document.getElementById('redoBtn').click());
    assert.equal(await p.evaluate(signature), edited, 'redo restores the edited state');
    assert.deepEqual((await p.evaluate(compareWithReference)).mismatches, [], 'and the engine agrees');
    await p.waitForFunction(() => document.getElementById('saveState').dataset.state === 'saved', { timeout: 30000 });
    assert.equal(await p.evaluate(signature), edited, 'the project was not touched by the engine failures');
  }
  // The tabs that read the intervals must show them without a page error (checked only by eye in M8.3.7).
  const tabs = await p.evaluate(async () => {
    const seen = {};
    for (const id of ['modeData', 'modeFig', 'modeGeo', 'modeLog', 'modeSection']) {
      document.getElementById(id).click();
      await new Promise((resolve) => setTimeout(resolve, 400));
      seen[id] = { pressed: document.getElementById(id).getAttribute('aria-pressed'), rows: document.querySelectorAll('#dataTable tr, #figArea svg, #geoArea svg').length };
    }
    return seen;
  });
  for (const [id, state] of Object.entries(tabs)) assert.equal(state.pressed, 'true', `${id} opens`);
  // Card M8.5.8m: type an age model (each keystroke supersedes the last), then open a generated Bacon table (median, then mean). With the
  // engine on the model comes from `core.age_model/1` and the table from `core.bacon/1`; in both modes the box text equals the text that
  // JavaScript writes byte for byte, so the saved text is the same engine on and off. It is checked again after the restart below.
  const typed = await p.evaluate(async () => {
    const I = window.ichantool, core = I.S.cores.find((c) => c.id === I.S.curCore), box = document.getElementById('ageText');
    const text = '0, 0\n0.5, 2.5\n1, 7.25\n4, 31';
    for (let i = 1; i <= text.length; i++) { box.value = text.slice(0, i); box.dispatchEvent(new Event('input')); }
    const pending = core.ageModelAnalysis?.state ?? null;
    await I.settleCoreAges([core]);
    const { parseAgeModel } = await import('app://corantool/app/js/core.js');
    return { pending, state: core.ageModelAnalysis?.state ?? null, same: JSON.stringify(core.ageModel.model) === JSON.stringify(parseAgeModel(text)), status: document.getElementById('ageStatus').textContent };
  });
  console.log('M8.5.8m: typed age model:', JSON.stringify(typed));
  assert.ok(typed.same, 'M8.5.8m: the typed model equals the JavaScript parse');
  assert.deepEqual([typed.pending, typed.state], engineOn ? ['pending', 'ready'] : [null, null], 'M8.5.8m: with the engine on the model was pending, then came from the engine');
  const baconFile = path.join(profile, 'generated_ages.txt');
  writeFileSync(baconFile, generatedBacon());
  await (await p.$('#ageFile')).uploadFile(baconFile);
  await p.waitForFunction(() => !!window.ichantool.S.age.bacon && document.getElementById('ageText').value.startsWith('# '), { timeout: 30000 });
  const median = await p.evaluate(baconBoxState, 'generated_ages.txt');
  await p.evaluate(() => { const select = document.getElementById('ageCenter'); select.value = 'mean'; select.dispatchEvent(new Event('change')); });
  await p.waitForFunction((before) => document.getElementById('ageText').value !== before, { timeout: 30000 }, median.box);
  const mean = await p.evaluate(baconBoxState, 'Bacon');
  for (const [label, state] of [['median', median], ['mean', mean]]) {
    assert.equal(state.center, label, `M8.5.8m: the ${label} of the table`);
    assert.ok(state.want && state.want.split('\n').length === 43, `M8.5.8m: JavaScript reads the generated table (${label})`);
    assert.equal(state.box, state.want, `M8.5.8m: the box text from the Bacon table (${label}) is byte-identical to the JavaScript text`);
    assert.equal(state.kept, state.want, `M8.5.8m: the core keeps that text (${label})`);
    assert.equal(state.state, engineOn ? 'ready' : null, `M8.5.8m: the model of the Bacon text came from the engine with it on (${label})`);
  }
  // Card M8.5.8p2 (decision P11): a new age unit converts the stored Bacon table again (yr BP: years), and going back to ka restores the text.
  const setUnit = (unit) => p.evaluate((u) => { const select = document.getElementById('ageUnits'); select.value = u; select.dispatchEvent(new Event('change')); }, unit);
  await setUnit('yr BP');
  await p.waitForFunction((before) => document.getElementById('ageText').value !== before, { timeout: 30000 }, mean.box);
  const inYears = await p.evaluate(baconBoxState, 'Bacon');
  assert.equal(inYears.box, inYears.want, 'M8.5.8p2: the box text in yr BP is byte-identical to the JavaScript text');
  assert.equal(inYears.box.split('\n')[2], `0, ${(120 + 3.3333).toFixed(4)}, 70, 180`, 'M8.5.8p2: yr BP ages are years (first row, mean)');
  await setUnit('ka');
  await p.waitForFunction((before) => document.getElementById('ageText').value === before, { timeout: 30000 }, mean.box);
  assert.equal((await p.evaluate(baconBoxState, 'Bacon')).kept, mean.box, 'M8.5.8p2: back in ka, the same text as before');
  const savedAgeText = mean.box, agesBefore = await p.evaluate(coreAgesAgainstJavaScript);
  console.log('M8.5.8m: core ages with the Bacon model:', JSON.stringify({ ...agesBefore, text: agesBefore.text.length }));
  assert.deepEqual(agesBefore.mismatches, [], 'M8.5.8m: the row ages from the Bacon model equal the JavaScript ones within 1e-9');
  await p.waitForFunction(() => document.getElementById('saveState').dataset.state === 'saved', { timeout: 30000 });
  assert.deepEqual(errors, [], 'no page error while the tabs show engine results');
  await close(run); run = null;
  run = await start();
  await run.page.waitForFunction(() => window.ichantool.S.sections.length === 6, { timeout: 60000 });
  assert.equal(await run.page.evaluate(signature), edited, 'pending edit survived a full process restart');
  const reopened = await run.page.evaluate(coreAgesAgainstJavaScript);
  console.log('M8.5.8m: reopened core:', JSON.stringify({ ...reopened, text: reopened.text.length }));
  assert.equal(reopened.text, savedAgeText, 'M8.5.8m: the saved age-model text is reopened byte for byte');
  assert.ok(reopened.model && reopened.present > 0, 'M8.5.8m: the reopened core has its model and ages');
  assert.deepEqual([reopened.rows, reopened.present], [agesBefore.rows, agesBefore.present], 'M8.5.8m: the same rows and ages as before saving');
  assert.deepEqual(reopened.mismatches, [], 'M8.5.8m: the reopened ages equal the JavaScript ones within 1e-9');
  await crashDesktopDiagnosticCheck(run.page, profile);
  run.browser.disconnect(); run.child.kill(); await run.exited; run = null;
  run = await start();
  await run.page.waitForFunction(() => window.ichantool.S.sections.length === 6, { timeout: 60000 });
  assert.equal(await run.page.evaluate(signature), edited, 'saved edit survived the renderer failure');
  await finishDesktopDiagnosticCheck(run.page, profile);
  // Card M8.5.8p2 (decision P12): a project saved when «yr BP» Bacon ages were divided by 1000 is repaired on load when the text is the
  // unedited old conversion (Spanish or English header); an edited text and a core in ka are left as they are. Engine on: `core.bacon/1`.
  const repair = await run.page.evaluate(async (table) => {
    const I = window.ichantool, [{ baconAgeText }, { tIn }] = await Promise.all([import('app://corantool/app/js/agemodel.js'), import('app://corantool/app/js/i18n.js')]);
    const tr = (lang) => (key, values) => (lang ? tIn(lang, key, values) : I.t(key, values));
    const text = (lang, ageDiv, a) => baconAgeText(table, { center: 'median', depthUnit: 'cm', ageDiv }, { head: tr(lang)('age.baconHead', { f: 'old_ages.txt', c: tr(lang)('age.c.median'), u: 'cm', a }), cols: tr(lang)('age.cols') }).text;
    const old = text('es', 1000, 'yr BP'), edited = old.slice(0, -1) + (old.endsWith('9') ? '8' : '9'), inKa = text('es', 1000, 'ka');
    const core = (id, units, t) => ({ id, name: id, units: 'cm', age: { text: t, units, bacon: table, center: 'median' } });
    const cores = [core('P12-es', 'yr BP', old), core('P12-en', 'yr BP', text('en', 1000, 'yr BP')), core('P12-edited', 'yr BP', edited), core('P12-ka', 'ka', inKa)];
    await I.loadProject({ version: 5, id: 'p12-e2e', name: 'P12 repair', cores, curCore: 'P12-es' });
    const byId = (id) => I.S.cores.find((c) => c.id === id);
    for (let i = 0; i < 300 && (byId('P12-es').ageModel.text === old || byId('P12-en').ageModel.text === cores[1].age.text); i++) await new Promise((r) => setTimeout(r, 100));
    return { want: text(null, 1, 'yr BP'), es: byId('P12-es').ageModel.text, en: byId('P12-en').ageModel.text, box: document.getElementById('ageText').value,
      editedKept: byId('P12-edited').ageModel.text === edited, kaKept: byId('P12-ka').ageModel.text === inKa };
  }, generatedBacon());
  assert.equal(repair.es, repair.want, 'M8.5.8p2: the unedited ÷1000 conversion with a Spanish header is converted again in years');
  assert.equal(repair.en, repair.want, 'M8.5.8p2: the same with an English header');
  assert.equal(repair.box, repair.want, 'M8.5.8p2: the open core shows the repaired text');
  assert.deepEqual([repair.editedKept, repair.kaKept], [true, true], 'M8.5.8p2: an edited text and a core in ka are left as they are');
  await run.page.waitForFunction(() => document.getElementById('saveState').dataset.state === 'saved', { timeout: 30000 });
  assert.deepEqual(errors, [], 'renderer errors');
  await close(run); run = null;
  console.log('Desktop E2E ok: app://, CSP, bundled ORT, trainer IPC, detection and pending save across restart');
} finally {
  if (run) { run.browser.disconnect(); run.child.kill(); }
  // Profiles contain only public example data and remain in the temporary directory for diagnosis.
}
