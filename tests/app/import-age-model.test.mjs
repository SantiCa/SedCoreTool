// Decision P23 (card M8.5.8p4): an import that brings an age text merges its age-only and depth rows with that text's model, parsed in
// JavaScript or, with the engine experiment on, from `core.age_model/1` (geo.js::planCoreImport, used by multiproxy.js::addImported).
// Expected tables are written by hand: with the model 0,0 / 20,10 an age of 5 lies at depth 10; with 0,0 / 20,20 at depth 5.
import test from 'node:test';
import assert from 'node:assert/strict';
import { planCoreImport, importNeedsAgeModel } from '../../app/js/geo.js';
import { createEngineAgeModel } from '../../app/js/engineagemodel.js';
import { parseAgeModel, parseAgeModelDetailed } from '../../app/js/core.js';

const OLD = '0,0\n20,20', NEW = '0,0\n20,10';
const engineError = (code, field = null) => Object.assign(new Error(code), { name: 'EngineError', code, field });
const abortError = () => Object.assign(new Error('cancelled'), { name: 'AbortError' });

/** A core with depth rows (Fe at 0, 10, 20) imported earlier and the age model OLD. */
const depthCore = () => ({ id: 'k', name: 'K', depth: [0, 10, 20], imp: { depth: [0, 10, 20], age: null, proxies: { Fe: [1, 2, 3] } },
  ageModel: { text: OLD, units: 'ka', model: parseAgeModel(OLD) } });
/** An age-only table: Ca = 7 at 5 ka. */
const ageOnly = () => ({ depth: null, age: [5], proxies: { Ca: [7] } });
const snapshot = (core) => structuredClone({ imp: core.imp, depth: core.depth, ageModel: core.ageModel });

const MERGED_NEW = { depth: [0, 10, 10, 20], age: [null, null, 5, null], proxies: { Fe: [1, 2, null, 3], Ca: [null, null, 7, null] } };
const MERGED_OLD = { depth: [0, 5, 10, 20], age: [null, 5, null, null], proxies: { Fe: [1, null, 2, 3], Ca: [null, 7, null, null] } };

/** The result of `core.age_model/1` for `text`, computed by the JavaScript reference (contract §9.11). */
function ageModelResult(text) {
  const { model } = parseAgeModelDetailed(text);
  const columns = model ? [['depth', model.depth], ['age', model.age]] : [['depth', []], ['age', []]];
  return { tables: { model: columns.map(([name, values]) => ({ name, unit: '', values: Array.from(values) })) }, summary: { rows: model ? model.depth.length : 0, reversals: model?.reversals ?? 0 } };
}

/** A fake engine client answering `answer(text)`; with `hold` the calls stay open until the test settles them. */
function fakeClient({ answer = ageModelResult, hold = false } = {}) {
  const calls = [];
  const client = {
    runWithText(method, req, opts = {}) {
      const call = { method, text: req.texts.text };
      calls.push(call);
      return new Promise((resolve, reject) => {
        call.resolve = () => resolve(answer(call.text));
        opts.signal?.addEventListener('abort', () => reject(abortError()), { once: true });
        if (!hold) { try { resolve(answer(call.text)); } catch (error) { reject(error); } }
      });
    },
  };
  return { client, calls };
}

/** An engine whose core already holds the model of its own text, as after opening the project. */
async function openedEngine(core, options) {
  const { client, calls } = fakeClient(options);
  const engine = createEngineAgeModel({ client });
  engine.request(core, core.ageModel.text);
  if (options?.hold) calls[0].resolve();
  await engine.all([core]);
  assert.equal(engine.stateOf(core)?.state, 'ready');
  return { engine, calls };
}

test('P23: which imports need a model: age-only rows meeting depth rows, either way round', () => {
  assert.equal(importNeedsAgeModel(depthCore(), ageOnly()), true);
  assert.equal(importNeedsAgeModel({ imp: ageOnly(), depth: [0] }, { depth: [1], age: null }), true);
  assert.equal(importNeedsAgeModel({ imp: null, depth: [0, 10] }, ageOnly()), true, 'age-only into a core with merged depths');
  assert.equal(importNeedsAgeModel(depthCore(), { depth: [5], age: null }), false);
  assert.equal(importNeedsAgeModel({ imp: ageOnly(), depth: null }, ageOnly()), false);
});

test('P23 (JavaScript): an age-only import that brings an age text merges with that text\'s model, writing nothing to the core', async () => {
  const core = depthCore(), before = snapshot(core);
  const plan = await planCoreImport(core, ageOnly(), NEW);
  assert.deepEqual(plan, { imp: MERGED_NEW }, 'Ca placed at depth 10 by the imported model (the previous model placed it at 5)');
  assert.deepEqual(snapshot(core), before, 'the core is written only by the caller');
  assert.deepEqual(await planCoreImport(core, ageOnly(), ''), { imp: MERGED_OLD }, 'without an age text: the core\'s current model, as before');
});

