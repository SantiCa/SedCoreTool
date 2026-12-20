// Card M8.5.8n: computed columns from `core.columns/1` (enginecolumns.js + computedcolumns.js engine path), and the JavaScript-path fixes
// of the card's "Also" items (own names only, cells that are not finite numbers read as missing, COL() in the free sheet).
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import path from 'node:path';
import { createEngineColumns, columnsRequest, decodeColumnErrors, columnFormulaError, COLUMN_ERROR_KEYS } from '../../app/js/enginecolumns.js';
import { applyCellEdits, applyComputedColumns, formulaErrorOf, freeCellColumn } from '../../app/js/computedcolumns.js';
import { coreEngineNotice, coreEnginePending } from '../../app/js/enginedepths.js';
import { createEngineAges } from '../../app/js/engineages.js';
import { createCoreJobGate } from '../../app/js/corejobs.js';
import { mergeCoreData } from '../../app/js/coredata.js';
import { readTableResult } from '../../app/js/tablesnapshot.js';
import { interpAge } from '../../app/js/core.js';
import { evalColumn, evalCells, fillLinear, formulaRefs } from '../../app/js/sheet.js';
import { fxText } from '../../app/js/i18n.js';
import { FIXTURE_DIR, pageRequest } from '../../tools/make_core_columns_fixtures.mjs';
import { withinClass } from './z11.mjs';

const columnsOf = (snapshot) => readTableResult(JSON.parse(new TextDecoder().decode(snapshot.buffers.meta.data)),
  snapshot.buffers.values.data, snapshot.buffers.valid.data);
const finiteOrMissing = (v) => (typeof v === 'number' && Number.isFinite(v) ? v : null);
const CODES = new Map(COLUMN_ERROR_KEYS.map((key, i) => [key, i + 1]));
const WITH_ARG = new Set(['badChar', 'expected', 'unexpected', 'extra', 'unkFn', 'noCol', 'argKind', 'tooManyArgs', 'tooCostly']);

/** The three packed error columns of a result, as `engineclient.js::run` gives them (`{data}` arrays). */
function packErrors(errors) {
  const keys = [], offsets = [0], bytes = [];
  for (const e of errors) {
    keys.push(e ? CODES.get(e.key) : 0);
    if (e && e.arg !== null) bytes.push(...new TextEncoder().encode(e.arg));
    offsets.push(bytes.length);
  }
  return { error_key: { data: keys, shape: [keys.length] }, error_arg_offsets: { data: offsets, shape: [offsets.length] }, error_arg_bytes: { data: bytes, shape: [bytes.length] } };
}

/** `core.columns/1` by the contract's rule (§9.12 "Evaluation of one request") with sheet.js, from the method's inputs only. */
function contractEngine(settings, data) {
  const n = data.x.length, missing = new Array(n).fill(null), named = new Map(settings.columns.map((c, j) => [c.name, data[`c${j}`]]));
  const outputs = [], errors = [];
  for (const f of settings.formulas) {
    try {
      const env = {}, put = (k, v) => Object.defineProperty(env, k, { value: v, enumerable: true, writable: true, configurable: true });
      for (const [k, v] of named) put(k, v);
      put('depth', data.depth ?? missing); put('age', data.age ?? missing);
      let refs = []; try { refs = formulaRefs(f.formula); } catch { /* reported by evalColumn */ }
      if (f.interp) for (const r of refs) if (named.has(r)) put(r, fillLinear(data.x, named.get(r)));
      const v = evalColumn(f.formula, env, n);
      named.set(f.name, v);
      outputs.push(v.map(finiteOrMissing)); errors.push(null);
    } catch (e) {
      outputs.push(missing.slice()); errors.push({ key: e.key, arg: e.args?.v === undefined ? null : String(e.args.v) });
    }
  }
  return {
    tables: { columns: outputs.map((values, k) => ({ name: `f${k}`, unit: '', values })) },
    columns: packErrors(errors), summary: { rows: n, errors: errors.filter(Boolean).length },
  };
}

