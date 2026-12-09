// @ts-check
// With the engine experiment on, the computed columns of a core (Data tab) come from `core.columns/1` (contract §9.12, card M8.5.8n)
// instead of `sheet.js::evalColumn`. One request per core carries the formulas that apply to it and the core's columns they name
// (`columnsRequest`, the page duties of §9.12 "The page"); the result is one output column per formula and three packed error columns
// (`decodeColumnErrors`). Per-core state (`core.columnsAnalysis`: pending, ready, error) is keyed by (target, revision); unchanged
// inputs are answered from the last result without a request; a newer request cancels the older one; a failure stays visible and
// nothing is computed in JavaScript instead (AGENTS §3.6). A core whose age model, record depths or (when a formula names `age`) row
// ages are still pending waits for them: its rows and ages are not final yet. Core jobs wait for a place in the page's gate
// (`corejobs.js`, card M8.5.8a). The result is published by `onPublish`, which the page answers with a fresh merge of the core, whose
// `computedcolumns.js::applyComputedColumns` then finds the stored result (contract §9.4).
// Pure module: no DOM; the engine client is injected.
import { FORMULA_LIMITS, formulaRefs } from './sheet.js';
import { buildTableSnapshot, tableInputNames } from './tablesnapshot.js';

/**
 * @typedef {{name: string, formula: string, core?: string, interp?: boolean, error?: string | null}} SheetColumn
 * @typedef {{id?: string, depth: (number | null)[] | null, age: (number | null)[] | null, proxies: Record<string, any[]>}} ColumnsCore
 * @typedef {{version: 1, formulas: {name: string, formula: string, interp: boolean}[], columns: {name: string}[]}} ColumnsSettings
 * @typedef {{settings: ColumnsSettings, data: {version: 1, rows: number, columns: {name: string, unit: string}[]},
 *   columns: Record<string, (number | null)[]>, sent: number[], refused: {position: number, key: 'tooManyCols' | 'tooLong', arg: null}[]}} ColumnsRequest
 * @typedef {{key: string, arg: string | null}} ColumnFormulaError
 * @typedef {{outputs: (number | null)[][], errors: (ColumnFormulaError | null)[]}} ColumnsOutcome
 * @typedef {{state: 'pending'} | {state: 'ready', summary: {rows: number, errors: number}} | {state: 'error', code: string, field: string | null}} CoreColumnsState
 * @typedef {{revision: number, settingsText: string, columns: Record<string, (number | null)[]>, rows: number, request: ColumnsRequest,
 *   controller: AbortController, settled: boolean, state: 'pending' | 'ready' | 'error', outcome: ColumnsOutcome | null,
 *   summary: {rows: number, errors: number}, failure: {code: string, field: string | null} | null, done: Promise<void>}} CoreColumnsJob
 */

/** Codes 1-16 of the `error_key` result column, in the order of contract §9.12 (0: no error). */
export const COLUMN_ERROR_KEYS = Object.freeze(['noBracket', 'noQuote', 'badChar', 'expected', 'incomplete', 'unexpected', 'extra', 'unkFn', 'invalid',
  'colOnly', 'noCol', 'argKind', 'tooManyTokens', 'tooDeep', 'tooManyArgs', 'tooCostly']);
/** The keys whose error carries an argument (the others have an empty slice of `error_arg_bytes`). */
const COLUMN_KEYS_WITH_ARGUMENT = new Set(['badChar', 'expected', 'unexpected', 'extra', 'unkFn', 'noCol', 'argKind', 'tooManyArgs', 'tooCostly']);

const columnsUtf8Length = (/** @type {string} */ text) => new TextEncoder().encode(text).length;
/** A finite number is present; anything else (missing, NaN, ±Infinity, a non-number) is missing (§9.12 "The page" 3). @param {unknown} v */
const presentColumnCell = (v) => (typeof v === 'number' && Number.isFinite(v) ? v : null);

/** True when the computed column `col` applies to the core `coreId` (absent, empty, `all` or the core's own identifier). @param {SheetColumn} col @param {string | undefined} coreId */
export const columnAppliesToCore = (col, coreId) => !(col.core && col.core !== 'all' && col.core !== coreId);

