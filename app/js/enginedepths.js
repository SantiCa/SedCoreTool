// @ts-check
// With the engine experiment on, the depths of a core's age-axis record series come from `core.depths/1` (contract §9.10) instead of
// `log.js::invertModel` and `interpAge` (card M8.5.8l). One request per core carries every age-axis series of that core, concatenated
// into one `query` table; the result is split back per series. Per-core state (`core.depthAnalysis`: pending, ready, error) is keyed by
// (target, revision); unchanged inputs are answered from the last result without a request; a newer request cancels the older one; a
// failure stays visible and nothing is computed in JavaScript instead (AGENTS §3.6). Core jobs wait for a place in the page's gate
// (`corejobs.js`, card M8.5.8a). The result is published by `onPublish`, which the page answers with a fresh merge of the core
// (`coredata.js::mergeCoreData`), whose call to `resolve` then finds the stored result.
// Pure module: no DOM; the engine client is injected. Drawing sites keep `log.js::toAxis` (decision Z3).
import { buildTableSnapshot, tableInputNames } from './tablesnapshot.js';

/**
 * @typedef {import('./core.js').AgeModel} AgeModel
 * @typedef {{state: 'pending'} | {state: 'ready', summary: {rows: number, outside: number}}
 *   | {state: 'error', code: string, field: string | null}} CoreDepthState
 * @typedef {{ages: readonly (readonly (number | null)[])[], model: AgeModel, depthUnit?: string, ageUnit?: string}} CoreDepthRequest
 * @typedef {{ages: (number | null)[][], model: {depth: number[], age: number[], min: number[] | null, max: number[] | null},
 *   depthUnit: string, ageUnit: string}} FrozenDepthInputs
 * @typedef {{revision: number, inputs: FrozenDepthInputs, controller: AbortController, settled: boolean,
 *   state: 'pending' | 'ready' | 'error', depths: (number | null)[][] | null, summary: {rows: number, outside: number},
 *   failure: {code: string, field: string | null} | null, done: Promise<void>}} CoreDepthJob
 */

/** @param {readonly (number | null)[] | null} a @param {readonly (number | null)[] | null} b */
function sameDepthNumberList(a, b) {
  if (a === b) return true;
  if (!a || !b || a.length !== b.length) return false;
  for (let i = 0; i < a.length; i++) {
    if (a[i] !== b[i]) return false;
  }
  return true;
}

/** @param {CoreDepthRequest} req @returns {FrozenDepthInputs} */
function freezeDepthInputs(req) {
  // The model is frozen with its range so that its table is the same resident `age_model` table that `core.ages/1` sends (§9.10).
  const ranged = !!(req.model.min && req.model.max);
  return {
    ages: req.ages.map((series) => Array.from(series)),
    model: {
      depth: Array.from(req.model.depth),
      age: Array.from(req.model.age),
      min: ranged ? Array.from(/** @type {number[]} */ (req.model.min)) : null,
      max: ranged ? Array.from(/** @type {number[]} */ (req.model.max)) : null,
    },
    depthUnit: req.depthUnit || 'm',
    ageUnit: req.ageUnit || 'ka',
  };
}

/** @param {FrozenDepthInputs} a @param {FrozenDepthInputs} b */
function sameCoreDepthInputs(a, b) {
  return a.depthUnit === b.depthUnit && a.ageUnit === b.ageUnit
    && a.ages.length === b.ages.length && a.ages.every((series, i) => sameDepthNumberList(series, b.ages[i]))
    && sameDepthNumberList(a.model.depth, b.model.depth)
    && sameDepthNumberList(a.model.age, b.model.age)
    && sameDepthNumberList(a.model.min, b.model.min)
    && sameDepthNumberList(a.model.max, b.model.max);
}

/** @param {readonly (number | null)[][]} depths */
const copyDepthSeries = (depths) => depths.map((series) => Array.from(series));

/**
 * @param {string} name
 * @param {{meta: string, values: string, valid: string}} tokens
 * @returns {Record<string, string>}
 */
function depthTableInputs(name, tokens) {
  const names = tableInputNames(name);
  return { [names.meta]: tokens.meta, [names.values]: tokens.values, [names.valid]: tokens.valid };
}

