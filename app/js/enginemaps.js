// @ts-check
// With the engine experiment on, Multiproxy and All-projects value-map gridding comes from `multiproxy.map_grid/1`
// (card M8.5.12) instead of `interp.js::interpolate`. Pure module: no DOM; the engine client is injected.
// Presentation options (ramp, reverse, scale, vmin, vmax, steps, opacity, contours, levels, labels, mask) are
// intentionally excluded from the cache key so changing map styling hits the cache immediately without recomputing.
import { INTERP_DEFAULT } from './interp.js';
import { buildTableSnapshot } from './tablesnapshot.js';

/** Limits enforced by `multiproxy.map_grid/1` (`kernels/maps.py`). */
export const MAP_GRID_LIMITS = Object.freeze({
  nx: 1000,
  ny: 1000,
  cells: 500_000,
  points: 50_000,
  globalSolvePoints: 2000,
});

const EM_METHODS = new Set(['idw', 'nearest', 'tin', 'mincurv', 'rbf', 'kriging', 'movavg']);
const EM_RBF_KINDS = new Set(['multiquadric', 'gaussian', 'tps']);
const EM_VARIOGRAMS = new Set(['spherical', 'exponential', 'gaussian', 'linear']);

const emFault = (/** @type {string} */ field) => Object.assign(new Error('INTERNAL'), { code: 'INTERNAL', field });
const emAbortError = () => Object.assign(new Error('Analysis cancelled'), { name: 'AbortError' });
const emFiniteOrNull = (/** @type {unknown} */ v) => (typeof v === 'number' && Number.isFinite(v) ? v : null);

/**
 * @param {readonly { name: string, unit: string, values: (number | null)[] }[]} a
 * @param {readonly { name: string, unit: string, values: (number | null)[] }[]} b
 */
function emSameColumns(a, b) {
  if (a.length !== b.length) return false;
  for (let c = 0; c < a.length; c++) {
    if (a[c].name !== b[c].name) return false;
    const va = a[c].values, vb = b[c].values;
    if (va.length !== vb.length) return false;
    for (let i = 0; i < va.length; i++) if (!Object.is(va[i], vb[i])) return false;
  }
  return true;
}

/**
 * Build the strict `settings` payload (snake_case `auto_vario`) and `points` columns for `multiproxy.map_grid/1`.
 * Finite coordinates/values are encoded with `valid = 1`; invalid/non-finite entries become `null` (`valid = 0`).
 * @param {readonly any[]} points
 * @param {readonly number[]} bbox
 * @param {number} nx
 * @param {number} ny
 * @param {Record<string, any>} [opt]
 */
export function mapGridRequest(points, bbox, nx, ny, opt = {}) {
  const o = { ...INTERP_DEFAULT, ...(opt || {}) };
  const rawAuto = opt && Object.hasOwn(opt, 'auto_vario') && !Object.hasOwn(opt, 'autoVario')
    ? /** @type {any} */ (opt).auto_vario
    : o.autoVario;
  const nxNum = Number(nx), nyNum = Number(ny);
  const nxInt = Number.isFinite(nxNum) ? Math.trunc(nxNum) : 0;
  const nyInt = Number.isFinite(nyNum) ? Math.trunc(nyNum) : 0;
  const neighNum = Number(o.neighbours);
  const neighInt = Number.isFinite(neighNum) ? Math.trunc(neighNum) : -1;

  const settings = {
    version: /** @type {1} */ (1),
    bbox: Array.isArray(bbox) ? bbox.map((v) => Number(v)) : [],
    nx: nxInt,
    ny: nyInt,
    method: String(o.method ?? INTERP_DEFAULT.method),
    power: Number(o.power),
    radius: Number(o.radius),
    neighbours: neighInt,
    rbf: String(o.rbf ?? INTERP_DEFAULT.rbf),
    shape: Number(o.shape),
    smooth: Number(o.smooth),
    variogram: String(o.variogram ?? INTERP_DEFAULT.variogram),
    auto_vario: Boolean(rawAuto),
    nugget: Number(o.nugget),
    sill: Number(o.sill),
    range: Number(o.range),
    hull: Boolean(o.hull),
  };

  const pts = Array.isArray(points) ? points : [];
  /** @type {(number | null)[]} */
  const lat = new Array(pts.length);
  /** @type {(number | null)[]} */
  const lon = new Array(pts.length);
  /** @type {(number | null)[]} */
  const value = new Array(pts.length);
  let validCount = 0;

  for (let i = 0; i < pts.length; i++) {
    const p = pts[i];
    const la = emFiniteOrNull(p?.lat);
    const lo = emFiniteOrNull(p?.lon);
    const va = emFiniteOrNull(p?.value);
    lat[i] = la;
    lon[i] = lo;
    value[i] = va;
    if (la !== null && lo !== null && va !== null && la >= -90 && la <= 90 && lo >= -180 && lo <= 180) {
      validCount++;
    }
  }

  const pointsColumns = [
    { name: 'lat', unit: '', values: lat },
    { name: 'lon', unit: '', values: lon },
    { name: 'value', unit: '', values: value },
  ];

  return {
    settings,
    pointsColumns,
    pointCount: pts.length,
    validCount,
  };
}

