// @ts-check
// The non-DOM part of the age-model box of the Age tab (card M8.5.8k; moved out of `app.js` without a change of behaviour):
// the status of a parsed model, and a Bacon table turned into the box text with its comment header. Pure module (no DOM, no
// `i18n.js`): the translated header strings arrive as arguments and the interface formats the numbers and looks up the texts.
import { parseAgeModelDetailed, baconToAgeText, minOf, maxOf } from './core.js';

/**
 * One piece of the status line: the `i18n.js` key and the values for its placeholders. Number values are shown by the
 * interface with `digits` decimals (`fmt`); strings are shown as they are.
 * @typedef {{key: string, values: Record<string, number | string>, digits: number}} StatusPart
 */

/**
 * Status of the age-model text after parsing: the model, the parts of the status line (joined by a space) and whether the
 * line is a warning (reversals, a pasted Bacon table, an ignored range or a parse issue).
 * @param {ReturnType<typeof parseAgeModelDetailed>} parsed
 * @param {string} units unit shown after the ages
 * @returns {{model: ReturnType<typeof parseAgeModelDetailed>['model'], parts: StatusPart[], warn: boolean}}
 */
export function describeAgeModel(parsed, units) {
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
  return { model: m, parts, warn: !!(m?.reversals || m?.bacon || m?.rangeIgnored || parsed.issue) };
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