/**
 * A fake engine client: keeps the snapshots it is given and answers `core.columns/1` with `handler(req, data, opts, call)` (`data`: the
 * request's table by column name) and `core.ages/1` with the age model's interpolation.
 */
function fakeClient(handler = (req, data) => contractEngine(req.inputs.settings, data)) {
  const snapshots = new Map(), calls = [], restarts = [];
  let forgets = 0;
  const client = {
    async ensureTable(_owner, key, snapshot) { const meta = `${key}:${snapshot.identity}`; snapshots.set(meta, snapshot); return { identity: snapshot.identity, meta, values: `${key}:v`, valid: `${key}:ok` }; },
    async run(method, req, opts) {
      calls.push({ method, req, opts });
      if (method === 'core.ages/1') {
        const model = columnsOf(snapshots.get(req.inputs.age_model)), query = columnsOf(snapshots.get(req.inputs.query))[0].values;
        const m = { depth: model[0].values, age: model[1].values };
        return { tables: { ages: [{ name: 'age', unit: 'ka', values: query.map((d) => interpAge(m, d)) }] }, summary: { rows: query.length, outside: 0 } };
      }
      const data = Object.fromEntries(columnsOf(snapshots.get(req.inputs.data)).map((c) => [c.name, c.values]));
      return handler(req, data, opts, calls.length);
    },
    forget() { forgets++; },
    async restart(opts) { restarts.push(opts); },
  };
  return { client, calls, restarts, forgets: () => forgets };
}

async function until(ready, what) {
  for (let turn = 0; turn < 10000; turn++) { if (ready()) return; await new Promise((r) => setImmediate(r)); }
  throw new Error(`never happened: ${what}`);
}

const SHEET = () => [
  { name: 'twice', formula: '[a] * 2' },
  { name: 'filled', formula: '[b] + 0' },
  { name: 'gappy', formula: '[b] + 0', interp: false },
  { name: 'logs', formula: 'log10([a])' },
  { name: 'broken', formula: 'nosuch([a])' },
  { name: 'smooth', formula: 'movavg([twice], 3)' },
];
function makeCore(sheetCore = {}) {
  return {
    id: 'c1', units: 'm', sections: [], records: [], user: {}, depth: null, age: null, proxies: {}, src: {}, ageText: '',
    ageModel: { text: '', units: 'ka', model: null },
    imp: { depth: [0, 1, 2, 3, 4], age: [null, null, null, null, null], proxies: { a: [1, 10, 100, null, 1000], b: [5, null, null, 8, 9] } },
    ...sheetCore,
  };
}
/** The merged table with its computed columns, engine on (`engine`) or off. */
function merge(core, columns, engine = null, extra = {}) {
  mergeCoreData(core, { afterMerge: (c) => { applyCellEdits(c); applyComputedColumns(c, columns, fxText, engine); }, ...extra });
  return core;
}
function assertSameColumns(actual, expected, message) {
  assert.deepEqual(Object.keys(actual.proxies), Object.keys(expected.proxies), `${message}: columns`);
  assert.deepEqual(actual.src, expected.src, `${message}: sources`);
  for (const [name, values] of Object.entries(expected.proxies)) {
    values.forEach((v, i) => assert.ok(withinClass(actual.proxies[name][i], finiteOrMissing(v), name === 'logs' ? 'ulp2' : name === 'smooth' ? 'rel' : 'exact'), `${message}: ${name}[${i}] ${actual.proxies[name][i]} vs ${v}`));
  }
}

