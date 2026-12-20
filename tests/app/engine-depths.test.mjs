// Card M8.5.8l: depths of age-axis record series from `core.depths/1` (enginedepths.js + coredata.js hook), and the `__proto__` column fix.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createEngineDepths, coreEngineNotice, coreEnginePending } from '../../app/js/enginedepths.js';
import { createEngineAges } from '../../app/js/engineages.js';
import { createCoreJobGate } from '../../app/js/corejobs.js';
import { mergeCoreData } from '../../app/js/coredata.js';
import { readTableResult } from '../../app/js/tablesnapshot.js';
import { interpAge } from '../../app/js/core.js';
import { invertModel } from '../../app/js/log.js';

/** The columns of a table snapshot, as the engine would read them. */
const columnsOf = (snapshot) => readTableResult(JSON.parse(new TextDecoder().decode(snapshot.buffers.meta.data)),
  snapshot.buffers.values.data, snapshot.buffers.valid.data);

/**
 * A fake engine client that keeps the snapshots it is given (per owner and key) and answers through `handler(method, req, tables, opts,
 * call)`, where `tables` maps each input table name of the request to its columns.
 */
function fakeClient(handler) {
  const snapshots = new Map(), calls = [], restarts = [];   // token of a table's meta buffer -> its snapshot
  let forgetCalls = 0;
  const client = {
    async ensureTable(_owner, key, snapshot) {
      const meta = `${key}:${snapshot.identity}`;
      snapshots.set(meta, snapshot);
      return { identity: snapshot.identity, meta, values: `${key}:val`, valid: `${key}:ok` };
    },
    async run(method, req, opts) {
      calls.push({ method, req });
      const tables = {};
      for (const name of ['age_model', 'query']) if (snapshots.has(req.inputs[name])) tables[name] = columnsOf(snapshots.get(req.inputs[name]));
      return handler(method, req, tables, opts, calls.length);
    },
    forget() { forgetCalls++; },
    async restart(opts) { restarts.push(opts); },
  };
  return { client, calls, restarts, forgets: () => forgetCalls };
}

/** `core.depths/1` and `core.ages/1` computed by the JavaScript reference (contract §9.8, §9.10). */
function referenceEngine(method, _req, tables) {
  const model = { depth: tables.age_model[0].values, age: tables.age_model[1].values };
  const query = tables.query[0].values;
  if (method === 'core.depths/1') {
    const inverse = invertModel(model);
    const values = query.map((a) => (a == null ? null : interpAge(inverse, a)));
    return { tables: { depths: [{ name: 'depth', unit: 'm', values }] }, summary: { rows: query.length, outside: values.filter((v, i) => v == null && query[i] != null).length } };
  }
  const values = query.map((d) => (d == null ? null : interpAge(model, d)));
  return { tables: { ages: [{ name: 'age', unit: 'ka', values }] }, summary: { rows: query.length, outside: 0 } };
}

async function until(ready, what) {
  for (let turn = 0; turn < 10000; turn++) { if (ready()) return; await new Promise((r) => setImmediate(r)); }
  throw new Error(`never happened: ${what}`);
}

const MODEL = { depth: [0, 2, 4, 6], age: [0, 15.5, 31.25, 80] };
function makeCore({ model = MODEL, records } = {}) {
  return {
    units: 'm', sections: [], user: {}, depth: null, age: null, proxies: {}, src: {}, ageText: '',
    ageModel: { text: '', units: 'ka', model },
    imp: { depth: [0.5, 1.5, 3], age: [null, null, null], proxies: { Ca: [1, 2, 3] } },
    records: records ?? [
      { axis: 'age', series: [{ name: 'd18O', x: [1.1, 7.3, null, 90, 20.123456789], y: [3.1, 3.2, 3.3, 3.4, 3.5] }] },
      { axis: 'depth', series: [{ name: 'MS', x: [0.25, 2.5], y: [10, 20] }] },
      { axis: 'age', series: [{ name: 'TOC', x: [33.3], y: [0.7] }, { name: 'CaCO3', x: [], y: [] }] },
    ],
  };
}
const tableOf = (c) => ({ depth: c.depth, age: c.age, proxies: c.proxies, src: c.src });
function referenceTable(core) {
  const copy = { ...core, depth: null, age: null, proxies: {}, src: {} };
  mergeCoreData(copy);
  return tableOf(copy);
}
/** Bit-for-bit comparison of two merged tables (Object.is on every number, keys in order). */
function assertSameTable(actual, expected, message) {
  assert.deepEqual(Object.keys(actual.proxies), Object.keys(expected.proxies), `${message}: columns`);
  assert.deepEqual(actual.src, expected.src, `${message}: sources`);
  for (const key of ['depth', 'age']) {
    assert.equal(actual[key]?.length, expected[key]?.length, `${message}: ${key} length`);
    actual[key]?.forEach((v, i) => assert.ok(Object.is(v, expected[key][i]), `${message}: ${key}[${i}] ${v} vs ${expected[key][i]}`));
  }
  for (const [name, values] of Object.entries(expected.proxies)) {
    values.forEach((v, i) => assert.ok(Object.is(actual.proxies[name][i], v), `${message}: ${name}[${i}]`));
  }
}
const hooks = (engineDepths) => ({ resolveDepths: (c, req) => engineDepths.resolve(c, req), clearDepths: (c) => engineDepths.clear(c) });

