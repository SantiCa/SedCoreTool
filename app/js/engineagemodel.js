// @ts-check
// With the engine experiment on, a core's age model comes from `core.age_model/1` and an opened Bacon table from `core.bacon/1`
// (contract §9.11, card M8.5.8m) instead of `core.js::parseAgeModelDetailed` and `baconToAgeText`. The texts travel as `u8` buffers
// (`engineclient.js::runWithText`, decision Z6). Decision Z5: while a parse is pending the core keeps the model last published for it
// (none at opening), and its state (`core.ageModelAnalysis`: pending, ready, error) says so; a failed or superseded parse changes no
// model (contract §9.4). A text equal to the one last sent is not sent again. Nothing is parsed in JavaScript instead (AGENTS §3.6).
// Decision Z7: `core.bacon/1` returns the rounded numbers and the page writes the text (`agemodel.js::baconRowsText`), so the saved text
// is byte-identical. Core jobs wait for a place in the page's gate (`corejobs.js`, card M8.5.8a).
// Pure module: no DOM; the engine client is injected.

/**
 * @typedef {import('./core.js').AgeModel} AgeModel
 * @typedef {import('./core.js').AgeParseResult} AgeParseResult
 * @typedef {{state: 'pending'} | {state: 'ready'} | {state: 'error', code: string, field: string | null}} CoreAgeModelState
 * @typedef {{center: string, depthUnit: string, ageDiv: number}} BaconOptions
 * @typedef {{tables: Record<string, {name: string, unit: string, values: (number | null)[]}[]>, summary: Record<string, any>}} TextRunResult
 * @typedef {{runWithText: (method: string, request: {scope: string, target: string, revision: number, priority?: 'interactive' | 'batch',
 *   inputs: Record<string, any>, texts: Record<string, string>}, options?: {signal?: AbortSignal}) => Promise<TextRunResult>,
 *   restart?: (options: {automatic: boolean}) => Promise<void>}} TextClient
 * @typedef {{revision: number, text: string, controller: AbortController, settled: boolean, state: 'pending' | 'ready' | 'error',
 *   failure: {code: string, field: string | null} | null, done: Promise<void>}} AgeModelJob
 */

/** @returns {AgeParseResult} */
const noAgeModel = () => ({ model: null, issue: null });

/** @param {unknown} error @returns {{code: string, field: string | null}} */
function ageModelFailure(error) {
  const failure = /** @type {any} */ (error);
  return { code: typeof failure?.code === 'string' ? failure.code : 'INTERNAL', field: typeof failure?.field === 'string' ? failure.field : null };
}

/**
 * The column `name` of a result table, required to have `rows` values with none missing.
 * @param {{name: string, values: (number | null)[]}[] | undefined} table @param {string} name @param {number} rows @param {string} where
 * @returns {number[]}
 */
function completeColumn(table, name, rows, where) {
  const values = table?.find((column) => column.name === name)?.values;
  if (!values || values.length !== rows || values.some((v) => typeof v !== 'number' || !Number.isFinite(v))) {
    throw Object.assign(new Error('INTERNAL'), { code: 'INTERNAL', field: where });
  }
  return Array.from(/** @type {number[]} */ (values));
}

/**
 * The result of `core.age_model/1` in the shape of `parseAgeModelDetailed` (contract §9.11 "Behaviour of core.js"): the model's
 * depth, age, range when kept, `rangeIgnored` and `bacon` only when set, and `reversals`; or no model with the `dupDepth` issue.
 * @param {TextRunResult} result @returns {AgeParseResult}
 */
export function ageParseOfResult(result) {
  const summary = result?.summary ?? {}, rows = Number(summary.rows);
  if (!Number.isSafeInteger(rows) || rows < 0) throw Object.assign(new Error('INTERNAL'), { code: 'INTERNAL', field: 'summary.rows' });
  if (!rows) {
    if (summary.issue === 'dupDepth' && typeof summary.issue_depth === 'number') return { model: null, issue: { kind: 'dupDepth', depth: summary.issue_depth } };
    return noAgeModel();
  }
  const table = result.tables?.model;
  /** @type {AgeModel} */
  const model = { depth: completeColumn(table, 'depth', rows, 'tables.model'), age: completeColumn(table, 'age', rows, 'tables.model') };
  if (table?.some((column) => column.name === 'age_min')) {
    model.min = completeColumn(table, 'age_min', rows, 'tables.model');
    model.max = completeColumn(table, 'age_max', rows, 'tables.model');
  }
  if (summary.range_ignored) model.rangeIgnored = Number(summary.range_ignored);
  if (summary.bacon === true) model.bacon = true;
  model.reversals = Number(summary.reversals ?? 0);
  return { model, issue: null };
}