test('M8.5.8n: pending shows each sent column empty (no JavaScript values); ready publishes the columns and error texts of the flag-off path', async () => {
  let release;
  const { client, calls } = fakeClient((req, data) => new Promise((resolve) => { release = () => resolve(contractEngine(req.inputs.settings, data)); }));
  const published = [];
  const engine = createEngineColumns({ client, onPublish: (c) => published.push(c) });
  const columns = SHEET(), core = merge(makeCore(), columns, engine);
  assert.deepEqual(core.columnsAnalysis, { state: 'pending' });
  assert.ok(coreEnginePending([core]));
  assert.deepEqual(coreEngineNotice([core]), { state: 'pending' });
  for (const name of ['twice', 'filled', 'gappy', 'logs', 'broken', 'smooth']) assert.deepEqual(core.proxies[name], [null, null, null, null, null], `${name} is empty while pending`);
  assert.ok(columns.every((col) => formulaErrorOf(core, col) === null), 'errors are left as they were while pending (none yet)');

  await until(() => release, 'core.columns/1 sent');
  assert.equal(calls[0].method, 'core.columns/1');
  assert.equal(calls[0].req.scope, 'core');
  assert.equal(calls[0].req.priority, 'interactive');
  assert.equal(calls[0].req.revision, 1);
  assert.deepEqual(Object.keys(calls[0].req.inputs).sort(), ['data', 'data_valid', 'data_values', 'settings']);
  assert.deepEqual(calls[0].req.inputs.settings, columnsRequest(merge(makeCore(), []), columns).settings);
  release();
  await engine.all([core]);
  assert.equal(published.length, 1);
  assert.deepEqual(core.columnsAnalysis, { state: 'ready', summary: { rows: 5, errors: 1 } });
  merge(core, columns, engine);   // the page answers a publication with a fresh merge, which finds the stored result
  assert.equal(calls.length, 1, 'unchanged inputs are not sent again');
  const offColumns = SHEET(), off = merge(makeCore(), offColumns);
  assertSameColumns(core, off, 'engine on vs off');
  assert.deepEqual(columns.map((col) => formulaErrorOf(core, col)), offColumns.map((col) => formulaErrorOf(off, col)), 'the same error texts');
  assert.match(formulaErrorOf(core, columns[4]), /nosuch/);
  assert.equal(core.proxies.broken, undefined, 'a failed formula has no column');
  assert.equal(coreEngineNotice([core]), null);
});

test('M8.5.8n: a failure is visible, changes no column, and Retry runs the request again', async () => {
  let fail = true;
  const { client, calls } = fakeClient((req, data) => { if (fail) throw Object.assign(new Error('x'), { code: 'LIMIT_EXCEEDED', field: 'settings.formulas' }); return contractEngine(req.inputs.settings, data); });
  const engine = createEngineColumns({ client, onPublish: () => {} });
  const columns = SHEET(), core = merge(makeCore(), columns, engine);
  await engine.all([core]);
  assert.deepEqual(core.columnsAnalysis, { state: 'error', code: 'LIMIT_EXCEEDED', field: 'settings.formulas' });
  assert.equal(coreEngineNotice([core]), core.columnsAnalysis, 'the Data tab shows it');
  assert.ok(!coreEnginePending([core]));
  merge(core, columns, engine);
  assert.equal(calls.length, 1, 'a failed request is not sent again by itself');
  assert.deepEqual(core.proxies.twice, [null, null, null, null, null], 'no value is computed in JavaScript instead');
  assert.ok(columns.every((col) => formulaErrorOf(core, col) === null));
  fail = false;
  await engine.retryFailed([core]);
  assert.equal(calls.length, 2);
  assert.equal(core.columnsAnalysis.state, 'ready');
  merge(core, columns, engine);
  assert.deepEqual(core.proxies.twice, [2, 20, 200, 1100, 2000], 'interp fills the gap of a');
});

test('M8.5.8n: an engine stop is retried once after an automatic restart; a lost table once after forgetting it', async () => {
  const { client, calls, restarts, forgets } = fakeClient((req, data, _o, call) => {
    if (call === 1) throw Object.assign(new Error('x'), { code: 'INVALID_BUFFER' });
    if (call === 2) throw Object.assign(new Error('x'), { code: 'ENGINE_UNAVAILABLE' });
    return contractEngine(req.inputs.settings, data);
  });
  const notices = [];
  const engine = createEngineColumns({ client, onNotice: (k) => notices.push(k) });
  const core = merge(makeCore(), SHEET(), engine);
  await engine.all([core]);
  assert.equal(calls.length, 3);
  assert.equal(forgets(), 1);
  assert.deepEqual(restarts, [{ automatic: true }]);
  assert.deepEqual(notices, ['engine.restarted']);
  assert.equal(core.columnsAnalysis.state, 'ready');
});

