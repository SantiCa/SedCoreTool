// @ts-check
// With the engine experiment on, Data-tab XY and stratigraphic plot statistics, Pearson r, and curve fits come from
// `plot.fits/1` (card M8.5.12) instead of `plot.js` (`fitCurve`, `plotStats`, `pearson`). Pure module: no DOM.
// Presentation options (title, width, height, panelWidth, font, colors, type, symbol, dash, base, y2, legend, grid,
// axis labels/ranges/log/invert, decimate) are excluded from the cache key so styling/export hits cache immediately.
import { FIT_KINDS } from './plot.js';
import { buildTableSnapshot } from './tablesnapshot.js';

/** Limits enforced by `plot.fits/1` (`kernels/fits.py` and `methods/plot_fits.py`). */
export const PLOT_FITS_LIMITS = Object.freeze({
  series: 128,
  movavgRows: 300_000,
  minDeg: 1,
  maxDeg: 6,
  minWindow: 2,
  maxWindow: 9999,
});

const EF_FIT_SET = new Set(FIT_KINDS);
const efFault = (/** @type {string} */ field) => Object.assign(new Error('INTERNAL'), { code: 'INTERNAL', field });
const efAbortError = () => Object.assign(new Error('Analysis cancelled'), { name: 'AbortError' });
const efFiniteOrNull = (/** @type {unknown} */ v) => (typeof v === 'number' && Number.isFinite(v) ? v : null);
const efFmtN = (/** @type {number} */ v) => (Math.abs(v) >= 1e4 || (Math.abs(v) < 1e-3 && v !== 0) ? v.toExponential(3) : +v.toPrecision(4));

/**
 * Format a fitted curve equation matching `plot.js::fitCurve` templates and `fmtN`.
 * @param {string} kind
 * @param {readonly number[]} [coef]
 * @param {number | null} [windowSize]
 * @returns {string}
 */
export function formatFitEquation(kind, coef = [], windowSize = null) {
  if (kind === 'linear' || kind === 'poly') {
    if (!coef.length) return '';
    return 'y = ' + coef.map((k, i) => (i === 0 ? efFmtN(k) : `${k < 0 ? '−' : '+'} ${efFmtN(Math.abs(k))}${i === 1 ? 'x' : `x^${i}`}`)).join(' ');
  }
  if (kind === 'exp') {
    if (coef.length < 2) return '';
    return `y = ${efFmtN(coef[0])}·e^(${efFmtN(coef[1])}x)`;
  }
  if (kind === 'power') {
    if (coef.length < 2) return '';
    return `y = ${efFmtN(coef[0])}·x^${efFmtN(coef[1])}`;
  }
  if (kind === 'log') {
    if (coef.length < 2) return '';
    return `y = ${efFmtN(coef[0])} ${coef[1] < 0 ? '−' : '+'} ${efFmtN(Math.abs(coef[1]))}·ln x`;
  }
  if (kind === 'movavg') {
    const rawW = windowSize ?? coef[0] ?? 5;
    const h = Math.floor(Math.max(2, Number(rawW)) / 2);
    return `movavg(${2 * h + 1})`;
  }
  return '';
}

/**
 * Build an evaluator for a decoded engine fit:
 * - `linear` / `poly`: Horner evaluation in the scaled domain `u = (2*t - (d0 + d1)) / (d1 - d0)` using `scaledCoef`.
 * - `exp`, `power`, `log`: analytic curve evaluator `(t) => number`.
 * - `movavg`: returns the `[x, y][]` polyline `fit.pts`.
 * @param {{ ok?: boolean, kind: string, coef?: readonly number[], scaledCoef?: readonly number[], domain?: readonly number[], pts?: readonly (readonly [number, number])[] | null }} fit
 * @returns {((t: number) => number) | (readonly (readonly [number, number])[]) | null}
 */
