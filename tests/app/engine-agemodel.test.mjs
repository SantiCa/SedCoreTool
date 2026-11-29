// Card M8.5.8m: the age model from `core.age_model/1` and Bacon tables from `core.bacon/1` (engineagemodel.js), the age-box text written
// from the engine's numbers (agemodel.js::baconRowsText, decision Z7) and the saved age fields normalised on load (decision Z8).
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { createEngineAgeModel, ageParseOfResult, baconRowsOfResult } from '../../app/js/engineagemodel.js';
import { describeAgeModel, baconAgeText, baconBoxText, baconRowsText, savedAgeFields } from '../../app/js/agemodel.js';
import { createCoreJobGate } from '../../app/js/corejobs.js';
import { coreEngineNotice, coreEnginePending } from '../../app/js/enginedepths.js';
import { parseAgeModelDetailed, baconToAgeText } from '../../app/js/core.js';

const FIXTURES = new URL('../fixtures/age_model/', import.meta.url);
const fixture = (name) => JSON.parse(fs.readFileSync(new URL(`${name}.json`, FIXTURES), 'utf8'));
const names = (prefix) => fs.readdirSync(FIXTURES).filter((f) => f.startsWith(prefix) && f.endsWith('.json')).map((f) => f.slice(0, -5)).sort();
const engineError = (code, field = null) => Object.assign(new Error(field ? `${code}: ${field}` : code), { name: 'EngineError', code, field });
const abortError = () => Object.assign(new Error('cancelled'), { name: 'AbortError' });

/** The result of `core.age_model/1` for `text`, as the engine gives it (contract §9.11), computed by the JavaScript reference. */
function ageModelResult(text) {
  const { model, issue } = parseAgeModelDetailed(text);
  const columns = model ? [['depth', model.depth], ['age', model.age], ...(model.min ? [['age_min', model.min], ['age_max', model.max]] : [])] : [['depth', []], ['age', []]];
  return {
    tables: { model: columns.map(([name, values]) => ({ name, unit: '', values: Array.from(values) })) },
    summary: { rows: model ? model.depth.length : 0, reversals: model?.reversals ?? 0, range_ignored: model?.rangeIgnored ?? 0, bacon: !!model?.bacon,
      issue: issue?.kind ?? null, issue_depth: issue ? issue.depth : null },
  };
}

/** The result of `core.bacon/1` from the rows of a reference fixture. */
function baconResult(expected, settings) {
  const age = { 1: 'a', 1000: 'ka', 1000000: 'Ma' }[settings.age_divisor];
  return { tables: { rows: ['depth', 'age', 'age_min', 'age_max'].map((name) => ({ name, unit: name === 'depth' ? settings.depth_unit : age, values: expected.rows[name] })) },
    summary: { rows: expected.summary.rows } };
}

/**
 * A fake client: every call is recorded with its own control (`resolve`, `reject`) and answered by `answer(call)` unless held.
 * `answer` may return a value or throw; `hold: true` keeps calls open until the test settles them.
 */
function fakeClient({ answer = (call) => ageModelResult(call.texts.text), hold = false } = {}) {
  const calls = [], restarts = [];
  const client = {
    runWithText(method, req, opts = {}) {
      const call = { method, req, texts: req.texts, signal: opts.signal };
      calls.push(call);
      return new Promise((resolve, reject) => {
        call.resolve = resolve; call.reject = reject;
        opts.signal?.addEventListener('abort', () => reject(abortError()), { once: true });
        if (!hold) { try { resolve(answer(call)); } catch (error) { reject(error); } }
      });
    },
    async restart(options) { restarts.push(options); },
  };
  return { client, calls, restarts };
}

const newCore = (text = '') => ({ ageModel: { text, units: 'ka', model: null } });
const tick = () => new Promise((resolve) => setImmediate(resolve));

test('at opening a core has no model until its first result, which is published with the reference parse', async () => {
  const published = [], { client, calls } = fakeClient();
  const ages = createEngineAgeModel({ client, onPublish: (core, parsed) => published.push({ core, parsed }) });
  const core = newCore('0, 1\n10, 5\n20, 9');
  assert.deepEqual(ages.request(core, core.ageModel.text), { model: null, issue: null }, 'nothing parsed in JavaScript while pending');
  assert.equal(core.ageModel.model, null);
  assert.deepEqual(ages.stateOf(core), { state: 'pending' });
  assert.ok(coreEnginePending([core]), 'the Data tab and the exports wait for the age model too');
  await ages.all([core]);
  assert.equal(calls.length, 1);
  assert.deepEqual([calls[0].method, calls[0].req.scope, calls[0].req.priority, calls[0].req.inputs], ['core.age_model/1', 'core', 'interactive', { settings: { version: 1 } }]);
  assert.match(calls[0].req.target, /^[0-9a-f-]{36}$/);
  assert.deepEqual(core.ageModel.model, parseAgeModelDetailed(core.ageModel.text).model);
  assert.deepEqual(ages.stateOf(core), { state: 'ready' });
  assert.equal(published.length, 1);
  assert.equal(published[0].core, core);
  assert.deepEqual(published[0].parsed, parseAgeModelDetailed(core.ageModel.text));
  assert.equal(coreEnginePending([core]), false);
});

