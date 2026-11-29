// @ts-check
// Cell edits and computed columns of the Data tab, applied to a core after its sources are merged (`coredata.js`,
// `afterMerge`). Pure module (no DOM, no `i18n.js`): the sheet's columns, the error-text function and, with the engine experiment on,
// the engine's computed columns (`enginecolumns.js`, card M8.5.8n) arrive as arguments (card M8.5.8j; moved out of `app.js`).
import { evalColumn, formulaRefs, fillLinear, checkComputedCount } from './sheet.js';
import { columnFormulaError, columnsRequest } from './enginecolumns.js';

/**
 * @typedef {{v: number | null, o?: number | null, at?: string}} CellEdit
 * @typedef {{depth: (number | null)[] | null, age: (number | null)[] | null, proxies: Record<string, (number | null)[]>,
 *   src: Record<string, string>, id?: string, edits?: Record<string, Record<string, CellEdit>>}} EditableCore
 * @typedef {{name: string, formula: string, core?: string, interp?: boolean, error?: string | null}} ComputedColumn
 * @typedef {{resolve: (core: any, request: import('./enginecolumns.js').ColumnsRequest) => import('./enginecolumns.js').ColumnsOutcome | null,
 *   clear: (core: any) => void}} EngineColumnsLike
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

/** A finite number is present; anything else is missing. @param {unknown} v @returns {number | null} */
const formulaInputCell = (v) => (typeof v === 'number' && Number.isFinite(v) ? v : null);
/**
 * A data column as formulas read it: missing where a cell is not a finite number (a text or boolean from a project file), so that the
 * JavaScript path reads the core's columns as `core.columns/1` receives them (contract §9.12 "The page" 3; card M8.5.8n). The array
 * itself when every cell is already a number or missing.
 * @param {readonly unknown[]} values @returns {(number | null)[]}
 */
const formulaInputColumn = (values) => (values.every((v) => v === null || formulaInputCell(v) !== null)
  ? /** @type {(number | null)[]} */ (values) : values.map(formulaInputCell));

/**
 * Computed columns of the Data tab (formulas over the core's columns), applied after merging, in the order of `columns`.
 * Each column's `error` is set to `errorText(e)` when its formula fails and to null otherwise. With `engine` (the engine experiment)
 * and at least one row, the columns come from `core.columns/1` (`applyEngineColumns`); a core without rows cannot be sent (contract §4)
 * and is evaluated here: its columns are empty and its formulas' errors are shown as without the engine (card M8.5.8n).
 * Names are looked up as own properties only, and the core's columns are read with every cell that is not a finite number missing, as
 * the method does (contract §9.12, "Differences" 1 and 4).
 * @param {EditableCore} c
 * @param {readonly ComputedColumn[]} columns the sheet's computed columns
 * @param {(e: unknown) => string} errorText
 * @param {EngineColumnsLike | null} [engine]
 */
export function applyComputedColumns(c, columns, errorText, engine = null) {
  const n = (c.depth || c.age || []).length;
  if (engine && n > 0) { applyEngineColumns(c, columns, errorText, engine); return; }
  engine?.clear(c);
  const x = formulaInputColumn(c.depth || c.age || []);
  const depth = c.depth ? formulaInputColumn(c.depth) : new Array(n).fill(null), age = c.age ? formulaInputColumn(c.age) : new Array(n).fill(null);
  /** Names that a computed column of this run has replaced: read as computed (non-finite cells kept, contract §9.12 step 4). */
  const computed = new Set();
  /** @type {Map<string, (number | null)[]>} */
  const dataColumns = new Map();
  /** @param {string} name */
  const formulaColumn = (name) => {
    if (computed.has(name)) return c.proxies[name];
    let values = dataColumns.get(name);
    if (!values) { values = formulaInputColumn(c.proxies[name]); dataColumns.set(name, values); }
    return values;
  };
  let applied = 0;
  for (const col of columns) {
    if (col.core && col.core !== 'all' && col.core !== c.id) continue;
    try { checkComputedCount(++applied);   // decision Z10: at most 256 per core
      /** @type {Record<string, any>} */
      const cols = { ...c.proxies, depth, age };
      /** @type {string[]} */
      let refs = [];
      try { refs = formulaRefs(col.formula); } catch { /* a formula that does not parse names nothing; evalColumn reports its error */ }
      for (const r of refs) {
        if (!Object.hasOwn(c.proxies, r)) continue;   // own properties only: never constructor, toString… (noCol, as the method)
        // V0.35: columns measured at different depths are interpolated to every row (linear, no extrapolation); depth and age are
        // never filled, but a column with that name is, and then replaces them for this formula
        if (col.interp !== false) cols[r] = fillLinear(x, formulaColumn(r));
        else if (r !== 'depth' && r !== 'age') cols[r] = formulaColumn(r);
      }
      const v = evalColumn(col.formula, cols, n);
      setComputedColumn(c, col.name, v); computed.add(col.name);
    } catch (e) { col.error = errorText(e); continue; }
    col.error = null;
  }
}