test('M8.5.8n: an edit supersedes the running request (cancelled); only the newest is published', async () => {
  const releases = [];
  const { client, calls } = fakeClient((req, data, opts) => new Promise((resolve, reject) => {
    releases.push(() => resolve(contractEngine(req.inputs.settings, data)));
    opts.signal.addEventListener('abort', () => reject(Object.assign(new Error('cancelled'), { name: 'AbortError' })));
  }));
  const published = [];
  const engine = createEngineColumns({ client, onPublish: (c) => published.push(c) });
  const columns = SHEET(), core = merge(makeCore(), columns, engine);
  await until(() => releases.length === 1, 'first request');
  core.edits = { a: { 1: { v: 11 } } };
  merge(core, columns, engine);
  await until(() => releases.length === 2, 'second request');
  assert.ok(calls[0].opts.signal.aborted, 'the first request is cancelled');
  assert.equal(calls[1].req.revision, 2);
  releases[1]();
  await engine.all([core]);
  assert.equal(published.length, 1);
  merge(core, columns, engine);
  assert.deepEqual(core.proxies.twice, [2, 22, 200, 1100, 2000]);
  assert.equal(calls.length, 2);
});

test('M8.5.8n: a formula naming age waits for the core ages; the request carries the published ages; one not naming it does not wait', async () => {
  const gate = createCoreJobGate({ limit: 2 });
  const { client, calls } = fakeClient();
  let engineAges, engineColumns;
  const refresh = (c) => merge(c, sheet, engineColumns, { resolveAges: (core, req) => { void engineAges.request(core, req); }, clearAges: (core) => engineAges.clear(core) });
  engineAges = createEngineAges({ client, gate, onPublish: (c) => refresh(c) });
  engineColumns = createEngineColumns({ client, gate, onPublish: (c) => refresh(c) });
  const sheet = [{ name: 'kyr', formula: '[age] * 1000' }, { name: 'twice', formula: '[a] * 2' }];
  const core = makeCore({ ageModel: { text: '', units: 'ka', model: { depth: [0, 4], age: [0, 40] } } });
  refresh(core);
  assert.equal(core.ageAnalysis.state, 'pending');
  assert.deepEqual(core.columnsAnalysis, { state: 'pending' }, 'waits for the ages');
  assert.ok(coreEnginePending([core]));
  await engineAges.all([core]);
  await engineColumns.all([core]);
  assert.deepEqual(calls.map((c) => c.method), ['core.ages/1', 'core.columns/1'], 'the columns are sent once the ages are published');
  assert.deepEqual(core.proxies.kyr, [0, 10000, 20000, 30000, 40000]);
  assert.equal(core.columnsAnalysis.state, 'ready');

  const noAge = [{ name: 'twice', formula: '[a] * 2' }];
  const other = makeCore({ ageModel: { text: '', units: 'ka', model: { depth: [0, 4], age: [0, 40] } } });
  const { client: client2, calls: calls2 } = fakeClient();
  const ages2 = createEngineAges({ client: client2 }), columns2 = createEngineColumns({ client: client2 });
  merge(other, noAge, columns2, { resolveAges: (c, req) => { void ages2.request(c, req); }, clearAges: (c) => ages2.clear(c) });
  assert.equal(other.ageAnalysis.state, 'pending');
  assert.equal(other.columnsAnalysis.state, 'pending');
  await until(() => calls2.length === 2, 'both requests sent');
  assert.deepEqual(calls2.map((c) => c.method).sort(), ['core.ages/1', 'core.columns/1'], 'a formula without age is sent at once');
});