test('keystrokes supersede each other: only the last text is published, the older requests are aborted', async () => {
  const published = [], { client, calls } = fakeClient({ hold: true });
  const ages = createEngineAgeModel({ client, onPublish: (core, parsed) => published.push(parsed) });
  const core = newCore(), typed = ['0', '0,', '0,1', '0,1\n', '0,1\n1', '0,1\n10,5'];
  for (const text of typed) ages.request(core, text);
  await tick();
  assert.equal(calls.length, typed.length, 'each keystroke sends its text');
  assert.deepEqual(calls.map((c) => c.req.revision), [1, 2, 3, 4, 5, 6], 'the revision increases with every change');
  assert.deepEqual(calls.map((c) => c.signal.aborted), [true, true, true, true, true, false], 'the older requests are cancelled');
  calls[2].resolve(ageModelResult(typed[2]));                    // a late answer of an older request is never published
  await tick();
  assert.equal(published.length, 0);
  assert.deepEqual(ages.stateOf(core), { state: 'pending' });
  calls[5].resolve(ageModelResult(typed[5]));
  await ages.all([core]);
  assert.equal(published.length, 1);
  assert.deepEqual(core.ageModel.model, parseAgeModelDetailed(typed[5]).model);
});

test('while a new parse is pending the core keeps its last published model and the status says so (decision Z5)', async () => {
  const { client, calls } = fakeClient({ hold: true });
  const ages = createEngineAgeModel({ client });
  const core = newCore(), first = '0, 1\n10, 5', second = '0, 1\n10, 5\n20, 9';
  ages.request(core, first);
  calls[0].resolve(ageModelResult(first));
  await ages.all([core]);
  const model = core.ageModel.model;
  assert.equal(model.depth.length, 2);
  const parsed = ages.request(core, second);
  assert.equal(parsed.model, model, 'the request returns the last published model');
  assert.equal(core.ageModel.model, model);
  const status = describeAgeModel(parsed, 'ka', ages.stateOf(core));
  assert.deepEqual(status.parts.map((p) => p.key), ['age.ok', 'age.enginePending']);
  assert.equal(status.parts[0].values.n, 2, 'the status describes the model in use');
  assert.equal(status.warn, false);
  assert.equal(ages.request(core, second), parsed, 'an unchanged text is not sent again');
  assert.equal(calls.length, 2);
  calls[1].resolve(ageModelResult(second));
  await ages.all([core]);
  assert.equal(core.ageModel.model.depth.length, 3);
});

test('a failure is visible, changes no model and nothing is parsed in JavaScript instead', async () => {
  const published = [];
  let fail = false;
  const { client, calls } = fakeClient({ answer: (call) => { if (fail) throw engineError('LIMIT_EXCEEDED', 'text'); return ageModelResult(call.texts.text); } });
  const ages = createEngineAgeModel({ client, onPublish: (core, parsed) => published.push(parsed) });
  const opened = newCore();
  fail = true;
  ages.request(opened, '0, 1\n10, 5');
  await ages.all([opened]);
  assert.equal(opened.ageModel.model, null, 'a core that never had a result has no model');
  assert.deepEqual(ages.stateOf(opened), { state: 'error', code: 'LIMIT_EXCEEDED', field: 'text' });
  assert.deepEqual(coreEngineNotice([opened]), { state: 'error', code: 'LIMIT_EXCEEDED', field: 'text' }, 'the Data tab shows it');
  const status = describeAgeModel(ages.request(opened, '0, 1\n10, 5'), 'ka', ages.stateOf(opened));
  assert.deepEqual(status.parts.map((p) => [p.key, p.values.e]), [['age.none', undefined], ['age.engineError', 'LIMIT_EXCEEDED: text']]);
  assert.equal(status.warn, true);
  assert.equal(calls.length, 1, 'the failed text is not sent again by itself');
  fail = false;
  const core = newCore();
  ages.request(core, '0, 1\n10, 5');
  await ages.all([core]);
  const model = core.ageModel.model;
  fail = true;
  ages.request(core, '0, 1\n10, 5\n20, 9');
  await ages.all([core]);
  assert.equal(core.ageModel.model, model, 'a failed parse changes nothing (contract §9.4)');
  assert.equal(ages.stateOf(core).state, 'error');
  assert.equal(published.length, 3, 'each failure and each result is published so that the page shows it');
  fail = false;
  await ages.retryFailed([opened, core]);
  assert.deepEqual([ages.stateOf(opened), ages.stateOf(core)], [{ state: 'ready' }, { state: 'ready' }], 'Retry sends the failed texts again');
  assert.equal(core.ageModel.model.depth.length, 3);
});