test('M8.5.8l: pending leaves the age-axis series out (no JavaScript depths); ready publishes the table equal to the flag-off table bit for bit', async () => {
  let release;
  const { client, calls } = fakeClient((method, req, tables) => new Promise((resolve) => { release = () => resolve(referenceEngine(method, req, tables)); }));
  const published = [];
  const engineDepths = createEngineDepths({ client, onPublish: (c) => published.push(c) });
  const core = makeCore();
  mergeCoreData(core, hooks(engineDepths));
  assert.deepEqual(core.depthAnalysis, { state: 'pending' });
  assert.deepEqual(Object.keys(core.proxies), ['MS', 'Ca'], 'while pending, the age-axis series are absent from the merged table');
  assert.deepEqual(core.depth, [0.25, 0.5, 1.5, 2.5, 3]);
  assert.ok(coreEnginePending([core]));
  assert.deepEqual(coreEngineNotice([core]), { state: 'pending' });

  await until(() => release, 'core.depths/1 sent');
  assert.equal(calls[0].method, 'core.depths/1');
  assert.equal(calls[0].req.scope, 'core');
  assert.equal(calls[0].req.priority, 'interactive');
  assert.equal(calls[0].req.revision, 1);
  assert.deepEqual(calls[0].req.inputs.settings, { version: 1 });
  assert.deepEqual(Object.keys(calls[0].req.inputs).sort(), ['age_model', 'age_model_valid', 'age_model_values', 'query', 'query_valid', 'query_values', 'settings']);
  assert.match(calls[0].req.inputs.query, /^age_query:/, 'the query table has its own resident key; age_model is shared with core.ages/1');
  release();
  await engineDepths.all([core]);
  assert.equal(published.length, 1);
  assert.deepEqual(core.depthAnalysis, { state: 'ready', summary: { rows: 6, outside: 1 } });
  // The page answers a publication with a fresh merge, which finds the stored result.
  mergeCoreData(core, hooks(engineDepths));
  assert.equal(calls.length, 1, 'unchanged inputs are not sent again');
  assertSameTable(tableOf(core), referenceTable(core), 'engine on vs off');
  assert.ok(Object.keys(core.proxies).includes('CaCO3'), 'an empty series still gives its (empty) column, as in JavaScript');
  assert.equal(coreEngineNotice([core]), null);
});

test('M8.5.8l: unchanged inputs are not sent again; a changed record or model sends a new revision and the older one is cancelled and never published', async () => {
  const resolvers = [], signals = [], targets = [];
  const { client, calls } = fakeClient((method, req, tables, opts) => {
    signals.push(opts.signal); targets.push(req.target);
    return new Promise((resolve) => resolvers.push(() => resolve(referenceEngine(method, req, tables))));
  });
  const published = [];
  const engineDepths = createEngineDepths({ client, onPublish: (c) => published.push(c) });
  const core = makeCore();
  mergeCoreData(core, hooks(engineDepths));
  mergeCoreData(core, hooks(engineDepths));
  await until(() => resolvers.length === 1, 'first request');
  mergeCoreData(core, hooks(engineDepths));
  await new Promise((r) => setImmediate(r));
  assert.equal(calls.length, 1, 'a running request with the same inputs is not sent again');

  core.records[0].series[0].x = [1.1, 7.3, null, 90, 21];   // an edited record supersedes the running request
  mergeCoreData(core, hooks(engineDepths));
  await until(() => resolvers.length === 2, 'second request');
  assert.equal(signals[0].aborted, true, 'the superseded request is cancelled');
  assert.equal(targets[0], targets[1], 'one session-local target per core');
  assert.deepEqual(calls.map((c) => c.req.revision), [1, 2]);
  resolvers[0]();
  await new Promise((r) => setImmediate(r));
  assert.equal(published.length, 0, 'a stale result is never published');
  assert.deepEqual(core.depthAnalysis, { state: 'pending' });
  resolvers[1]();
  await engineDepths.all([core]);
  assert.equal(published.length, 1);
  mergeCoreData(core, hooks(engineDepths));
  assertSameTable(tableOf(core), referenceTable(core), 'after superseding');

  // Removing the age model clears the state; the series disappear as in JavaScript.
  core.ageModel.model = null;
  mergeCoreData(core, hooks(engineDepths));
  assert.equal(core.depthAnalysis, undefined);
  assertSameTable(tableOf(core), referenceTable(core), 'without a model');
});

