// @ts-check
// The non-DOM part of the age-model box of the Age tab (card M8.5.8k; moved out of `app.js` without a change of behaviour):
// the status of a parsed model, and a Bacon table turned into the box text with its comment header. Pure module (no DOM, no
// `i18n.js`): the translated header strings arrive as arguments and the interface formats the numbers and looks up the texts.
// Card M8.5.8m: the engine's state in the status line, the box text written from the numbers of `core.bacon/1` with the same template
// (decision Z7), and the saved age fields normalised on load (decision Z8).
import { parseAgeModelDetailed, baconToAgeText, minOf, maxOf, AGE_YEARS } from './core.js';

/**
 * One piece of the status line: the `i18n.js` key and the values for its placeholders. Number values are shown by the
 * interface with `digits` decimals (`fmt`); strings are shown as they are.
 * @typedef {{key: string, values: Record<string, number | string>, digits: number}} StatusPart
 */

/**
 * Status of the age-model text after parsing: the model, the parts of the status line (joined by a space) and whether the
 * line is a warning (reversals, a pasted Bacon table, an ignored range, a parse issue or an engine failure).
 * With the engine experiment on, `engine` is the core's `core.age_model/1` state (`engineagemodel.js`): `parsed` is then the parse
 * last published, and a pending parse (decision Z5) or a failed one adds a part.
 * @param {ReturnType<typeof parseAgeModelDetailed>} parsed
 * @param {string} units unit shown after the ages
 * @param {{state: string, code?: string, field?: string | null} | null} [engine]
 * @returns {{model: ReturnType<typeof parseAgeModelDetailed>['model'], parts: StatusPart[], warn: boolean}}
 */
export function describeAgeModel(parsed, units, engine = null) {
  const m = parsed.model;
  /** @type {StatusPart[]} */
  let parts;
  if (m) {
    parts = [{ key: 'age.ok', values: { n: m.depth.length, a: minOf(m.age), b: maxOf(m.age), u: units }, digits: 3 }];
    if (m.reversals) parts.push({ key: 'age.reversal', values: { n: m.reversals }, digits: 3 });
    if (m.bacon) parts.push({ key: 'age.baconPasted', values: {}, digits: 3 });
    if (m.rangeIgnored) parts.push({ key: 'age.rangeIgnored', values: { n: m.rangeIgnored }, digits: 3 });
  } else if (parsed.issue?.kind === 'dupDepth') parts = [{ key: 'age.dupDepth', values: { d: parsed.issue.depth }, digits: 4 }];
  else parts = [{ key: 'age.none', values: {}, digits: 3 }];
  if (engine?.state === 'pending') parts.push({ key: 'age.enginePending', values: {}, digits: 3 });
  else if (engine?.state === 'error') parts.push({ key: 'age.engineError', values: { e: engine.field ? `${engine.code}: ${engine.field}` : String(engine.code) }, digits: 3 });
  return { model: m, parts, warn: !!(m?.reversals || m?.bacon || m?.rangeIgnored || parsed.issue || engine?.state === 'error') };
}

/**
 * V0.28: a Bacon table (`*_ages.txt`) as the age-box text: two comment lines (`labels.head`, `labels.cols`, already translated)
 * and one `depth, age[, min, max]` row per sample in core units. Null when the text is not a Bacon table.
 * @param {string} raw
 * @param {Parameters<typeof baconToAgeText>[1]} options
 * @param {{head: string, cols: string}} labels
 * @returns {{text: string, count: number} | null}
 */
export function baconAgeText(raw, options, labels) {
  const rows = baconToAgeText(raw, options);
  if (!rows) return null;
  return { text: `# ${labels.head}\n# ${labels.cols}\n` + rows.join('\n'), count: rows.length };
}

