// Card M8.5.8k: the status of a parsed age model and the Bacon table as age-box text (agemodel.js), moved out of app.js without a change of behaviour.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { describeAgeModel, baconAgeText } from '../../app/js/agemodel.js';
import { parseAgeModelDetailed, baconToAgeText } from '../../app/js/core.js';

const fixture = (name) => JSON.parse(fs.readFileSync(new URL(`../fixtures/age_model/${name}.json`, import.meta.url), 'utf8'));
const describe = (text, units = 'ka') => describeAgeModel(parseAgeModelDetailed(text), units);

test('a plain model: one status part with count, range and unit, no warning', () => {
  const d = describe('0, 1\n10, 5\n20, 9');
  assert.deepEqual(d.parts, [{ key: 'age.ok', values: { n: 3, a: 1, b: 9, u: 'ka' }, digits: 3 }]);
  assert.equal(d.warn, false);
  assert.equal(d.model.depth.length, 3);
});

test('reversals add a part and raise the warning', () => {
  const d = describe('0, 1\n10, 5\n20, 3');
  assert.deepEqual(d.parts.map((p) => p.key), ['age.ok', 'age.reversal']);
  assert.equal(d.parts[1].values.n, d.model.reversals);
  assert.equal(d.warn, true);
});

test('a pasted Bacon table adds the pasted note and warns', () => {
  const d = describe(fixture('age-bacon-pasted').inputs.text ?? 'depth,min,max,median,mean\n0,1,3,2,2\n10,5,7,6,6');
  assert.deepEqual(d.parts.map((p) => p.key), ['age.ok', 'age.baconPasted']);
  assert.equal(d.warn, true);
});

test('an ignored range adds a part and warns', () => {
  const d = describe('depth,age,min,max\n0,1,5,6\n10,5,4,9');
  assert.deepEqual(d.parts.map((p) => p.key), ['age.ok', 'age.rangeIgnored']);
  assert.equal(d.parts[1].values.n, d.model.rangeIgnored);
  assert.equal(d.warn, true);
});

test('a repeated depth with different ages gives the dupDepth part with four digits and warns', () => {
  const d = describe('0, 1\n10, 5\n10, 6');
  assert.equal(d.model, null);
  assert.deepEqual(d.parts, [{ key: 'age.dupDepth', values: { d: 10 }, digits: 4 }]);
  assert.equal(d.warn, true);
});

test('no model: the none part and no warning', () => {
  for (const text of ['', '# only a comment', '0, 1']) {
    const d = describe(text);
    assert.equal(d.model, null);
    assert.deepEqual(d.parts, [{ key: 'age.none', values: {}, digits: 3 }]);
    assert.equal(d.warn, false);
  }
});

// The expected text is built the way app.js wrote it before the card: header literal + baconToAgeText rows.
for (const name of ['bacon-median-cm-ka', 'bacon-mean-cm-ka', 'bacon-mean-m-ma']) {
  test(`baconAgeText is byte-equal to the former app.js text (${name})`, () => {
    const { settings, table_text: raw } = fixture(name).inputs;
    const options = { center: settings.center, depthUnit: settings.depth_unit, ageDiv: settings.age_divisor };
    const labels = { head: `Bacon (f.txt): ${settings.center} and 95 % interval; depth in ${settings.depth_unit}, age in x`, cols: 'depth, age, minimum age, maximum age' };
    const rows = baconToAgeText(raw, options);
    const got = baconAgeText(raw, options, labels);
    assert.equal(got.text, `# ${labels.head}\n# ${labels.cols}\n` + rows.join('\n'));
    assert.equal(got.count, rows.length);
    assert.ok(got.count > 1);
  });
}

test('baconAgeText gives null for text that is not a Bacon table', () => {
  assert.equal(baconAgeText('0, 1\n10, 5', {}, { head: 'h', cols: 'c' }), null);
  assert.equal(baconAgeText('', {}, { head: 'h', cols: 'c' }), null);
});
