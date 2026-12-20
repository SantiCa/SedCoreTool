// Card M8.5.8p2: the age unit «yr BP» counted in years (decisions P10-P12, docs/roadmap.md "Decisions for card M8.5.8p").
// Every input and expected result below is written by hand (not taken from a regeneration).
import test from 'node:test';
import assert from 'node:assert/strict';
import { unitFactor, ageAxisDisplay, recordUnitOption, AGE_YEARS } from '../../app/js/core.js';
import { baconBoxText, uneditedOldConversion, repairYrBpBacon, OLD_YR_BP_DIVISOR } from '../../app/js/agemodel.js';
import { tIn, languages } from '../../app/js/i18n.js';

// A Bacon `*_ages.txt` table: depth in cm, ages in cal yr BP.
const TABLE = 'depth min max median mean\n0 9500 10500 10000 10010\n10 11000 13000 12000 12050\n';
const ES_OLD = '# Bacon (MD99_ages.txt): Mediana e intervalo del 95 %; profundidad en cm, edad en yr BP\n# profundidad, edad, edad mínima, edad máxima\n0, 10, 9.5, 10.5\n10, 12, 11, 13';
const EN_OLD = '# Bacon (MD99_ages.txt): Median and 95 % interval; depth in cm, age in yr BP\n# depth, age, minimum age, maximum age\n0, 10, 9.5, 10.5\n10, 12, 11, 13';
const EN_NEW = '# Bacon (MD99_ages.txt): Median and 95 % interval; depth in cm, age in yr BP\n# depth, age, minimum age, maximum age\n0, 10000, 9500, 10500\n10, 12000, 11000, 13000';
const en = (key, values) => tIn('en', key, values);
const env = (convertFor = () => null) => ({ translate: en, translations: languages().map((l) => (key, values) => tIn(l, key, values)), convertFor });
const core = (name, units, text, bacon = TABLE, extra = {}) => ({ name, units: 'cm', sections: [], ageModel: { text, units, bacon, center: 'median', model: null }, ...extra });

test('P10: yr BP is years in the one table of age units', () => {
  assert.equal(AGE_YEARS['yr BP'], 1);
  assert.equal(unitFactor('ka', 'yr BP', 'age'), 1000);
  assert.equal(unitFactor('yr BP', 'Ma', 'age'), 1e-6);
  assert.equal(unitFactor('a', 'yr BP', 'age'), 1);
});

test('P10: a Bacon table opened in yr BP gives years', async () => {
  const source = { name: 'MD99_ages.txt', depthUnit: 'cm', ageUnit: 'yr BP', center: 'median' };
  assert.equal((await baconBoxText(TABLE, source, en)).text, EN_NEW);
  const calls = [];
  const convert = async (raw, options) => { calls.push(options.ageDiv); return [[0, 10000, 9500, 10500], [10, 12000, 11000, 13000]]; };
  assert.equal((await baconBoxText(TABLE, source, en, convert)).text, EN_NEW);
  assert.deepEqual(calls, [1], 'the engine receives age_divisor 1 for yr BP');
});

test('P10: the core column converts an age axis from yr BP; the record dialog proposes a for a core in yr BP', () => {
  assert.deepEqual(ageAxisDisplay('ka', 'yr BP'), { unit: 'ka', factor: 0.001 });
  assert.deepEqual(ageAxisDisplay('a', 'yr BP'), { unit: 'a', factor: 1 });
  assert.deepEqual(ageAxisDisplay('', 'yr BP'), { unit: 'yr BP', factor: 1 });
  assert.deepEqual(ageAxisDisplay('Ma', 'ka'), { unit: 'Ma', factor: 0.001 });
  assert.deepEqual(ageAxisDisplay('ka', 'kyr?'), { unit: 'kyr?', factor: 1 }, 'an unknown core unit is not converted');
  assert.equal(recordUnitOption('yr BP', 'age'), 'a');
  assert.equal(recordUnitOption('ka', 'age'), 'ka');
  assert.equal(recordUnitOption('cm', 'depth'), 'cm');
  assert.equal(recordUnitOption('ft', 'depth'), null);
});

test('P11: a stored Bacon table converted again in another age unit gives that unit, header included', async () => {
  const inKa = await baconBoxText(TABLE, { name: 'Bacon', depthUnit: 'cm', ageUnit: 'ka', center: 'median' }, en);
  const inMa = await baconBoxText(TABLE, { name: 'Bacon', depthUnit: 'cm', ageUnit: 'Ma', center: 'median' }, en);
  assert.deepEqual(inKa.text.split('\n').slice(2), ['0, 10, 9.5, 10.5', '10, 12, 11, 13']);
  assert.deepEqual(inMa.text.split('\n'), ['# Bacon (Bacon): Median and 95 % interval; depth in cm, age in Ma', '# depth, age, minimum age, maximum age',
    '0, 0.01, 0.0095, 0.0105', '10, 0.012, 0.011, 0.013']);
});