test('an empty text means no model at once and sends nothing (decision Z6)', async () => {
  const { client, calls } = fakeClient();
  const ages = createEngineAgeModel({ client });
  const core = newCore();
  ages.request(core, '0, 1\n10, 5');
  await ages.all([core]);
  assert.ok(core.ageModel.model);
  assert.deepEqual(ages.request(core, ''), { model: null, issue: null });
  assert.equal(core.ageModel.model, null);
  assert.equal(ages.stateOf(core), undefined);
  assert.deepEqual(ages.request(core, 42), { model: null, issue: null }, 'a non-text value is no text');
  assert.equal(calls.length, 1);
  assert.deepEqual(ages.request(null, 'x'), { model: null, issue: null });
});

test('the engine is restarted once on ENGINE_UNAVAILABLE and the parse waits for a place in the core gate', async () => {
  let failures = 1;
  const notices = [], { client, calls, restarts } = fakeClient({ answer: (call) => { if (failures-- > 0) throw engineError('ENGINE_UNAVAILABLE'); return ageModelResult(call.texts.text); } });
  const gate = createCoreJobGate({ limit: 1 }), held = await gate.acquire();
  const ages = createEngineAgeModel({ client, gate, onNotice: (key) => notices.push(key) });
  const core = newCore();
  ages.request(core, '0, 1\n10, 5');
  await tick();
  assert.equal(calls.length, 0, 'waits in the gate');
  held();
  await ages.all([core]);
  assert.deepEqual([calls.length, restarts, notices], [2, [{ automatic: true }], ['engine.restarted']]);
  assert.deepEqual(ages.stateOf(core), { state: 'ready' });
});

test('the engine result reads as parseAgeModelDetailed on every age-model fixture', () => {
  const ageNames = names('age-');
  assert.equal(ageNames.length, 41);
  for (const name of ageNames) {
    const { inputs, expected } = fixture(name);
    const result = { tables: { model: Object.entries(expected.model).map(([column, values]) => ({ name: column, unit: '', values })) }, summary: expected.summary };
    const got = ageParseOfResult(result), want = parseAgeModelDetailed(inputs.text);
    if (want.issue) {
      assert.equal(got.model, null, name);
      assert.equal(got.issue.kind, want.issue.kind, name);
      assert.ok(got.issue.depth === want.issue.depth, `${name}: the depth named (-0 is written 0)`);
    } else assert.deepStrictEqual(got, want, name);
  }
});

test('a model result with a missing or non-finite value is an engine fault, never a model', () => {
  const result = ageModelResult('0, 1\n10, 5');
  result.tables.model[1].values[1] = null;
  assert.throws(() => ageParseOfResult(result), (error) => error.code === 'INTERNAL' && error.field === 'tables.model');
  assert.throws(() => ageParseOfResult({ tables: {}, summary: { rows: -1 } }), (error) => error.code === 'INTERNAL');
});

// Decision Z7: the box text written from the engine's numbers equals the text of `baconAgeText` (`baconToAgeText`) on every fixture.
const labels = { head: 'Bacon (generated_ages.txt): median and 95 % interval; depth in cm, age in ka', cols: 'depth, age, minimum age, maximum age' };
for (const name of names('bacon-')) {
  test(`the Bacon text from core.bacon/1 is byte-identical to baconToAgeText (${name})`, async () => {
    const { inputs, expected } = fixture(name), settings = inputs.settings;
    const options = { center: settings.center, depthUnit: settings.depth_unit, ageDiv: settings.age_divisor };
    const overflow = name === 'bacon-depth-overflow-mm';
    const { client, calls } = fakeClient({ answer: () => { if (overflow) throw engineError('UNSUPPORTED_INPUT', 'table_text'); return baconResult(expected, settings); } });
    const ages = createEngineAgeModel({ client }), core = newCore();
    const converted = ages.bacon(core, inputs.table_text, options);
    if (overflow) {
      // The engine refuses a conversion that is not finite (maintainer, 29 Nov 2026); JavaScript writes Infinity (a quirk for card M8.5.8p).
      await assert.rejects(converted, (error) => error.code === 'UNSUPPORTED_INPUT' && error.field === 'table_text');
      assert.ok(baconToAgeText(inputs.table_text, options).some((line) => line.startsWith('Infinity')));
      assert.throws(() => baconRowsOfResult(baconResult(expected, settings)), (error) => error.code === 'INTERNAL', 'a missing slot is never written');
      return;
    }
    const rows = await converted;
    assert.deepEqual(calls[0].req.inputs, { settings: { version: 1, center: settings.center, depth_unit: settings.depth_unit, age_divisor: settings.age_divisor } });
    assert.deepEqual(Object.keys(calls[0].texts), ['table_text']);
    const fromEngine = baconRowsText(rows, labels), fromJavaScript = baconAgeText(inputs.table_text, options, labels);
    assert.equal(fromEngine?.text ?? null, fromJavaScript?.text ?? null);
    assert.equal(fromEngine?.count ?? null, fromJavaScript?.count ?? null);
    if (fromEngine) assert.deepEqual(fromEngine.text.split('\n').slice(2), expected.text_lines, 'the lines recorded by the fixture');
    else assert.equal(expected.summary.rows < 2, true);
  });
}