/**
 * Card M8.5.8m (decision Z7): the age-box text of a Bacon table from the rows of `core.bacon/1` (`[depth, age, age_min, age_max]`,
 * already rounded as `toPrecision(8)`), written with the template of `baconAgeText` and `baconToAgeText` (each number by
 * `Number::toString`), so that the saved text is byte-identical. Null when there are no rows (not a Bacon table).
 * @param {readonly (readonly number[])[] | null} rows
 * @param {{head: string, cols: string}} labels
 * @returns {{text: string, count: number} | null}
 */
export function baconRowsText(rows, labels) {
  const lines = baconRowLines(rows);
  return lines && { text: `# ${labels.head}\n# ${labels.cols}\n` + lines.join('\n'), count: lines.length };
}
/** The data lines of the box text from the rows of `core.bacon/1`; null when there are fewer than two. @param {readonly (readonly number[])[] | null} rows */
const baconRowLines = (rows) => (!rows || rows.length < 2 ? null : rows.map(([depth, age, low, high]) => `${depth}, ${age}, ${low}, ${high}`));

/**
 * A Bacon table opened in the age box (V0.28) as the box text: the options from the depth unit, the age unit and the centre, the
 * translated comment header, and the conversion by `convert` (with the engine experiment on, `core.bacon/1`, which may reject; card
 * M8.5.8m) or by `baconToAgeText`. Null when the text is not a Bacon table.
 * @param {string} raw
 * @param {{name: string, depthUnit: string, ageUnit: string, center: string}} source
 * @param {(key: string, values?: Record<string, string | number>) => string} translate
 * @param {((raw: string, options: {center: string, depthUnit: string, ageDiv: number}) => Promise<number[][] | null>) | null} [convert]
 * @returns {Promise<{text: string, count: number} | null>}
 */
export async function baconBoxText(raw, { name, depthUnit, ageUnit, center }, translate, convert = null) {
  // decision P10: the divisor is the years of the age unit (core.js::AGE_YEARS; `yr BP` 1, sent to `core.bacon/1` as `age_divisor` 1)
  const options = { center, depthUnit, ageDiv: /** @type {Record<string, number>} */ (AGE_YEARS)[ageUnit] || 1000 };
  const labels = { head: translate('age.baconHead', { f: name, c: translate('age.c.' + center), u: depthUnit, a: ageUnit }), cols: translate('age.cols') };
  return convert ? baconRowsText(await convert(raw, options), labels) : baconAgeText(raw, /** @type {any} */ (options), labels);
}

/**
 * Decision Z8: the age fields of a saved core (`q.age`, or the older `q.ageText`) as the program keeps them. A text or Bacon table
 * that is not text becomes empty, and a centre other than `median` or `mean` becomes `median` (malformed files only: the next save
 * writes the normalised values). In both modes, so that the engine never receives another centre.
 * @param {any} q
 * @returns {{text: string, units: string, bacon: string | null, center: 'median' | 'mean'}}
 */
export function savedAgeFields(q) {
  const age = q?.age && typeof q.age === 'object' ? q.age : {};
  const text = typeof age.text === 'string' && age.text ? age.text : typeof q?.ageText === 'string' ? q.ageText : '';
  return { text, units: age.units || 'ka', bacon: typeof age.bacon === 'string' && age.bacon ? age.bacon : null,
    center: age.center === 'mean' ? 'mean' : 'median' };
}

/** The depth unit of a core's Bacon conversion: that of its first section, else the core's own (V0.28). @param {any} core */
export const baconDepthUnit = (core) => core?.sections?.[0]?.units || core?.units || 'cm';

/** Decision P12: the divisor that the program used for `yr BP` before decision P10 (ages 1000 times too small). */
export const OLD_YR_BP_DIVISOR = 1000;

/**
 * Decision P12: whether `saved` is, byte for byte, the box text that the old rule wrote for a Bacon table in `yr BP`: the two comment
 * lines of `baconBoxText` in one of the languages (`headers`, with the file name `{f}` left open) and then exactly `oldLines`, the data
 * lines of the conversion with divisor 1000, joined by `\n`. Returns the file name of the header (to write it again), or null when the
 * text differs in any way (a text the user edited is never repaired).
 * @param {string} saved @param {readonly string[]} oldLines @param {readonly {head: string, cols: string}[]} headers
 * @returns {string | null}
 */