/**
 * The inputs of `core.columns/1` for one core (contract §9.12 "The page"): the formulas that apply to it, minus those the page refuses
 * itself (position beyond `FORMULA_LIMITS.columnsPerCore`: `tooManyCols`; more than `FORMULA_LIMITS.bytes` UTF-8 bytes: `tooLong`, which
 * a `utf8json` string cannot carry), and the core's columns they name (`formulaRefs`, in order of first mention; a formula that does not
 * parse names nothing) as positional `c0…`, with `depth` and `age` only when named. `core.proxies` must hold the merged table after cell
 * edits and before any computed column. `sent` and `refused` give positions in `sheetColumns`. The fixtures' generator uses this
 * function (`tools/make_core_columns_fixtures.mjs::pageRequest`).
 * @param {ColumnsCore} core @param {readonly SheetColumn[]} sheetColumns
 * @returns {ColumnsRequest}
 */
export function columnsRequest(core, sheetColumns) {
  const applying = sheetColumns.map((col, position) => ({ col, position })).filter(({ col }) => columnAppliesToCore(col, core.id));
  /** @type {{col: SheetColumn, position: number}[]} */
  const sent = [];
  /** @type {ColumnsRequest['refused']} */
  const refused = [];
  applying.forEach(({ col, position }, k) => {
    if (k + 1 > FORMULA_LIMITS.columnsPerCore) refused.push({ position, key: 'tooManyCols', arg: null });
    else if (columnsUtf8Length(String(col.formula)) > FORMULA_LIMITS.bytes) refused.push({ position, key: 'tooLong', arg: null });
    else sent.push({ col, position });
  });
  /** @type {string[]} */
  const named = [];
  for (const { col } of sent) {
    /** @type {string[]} */
    let refs = [];
    try { refs = formulaRefs(col.formula); } catch { /* the method reports the error */ }
    for (const r of refs) if (!named.includes(r)) named.push(r);
  }
  const dataNames = named.filter((r) => Object.hasOwn(core.proxies, r));
  const axis = core.depth || core.age || [], n = axis.length;
  const missing = () => new Array(n).fill(null);
  /** @type {Record<string, (number | null)[]>} */
  const columns = { x: axis.map(presentColumnCell) };
  dataNames.forEach((name, j) => { columns[`c${j}`] = core.proxies[name].map(presentColumnCell); });
  if (named.includes('depth')) columns.depth = (core.depth || missing()).map(presentColumnCell);
  if (named.includes('age')) columns.age = (core.age || missing()).map(presentColumnCell);
  /** @type {ColumnsSettings} */
  const settings = { version: 1, formulas: sent.map(({ col }) => ({ name: col.name, formula: col.formula, interp: col.interp !== false })), columns: dataNames.map((name) => ({ name })) };
  const data = { version: /** @type {1} */ (1), rows: n, columns: Object.keys(columns).map((name) => ({ name, unit: '' })) };
  return { settings, data, columns, sent: sent.map((s) => s.position), refused };
}

/**
 * The error of a formula in the shape of a `sheet.js` error (`{key, args}`), so that `i18n.js::fxText` writes the same text as for the
 * JavaScript path: `v` is the argument when there is one, and the bounds `{n}` and `{m}` of the key come from `FORMULA_LIMITS` (§9.12).
 * @param {string} key @param {string | null} arg
 * @returns {{key: string, args: Record<string, string | number>}}
 */
export function columnFormulaError(key, arg) {
  /** @type {Record<string, string | number>} */
  const args = {};
  if (arg !== null) args.v = arg;
  const bound = /** @type {Record<string, number>} */ ({ tooLong: FORMULA_LIMITS.bytes, tooManyTokens: FORMULA_LIMITS.tokens, tooDeep: FORMULA_LIMITS.depth,
    tooManyArgs: FORMULA_LIMITS.args, tooManyCols: FORMULA_LIMITS.columnsPerCore, tooCostly: FORMULA_LIMITS.operations })[key];
  if (bound !== undefined) args.n = bound;
  if (key === 'tooCostly') args.m = FORMULA_LIMITS.liveColumns;
  return { key, args };
}

/** @param {string} field */
const columnsResultFault = (field) => Object.assign(new Error('INTERNAL'), { code: 'INTERNAL', field });