test('M8.5.8n: a failed prerequisite sends nothing and leaves its own error on show', async () => {
  const { client, calls } = fakeClient();
  const engine = createEngineColumns({ client });
  const core = makeCore();
  core.depthAnalysis = { state: 'error', code: 'INTERNAL', field: null };
  const columns = SHEET();
  applyComputedColumns(merge(core, []), columns, fxText, engine);
  assert.equal(calls.length, 0);
  assert.equal(core.columnsAnalysis, undefined);
  assert.equal(coreEngineNotice([core]), core.depthAnalysis);
  delete core.depthAnalysis;
  core.ageModelAnalysis = { state: 'error', code: 'LIMIT_EXCEEDED', field: 'text' };   // the core keeps its last model (Z5): not a reason to wait
  applyComputedColumns(merge(core, []), SHEET(), fxText, engine);
  await engine.all([core]);
  assert.equal(calls.length, 1);
  assert.equal(core.columnsAnalysis.state, 'ready');
  core.ageModelAnalysis = { state: 'pending' };
  const waiting = createEngineColumns({ client });
  applyComputedColumns(merge(core, []), SHEET(), fxText, waiting);
  assert.deepEqual(core.columnsAnalysis, { state: 'pending' }, 'a pending age model is waited for');
  assert.equal(calls.length, 1);
});

test('M8.5.8n: a core without rows sends nothing and shows what the JavaScript path shows (empty columns, formula errors)', () => {
  const { client, calls } = fakeClient();
  const engine = createEngineColumns({ client });
  const empty = () => ({ id: 'e', depth: null, age: null, proxies: {}, src: {} });
  const columns = [{ name: 'k', formula: '1 + 1' }, { name: 'bad', formula: '[nope]' }, { name: 'syntax', formula: '(1' }];
  const on = empty(); applyComputedColumns(on, columns, fxText, engine);
  const onErrors = columns.map((c) => formulaErrorOf(on, c));
  const off = empty(); applyComputedColumns(off, columns, fxText);
  assert.equal(calls.length, 0);
  assert.equal(on.columnsAnalysis, undefined);
  assert.deepEqual(on.proxies, off.proxies);
  assert.deepEqual(on.proxies.k, []);
  assert.deepEqual(onErrors, columns.map((c) => formulaErrorOf(off, c)));
  assert.deepEqual(onErrors.map((e) => e !== null), [false, true, true]);
});

test('M8.5.8n: the page refuses tooManyCols and tooLong itself (texts as JavaScript) and sends the rest', async () => {
  const { client, calls } = fakeClient();
  const engine = createEngineColumns({ client });
  const sheet = () => [{ name: 'long', formula: `[a] + "${'y'.repeat(4096)}"` }, ...Array.from({ length: 257 }, (_, i) => ({ name: `k${i}`, formula: '[a] + 1' }))];
  const onCols = sheet(), core = merge(makeCore(), onCols, engine);
  await engine.all([core]);
  merge(core, onCols, engine);
  const offCols = sheet();
  assert.equal(calls[0].req.inputs.settings.formulas.length, 255);
  const offCore = merge(makeCore(), offCols);
  assert.deepEqual(onCols.map((c) => formulaErrorOf(core, c)), offCols.map((c) => formulaErrorOf(offCore, c)));
  assert.match(formulaErrorOf(core, onCols[0]), /4096/);
  assert.match(formulaErrorOf(core, onCols[257]), /256/);
});