/**
 * Validate `settings` and point counts before uploading to the engine.
 * @param {ReturnType<typeof mapGridRequest>} req
 * @returns {{ code: string, field: string | null } | null}
 */
function emPreflight(req) {
  const s = req.settings;
  if (!Array.isArray(s.bbox) || s.bbox.length !== 4 || s.bbox.some((v) => !Number.isFinite(v))) {
    return { code: 'INVALID_REQUEST', field: 'settings.bbox' };
  }
  const [x0, y0, x1, y1] = s.bbox;
  if (x0 < -360 || x1 > 360 || y0 < -90 || y1 > 90 || !(x1 > x0 && y1 > y0)) {
    return { code: 'INVALID_REQUEST', field: 'settings.bbox' };
  }
  if (!Number.isInteger(s.nx) || s.nx < 1) return { code: 'INVALID_REQUEST', field: 'settings.nx' };
  if (s.nx > MAP_GRID_LIMITS.nx) return { code: 'LIMIT_EXCEEDED', field: 'settings.nx' };
  if (!Number.isInteger(s.ny) || s.ny < 1) return { code: 'INVALID_REQUEST', field: 'settings.ny' };
  if (s.ny > MAP_GRID_LIMITS.ny) return { code: 'LIMIT_EXCEEDED', field: 'settings.ny' };
  if (s.nx * s.ny > MAP_GRID_LIMITS.cells) return { code: 'LIMIT_EXCEEDED', field: 'settings.nx' };
  if (!EM_METHODS.has(s.method)) return { code: 'INVALID_REQUEST', field: 'settings.method' };
  if (!Number.isFinite(s.power) || s.power <= 0) return { code: 'INVALID_REQUEST', field: 'settings.power' };
  if (!Number.isFinite(s.radius) || s.radius < 0) return { code: 'INVALID_REQUEST', field: 'settings.radius' };
  if (!Number.isInteger(s.neighbours) || s.neighbours < 0) return { code: 'INVALID_REQUEST', field: 'settings.neighbours' };
  if (!EM_RBF_KINDS.has(s.rbf)) return { code: 'INVALID_REQUEST', field: 'settings.rbf' };
  if (!Number.isFinite(s.shape) || s.shape <= 0) return { code: 'INVALID_REQUEST', field: 'settings.shape' };
  if (!Number.isFinite(s.smooth) || s.smooth < 0) return { code: 'INVALID_REQUEST', field: 'settings.smooth' };
  if (!EM_VARIOGRAMS.has(s.variogram)) return { code: 'INVALID_REQUEST', field: 'settings.variogram' };
  if (!Number.isFinite(s.nugget) || s.nugget < 0) return { code: 'INVALID_REQUEST', field: 'settings.nugget' };
  if (!Number.isFinite(s.sill) || s.sill < 0) return { code: 'INVALID_REQUEST', field: 'settings.sill' };
  if (!Number.isFinite(s.range) || s.range <= 0) return { code: 'INVALID_REQUEST', field: 'settings.range' };
  if (req.pointCount > MAP_GRID_LIMITS.points) return { code: 'LIMIT_EXCEEDED', field: 'points.rows' };
  return null;
}

/**
 * Decode a `multiproxy.map_grid/1` response into `{ grid, nx, ny, info }`.
 * @param {{ tables?: Record<string, { name: string, unit: string, values: (number | null)[] }[]>, summary?: Record<string, any> }} result
 * @param {number} [expectedCells]
 * @returns {{ grid: (number | null)[], nx: number, ny: number, info: Record<string, any> }}
 */