/**
 * The errors of the `count` formulas of one result, from its packed columns `error_key` (u8[F]), `error_arg_offsets` (u32le[F + 1],
 * non-decreasing from 0) and `error_arg_bytes` (u8[B], B = the last offset): null for a formula without error, otherwise its key and its
 * complete argument (UTF-8; null for a key without one). The columns come from another process: anything malformed is an engine fault
 * (`INTERNAL`, naming the column). Reference: `methods/core_columns.py::decode_errors`.
 * @param {Record<string, {data: ArrayLike<number>}> | undefined} columns @param {number} count
 * @returns {(ColumnFormulaError | null)[]}
 */
export function decodeColumnErrors(columns, count) {
  const keys = columns?.error_key?.data, offsets = columns?.error_arg_offsets?.data, bytes = columns?.error_arg_bytes?.data;
  if (!keys || keys.length !== count) throw columnsResultFault('error_key');
  if (!offsets || offsets.length !== count + 1 || offsets[0] !== 0) throw columnsResultFault('error_arg_offsets');
  if (!bytes || offsets[count] !== bytes.length) throw columnsResultFault('error_arg_bytes');
  const decoder = new TextDecoder('utf-8', { fatal: true }), all = Uint8Array.from(bytes);
  /** @type {(ColumnFormulaError | null)[]} */
  const errors = [];
  for (let k = 0; k < count; k++) {
    const start = offsets[k], end = offsets[k + 1], code = keys[k];
    if (!Number.isSafeInteger(start) || !Number.isSafeInteger(end) || end < start) throw columnsResultFault('error_arg_offsets');
    if (!Number.isInteger(code) || code < 0 || code > COLUMN_ERROR_KEYS.length) throw columnsResultFault('error_key');
    if (!code) {
      if (end !== start) throw columnsResultFault('error_arg_bytes');
      errors.push(null);
      continue;
    }
    const key = COLUMN_ERROR_KEYS[code - 1];
    if (!COLUMN_KEYS_WITH_ARGUMENT.has(key)) {
      if (end !== start) throw columnsResultFault('error_arg_bytes');
      errors.push({ key, arg: null });
      continue;
    }
    let arg;
    try { arg = decoder.decode(all.subarray(start, end)); } catch { throw columnsResultFault('error_arg_bytes'); }
    errors.push({ key, arg });
  }
  return errors;
}

/** @param {Record<string, (number | null)[]>} a @param {Record<string, (number | null)[]>} b */
function sameColumnsData(a, b) {
  const names = Object.keys(a);
  if (names.length !== Object.keys(b).length) return false;
  for (const name of names) {
    const x = a[name], y = b[name];
    if (!y || x.length !== y.length) return false;
    for (let i = 0; i < x.length; i++) if (!Object.is(x[i], y[i])) return false;   // -0 is a different input (Z11: -0 kept)
  }
  return true;
}

/**
 * What the core's other engine work means for its computed columns: `pending` while its age model or record depths (its rows) are
 * pending, or its row ages when a formula names `age`; `error` when its record depths, or its row ages when named, failed (the table is
 * not final: nothing is sent and the Data tab shows that error); otherwise null. A failed age-model parse is not a reason: the core
 * keeps the model last published (decision Z5) and its depths and ages follow that model.
 * @param {any} core @param {ColumnsRequest} request
 * @returns {'pending' | 'error' | null}
 */
function columnsPrerequisite(core, request) {
  const results = [core?.depthAnalysis?.state, ...(Object.hasOwn(request.columns, 'age') ? [core?.ageAnalysis?.state] : [])];
  if (results.includes('error')) return 'error';
  return core?.ageModelAnalysis?.state === 'pending' || results.includes('pending') ? 'pending' : null;
}

/**
 * @param {{client: {
 *   ensureTable: (owner: object, key: string, snapshot: import('./tablesnapshot.js').TableSnapshot, options?: {signal?: AbortSignal}) => Promise<{identity: string, meta: string, values: string, valid: string}>,
 *   run: (method: string, request: {scope: string, target: string, revision: number, priority?: 'interactive' | 'batch', inputs: Record<string, any>}, options?: {signal?: AbortSignal}) => Promise<{tables: Record<string, {name: string, unit: string, values: (number | null)[]}[]>, columns?: Record<string, {data: ArrayLike<number>}>, summary: Record<string, any>}>,
 *   forget?: (owner: object) => void,
 *   restart?: (options: {automatic: boolean}) => Promise<void>,
 * }, onPublish?: (core: any) => void, onNotice?: (key: 'engine.restarted') => void,
 *   gate?: {acquire: (signal?: AbortSignal) => Promise<() => void>} | null}} deps
 */