export function makeEngineFitEvaluator(fit) {
  if (!fit || fit.ok === false || fit.kind === 'none') return null;
  if (fit.kind === 'movavg') return fit.pts ?? [];
  const coef = fit.coef || [];
  if (fit.kind === 'linear' || fit.kind === 'poly') {
    const sc = fit.scaledCoef || [];
    const d0 = fit.domain?.[0] ?? 0, d1 = fit.domain?.[1] ?? 0;
    if (Number.isFinite(d0) && Number.isFinite(d1) && d1 !== d0 && sc.length > 0) {
      const mid = d0 + d1, span = d1 - d0;
      return (t) => {
        const u = (2 * t - mid) / span;
        let acc = 0;
        for (let i = sc.length - 1; i >= 0; i--) acc = acc * u + sc[i];
        return acc;
      };
    }
    if (!coef.length) return null;
    return (t) => {
      let acc = 0;
      for (let i = coef.length - 1; i >= 0; i--) acc = acc * t + coef[i];
      return acc;
    };
  }
  if (fit.kind === 'exp') {
    if (coef.length < 2) return null;
    const a = coef[0], b = coef[1];
    return (t) => a * Math.exp(b * t);
  }
  if (fit.kind === 'power') {
    if (coef.length < 2) return null;
    const a = coef[0], b = coef[1];
    return (t) => a * (t ** b);
  }
  if (fit.kind === 'log') {
    if (coef.length < 2) return null;
    const c0 = coef[0], c1 = coef[1];
    return (t) => c0 + c1 * Math.log(t);
  }
  return null;
}

/**
 * @param {readonly { columns: { name: string, unit: string, values: (number | null)[] }[] }[]} a
 * @param {readonly { columns: { name: string, unit: string, values: (number | null)[] }[] }[]} b
 */
function efSameSeriesTables(a, b) {
  if (a.length !== b.length) return false;
  for (let k = 0; k < a.length; k++) {
    const ca = a[k].columns, cb = b[k].columns;
    if (ca.length !== cb.length) return false;
    for (let c = 0; c < ca.length; c++) {
      if (ca[c].name !== cb[c].name) return false;
      const va = ca[c].values, vb = cb[c].values;
      if (va.length !== vb.length) return false;
      for (let i = 0; i < va.length; i++) if (!Object.is(va[i], vb[i])) return false;
    }
  }
  return true;
}

/**
 * Collect series in the exact order `buildXYPlot` / `buildStratPlot` iterates and build the `plot.fits/1` request.
 * Series with `< 1` valid `(x, y)` pair receive `table: null`.
 * @param {'xy' | 'strat'} kind
 * @param {Record<string, any>} spec
 */