test('P12: an unedited old conversion is recognised in either language and gives its file name; anything else is not', () => {
  const headers = languages().map((l) => ({ head: tIn(l, 'age.baconHead', { c: tIn(l, 'age.c.median'), u: 'cm', a: 'yr BP' }), cols: tIn(l, 'age.cols') }));
  const lines = ['0, 10, 9.5, 10.5', '10, 12, 11, 13'];
  assert.equal(OLD_YR_BP_DIVISOR, 1000);
  assert.equal(uneditedOldConversion(ES_OLD, lines, headers), 'MD99_ages.txt');
  assert.equal(uneditedOldConversion(EN_OLD, lines, headers), 'MD99_ages.txt');
  assert.equal(uneditedOldConversion(ES_OLD.replace('9.5', '9.6'), lines, headers), null, 'an edited number');
  assert.equal(uneditedOldConversion(ES_OLD + '\n', lines, headers), null, 'a line added at the end');
  assert.equal(uneditedOldConversion(ES_OLD.replace('\n0, 10,', '\n0, 10 ,'), lines, headers), null, 'a space added');
  assert.equal(uneditedOldConversion(ES_OLD.replace('# profundidad, edad', '# profundidad,  edad'), lines, headers), null, 'an edited comment line');
  assert.equal(uneditedOldConversion(ES_OLD.replace('Mediana', 'Media'), lines, headers), null, 'a header of the other centre');
  assert.equal(uneditedOldConversion(ES_OLD.replace('edad en yr BP', 'edad en ka'), lines, headers), null, 'a header of another unit');
  assert.equal(uneditedOldConversion(ES_OLD.split('\n').slice(2).join('\n'), lines, headers), null, 'the data lines alone');
});

test('P12: on load, unedited ÷1000 texts of several cores are converted again; edited texts, ka cores and cores without a table are left', async () => {
  const es = core('MD99-2', 'yr BP', ES_OLD), english = core('GeoB-1', 'yr BP', EN_OLD), edited = core('Edited', 'yr BP', ES_OLD.replace('13', '13.5'));
  const ka = core('In ka', 'ka', ES_OLD.replace('edad en yr BP', 'edad en ka')), noTable = core('No table', 'yr BP', ES_OLD, null);
  const repaired = core('Already repaired', 'yr BP', EN_NEW);
  const { fixed, refused } = await repairYrBpBacon([es, edited, ka, noTable, english, repaired], env());
  assert.deepEqual(fixed.map((q) => [q.core.name, q.from, q.text]), [['MD99-2', ES_OLD, EN_NEW], ['GeoB-1', EN_OLD, EN_NEW]]);
  assert.deepEqual(refused, []);
  for (const c of [es, english, edited, ka, noTable, repaired]) assert.ok(typeof c.ageModel.text === 'string', 'the cores themselves are not written (the caller does)');
  assert.equal(es.ageModel.text, ES_OLD);
});

test('P12: the depth unit of the core and the mean centre are those of the old conversion', async () => {
  const head = '# Bacon (x.txt): Media e intervalo del 95 %; profundidad en m, edad en yr BP\n# profundidad, edad, edad mínima, edad máxima\n';
  const c = core('In metres', 'yr BP', head + '0, 10.01, 9.5, 10.5\n0.1, 12.05, 11, 13', TABLE, { sections: [{ units: 'm' }] });
  c.ageModel.center = 'mean';
  const { fixed } = await repairYrBpBacon([c], env());
  assert.deepEqual(fixed.map((q) => q.text), ['# Bacon (x.txt): Mean and 95 % interval; depth in m, age in yr BP\n# depth, age, minimum age, maximum age\n0, 10010, 9500, 10500\n0.1, 12050, 11000, 13000']);
});

test('P12: through a fake engine conversion the old divisor is sent first, then 1; a refusal changes nothing and is reported', async () => {
  const calls = [];
  const convert = async (raw, { ageDiv }) => { calls.push(ageDiv); return [[0, 10000 / ageDiv, 9500 / ageDiv, 10500 / ageDiv], [10, 12000 / ageDiv, 11000 / ageDiv, 13000 / ageDiv]]; };
  const c = core('MD99-2', 'yr BP', ES_OLD);
  const { fixed } = await repairYrBpBacon([c], env(() => convert));
  assert.deepEqual(calls, [1000, 1]);
  assert.deepEqual(fixed.map((q) => q.text), [EN_NEW]);
  const refusal = Object.assign(new Error('UNSUPPORTED_INPUT: table_text'), { code: 'UNSUPPORTED_INPUT', field: 'table_text' });
  const out = await repairYrBpBacon([c], env(() => async () => { throw refusal; }));
  assert.deepEqual([out.fixed, out.refused.map((q) => [q.core.name, q.error.code])], [[], [['MD99-2', 'UNSUPPORTED_INPUT']]]);
  const aborted = await repairYrBpBacon([c], env(() => async () => { throw Object.assign(new Error('Superseded'), { name: 'AbortError' }); }));
  assert.deepEqual([aborted.fixed, aborted.refused], [[], []], 'a superseded conversion is neither repaired nor reported');
});
