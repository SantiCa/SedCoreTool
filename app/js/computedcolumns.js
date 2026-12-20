// @ts-check
// Cell edits and computed columns of the Data tab, applied to a core after its sources are merged (`coredata.js`,
// `afterMerge`). Pure module (no DOM, no `i18n.js`): the sheet's columns, the error-text function and, with the engine experiment on,
// the engine's computed columns (`enginecolumns.js`, card M8.5.8n) arrive as arguments (card M8.5.8j; moved out of `app.js`).
import { evalColumn, formulaRefs, fillLinear, checkComputedCount } from './sheet.js';
import { columnFormulaError, columnsRequest } from './enginecolumns.js';

/**
 * @typedef {{v: number | null, o?: number | null, at?: string}} CellEdit
 * @typedef {{depth: (number | null)[] | null, age: (number | null)[] | null, proxies: Record<string, (number | null)[]>,
 *   src: Record<string, string>, id?: string, edits?: Record<string, Record<string, CellEdit>>, formulaErrors?: FormulaErrors}} EditableCore
 * @typedef {{name: string, formula: string, core?: string, interp?: boolean}} ComputedColumn
 * @typedef {Map<ComputedColumn, string>} FormulaErrors the error text of each computed column that fails in a core (decision P22)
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
 * Decision P22: the errors belong to the core, at run time only: `c.formulaErrors` maps each column whose formula fails in this core to
 * `errorText(e)`, and is replaced at every run (the project file writes only named core fields, so it is never saved; nothing is written
 * on the columns, which are saved). With `engine` (the engine experiment)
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
  const n = (c.depth || c.age || []).length, previous = c.formulaErrors;
  /** @type {FormulaErrors} */
  const errors = new Map();
  c.formulaErrors = errors;
  if (engine && n > 0) { applyEngineColumns(c, columns, errorText, engine, errors, previous); return; }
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
    } catch (e) { errors.set(col, errorText(e)); }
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
 * error's key and argument become the core's error text for that column. While the request is pending or failed, each sent formula's
 * column is present with every value missing (unless a core column already has its name) and keeps the error the core last had for it
 * (`previous`, decision P22); the Data tab shows the pending or failed state (`enginedepths.js::coreEngineNotice`).
 * @param {EditableCore} c @param {readonly ComputedColumn[]} columns @param {(e: unknown) => string} errorText @param {EngineColumnsLike} engine
 * @param {FormulaErrors} errors this run's errors of the core @param {FormulaErrors | undefined} previous the core's errors of the run before
 */
function applyEngineColumns(c, columns, errorText, engine, errors, previous) {
  const n = (c.depth || c.age || []).length, request = columnsRequest(c, columns);
  for (const refusal of request.refused) errors.set(columns[refusal.position], errorText(columnFormulaError(refusal.key, null)));
  if (!request.sent.length) { engine.clear(c); return; }
  const outcome = engine.resolve(c, request);
  request.sent.forEach((position, k) => {
    const col = columns[position];
    if (!outcome) {
      if (!Object.hasOwn(c.proxies, col.name)) setComputedColumn(c, col.name, new Array(n).fill(null));
      const last = previous?.get(col);
      if (last != null) errors.set(col, last);
      return;
    }
    const error = outcome.errors[k];
    if (error) { errors.set(col, errorText(columnFormulaError(error.key, error.arg))); return; }
    setComputedColumn(c, col.name, outcome.outputs[k]);
  });
}

/**
 * The error text of the computed column `col` in core `c` (decision P22), or null when it computes there (or does not apply to it).
 * @param {{formulaErrors?: FormulaErrors} | null | undefined} c @param {ComputedColumn} col @returns {string | null}
 */
export function formulaErrorOf(c, col) { return c?.formulaErrors?.get(col) ?? null; }

/**
 * The cores where the computed column `col` fails, for the formula form (decision P22): the first `limit` in the order of `cores` with
 * their names and error texts, and how many more there are.
 * @param {readonly {name: string, formulaErrors?: FormulaErrors}[]} cores @param {ComputedColumn} col @param {number} [limit]
 * @returns {{shown: {name: string, error: string}[], more: number}}
 */
export function formulaErrorCores(cores, col, limit = 5) {
  /** @type {{name: string, error: string}[]} */
  const failing = [];
  for (const c of cores) { const error = formulaErrorOf(c, col); if (error !== null) failing.push({ name: c.name, error }); }
  return { shown: failing.slice(0, limit), more: Math.max(0, failing.length - limit) };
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