export function plotFitsRequest(kind, spec) {
  /** @type {{ x: any[], y: any[], fit: string, deg: number, window: number, compute_r: boolean, name: string }[]} */
  const items = [];
  if (kind === 'strat') {
    for (const p of spec?.panels || []) {
      const fit = typeof p?.fit === 'string' && EF_FIT_SET.has(p.fit) ? p.fit : 'none';
      const rawDeg = Number(p?.deg);
      const deg = Number.isFinite(rawDeg) ? Math.max(PLOT_FITS_LIMITS.minDeg, Math.min(PLOT_FITS_LIMITS.maxDeg, Math.trunc(rawDeg))) : 2;
      const rawWin = Number(p?.window);
      const win = Number.isFinite(rawWin) ? Math.max(PLOT_FITS_LIMITS.minWindow, Math.min(PLOT_FITS_LIMITS.maxWindow, Math.trunc(rawWin))) : 5;
      for (const se of p?.series || []) {
        items.push({
          x: Array.isArray(se?.x) ? se.x : [],
          y: Array.isArray(se?.y) ? se.y : [],
          fit,
          deg,
          window: win,
          compute_r: false,
          name: `${p?.label ?? ''} · ${se?.name ?? ''}`,
        });
      }
    }
  } else {
    for (const se of spec?.series || []) {
      const fit = typeof se?.fit === 'string' && EF_FIT_SET.has(se.fit) ? se.fit : 'none';
      const rawDeg = Number(se?.deg);
      const deg = Number.isFinite(rawDeg) ? Math.max(PLOT_FITS_LIMITS.minDeg, Math.min(PLOT_FITS_LIMITS.maxDeg, Math.trunc(rawDeg))) : 2;
      const rawWin = Number(se?.window);
      const win = Number.isFinite(rawWin) ? Math.max(PLOT_FITS_LIMITS.minWindow, Math.min(PLOT_FITS_LIMITS.maxWindow, Math.trunc(rawWin))) : 5;
      items.push({
        x: Array.isArray(se?.x) ? se.x : [],
        y: Array.isArray(se?.y) ? se.y : [],
        fit,
        deg,
        window: win,
        compute_r: true,
        name: String(se?.name ?? ''),
      });
    }
  }

  /** @type {{ table: number | null, fit: string, deg: number, window: number, compute_r: boolean }[]} */
  const seriesSpecs = [];
  /** @type {{ columns: { name: string, unit: string, values: (number | null)[] }[] }[]} */
  const tables = [];
  /** @type {{ name: string }[]} */
  const seriesMeta = [];

  for (const item of items) {
    const xSrc = item.x, ySrc = item.y;
    const minLen = Math.min(xSrc.length, ySrc.length);
    let validPairs = 0;
    for (let i = 0; i < minLen; i++) {
      if (efFiniteOrNull(xSrc[i]) !== null && efFiniteOrNull(ySrc[i]) !== null) {
        validPairs++;
      }
    }
    let tableIdx = null;
    if (validPairs >= 1) {
      const nRows = Math.max(xSrc.length, ySrc.length);
      /** @type {(number | null)[]} */
      const xVals = new Array(nRows);
      /** @type {(number | null)[]} */
      const yVals = new Array(nRows);
      for (let i = 0; i < nRows; i++) {
        xVals[i] = i < xSrc.length ? efFiniteOrNull(xSrc[i]) : null;
        yVals[i] = i < ySrc.length ? efFiniteOrNull(ySrc[i]) : null;
      }
      tableIdx = tables.length;
      tables.push({
        columns: [
          { name: 'x', unit: '', values: xVals },
          { name: 'y', unit: '', values: yVals },
        ],
      });
    }
    seriesSpecs.push({
      table: tableIdx,
      fit: item.fit,
      deg: item.deg,
      window: item.window,
      compute_r: item.compute_r,
    });
    seriesMeta.push({ name: item.name });
  }

  return {
    settings: {
      version: /** @type {1} */ (1),
      series: seriesSpecs,
    },
    tables,
    seriesMeta,
  };
}

/**
 * Decode a `plot.fits/1` response into `{ fits, stats, rawFits, rawStats }` indexed identically to series order.
 * @param {{ tables?: Record<string, { name: string, unit: string, values: (number | null)[] }[]>, summary?: Record<string, any> }} result
 * @param {readonly { name?: string }[]} [seriesMeta]
 */