test('M8.5.8n: decodeColumnErrors reads keys and complete arguments (outside the BMP whole) and refuses malformed columns', () => {
  const errors = [null, { key: 'badChar', arg: '\u{1F600}' }, { key: 'noCol', arg: '' }, { key: 'incomplete', arg: null }, { key: 'tooCostly', arg: 'movavg' }, { key: 'noCol', arg: 'é'.repeat(300) }];
  assert.deepEqual(decodeColumnErrors(packErrors(errors), errors.length), errors);
  const text = fxText(columnFormulaError('badChar', '\u{1F600}'));
  assert.ok(text.includes('\u{1F600}'), `the whole character is shown: ${text}`);
  assert.equal(fxText(columnFormulaError('tooCostly', 'movavg')), fxText({ key: 'tooCostly', args: { v: 'movavg', n: 1e8, m: 64 } }));
  const bad = (mutate, field) => { const cols = packErrors(errors); mutate(cols); assert.throws(() => decodeColumnErrors(cols, errors.length), (e) => e.code === 'INTERNAL' && e.field === field); };
  bad((c) => c.error_key.data.pop(), 'error_key');
  bad((c) => { c.error_key.data[0] = 17; }, 'error_key');
  bad((c) => { c.error_arg_offsets.data[0] = 1; }, 'error_arg_offsets');
  bad((c) => { c.error_arg_offsets.data[3] = 0; }, 'error_arg_offsets');
  bad((c) => c.error_arg_bytes.data.push(1), 'error_arg_bytes');
  bad((c) => { c.error_arg_bytes.data[0] = 0xff; }, 'error_arg_bytes');
  bad((c) => { c.error_key.data[0] = CODES.get('incomplete'); c.error_key.data[1] = CODES.get('incomplete'); }, 'error_arg_bytes');
  assert.throws(() => decodeColumnErrors(undefined, 1), (e) => e.code === 'INTERNAL');
});

test('M8.5.8n: a result of the wrong shape is an engine fault, shown as INTERNAL', async () => {
  const { client } = fakeClient((req, data) => { const r = contractEngine(req.inputs.settings, data); r.tables.columns.pop(); return r; });
  const engine = createEngineColumns({ client });
  const core = merge(makeCore(), SHEET(), engine);
  await engine.all([core]);
  assert.deepEqual(core.columnsAnalysis, { state: 'error', code: 'INTERNAL', field: 'tables.columns' });
});

test('M8.5.8n: every fixture through the engine path gives the JavaScript path\'s values (Z11) and error texts; the request is the fixture\'s', async () => {
  assert.equal(pageRequest, columnsRequest, 'the fixtures record the page\'s own request');
  const files = readdirSync(FIXTURE_DIR).filter((f) => f.endsWith('.json'));
  let compared = 0;
  for (const file of files) {
    const doc = JSON.parse(readFileSync(path.join(FIXTURE_DIR, file), 'utf8'));
    if (doc.inputs.data_values_file) continue;
    const data = doc.inputs.data_columns, axis = doc.page_core.axis, proxies = {};
    doc.inputs.settings.columns.forEach((c, j) => { proxies[c.name] = data[`c${j}`]; });
    const core = () => ({ id: doc.page_core.id ?? 'core-a', depth: axis === 'depth' ? data.x : null, age: data.age ?? (axis === 'age' ? data.x : null), proxies: { ...proxies }, src: {} });
    const sheet = () => structuredClone(doc.page?.formulas ?? doc.inputs.settings.formulas);
    const full = doc.expected.full_args ?? {}, errs = new Map(doc.expected.summary.errors.map((e) => [e.index, { key: e.key, arg: full[e.index] ?? e.arg }]));
    const answer = () => ({
      tables: { columns: doc.expected.tables.columns.columns.map(({ name }) => ({ name, unit: '', values: doc.expected.columns[name] })) },
      columns: packErrors(doc.inputs.settings.formulas.map((_, k) => errs.get(k) ?? null)), summary: doc.expected.summary,
    });
    const { client, calls } = fakeClient(answer);
    const engine = createEngineColumns({ client });
    const onCols = sheet(), on = core();
    applyComputedColumns(on, onCols, fxText, engine);
    await engine.all([on]);
    assert.deepEqual(calls[0].req.inputs.settings, doc.inputs.settings, `${file}: the settings sent`);
    assert.equal(on.columnsAnalysis?.state, 'ready', `${file}: ${JSON.stringify(on.columnsAnalysis)}`);
    const on2 = Object.assign(on, { proxies: { ...proxies }, src: {} }); applyComputedColumns(on2, onCols, fxText, engine);   // a fresh merge of the same core
    assert.equal(calls.length, 1, `${file}: answered from the cache`);
    const offCols = sheet(), off = core(); applyComputedColumns(off, offCols, fxText);
    assert.deepEqual(onCols.map((c) => formulaErrorOf(on2, c)), offCols.map((c) => formulaErrorOf(off, c)), `${file}: the same error texts`);
    assert.deepEqual(Object.keys(on2.proxies), Object.keys(off.proxies), `${file}: the same columns`);
    doc.inputs.settings.formulas.forEach((f, k) => {
      if (errs.has(k)) return;
      const cls = doc.expected.fragile.includes(k) ? 'exact' : doc.expected.tolerance[k];
      off.proxies[f.name].forEach((v, i) => assert.ok(withinClass(on2.proxies[f.name][i], finiteOrMissing(v), cls), `${file} ${f.name}[${i}]: ${on2.proxies[f.name]} vs ${off.proxies[f.name]}`));
    });
    compared++;
  }
  assert.ok(compared >= 60, `fixtures compared: ${compared}`);
});