/**
 * The rows of `core.bacon/1` as `[depth, age, age_min, age_max]` numbers, in file order; null when the table gave no rows (the file is
 * then read as plain age-model text, as `baconToAgeText` returning null means). A missing value is an engine fault: the method refuses
 * a table whose conversion is not finite (maintainer, 29 Nov 2026).
 * @param {TextRunResult} result @returns {number[][] | null}
 */
export function baconRowsOfResult(result) {
  const rows = Number(result?.summary?.rows);
  if (!Number.isSafeInteger(rows) || rows < 0) throw Object.assign(new Error('INTERNAL'), { code: 'INTERNAL', field: 'summary.rows' });
  if (rows < 2) return null;
  const table = result.tables?.rows;
  const columns = ['depth', 'age', 'age_min', 'age_max'].map((name) => completeColumn(table, name, rows, 'tables.rows'));
  return Array.from({ length: rows }, (_, i) => columns.map((column) => column[i]));
}

/**
 * @param {{client: TextClient, onPublish?: (core: any, parsed: AgeParseResult) => void, onNotice?: (key: 'engine.restarted') => void,
 *   gate?: {acquire: (signal?: AbortSignal) => Promise<() => void>} | null}} deps
 */
export function createEngineAgeModel({ client, onPublish, onNotice, gate = null }) {
  /** @type {WeakMap<object, string>} */
  const targets = new WeakMap();
  /** @type {WeakMap<object, number>} */
  const revisions = new WeakMap();
  /** @type {WeakMap<object, AgeModelJob>} */
  const jobs = new WeakMap();
  /** The parse last published for each core (decision Z5: kept while a newer one is pending or after one fails). @type {WeakMap<object, AgeParseResult>} */
  const published = new WeakMap();
  /** @type {WeakMap<object, {revision: number, controller: AbortController}>} */
  const baconJobs = new WeakMap();
  /** @type {Map<object, AgeModelJob>} */
  const unsettled = new Map();
  /** Owner of the jobs of a page without a core (never expected; keeps the engine path instead of a fallback). */
  const noCore = {};

  /** @param {object} core */
  function targetOf(core) {
    let id = targets.get(core);
    if (!id) {
      id = crypto.randomUUID();
      targets.set(core, id);
    }
    return id;
  }

  /**
   * Run one text method for `core`, holding a place of the gate, after one automatic engine restart on `ENGINE_UNAVAILABLE` and once
   * more after `INVALID_BUFFER` (the text is uploaded again on every attempt).
   * @param {object} core @param {string} method @param {number} revision @param {Record<string, any>} settings @param {Record<string, string>} texts
   * @param {AbortSignal} signal
   */
  async function runText(core, method, revision, settings, texts, signal) {
    const target = targetOf(core);
    const release = gate ? await gate.acquire(signal) : null;
    try {
      let restarted = false;
      for (let attempt = 0; ; attempt++) {
        try {
          return await client.runWithText(method, { scope: 'core', target, revision, priority: 'interactive', inputs: { settings }, texts }, { signal });
        } catch (error) {
          const code = /** @type {any} */ (error)?.code;
          if (attempt === 0 && code === 'INVALID_BUFFER' && !signal.aborted) continue;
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

  /** @param {any} core @param {string} text @returns {AgeModelJob} */
  function start(core, text) {
    jobs.get(core)?.controller.abort();
    const revision = (revisions.get(core) || 0) + 1;
    revisions.set(core, revision);
    core.ageModelAnalysis = { state: 'pending' };
    const controller = new AbortController();
    /** @type {AgeModelJob} */
    const job = { revision, text, controller, settled: false, state: 'pending', failure: null, done: Promise.resolve() };
    const current = () => jobs.get(core) === job && !controller.signal.aborted;
    job.done = (async () => {
      /** @type {AgeParseResult | null} */
      let parsed = null;
      let changed = false;
      try {
        const result = await runText(core, 'core.age_model/1', revision, { version: 1 }, { text }, controller.signal);
        if (!current()) return;
        parsed = ageParseOfResult(result);
        published.set(core, parsed);
        if (core.ageModel) core.ageModel.model = parsed.model;
        job.state = 'ready';
        core.ageModelAnalysis = { state: 'ready' };
        changed = true;
      } catch (error) {
        if (/** @type {any} */ (error)?.name === 'AbortError' || !current()) return;
        job.state = 'error';
        job.failure = ageModelFailure(error);
        core.ageModelAnalysis = { state: 'error', ...job.failure };
        changed = true;
      } finally {
        job.settled = true;
        if (unsettled.get(core) === job) unsettled.delete(core);
        if (changed) onPublish?.(core, published.get(core) ?? noAgeModel());
      }
    })();
    jobs.set(core, job);
    unsettled.set(core, job);
    return job;
  }

  /**
   * Ask for the model of `text` for `core` and return, synchronously, the parse to use now: the one last published for the core (the
   * model of an earlier text while this one is pending; none at opening). An empty text means no model at once and sends nothing
   * (decision Z6); a text equal to the one last sent is not sent again. The core's `ageModel.model` is set to the returned model, and
   * again by each later publication, which then calls `onPublish(core, parsed)`.
   * @param {any} core @param {unknown} text
   * @returns {AgeParseResult}
   */
  function request(core, text) {
    const value = typeof text === 'string' ? text : '';
    if (!core) return noAgeModel();
    if (!value) {
      clear(core);
      published.set(core, noAgeModel());
    } else {
      const previous = jobs.get(core);
      if (!previous || previous.text !== value) start(core, value);
    }
    const parsed = published.get(core) ?? noAgeModel();
    if (core.ageModel) core.ageModel.model = parsed.model;
    return parsed;
  }

  /**
   * Convert a Bacon table with `core.bacon/1`: its rows as numbers (`baconRowsOfResult`), or null when it is not a Bacon table. A newer
   * conversion for the same core supersedes this one, which then rejects with an `AbortError`; a refusal rejects with the engine's error
   * (code and field), and the caller writes nothing.
   * @param {any} core @param {unknown} raw @param {BaconOptions} options
   * @returns {Promise<number[][] | null>}
   */
  async function bacon(core, raw, options) {
    const owner = core || noCore, text = typeof raw === 'string' ? raw : '';
    baconJobs.get(owner)?.controller.abort();
    if (!text) { baconJobs.delete(owner); return null; }   // baconToAgeText('') is null: nothing to send (decision Z6)
    const revision = (baconJobs.get(owner)?.revision ?? 0) + 1, controller = new AbortController();
    baconJobs.set(owner, { revision, controller });
    const settings = { version: 1, center: options.center, depth_unit: options.depthUnit, age_divisor: options.ageDiv };
    try {
      const result = await runText(owner, 'core.bacon/1', revision, settings, { table_text: text }, controller.signal);
      if (baconJobs.get(owner)?.controller !== controller) throw Object.assign(new Error('Superseded'), { name: 'AbortError' });
      return baconRowsOfResult(result);
    } finally {
      if (baconJobs.get(owner)?.controller === controller) baconJobs.delete(owner);
    }
  }

  /** Forget the engine state of a core whose text is empty (no model). @param {any} core */
  function clear(core) {
    if (!core) return;
    const job = jobs.get(core);
    if (job) {
      job.controller.abort();
      jobs.delete(core);
      if (unsettled.get(core) === job) unsettled.delete(core);
    }
    delete core.ageModelAnalysis;
  }

  /** Wait until every core in `cores` with a pending parse settles (re-checking if superseded while awaiting). @param {readonly any[]} cores */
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

  /** Send again the text of every core of `cores` whose parse failed (the manual Retry, after the page restarted the engine). @param {readonly any[]} cores */
  async function retryFailed(cores) {
    const retries = [];
    for (const core of cores || []) {
      const previous = core ? jobs.get(core) : undefined;
      if (previous?.state === 'error') retries.push(start(core, previous.text).done);
    }
    await Promise.all(retries);
  }

  /** Cancel every pending parse (project closed or replaced). */
  function releaseAll() {
    for (const [core, job] of unsettled) {
      job.controller.abort();
      jobs.delete(core);
    }
    unsettled.clear();
  }

  return {
    request,
    bacon,
    clear,
    all,
    retryFailed,
    releaseAll,
    /** @param {any} core @returns {CoreAgeModelState | undefined} */
    stateOf: (core) => core?.ageModelAnalysis,
  };
}