export function decodeMapGridResult(result, expectedCells = undefined) {
  if (!result || typeof result !== 'object') throw emFault('result');
  const tables = result.tables;
  if (!tables || typeof tables !== 'object' || !Array.isArray(tables.grid)) throw emFault('tables.grid');
  const valCol = tables.grid.find((c) => c?.name === 'value');
  if (!valCol || !Array.isArray(valCol.values)) throw emFault('tables.grid');
  const summary = result.summary;
  if (!summary || typeof summary !== 'object') throw emFault('summary');
  const cells = valCol.values.length;
  if (expectedCells !== undefined && cells !== expectedCells) throw emFault('tables.grid');

  /** @type {(number | null)[]} */
  const grid = new Array(cells);
  for (let i = 0; i < cells; i++) {
    const v = valCol.values[i];
    grid[i] = typeof v === 'number' && Number.isFinite(v) ? v : null;
  }

  /** @type {Record<string, any>} */
  const info = { merged: typeof summary.merged === 'number' && Number.isFinite(summary.merged) ? summary.merged : 0 };
  if (summary.fallback) info.fallback = summary.fallback;
  if (summary.few) info.few = true;
  if (summary.variogram && typeof summary.variogram === 'object') {
    info.variogram = {
      model: String(summary.variogram.model),
      nugget: Number(summary.variogram.nugget),
      sill: Number(summary.variogram.sill),
      range: Number(summary.variogram.range),
    };
  }
  return { grid, nx: Number(summary.nx), ny: Number(summary.ny), info };
}

/**
 * Project-scope orchestrator for `multiproxy.map_grid/1` supporting independent slots (`'geo'`, `'all'`).
 * @param {{
 *   client: {
 *     ensureTable: (owner: object, key: string, snapshot: import('./tablesnapshot.js').TableSnapshot, options?: { signal?: AbortSignal }) => Promise<{ identity: string, meta: string, values: string, valid: string }>,
 *     run: (method: string, request: { scope: string, target: string, revision: number, priority?: 'interactive' | 'batch', inputs: Record<string, any> }, options?: { signal?: AbortSignal }) => Promise<{ tables: Record<string, { name: string, unit: string, values: (number | null)[] }[]>, summary: Record<string, any> }>,
 *     forget?: (owner: object) => void,
 *     restart?: (options: { automatic: boolean }) => Promise<void>,
 *   },
 *   onChange?: (slot: string) => void,
 *   onNotice?: (key: 'engine.restarted') => void,
 * }} deps
 */