// ---- the card's "Also" fixes of the JavaScript path ----------------------------------------------------------------------------

test('M8.5.8n Also (1): with interp on, an inherited name ([constructor], [toString]…) is noCol, not a browser error', () => {
  for (const name of ['constructor', 'toString', 'valueOf', 'hasOwnProperty', '__proto__']) {
    const columns = [{ name: 'x', formula: `[${name}]` }], c = { id: 'c', depth: [0, 1], age: null, proxies: { a: [1, 2] }, src: {} };
    applyComputedColumns(c, columns, (e) => (e.key ? `${e.key}:${e.args?.v}` : `browser:${e.message}`));
    assert.equal(formulaErrorOf(c, columns[0]), `noCol:${name}`, name);
  }
});

test('M8.5.8n Also (4): a core cell that is not a finite number (from a project file) is missing for formulas, as the engine receives it', () => {
  const columns = [{ name: 'on', formula: '[a]' }, { name: 'off', formula: '[a] + 0', interp: false }, { name: 'pick', formula: 'if([a], 1, 2)', interp: false }, { name: 'n', formula: 'count([a])' }];
  const c = { id: 'c', depth: [0, 1, 2, 3, 4], age: null, proxies: { a: [1, '7', 3, true, 5] }, src: { a: 'imp' } };
  const request = columnsRequest(c, columns);
  applyComputedColumns(c, columns, (e) => e.key);
  assert.deepEqual(request.columns.c0, [1, null, 3, null, 5], 'sent missing');
  assert.deepEqual(c.proxies.on, [1, 2, 3, 4, 5], 'filled between its neighbours, as the method does (not the text "7" as an anchor)');
  assert.deepEqual(c.proxies.off, [1, null, 3, null, 5]);
  assert.deepEqual(c.proxies.pick, [1, null, 1, null, 1], 'a text is not true');
  assert.deepEqual(c.proxies.n, [5, 5, 5, 5, 5], 'count of the filled column');
  assert.deepEqual(c.proxies.a, [1, '7', 3, true, 5], 'the core column itself is not changed');
  const engine = contractEngine(request.settings, request.columns);
  assert.deepEqual(engine.tables.columns.map((col) => col.values), [c.proxies.on, c.proxies.off, c.proxies.pick, c.proxies.n]);
});

test('M8.5.8n Also: COL() in the free sheet looks names up as own columns of the core (constructor, toString… are noCol)', () => {
  const core = { id: 'c', name: 'Core', depth: [0, 1], age: null, proxies: { a: [1, 2] } };
  for (const name of ['constructor', 'toString', '__proto__', 'valueOf']) {
    const out = evalCells({ A1: `=COL("${name}")` }, (n, coreName) => freeCellColumn([core], core, n, coreName));
    assert.equal(out.A1?.err?.key, 'noCol', name);
  }
  const ok = evalCells({ A1: '=SUM(COL("a"))', A2: '=COL("depth")', A3: '=COL("a", "Core")', A4: '=COL("a", "Nope")' }, (n, coreName) => freeCellColumn([core], core, n, coreName));
  assert.equal(ok.A1, 3);
  assert.equal(ok.A2, 0.5);
  assert.equal(ok.A3, 1.5);
  assert.equal(ok.A4.err.key, 'noCore');
});