test('M8.5.8l: a failure is visible, nothing is computed in JavaScript, and Retry recovers', async () => {
  let fail = true;
  const { client, restarts } = fakeClient((method, req, tables) => (fail
    ? Promise.reject(Object.assign(new Error('bad'), { code: 'UNSUPPORTED_INPUT', field: 'age_model.depth' }))
    : referenceEngine(method, req, tables)));
  const published = [];
  const engineDepths = createEngineDepths({ client, onPublish: (c) => published.push(c) });
  const core = makeCore();
  mergeCoreData(core, hooks(engineDepths));
  await engineDepths.all([core]);
  assert.deepEqual(core.depthAnalysis, { state: 'error', code: 'UNSUPPORTED_INPUT', field: 'age_model.depth' });
  mergeCoreData(core, hooks(engineDepths));   // the refresh after the publication keeps the error and sends nothing
  assert.deepEqual(core.depthAnalysis, { state: 'error', code: 'UNSUPPORTED_INPUT', field: 'age_model.depth' });
  assert.deepEqual(Object.keys(core.proxies), ['MS', 'Ca'], 'no JavaScript fallback: the age-axis series stay out');
  assert.deepEqual(coreEngineNotice([core]), core.depthAnalysis);
  assert.equal(coreEnginePending([core]), false);
  assert.equal(published.length, 1);
  assert.deepEqual(restarts, [], 'a refused input does not restart the engine');

  fail = false;
  await engineDepths.retryFailed([core]);
  assert.equal(core.depthAnalysis.state, 'ready');
  mergeCoreData(core, hooks(engineDepths));
  assertSameTable(tableOf(core), referenceTable(core), 'after Retry');
});

test('M8.5.8l: one retry after INVALID_BUFFER, one automatic restart on ENGINE_UNAVAILABLE, then the error shows', async () => {
  const notices = [];
  const { client, restarts, forgets } = fakeClient((method, req, tables, _opts, call) => {
    if (call === 1) return Promise.reject(Object.assign(new Error('lost'), { code: 'INVALID_BUFFER' }));
    if (call === 2) return Promise.reject(Object.assign(new Error('died'), { code: 'ENGINE_UNAVAILABLE' }));
    return referenceEngine(method, req, tables);
  });
  const engineDepths = createEngineDepths({ client, onNotice: (k) => notices.push(k) });
  const core = makeCore();
  mergeCoreData(core, hooks(engineDepths));
  await engineDepths.all([core]);
  assert.equal(core.depthAnalysis.state, 'ready');
  assert.equal(forgets(), 1);
  assert.deepEqual(restarts, [{ automatic: true }]);
  assert.deepEqual(notices, ['engine.restarted']);

  const down = fakeClient(() => Promise.reject(Object.assign(new Error('died'), { code: 'ENGINE_UNAVAILABLE' })));
  const failing = createEngineDepths({ client: down.client });
  const other = makeCore();
  mergeCoreData(other, hooks(failing));
  await failing.all([other]);
  assert.deepEqual(down.restarts, [{ automatic: true }], 'the engine is restarted automatically once only');
  assert.equal(down.calls.length, 2);
  assert.deepEqual(other.depthAnalysis, { state: 'error', code: 'ENGINE_UNAVAILABLE', field: null });
});