export function createEngineMaps({ client, onChange, onNotice }) {
  /** @type {Map<string, { targetId: string, pointsOwner: object, revision: number, currentJob: any, cached: { settingsText: string, pointsColumns: any[], grid: (number | null)[], info: Record<string, any> } | null, state: { status: 'pending' } | { status: 'ready', grid: (number | null)[], info: Record<string, any> } | { status: 'error', error: { code: string, field: string | null } } | null }>} */
  const slots = new Map();

  /** @param {string} slot */
  function emGetSlot(slot) {
    let st = slots.get(slot);
    if (!st) {
      st = {
        targetId: crypto.randomUUID(),
        pointsOwner: {},
        revision: 0,
        currentJob: null,
        cached: null,
        state: null,
      };
      slots.set(slot, st);
    }
    return st;
  }

  /** @param {any} slotState @param {any} job */
  const emIsCurrent = (slotState, job) => slotState.currentJob === job && !job.controller.signal.aborted;

  /**
   * @param {string} slot
   * @param {ReturnType<typeof mapGridRequest>} req
   * @param {string} settingsText
   */
  function emStartJob(slot, req, settingsText) {
    const slotState = emGetSlot(slot);
    slotState.currentJob?.controller.abort();
    const rev = ++slotState.revision;
    const controller = new AbortController();
    slotState.state = { status: 'pending' };

    const job = {
      revision: rev,
      settingsText,
      pointsColumns: req.pointsColumns,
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
        const snapshot = await buildTableSnapshot(req.pointsColumns);
        if (controller.signal.aborted) throw emAbortError();

        let res;
        for (let attempt = 0; ; attempt++) {
          try {
            const tokens = await client.ensureTable(slotState.pointsOwner, `multiproxy_map_points_${slot}`, snapshot, { signal: controller.signal });
            res = await client.run('multiproxy.map_grid/1', {
              scope: 'project',
              target: slotState.targetId,
              revision: rev,
              priority: 'interactive',
              inputs: {
                settings: req.settings,
                points: tokens.meta,
                points_values: tokens.values,
                points_valid: tokens.valid,
              },
            }, { signal: controller.signal });
            break;
          } catch (error) {
            const code = /** @type {any} */ (error)?.code;
            if (attempt === 0 && code === 'INVALID_BUFFER' && !controller.signal.aborted) {
              client.forget?.(slotState.pointsOwner);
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

        if (!emIsCurrent(slotState, job)) return;
        const decoded = decodeMapGridResult(res, req.settings.nx * req.settings.ny);
        slotState.cached = {
          settingsText,
          pointsColumns: req.pointsColumns,
          grid: decoded.grid,
          info: decoded.info,
        };
        job.status = 'ready';
        slotState.state = { status: 'ready', grid: decoded.grid, info: decoded.info };
        published = true;
      } catch (error) {
        const failure = /** @type {any} */ (error);
        if (failure?.name === 'AbortError' || !emIsCurrent(slotState, job)) return;
        job.status = 'error';
        job.error = {
          code: typeof failure?.code === 'string' ? failure.code : 'INTERNAL',
          field: typeof failure?.field === 'string' ? failure.field : null,
        };
        slotState.state = { status: 'error', error: job.error };
        published = true;
      } finally {
        job.settled = true;
        if (published) onChange?.(slot);
      }
    })();

    slotState.currentJob = job;
    return job;
  }

  /**
   * Request an interpolated grid for `slot`. Returns cached results synchronously when inputs match,
   * `{ status: 'pending' }` while computing, or `{ status: 'error', error }` on validation/engine failure.
   * @param {string} slot
   * @param {readonly any[]} pts
   * @param {readonly number[]} bbox
   * @param {number} nx
   * @param {number} ny
   * @param {Record<string, any>} [opt]
   * @returns {{ status: 'pending' } | { status: 'ready', grid: (number | null)[], info: Record<string, any> } | { status: 'error', error: { code: string, field: string | null } }}
   */
  function request(slot, pts, bbox, nx, ny, opt = {}) {
    const slotKey = String(slot || 'geo');
    const slotState = emGetSlot(slotKey);
    const req = mapGridRequest(pts, bbox, nx, ny, opt);
    const bad = emPreflight(req);
    if (bad) {
      slotState.currentJob?.controller.abort();
      slotState.currentJob = null;
      slotState.state = { status: 'error', error: bad };
      return slotState.state;
    }

    if (req.pointCount < 1 || req.validCount < 1) {
      slotState.currentJob?.controller.abort();
      slotState.currentJob = null;
      const empty = { status: /** @type {'ready'} */ ('ready'), grid: new Array(req.settings.nx * req.settings.ny).fill(null), info: { merged: 0 } };
      slotState.state = empty;
      return empty;
    }

    const settingsText = JSON.stringify(req.settings);
    if (slotState.cached && slotState.cached.settingsText === settingsText && emSameColumns(slotState.cached.pointsColumns, req.pointsColumns)) {
      slotState.state = { status: 'ready', grid: slotState.cached.grid, info: slotState.cached.info };
      return slotState.state;
    }

    const job = slotState.currentJob;
    if (job && job.settingsText === settingsText && emSameColumns(job.pointsColumns, req.pointsColumns)) {
      if (job.status === 'error' && job.error) {
        slotState.state = { status: 'error', error: job.error };
        return slotState.state;
      }
      if (job.status === 'pending') {
        slotState.state = { status: 'pending' };
        return slotState.state;
      }
    }

    emStartJob(slotKey, req, settingsText);
    return { status: 'pending' };
  }

  /** @param {string} [slot] */
  async function settle(slot = undefined) {
    const targets = slot !== undefined ? (slots.has(slot) ? [slots.get(slot)] : []) : [...slots.values()];
    await Promise.all(targets.map(async (slotState) => {
      if (!slotState) return;
      for (let round = 0; round < 50; round++) {
        const job = slotState.currentJob;
        if (!job) return;
        await job.done;
        if (slotState.currentJob === job && job.settled) return;
      }
    }));
  }

  /** @param {string} slot */
  function stateOf(slot) {
    return slots.get(String(slot || 'geo'))?.state ?? null;
  }

  function releaseAll() {
    for (const slotState of slots.values()) {
      slotState.currentJob?.controller.abort();
      slotState.currentJob = null;
      slotState.cached = null;
      slotState.state = null;
      client.forget?.(slotState.pointsOwner);
    }
  }

  return {
    request,
    settle,
    stateOf,
    releaseAll,
  };
}