test('baconBoxText builds the same text through the engine and through JavaScript, and a refusal writes nothing', async () => {
  const { inputs, expected } = fixture('bacon-mean-cm-ka'), settings = inputs.settings;
  const translate = (key, values = {}) => `${key}(${Object.values(values).join('|')})`;
  const source = { name: 'f.txt', depthUnit: settings.depth_unit, ageUnit: 'ka', center: settings.center };
  const { client } = fakeClient({ answer: () => baconResult(expected, settings) });
  const ages = createEngineAgeModel({ client });
  const viaEngine = await baconBoxText(inputs.table_text, source, translate, (raw, options) => ages.bacon(newCore(), raw, options));
  const viaJavaScript = await baconBoxText(inputs.table_text, source, translate);
  assert.equal(viaEngine.text, viaJavaScript.text);
  assert.ok(viaEngine.text.startsWith('# age.baconHead(f.txt|age.c.mean()|cm|ka)\n# age.cols()\n'));
  const refusing = createEngineAgeModel({ client: fakeClient({ answer: () => { throw engineError('UNSUPPORTED_INPUT', 'table_text'); } }).client });
  await assert.rejects(baconBoxText(inputs.table_text, source, translate, (raw, options) => refusing.bacon(newCore(), raw, options)), (error) => error.code === 'UNSUPPORTED_INPUT');
});

test('a newer Bacon conversion of the same core supersedes the older one; an empty table sends nothing', async () => {
  const { inputs, expected } = fixture('bacon-median-cm-ka'), settings = inputs.settings;
  const options = { center: settings.center, depthUnit: settings.depth_unit, ageDiv: settings.age_divisor };
  const { client, calls } = fakeClient({ hold: true });
  const ages = createEngineAgeModel({ client }), core = newCore();
  const older = assert.rejects(ages.bacon(core, inputs.table_text, options), (error) => error.name === 'AbortError');
  const newer = ages.bacon(core, inputs.table_text, { ...options, center: 'mean' });
  await tick();
  assert.equal(calls.length, 2);
  assert.deepEqual([calls[0].signal.aborted, calls[1].req.revision > calls[0].req.revision], [true, true]);
  await older;
  calls[1].resolve(baconResult(expected, settings));
  assert.equal((await newer).length, expected.summary.rows);
  assert.equal(await ages.bacon(core, '', options), null);
  assert.equal(calls.length, 2);
});

test('decision Z8: saved age fields are normalised on load (malformed files only)', () => {
  assert.deepEqual(savedAgeFields({ age: { text: '0,1\n2,3', units: 'Ma', bacon: 'depth min max median mean', center: 'mean' } }),
    { text: '0,1\n2,3', units: 'Ma', bacon: 'depth min max median mean', center: 'mean' }, 'well-formed fields are kept');
  assert.deepEqual(savedAgeFields({ age: { text: 12, bacon: { x: 1 }, center: 'depth' } }), { text: '', units: 'ka', bacon: null, center: 'median' });
  assert.deepEqual(savedAgeFields({ age: { text: ['0,1'], center: '__proto__' }, ageText: '5,6\n7,8' }), { text: '5,6\n7,8', units: 'ka', bacon: null, center: 'median' }, 'the older ageText field is still read');
  assert.deepEqual(savedAgeFields({ ageText: 7 }), { text: '', units: 'ka', bacon: null, center: 'median' });
  assert.deepEqual(savedAgeFields({}), { text: '', units: 'ka', bacon: null, center: 'median' });
  assert.deepEqual(savedAgeFields({ age: 'x' }), { text: '', units: 'ka', bacon: null, center: 'median' });
});