export function decodePlotFitsResult(result, seriesMeta = []) {
  if (!result || typeof result !== 'object') throw efFault('result');
  const tables = result.tables;
  if (!tables || typeof tables !== 'object') throw efFault('tables');
  const statsCols = tables.stats, fitsCols = tables.fits, movavgCols = tables.movavg;
  if (!Array.isArray(statsCols)) throw efFault('tables.stats');
  if (!Array.isArray(fitsCols)) throw efFault('tables.fits');
  if (!Array.isArray(movavgCols)) throw efFault('tables.movavg');

  const statsMap = new Map(statsCols.map((c) => [c?.name, c?.values]));
  const fitsMap = new Map(fitsCols.map((c) => [c?.name, c?.values]));
  const movavgMap = new Map(movavgCols.map((c) => [c?.name, c?.values]));

  const statN = statsMap.get('n');
  if (!statN) throw efFault('tables.stats');
  const nSeries = statN.length;
  for (const name of ['n', 'mean', 'sd', 'min', 'median', 'max', 'r']) {
    const col = statsMap.get(name);
    if (!col || col.length !== nSeries) throw efFault('tables.stats');
  }
  for (const name of ['ok', 'kind_code', 'n', 'r2', 'n_coef', 'domain0', 'domain1', 'c0', 'c1', 'c2', 'c3', 'c4', 'c5', 'c6', 's0', 's1', 's2', 's3', 's4', 's5', 's6']) {
    const col = fitsMap.get(name);
    if (!col || col.length !== nSeries) throw efFault('tables.fits');
  }
  const maIdxCol = movavgMap.get('series_idx'), maXCol = movavgMap.get('x'), maYCol = movavgMap.get('y');
  if (!maIdxCol || !maXCol || !maYCol || maIdxCol.length !== maXCol.length || maIdxCol.length !== maYCol.length) {
    throw efFault('tables.movavg');
  }

  /** @type {Map<number, [number, number][]>} */
  const movavgByIdx = new Map();
  for (let m = 0; m < maIdxCol.length; m++) {
    const sIdx = maIdxCol[m], px = maXCol[m], py = maYCol[m];
    if (typeof sIdx !== 'number' || !Number.isInteger(sIdx) || typeof px !== 'number' || !Number.isFinite(px) || typeof py !== 'number' || !Number.isFinite(py)) {
      throw efFault('tables.movavg');
    }
    let list = movavgByIdx.get(sIdx);
    if (!list) { list = []; movavgByIdx.set(sIdx, list); }
    list.push([px, py]);
  }

  /** @type {(Record<string, any> | null)[]} */
  const fits = new Array(nSeries);
  /** @type {Record<string, any>[]} */
  const stats = new Array(nSeries);
  /** @type {Record<string, any>[]} */
  const rawFits = new Array(nSeries);
  /** @type {Record<string, any>[]} */
  const rawStats = new Array(nSeries);

  for (let i = 0; i < nSeries; i++) {
    const nStat = Number(statN[i] ?? 0);
    const rStat = {
      n: nStat,
      mean: statsMap.get('mean')?.[i] ?? null,
      sd: statsMap.get('sd')?.[i] ?? null,
      min: statsMap.get('min')?.[i] ?? null,
      median: statsMap.get('median')?.[i] ?? null,
      max: statsMap.get('max')?.[i] ?? null,
      r: statsMap.get('r')?.[i] ?? null,
    };
    rawStats[i] = rStat;
    const sName = seriesMeta[i]?.name;
    stats[i] = {
      ...(sName !== undefined ? { name: sName } : {}),
      n: nStat,
      ...(nStat > 0 ? { mean: rStat.mean, sd: rStat.sd, min: rStat.min, median: rStat.median, max: rStat.max } : {}),
      r: rStat.r,
    };

    const ok = fitsMap.get('ok')?.[i] === 1;
    const kindCode = Number(fitsMap.get('kind_code')?.[i] ?? 0);
    const kind = FIT_KINDS[kindCode] ?? 'none';
    const nFit = Number(fitsMap.get('n')?.[i] ?? 0);
    const r2 = fitsMap.get('r2')?.[i] ?? null;
    const nCoef = Math.max(0, Math.min(7, Math.trunc(Number(fitsMap.get('n_coef')?.[i] ?? 0))));
    const d0 = fitsMap.get('domain0')?.[i] ?? 0;
    const d1 = fitsMap.get('domain1')?.[i] ?? 0;
    /** @type {number[]} */
    const coef = [];
    /** @type {number[]} */
    const scaledCoef = [];
    for (let j = 0; j < nCoef; j++) {
      const cv = fitsMap.get(`c${j}`)?.[i];
      if (typeof cv === 'number' && Number.isFinite(cv)) coef.push(cv);
      const sv = fitsMap.get(`s${j}`)?.[i];
      if (typeof sv === 'number' && Number.isFinite(sv)) scaledCoef.push(sv);
    }
    const winRaw = kind === 'movavg' ? (fitsMap.get('c0')?.[i] ?? null) : null;
    const pts = kind === 'movavg' ? (movavgByIdx.get(i) ?? []) : null;

    const rawFit = {
      ok,
      kind,
      kindCode,
      n: nFit,
      r2,
      coef,
      scaledCoef,
      domain: [Number(d0), Number(d1)],
      window: winRaw,
      pts,
    };
    rawFits[i] = rawFit;

    if (!ok || kind === 'none') {
      fits[i] = null;
    } else if (kind === 'movavg') {
      fits[i] = {
        pts: makeEngineFitEvaluator(rawFit),
        eq: formatFitEquation('movavg', [], winRaw),
        r2: null,
        n: nFit,
      };
    } else {
      fits[i] = {
        fn: makeEngineFitEvaluator(rawFit),
        eq: formatFitEquation(kind, coef),
        r2,
        n: nFit,
      };
    }
  }

  return { fits, stats, rawFits, rawStats };
}