/** The engine states of a core's merged table, in the order their errors are shown. */
const CORE_ENGINE_STATES = ['ageModelAnalysis', 'ageAnalysis', 'depthAnalysis', 'columnsAnalysis'];

/**
 * What a group of cores shows for its engine work on the merged table (row ages of card M8.5.8, record depths of card M8.5.8l, the age
 * model of card M8.5.8m, the computed columns of card M8.5.8n): the first error (age model, then ages, then depths, then computed
 * columns; the state object itself), otherwise `{state: 'pending'}` while any of it is pending, otherwise null.
 * @param {readonly any[]} cores
 * @returns {{state: 'pending'} | {state: 'error', code: string, field: string | null} | null}
 */
export function coreEngineNotice(cores) {
  for (const key of CORE_ENGINE_STATES) {
    const failed = (cores || []).find((c) => c?.[key]?.state === 'error');
    if (failed) return failed[key];
  }
  return coreEnginePending(cores) ? { state: 'pending' } : null;
}

/** True while the age model, the row ages, the record depths or the computed columns of any of `cores` wait for the engine. @param {readonly any[]} cores */
export function coreEnginePending(cores) {
  return (cores || []).some((c) => CORE_ENGINE_STATES.some((key) => c?.[key]?.state === 'pending'));
}

/**
 * @param {{client: {
 *   ensureTable: (owner: object, key: string, snapshot: import('./tablesnapshot.js').TableSnapshot, options?: {signal?: AbortSignal}) => Promise<{identity: string, meta: string, values: string, valid: string}>,
 *   run: (method: string, request: {scope: string, target: string, revision: number, priority?: 'interactive' | 'batch', inputs: Record<string, any>}, options?: {signal?: AbortSignal}) => Promise<{tables: Record<string, {name: string, unit: string, values: (number | null)[]}[]>, summary: Record<string, any>}>,
 *   forget?: (owner: object) => void,
 *   restart?: (options: {automatic: boolean}) => Promise<void>,
 * }, onPublish?: (core: any) => void, onNotice?: (key: 'engine.restarted') => void,
 *   gate?: {acquire: (signal?: AbortSignal) => Promise<() => void>} | null}} deps
 */