test('P23 (JavaScript): a depth import into an age-only core, and an age-only import into merged depths, use the imported model', async () => {
  const ageCore = { id: 'a', name: 'A', depth: null, imp: ageOnly(), ageModel: { text: OLD, units: 'ka', model: parseAgeModel(OLD) } };
  assert.deepEqual(await planCoreImport(ageCore, { depth: [0, 10, 20], age: null, proxies: { Fe: [1, 2, 3] } }, NEW),
    { imp: { depth: [0, 10, 10, 20], age: [null, 5, null, null], proxies: { Ca: [null, 7, null, null], Fe: [1, null, 2, 3] } } });
  const merged = { id: 'm', name: 'M', depth: [0, 20], imp: null, ageModel: { text: OLD, units: 'ka', model: parseAgeModel(OLD) } };
  assert.deepEqual(await planCoreImport(merged, ageOnly(), NEW), { imp: { depth: [10], age: [5], proxies: { Ca: [7] } } });
  assert.deepEqual(await planCoreImport(merged, ageOnly(), null), { imp: { depth: [5], age: [5], proxies: { Ca: [7] } } });
});

test('P23 (JavaScript): a text whose model cannot place the rows rejects the import (null) and leaves the core as it was', async () => {
  const core = depthCore(), before = snapshot(core);
  assert.deepEqual(await planCoreImport(core, ageOnly(), '0,10\n20,0'), { imp: null }, 'ages decreasing with depth: not invertible');
  assert.deepEqual(snapshot(core), before);
});

test('P23 (engine): the import waits for core.age_model/1 of the imported text and merges with that model', async () => {
  const core = depthCore();
  const { engine, calls } = await openedEngine(core);
  const plan = await planCoreImport(core, ageOnly(), NEW, { engine });
  assert.deepEqual(plan, { imp: MERGED_NEW });
  assert.deepEqual(calls.map((c) => c.text), [OLD, NEW], 'the imported text was sent to the engine');
  assert.deepEqual(core.imp, depthCore().imp, 'imported data written only by the caller');
  assert.equal(core.ageModel.text, OLD, 'the text written only by the caller');
  assert.deepEqual(core.ageModel.model.age, [0, 10], 'the published model is the imported text\'s, which the caller then stores');
});

test('P23 (engine): a refusal rejects that core visibly and leaves it as it was (text, imported data, model)', async () => {
  const core = depthCore(), before = snapshot(core);
  const { engine, calls } = await openedEngine(core, { answer: (text) => { if (text === NEW) throw engineError('UNSUPPORTED_INPUT', 'text'); return ageModelResult(text); } });
  const plan = await planCoreImport(core, ageOnly(), NEW, { engine });
  assert.deepEqual(plan, { failure: { code: 'UNSUPPORTED_INPUT', field: 'text' } });
  await engine.all([core]);
  assert.deepEqual(calls.map((c) => c.text), [OLD, NEW, OLD], 'the core\'s own text is sent again after the failure');
  assert.equal(engine.stateOf(core)?.state, 'ready', 'no engine error is left on the core');
  assert.deepEqual(snapshot(core), before);
});

test('P23 (engine): an import interrupted while waiting (project replaced) writes nothing', async () => {
  const core = depthCore(), before = snapshot(core);
  const { engine, calls } = await openedEngine(core, { hold: true });
  let alive = true;
  const pending = planCoreImport(core, ageOnly(), NEW, { engine, alive: () => alive });
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(calls.length, 2, 'the imported text is being parsed');
  alive = false; engine.releaseAll();   // what closing the project does
  assert.deepEqual(await pending, { interrupted: true });
  assert.deepEqual(snapshot(core), before);
});

test('P23 (engine): a published model that cannot place the rows rejects the import and the core gets its own model back', async () => {
  const core = depthCore(), before = snapshot(core);
  const { engine, calls } = await openedEngine(core);
  assert.deepEqual(await planCoreImport(core, ageOnly(), '0,10\n20,0', { engine }), { imp: null });
  await engine.all([core]);
  assert.deepEqual(calls.map((c) => c.text), [OLD, '0,10\n20,0', OLD]);
  assert.deepEqual(snapshot(core), before);
});

test('P23 (engine): an import that needs no model sends nothing', async () => {
  const core = depthCore();
  const { engine, calls } = await openedEngine(core);
  assert.deepEqual(await planCoreImport(core, { depth: [0, 10, 20], age: null, proxies: { Mn: [4, 5, 6] } }, NEW, { engine }),
    { imp: { depth: [0, 10, 20], age: null, proxies: { Fe: [1, 2, 3], Mn: [4, 5, 6] } } });
  assert.equal(calls.length, 1);
});