/**
 * Project-scope orchestrator for `plot.fits/1`.
 * @param {{
 *   client: {
 *     ensureTable: (owner: object, key: string, snapshot: import('./tablesnapshot.js').TableSnapshot, options?: { signal?: AbortSignal }) => Promise<{ identity: string, meta: string, values: string, valid: string }>,
 *     run: (method: string, request: { scope: string, target: string, revision: number, priority?: 'interactive' | 'batch', inputs: Record<string, any> }, options?: { signal?: AbortSignal }) => Promise<{ tables: Record<string, { name: string, unit: string, values: (number | null)[] }[]>, summary: Record<string, any> }>,
 *     forget?: (owner: object) => void,
 *     restart?: (options: { automatic: boolean }) => Promise<void>,
 *   },
 *   onChange?: () => void,
 *   onNotice?: (key: 'engine.restarted') => void,
 * }} deps
 */
export function createEngineFits({ client, onChange, onNotice }) {
  const targetId = crypto.randomUUID();
  /** @type {object[]} */
  const seriesOwners = [];
  let revision = 0;
  /** @type {any} */
  let currentJob = null;
  /** @type {{ settingsText: string, tables: any[], fits: (Record<string, any> | null)[], stats: Record<string, any>[] } | null} */
  let cached = null;
  /** @type {{ status: 'pending' } | { status: 'ready', fits: (Record<string, any> | null)[], stats: Record<string, any>[] } | { status: 'error', error: { code: string, field: string | null } } | null} */
  let currentState = null;

  /** @param {number} idx */
  function efOwner(idx) {
    while (seriesOwners.length <= idx) seriesOwners.push({});
    return seriesOwners[idx];
  }

  /** @param {any} job */
  const efIsCurrent = (job) => currentJob === job && !job.controller.signal.aborted;

  /**
   * @param {ReturnType<typeof plotFitsRequest>} req
   * @param {string} settingsText
   */
  function efStartJob(req, settingsText) {
    currentJob?.controller.abort();
    const rev = ++revision;
    const controller = new AbortController();
    currentState = { status: 'pending' };

    const job = {
      revision: rev,
      settingsText,
      tables: req.tables,
      controller,
      settled: false,
      status: /** @type {'pending' | 'ready' | 'error'} */ ('pending'),
      error: /** @type {{ code: string, field: string | null } | null} */ (null),
      done: Promise.resolve(),
    };

    job.done = (async () => {
      let published = false;
      let restarted = false;
      try {
        const snapshots = await Promise.all(req.tables.map((tbl) => buildTableSnapshot(tbl.columns)));
        if (controller.signal.aborted) throw efAbortError();

        let res;
        for (let attempt = 0; ; attempt++) {
          try {
            /** @type {Record<string, any>} */
            const inputs = { settings: req.settings };
            for (let k = 0; k < snapshots.length; k++) {
              const tokens = await client.ensureTable(efOwner(k), `plot_fits_series_${k}`, snapshots[k], { signal: controller.signal });
              inputs[`series${k}`] = tokens.meta;
              inputs[`series${k}_values`] = tokens.values;
              inputs[`series${k}_valid`] = tokens.valid;
            }
            res = await client.run('plot.fits/1', {
              scope: 'project',
              target: targetId,
              revision: rev,
              priority: 'interactive',
              inputs,
            }, { signal: controller.signal });
            break;
          } catch (error) {
            const code = /** @type {any} */ (error)?.code;
            if (attempt === 0 && code === 'INVALID_BUFFER' && !controller.signal.aborted) {
              for (const owner of seriesOwners) client.forget?.(owner);
              continue;
            }
            if (code === 'ENGINE_UNAVAILABLE' && !restarted && !controller.signal.aborted && client.restart) {
              restarted = true;
              try { await client.restart({ automatic: true }); } catch { throw error; }
              onNotice?.('engine.restarted');
              continue;
            }
            throw error;
          }
        }

        if (!efIsCurrent(job)) return;
        const decoded = decodePlotFitsResult(res, req.seriesMeta);
        cached = {
          settingsText,
          tables: req.tables,
          fits: decoded.fits,
          stats: decoded.stats,
        };
        job.status = 'ready';
        currentState = { status: 'ready', fits: decoded.fits, stats: decoded.stats };
        published = true;
      } catch (error) {
        const failure = /** @type {any} */ (error);
        if (failure?.name === 'AbortError' || !efIsCurrent(job)) return;
        job.status = 'error';
        job.error = {
          code: typeof failure?.code === 'string' ? failure.code : 'INTERNAL',
          field: typeof failure?.field === 'string' ? failure.field : null,
        };
        currentState = { status: 'error', error: job.error };
        published = true;
      } finally {
        job.settled = true;
        if (published) onChange?.();
      }
    })();

    currentJob = job;
    return job;
  }

  /**
   * Request statistics and curve fits for `kind` (`'xy'` | `'strat'`) and `spec`.
   * @param {'xy' | 'strat'} kind
   * @param {Record<string, any>} spec
   * @returns {{ status: 'pending' } | { status: 'ready', fits: (Record<string, any> | null)[], stats: Record<string, any>[] } | { status: 'error', error: { code: string, field: string | null } }}
   */
  function request(kind, spec) {
    const req = plotFitsRequest(kind, spec);
    if (req.settings.series.length > PLOT_FITS_LIMITS.series) {
      currentJob?.controller.abort();
      currentJob = null;
      currentState = { status: 'error', error: { code: 'LIMIT_EXCEEDED', field: 'settings.series' } };
      return currentState;
    }
    if (!req.settings.series.length) {
      currentJob?.controller.abort();
      currentJob = null;
      currentState = { status: 'ready', fits: [], stats: [] };
      return currentState;
    }

    const settingsText = JSON.stringify(req.settings);
    if (cached && cached.settingsText === settingsText && efSameSeriesTables(cached.tables, req.tables)) {
      currentState = { status: 'ready', fits: cached.fits, stats: cached.stats };
      return currentState;
    }

    if (currentJob && currentJob.settingsText === settingsText && efSameSeriesTables(currentJob.tables, req.tables)) {
      if (currentJob.status === 'error' && currentJob.error) {
        currentState = { status: 'error', error: currentJob.error };
        return currentState;
      }
      if (currentJob.status === 'pending') {
        currentState = { status: 'pending' };
        return currentState;
      }
    }

    efStartJob(req, settingsText);
    return { status: 'pending' };
  }

  async function settle() {
    for (let round = 0; round < 50; round++) {
      const job = currentJob;
      if (!job) return;
      await job.done;
      if (currentJob === job && job.settled) return;
    }
  }

  function releaseAll() {
    currentJob?.controller.abort();
    currentJob = null;
    cached = null;
    currentState = null;
    for (const owner of seriesOwners) client.forget?.(owner);
  }

  return {
    request,
    settle,
    stateOf: () => currentState,
    releaseAll,
  };
}