test('M8.5.8l: cores wait behind the gate; releaseAll cancels without publishing; flag off and no age-axis series send nothing', async () => {
  const gate = createCoreJobGate({ limit: 1 });
  const resolvers = [];
  const { client, calls } = fakeClient((method, req, tables) => new Promise((resolve) => resolvers.push(() => resolve(referenceEngine(method, req, tables)))));
  const published = [];
  const engineDepths = createEngineDepths({ client, gate, onPublish: (c) => published.push(c) });
  const [a, b] = [makeCore(), makeCore()];
  mergeCoreData(a, hooks(engineDepths));
  await until(() => calls.length === 1, 'core a runs');
  mergeCoreData(b, hooks(engineDepths));
  await until(() => gate.stats().waiting === 1, 'core b waits');
  engineDepths.releaseAll();
  resolvers[0]();
  await engineDepths.all([a, b]);
  assert.equal(published.length, 0);
  assert.deepEqual(gate.stats(), { holders: 0, waiting: 0 });
  assert.equal(calls.length, 1, 'the released waiter never ran');

  const onlyDepth = makeCore({ records: [{ axis: 'depth', series: [{ name: 'MS', x: [1], y: [2] }] }] });
  mergeCoreData(onlyDepth, hooks(engineDepths));
  assert.equal(onlyDepth.depthAnalysis, undefined);
  const emptySeries = makeCore({ records: [{ axis: 'age', series: [{ name: 'X', x: [], y: [] }] }] });
  mergeCoreData(emptySeries, hooks(engineDepths));
  assert.equal(emptySeries.depthAnalysis, undefined, 'no query row: nothing to send');
  assertSameTable(tableOf(emptySeries), referenceTable(emptySeries), 'empty age-axis series');
  assert.equal(calls.length, 1);

  const plain = makeCore();
  mergeCoreData(plain);
  assert.equal(plain.depthAnalysis, undefined, 'flag off: no state');
  assert.deepEqual(Object.keys(plain.proxies), ['d18O', 'MS', 'TOC', 'CaCO3', 'Ca'], 'flag off: JavaScript depths as before');
});

test('M8.5.8l: a core with engine ages and engine depths publishes through fresh merges, ends equal to JavaScript and does not loop', async () => {
  const { client, calls } = fakeClient((method, req, tables) => referenceEngine(method, req, tables));
  const gate = createCoreJobGate({ limit: 2 });
  let engineAges = null, engineDepths = null;
  const published = [];
  const refresh = (c) => mergeCoreData(c, {
    resolveAges: (core, req) => { void engineAges.request(core, req); }, clearAges: (core) => engineAges.clear(core), ...hooks(engineDepths),
  });
  engineAges = createEngineAges({ client, gate, onPublish: (c) => { published.push('ages'); refresh(c); } });
  engineDepths = createEngineDepths({ client, gate, onPublish: (c) => { published.push('depths'); refresh(c); } });
  const settle = async (cores) => { await engineDepths.all(cores); await engineAges.all(cores); };   // app.js::settleCoreAges
  const core = makeCore();
  refresh(core);
  await settle([core]);
  for (let turn = 0; turn < 50; turn++) await new Promise((r) => setImmediate(r));
  assert.equal(core.depthAnalysis.state, 'ready');
  assert.equal(core.ageAnalysis.state, 'ready');
  const depthRuns = calls.filter((c) => c.method === 'core.depths/1').length, ageRuns = calls.filter((c) => c.method === 'core.ages/1').length;
  assert.equal(depthRuns, 1);
  assert.ok(ageRuns <= 2, `at most one ages run before and one after the depths arrived (${ageRuns})`);
  assert.equal(published.filter((p) => p === 'depths').length, 1);
  const runs = calls.length;
  refresh(core);
  await settle([core]);
  assert.equal(calls.length, runs, 'a further refresh hits both caches');
  assertSameTable(tableOf(core), referenceTable(core), 'ages and depths from the engine');
});

test('M8.5.8l (Also, from M8.5.8g): an imported column named __proto__ becomes an own column and the prototype stays', () => {
  const core = makeCore({ records: [] });
  core.imp = { depth: [1, 2], age: null, proxies: JSON.parse('{"__proto__": [5, 6], "Ca": [1, 2]}') };
  mergeCoreData(core);
  assert.equal(Object.getPrototypeOf(core.proxies), Object.prototype, 'the prototype of proxies is not replaced');
  assert.equal(Object.getPrototypeOf(core.src), Object.prototype);
  assert.deepEqual(Object.keys(core.proxies), ['__proto__', 'Ca']);
  assert.ok(Object.hasOwn(core.proxies, '__proto__'));
  assert.deepEqual(core.proxies['__proto__'], [5, 6]);
  assert.equal(core.src['__proto__'], 'imp');
  assert.deepEqual(Object.keys({ ...core.proxies }), ['__proto__', 'Ca'], 'a spread (computedcolumns.js) still sees the column');
  // A manual column and an age-axis record with that name go the same way.
  const manual = makeCore({ records: [{ axis: 'age', series: [{ name: '__proto__', x: [10], y: [7] }] }] });
  manual.imp = null;
  mergeCoreData(manual);
  assert.ok(Object.hasOwn(manual.proxies, '__proto__'));
  assert.equal(manual.src['__proto__'], 'rec');
  assert.equal(Object.getPrototypeOf(manual.proxies), Object.prototype);
});