// ---- decision P22 (card M8.5.8p4): errors per core, the same with the engine on and off ------------------------------------------------

test('P22: with the engine, each core keeps its own error (one failing, one computing, one failing differently), as without it', async () => {
  const sheet = () => [{ name: 'x', formula: '[b] / [c]' }];
  const cores = () => [
    makeCore({ id: 'k1', name: 'K1', imp: { depth: [0, 1], age: null, proxies: { a: [1, 2] } } }),
    makeCore({ id: 'k2', name: 'K2', imp: { depth: [0, 1], age: null, proxies: { b: [1, 2], c: [2, 4] } } }),
    makeCore({ id: 'k3', name: 'K3', imp: { depth: [0, 1], age: null, proxies: { b: [1, 2] } } })];
  const { client } = fakeClient();
  const engine = createEngineColumns({ client });
  const onCols = sheet(), on = cores();
  for (const c of on) merge(c, onCols, engine);
  await engine.all(on);
  for (const c of on) merge(c, onCols, engine);   // the fresh merge after the publications
  const offCols = sheet(), off = cores().map((c) => merge(c, offCols));
  const onErrors = on.map((c) => formulaErrorOf(c, onCols[0])), offErrors = off.map((c) => formulaErrorOf(c, offCols[0]));
  assert.deepEqual(onErrors, offErrors, 'the same errors per core engine on and off');
  assert.deepEqual(offErrors.map((e) => e !== null), [true, false, true]);
  assert.equal(offErrors[0], fxText({ key: 'noCol', args: { v: 'b' } }));
  assert.equal(offErrors[2], fxText({ key: 'noCol', args: { v: 'c' } }), 'a different error, also kept');
  assert.deepEqual(on[1].proxies.x, [0.5, 0.5]);
});

test('P22: while a newer engine request is pending, a core keeps the errors it last had; the answer replaces them', async () => {
  const releases = [];
  const { client } = fakeClient((req, data, opts) => new Promise((resolve, reject) => {
    releases.push(() => resolve(contractEngine(req.inputs.settings, data)));
    opts.signal.addEventListener('abort', () => reject(Object.assign(new Error('cancelled'), { name: 'AbortError' })));
  }));
  const engine = createEngineColumns({ client });
  const columns = [{ name: 'bad', formula: 'nosuch([a])' }, { name: 'ok', formula: '[a] + 1' }], core = merge(makeCore(), columns, engine);
  await until(() => releases.length === 1, 'first request');
  releases[0]();
  await engine.all([core]);
  merge(core, columns, engine);
  const error = formulaErrorOf(core, columns[0]);
  assert.match(error, /nosuch/);
  core.edits = { a: { 1: { v: 11 } } };   // new inputs: a new request, pending
  merge(core, columns, engine);
  assert.deepEqual(core.columnsAnalysis, { state: 'pending' });
  assert.equal(formulaErrorOf(core, columns[0]), error, 'kept while pending');
  assert.equal(formulaErrorOf(core, columns[1]), null);
  columns[0].formula = '[a] * 3';
  merge(core, columns, engine);
  await until(() => releases.length === 3, 'third request');
  assert.equal(formulaErrorOf(core, columns[0]), error, 'still the last answer while the fixed formula is pending');
  releases[2]();
  await engine.all([core]);
  merge(core, columns, engine);
  assert.equal(formulaErrorOf(core, columns[0]), null, 'the answer clears it');
  assert.deepEqual(core.proxies.bad, [3, 33, 300, 1650, 3000]);
});