/** Write a computed column as an own property whatever its name. @param {EditableCore} c @param {string} name @param {(number | null)[]} values */
function setComputedColumn(c, name, values) {
  Object.defineProperty(c.proxies, name, { value: values, writable: true, enumerable: true, configurable: true });
  Object.defineProperty(c.src, name, { value: 'calc', writable: true, enumerable: true, configurable: true });
}

/**
 * The engine path (card M8.5.8n, contract §9.12 "The page" 5): the page refuses `tooManyCols` and `tooLong` itself; the other formulas
 * are sent and, once the engine has answered these inputs, column `f<k>` becomes the core column named by formula k, in order, and an
 * error's key and argument become the column's `error` text. While the request is pending or failed, each sent formula's column is
 * present with every value missing (unless a core column already has its name) and its `error` is left as it was; the Data tab shows the
 * pending or failed state (`enginedepths.js::coreEngineNotice`).
 * @param {EditableCore} c @param {readonly ComputedColumn[]} columns @param {(e: unknown) => string} errorText @param {EngineColumnsLike} engine
 */
function applyEngineColumns(c, columns, errorText, engine) {
  const n = (c.depth || c.age || []).length, request = columnsRequest(c, columns);
  for (const refusal of request.refused) columns[refusal.position].error = errorText(columnFormulaError(refusal.key, null));
  if (!request.sent.length) { engine.clear(c); return; }
  const outcome = engine.resolve(c, request);
  request.sent.forEach((position, k) => {
    const col = columns[position];
    if (!outcome) {
      if (!Object.hasOwn(c.proxies, col.name)) setComputedColumn(c, col.name, new Array(n).fill(null));
      return;
    }
    const error = outcome.errors[k];
    if (error) { col.error = errorText(columnFormulaError(error.key, error.arg)); return; }
    setComputedColumn(c, col.name, outcome.outputs[k]);
    col.error = null;
  });
}

/**
 * The column `name` of a core for a free-sheet cell (`COL("name", "core")`, TECHNICAL §17.4): `depth` and `age` are the core's axes, any
 * other name must be an own column of the core (never `constructor`, `toString`…: `noCol`, as column formulas since card M8.5.8f).
 * `coreName` (name or identifier) picks the core; without it, `current`.
 * @param {readonly any[]} cores @param {any} current @param {unknown} name @param {unknown} coreName
 * @returns {(number | null)[]}
 */
export function freeCellColumn(cores, current, name, coreName) {
  const c = coreName ? cores.find((x) => x.name === coreName || x.id === coreName) : current;
  if (!c) throw Object.assign(new Error('noCore'), { key: 'noCore', args: { v: coreName } });
  if (name === 'depth' || name === 'age') return c[name] || [];
  if (typeof name !== 'string' || !Object.hasOwn(c.proxies, name)) throw Object.assign(new Error('noCol'), { key: 'noCol', args: { v: name } });
  return c.proxies[name];
}