export function createEngineColumns({ client, onPublish, onNotice, gate = null }) {
  /** @type {WeakMap<object, string>} */
  const targets = new WeakMap();
  /** @type {WeakMap<object, number>} */
  const revisions = new WeakMap();
  /** @type {WeakMap<object, CoreColumnsJob>} */
  const jobs = new WeakMap();
  /** @type {Map<object, CoreColumnsJob>} */
  const unsettled = new Map();

  /** @param {object} core */
  function targetOf(core) {
    let id = targets.get(core);
    if (!id) {
      id = crypto.randomUUID();
      targets.set(core, id);
    }
    return id;
  }

  /** @param {any} core @param {CoreColumnsJob} job */
  const isCurrentJob = (core, job) => jobs.get(core) === job && !job.controller.signal.aborted;

  /**
   * Run `core.columns/1` for one core, retrying once after a resident-table loss (`INVALID_BUFFER`) and after one automatic engine
   * restart on `ENGINE_UNAVAILABLE`. A table beyond the §4 limits is refused here by `buildTableSnapshot` (`LIMIT_EXCEEDED`).
   * @param {any} core @param {CoreColumnsJob} job
   */
  async function runCoreColumns(core, job) {
    const { request } = job;
    const snapshot = await buildTableSnapshot(request.data.columns.map(({ name }) => ({ name, unit: '', values: request.columns[name] })));
    const signal = job.controller.signal;
    const target = targetOf(core);
    // The place is held across retries and freed on every exit: result, error, abort (superseded, cleared or released).
    const release = gate ? await gate.acquire(signal) : null;
    try {
      let restarted = false;
      for (let attempt = 0; ; attempt++) {
        try {
          const tokens = await client.ensureTable(core, 'columns_data', snapshot, { signal });
          const names = tableInputNames('data');
          return await client.run('core.columns/1', {
            scope: 'core',
            target,
            revision: job.revision,
            priority: 'interactive',
            inputs: { [names.meta]: tokens.meta, [names.values]: tokens.values, [names.valid]: tokens.valid, settings: request.settings },
          }, { signal });
        } catch (error) {
          const code = /** @type {any} */ (error)?.code;
          if (attempt === 0 && code === 'INVALID_BUFFER' && !signal.aborted) {
            client.forget?.(core);
            continue;
          }
          if (code === 'ENGINE_UNAVAILABLE' && !restarted && !signal.aborted && client.restart) {
            restarted = true;
            try { await client.restart({ automatic: true }); } catch { throw error; }
            onNotice?.('engine.restarted');
            continue;
          }
          throw error;
        }
      }
    } finally {
      release?.();
    }
  }

  /**
   * The outputs and errors of a result, checked: one column `f<k>` of `rows` values per formula, the error columns decoded, and a formula
   * with an error has no present value.
   * @param {Awaited<ReturnType<typeof client.run>>} result @param {ColumnsRequest} request
   * @returns {ColumnsOutcome}
   */
  function outcomeOf(result, request) {
    const count = request.settings.formulas.length, rows = request.data.rows, table = result.tables?.columns;
    if (!Array.isArray(table) || table.length !== count) throw columnsResultFault('tables.columns');
    const outputs = request.settings.formulas.map((_, k) => {
      const column = table[k];
      if (column?.name !== `f${k}` || !Array.isArray(column.values) || column.values.length !== rows) throw columnsResultFault('tables.columns');
      return Array.from(column.values, presentColumnCell);
    });
    const errors = decodeColumnErrors(result.columns, count);
    errors.forEach((error, k) => { if (error && outputs[k].some((v) => v !== null)) throw columnsResultFault('tables.columns'); });
    return { outputs, errors };
  }

  /** @param {any} core @param {ColumnsRequest} request @param {string} settingsText */
  function start(core, request, settingsText) {
    jobs.get(core)?.controller.abort();
    const revision = (revisions.get(core) || 0) + 1;
    revisions.set(core, revision);
    core.columnsAnalysis = { state: 'pending' };
    const controller = new AbortController(), rows = request.data.rows;
    /** @type {CoreColumnsJob} */
    const job = { revision, settingsText, columns: request.columns, rows, request, controller, settled: false, state: 'pending', outcome: null,
      summary: { rows, errors: 0 }, failure: null, done: Promise.resolve() };
    job.done = (async () => {
      let published = false;
      try {
        const result = await runCoreColumns(core, job);
        if (!isCurrentJob(core, job)) return;
        job.outcome = outcomeOf(result, request);
        job.summary = { rows, errors: job.outcome.errors.filter(Boolean).length };
        job.state = 'ready';
        core.columnsAnalysis = { state: 'ready', summary: job.summary };
        published = true;
      } catch (error) {
        const failure = /** @type {any} */ (error);
        if (failure?.name === 'AbortError' || !isCurrentJob(core, job)) return;
        job.state = 'error';
        job.failure = { code: typeof failure?.code === 'string' ? failure.code : 'INTERNAL', field: typeof failure?.field === 'string' ? failure.field : null };
        core.columnsAnalysis = { state: 'error', ...job.failure };
        published = true;
      } finally {
        job.settled = true;
        if (unsettled.get(core) === job) unsettled.delete(core);
        if (published) onPublish?.(core);
      }
    })();
    jobs.set(core, job);
    unsettled.set(core, job);
    return job;
  }

  /**
   * The outputs and errors of `request` (made by `columnsRequest` for `core`, with at least one row and one formula) when the engine has
   * answered these inputs; otherwise null, with `core.columnsAnalysis` pending (a request was started or is running, or the core's rows or
   * ages are not final yet) or in error, or absent when the core's own age model, record depths or ages failed. Synchronous: called by
   * `computedcolumns.js::applyComputedColumns` during a merge.
   * @param {any} core @param {ColumnsRequest} request
   * @returns {ColumnsOutcome | null}
   */
  function resolve(core, request) {
    const waiting = columnsPrerequisite(core, request);
    if (waiting) {
      clear(core);
      if (waiting === 'pending') core.columnsAnalysis = { state: 'pending' };   // sent once the rows and ages are published (a fresh merge)
      return null;
    }
    const settingsText = JSON.stringify(request.settings), previous = jobs.get(core);
    if (previous && previous.settingsText === settingsText && sameColumnsData(previous.columns, request.columns)) {
      if (previous.state === 'ready' && previous.outcome) {
        core.columnsAnalysis = { state: 'ready', summary: previous.summary };
        return { outputs: previous.outcome.outputs.map((v) => Array.from(v)), errors: previous.outcome.errors.slice() };
      }
      core.columnsAnalysis = previous.state === 'error' && previous.failure ? { state: 'error', ...previous.failure } : { state: 'pending' };
      return null;
    }
    start(core, request, settingsText);
    return null;
  }

  /** Clear the state of a core that sends nothing (no computed column applies, or no row). @param {any} core */
  function clear(core) {
    if (!core) return;
    const job = jobs.get(core);
    if (job) {
      job.controller.abort();
      jobs.delete(core);
      if (unsettled.get(core) === job) unsettled.delete(core);
    }
    delete core.columnsAnalysis;
  }

  /** Wait until every core in `cores` with a pending job settles (re-checking if superseded while awaiting). @param {readonly any[]} cores */
  async function all(cores) {
    await Promise.all((cores || []).map(async (core) => {
      for (let round = 0; round < 50; round++) {
        const job = core ? jobs.get(core) : undefined;
        if (!job) return;
        await job.done;
        if (jobs.get(core) === job && job.settled) return;
      }
    }));
  }

  /**
   * Run again every core of `cores` whose computed columns failed (the manual Retry, after the page restarted the engine for ages,
   * `engineages.js::restartAndRetry`).
   * @param {readonly any[]} cores
   */
  async function retryFailed(cores) {
    const retries = [];
    for (const core of cores || []) {
      const previous = core ? jobs.get(core) : undefined;
      if (previous?.state === 'error') retries.push(start(core, previous.request, previous.settingsText).done);
    }
    await Promise.all(retries);
  }

  /** Cancel every in-flight job (project closed or replaced). */
  function releaseAll() {
    for (const [core, job] of unsettled) {
      job.controller.abort();
      jobs.delete(core);
    }
    unsettled.clear();
  }

  return {
    resolve,
    clear,
    all,
    retryFailed,
    releaseAll,
    /** @param {any} core @returns {CoreColumnsState | undefined} */
    stateOf: (core) => core?.columnsAnalysis,
  };
}