export function createEngineDepths({ client, onPublish, onNotice, gate = null }) {
  /** @type {WeakMap<object, string>} */
  const targets = new WeakMap();
  /** @type {WeakMap<object, number>} */
  const revisions = new WeakMap();
  /** @type {WeakMap<object, CoreDepthJob>} */
  const jobs = new WeakMap();
  /** @type {Map<object, CoreDepthJob>} */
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

  /** @param {any} core @param {CoreDepthJob} job */
  const isCurrentJob = (core, job) => jobs.get(core) === job && !job.controller.signal.aborted;

  /**
   * Run `core.depths/1` for one core, retrying once after a resident-table loss (`INVALID_BUFFER`) and after one automatic engine
   * restart on `ENGINE_UNAVAILABLE`.
   * @param {any} core @param {CoreDepthJob} job
   */
  async function runCoreDepths(core, job) {
    const { ages, model, depthUnit, ageUnit } = job.inputs;
    const modelColumns = [
      { name: 'depth', unit: depthUnit, values: model.depth },
      { name: 'age', unit: ageUnit, values: model.age },
      ...(model.min && model.max ? [
        { name: 'age_min', unit: ageUnit, values: model.min },
        { name: 'age_max', unit: ageUnit, values: model.max },
      ] : []),
    ];
    const queryColumns = [{ name: 'age', unit: ageUnit, values: ages.flat() }];
    const [modelSnapshot, querySnapshot] = await Promise.all([
      buildTableSnapshot(modelColumns),
      buildTableSnapshot(queryColumns),
    ]);
    const signal = job.controller.signal;
    const target = targetOf(core);
    // The place is held across retries and freed on every exit: result, error, abort (superseded, cleared or released).
    const release = gate ? await gate.acquire(signal) : null;
    try {
      let restarted = false;
      for (let attempt = 0; ; attempt++) {
        try {
          // `age_model` is the resident table that `engineages.js` also keeps for this core; the query has its own key.
          const modelTokens = await client.ensureTable(core, 'age_model', modelSnapshot, { signal });
          const queryTokens = await client.ensureTable(core, 'age_query', querySnapshot, { signal });
          return await client.run('core.depths/1', {
            scope: 'core',
            target,
            revision: job.revision,
            priority: 'interactive',
            inputs: {
              ...depthTableInputs('age_model', modelTokens),
              ...depthTableInputs('query', queryTokens),
              settings: { version: 1 },
            },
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

  /** @param {any} core @param {FrozenDepthInputs} frozen */
  function start(core, frozen) {
    jobs.get(core)?.controller.abort();
    const revision = (revisions.get(core) || 0) + 1;
    revisions.set(core, revision);
    const rows = frozen.ages.reduce((n, series) => n + series.length, 0);
    core.depthAnalysis = { state: 'pending' };
    const controller = new AbortController();
    /** @type {CoreDepthJob} */
    const job = { revision, inputs: frozen, controller, settled: false, state: 'pending', depths: null, summary: { rows, outside: 0 }, failure: null, done: Promise.resolve() };
    job.done = (async () => {
      let published = false;
      try {
        const result = await runCoreDepths(core, job);
        if (!isCurrentJob(core, job)) return;
        const depthColumn = result.tables?.depths?.find((col) => col.name === 'depth');
        if (!depthColumn || depthColumn.values.length !== rows) {
          throw Object.assign(new Error('INTERNAL'), { code: 'INTERNAL', field: 'tables.depths' });
        }
        let offset = 0;
        job.depths = frozen.ages.map((series) => {
          const part = depthColumn.values.slice(offset, offset + series.length);
          offset += series.length;
          return part;
        });
        job.summary = { rows: Number(result.summary?.rows ?? rows), outside: Number(result.summary?.outside ?? 0) };
        job.state = 'ready';
        core.depthAnalysis = { state: 'ready', summary: job.summary };
        published = true;
      } catch (error) {
        const failure = /** @type {any} */ (error);
        if (failure?.name === 'AbortError' || !isCurrentJob(core, job)) return;
        job.state = 'error';
        job.failure = { code: typeof failure?.code === 'string' ? failure.code : 'INTERNAL', field: failure?.field ?? null };
        core.depthAnalysis = { state: 'error', ...job.failure };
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
   * The depths of the age-axis series of `core` for `req` (one array per series of `req.ages`, in that order) when the engine has
   * answered these inputs; otherwise null, with `core.depthAnalysis` pending (a request was started, or one is running) or in error.
   * Synchronous: called by `coredata.js::collectCoreParts` during a merge.
   * @param {any} core @param {CoreDepthRequest} req
   * @returns {(number | null)[][] | null}
   */
  function resolve(core, req) {
    const frozen = freezeDepthInputs(req);
    if (!frozen.ages.some((series) => series.length)) {
      clear(core); // nothing to send (the method needs one query row): every series has no depth, as in JavaScript
      return frozen.ages.map(() => []);
    }
    const previous = jobs.get(core);
    if (previous && sameCoreDepthInputs(previous.inputs, frozen)) {
      if (previous.state === 'ready' && previous.depths) {
        core.depthAnalysis = { state: 'ready', summary: previous.summary };
        return copyDepthSeries(previous.depths);
      }
      core.depthAnalysis = previous.state === 'error' && previous.failure ? { state: 'error', ...previous.failure } : { state: 'pending' };
      return null;
    }
    start(core, frozen);
    return null;
  }

  /** Clear the state of a core that has no age-axis series to place (no model, or no such record). @param {any} core */
  function clear(core) {
    if (!core) return;
    const job = jobs.get(core);
    if (job) {
      job.controller.abort();
      jobs.delete(core);
      if (unsettled.get(core) === job) unsettled.delete(core);
    }
    delete core.depthAnalysis;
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
   * Run again every core of `cores` whose depths failed (the manual Retry). The engine is not restarted here: the page restarts it once
   * for ages and depths together (`engineages.js::restartAndRetry`) before calling this.
   * @param {readonly any[]} cores
   */
  async function retryFailed(cores) {
    const retries = [];
    for (const core of cores || []) {
      const previous = core ? jobs.get(core) : undefined;
      if (!previous || previous.state !== 'error') continue;
      retries.push(start(core, previous.inputs).done);
    }
    await Promise.all(retries);
  }

  /** Cancel every in-flight core depth job (project closed or replaced). */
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
    /** @param {any} core @returns {CoreDepthState | undefined} */
    stateOf: (core) => core?.depthAnalysis,
  };
}