export function uneditedOldConversion(saved, oldLines, headers) {
  const lines = String(saved).split('\n');
  if (lines.length !== oldLines.length + 2 || oldLines.some((line, i) => lines[i + 2] !== line)) return null;
  for (const { head, cols } of headers) {
    const at = head.indexOf('{f}');
    if (at < 0 || lines[1] !== `# ${cols}`) continue;
    const before = `# ${head.slice(0, at)}`, after = head.slice(at + 3);
    if (lines[0].length >= before.length + after.length && lines[0].startsWith(before) && lines[0].endsWith(after)) return lines[0].slice(before.length, lines[0].length - after.length);
  }
  return null;
}

/**
 * The data lines of a Bacon table converted with `options` (by `convert`, the engine's `core.bacon/1`, or by `baconToAgeText`); null when
 * it is not a Bacon table. A refusal rejects.
 * @param {string} raw @param {{center: string, depthUnit: string, ageDiv: number}} options
 * @param {((raw: string, options: {center: string, depthUnit: string, ageDiv: number}) => Promise<number[][] | null>) | null} convert
 * @returns {Promise<string[] | null>}
 */
async function baconLines(raw, options, convert) {
  return convert ? baconRowLines(await convert(raw, options)) : baconToAgeText(raw, /** @type {any} */ (options));
}

/**
 * Decision P12: the cores of a loaded project whose age text is an unedited conversion of their stored Bacon table in `yr BP` made with
 * the old divisor 1000 (`uneditedOldConversion`), each with its table converted again in years under the same file name. Cores in
 * another unit, without a stored table or with an edited text are not touched. A conversion that rejects is listed in `refused` and
 * changes nothing. The caller writes `text` into each core whose text is still `from` (saved at the next save) and names the cores.
 * `translate` writes the new header (the interface language); `translations` give the old header in every language of the program;
 * `convertFor` the core's engine conversion (null: JavaScript).
 * @param {readonly any[]} cores loaded cores (`ageModel` {text, units, bacon, center})
 * @param {{translate: (key: string, values?: Record<string, string | number>) => string,
 *   translations: readonly ((key: string, values?: Record<string, string | number>) => string)[],
 *   convertFor: (core: any) => ((raw: string, options: {center: string, depthUnit: string, ageDiv: number}) => Promise<number[][] | null>) | null | undefined}} env
 * @returns {Promise<{fixed: {core: any, from: string, text: string}[], refused: {core: any, error: any}[]}>}
 */
export async function repairYrBpBacon(cores, { translate, translations, convertFor }) {
  /** @type {{core: any, from: string, text: string}[]} */
  const fixed = [];
  /** @type {{core: any, error: any}[]} */
  const refused = [];
  for (const core of cores) {
    const age = core?.ageModel;
    if (age?.units !== 'yr BP' || typeof age.bacon !== 'string' || !age.bacon || typeof age.text !== 'string') continue;
    const center = age.center === 'mean' ? 'mean' : 'median', depthUnit = baconDepthUnit(core), convert = convertFor(core) || null;
    try {
      const oldLines = await baconLines(age.bacon, { center, depthUnit, ageDiv: OLD_YR_BP_DIVISOR }, convert);
      const headers = translations.map((tr) => ({ head: tr('age.baconHead', { c: tr('age.c.' + center), u: depthUnit, a: 'yr BP' }), cols: tr('age.cols') }));
      const name = oldLines && uneditedOldConversion(age.text, oldLines, headers);
      if (name == null) continue;
      const next = await baconBoxText(age.bacon, { name, depthUnit, ageUnit: 'yr BP', center }, translate, convert);
      if (next) fixed.push({ core, from: age.text, text: next.text });
    } catch (error) {
      if (/** @type {any} */ (error)?.name !== 'AbortError') refused.push({ core, error });
    }
  }
  return { fixed, refused };
}
