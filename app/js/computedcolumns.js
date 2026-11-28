// @ts-check
// Cell edits and computed columns of the Data tab, applied to a core after its sources are merged (`coredata.js`,
// `afterMerge`). Pure module (no DOM, no `i18n.js`): the sheet's columns and the error-text function arrive as arguments
// (card M8.5.8j; moved out of `app.js`).
import { evalColumn, formulaRefs, fillLinear, checkComputedCount } from './sheet.js';

/**
 * @typedef {{v: number | null, o?: number | null, at?: string}} CellEdit
 * @typedef {{depth: (number | null)[] | null, age: (number | null)[] | null, proxies: Record<string, (number | null)[]>,
 *   src: Record<string, string>, id?: string, edits?: Record<string, Record<string, CellEdit>>}} EditableCore
 * @typedef {{name: string, formula: string, core?: string, interp?: boolean, error?: string | null}} ComputedColumn
 */

/**
 * V0.35: cells edited by hand in the Data sheet. c.edits[column][axisValue] = { v: new value (null = deleted), o: original
 * value, at: ISO date }. They are applied over the merged data (so analyses and computed columns use them) and the
 * original is kept to show and restore it. Rows are matched by depth (or age for age-only cores).
 * @param {EditableCore} c
 */
export function applyCellEdits(c) {
  if (!c.edits) return;
  const ax = c.depth || c.age || [], pos = new Map();
  ax.forEach((x, k) => { const key = String(x); if (!pos.has(key)) pos.set(key, k); });
  for (const [name, e] of Object.entries(c.edits)) {
    const arr = c.proxies[name]; if (!arr) continue;
    for (const [key, ed] of Object.entries(e)) { const k = pos.get(key); if (k == null) continue; ed.o = arr[k]; arr[k] = ed.v; }
  }
}

/**
 * Computed columns of the Data tab (formulas over the core's columns), applied after merging, in the order of `columns`.
 * Each column's `error` is set to `errorText(e)` when its formula fails and to null otherwise.
 * @param {EditableCore} c
 * @param {readonly ComputedColumn[]} columns the sheet's computed columns
 * @param {(e: unknown) => string} errorText
 */
export function applyComputedColumns(c, columns, errorText) {
  const n = (c.depth || c.age || []).length; let applied = 0;
  for (const col of columns) {
    if (col.core && col.core !== 'all' && col.core !== c.id) continue;
    try { checkComputedCount(++applied);   // decision Z10: at most 256 per core
      /** @type {Record<string, any>} */
      const cols = { ...c.proxies, depth: c.depth || new Array(n).fill(null), age: c.age || new Array(n).fill(null) };
      // V0.35: columns measured at different depths are interpolated to every row (linear, no extrapolation)
      if (col.interp !== false) { const x = c.depth || c.age || []; for (const r of formulaRefs(col.formula)) if (c.proxies[r]) cols[r] = fillLinear(x, c.proxies[r]); }
      const v = evalColumn(col.formula, cols, n);
      c.proxies[col.name] = v; c.src[col.name] = 'calc';
    } catch (e) { col.error = errorText(e); continue; }
    col.error = null;
  }
}
