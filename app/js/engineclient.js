// @ts-check
// Renderer side of the engine bridge (window.corantoolDesktop.engine, see desktop/engine-ipc.js): uploads the inputs of
// one section analysis in bounded chunks, requests it, downloads the result columns and always releases every token.
// It also keeps the working pixels of sections (card M8.4.9) and record tables (card M8.4.10) in the engine, and runs any method of the
// engine's method table through `method.run` (card M8.5.3, contract §9). Pure: the bridge is passed in, so Node can test it with a fake. No DOM.
import { createResidentStore } from './residentstore.js';
import { describePixels, PIXEL_INPUTS } from './sectionpixels.js';
import { TABLE_METADATA_CHARGE, readTableResult } from './tablesnapshot.js';

const CHUNK_BYTES = 1048576, READS_IN_FLIGHT = 2, CHUNKS_IN_FLIGHT = 2;
const OUTPUT_TYPES = /** @type {const} */ ({ u8: Uint8Array, u16le: Uint16Array, i32le: Int32Array, u32le: Uint32Array, u64le: BigUint64Array, f64le: Float64Array });
const LITTLE_ENDIAN = new Uint8Array(new Uint16Array([1]).buffer)[0] === 1;

/** A failure reported by the engine or its bridge: a stable `code` and, for a rejected input, the `field` at fault. */
export class EngineError extends Error {
  /** @param {string} code @param {string | null} [field] */
  constructor(code, field = null) { super(field ? `${code}: ${field}` : code); this.name = 'EngineError'; this.code = code; this.field = field; }
}

/** @param {unknown} value @returns {value is {error: {code: string, field?: string}}} */
const isFailure = (value) => !!value && typeof value === 'object' && 'error' in value && !!/** @type {any} */ (value).error;
/** @template T @param {T} value @returns {T} */
function unwrap(value) {
  if (isFailure(value)) throw new EngineError(String(value.error.code), value.error.field ?? null);
  return value;
}

/** @param {Uint8Array} bytes @returns {Promise<string>} */
async function sha256(bytes) {
  return [...new Uint8Array(await crypto.subtle.digest('SHA-256', /** @type {Uint8Array<ArrayBuffer>} */ (bytes)))].map((b) => b.toString(16).padStart(2, '0')).join('');
}
/** @param {ArrayLike<number> & {buffer: ArrayBufferLike, byteOffset: number, byteLength: number}} typed @returns {Uint8Array} */
const bytesOf = (typed) => new Uint8Array(typed.buffer, typed.byteOffset, typed.byteLength);
const abortError = () => Object.assign(new Error('Analysis cancelled'), { name: 'AbortError' });

// Inputs of one analysis. The four masks are large and change only when the section's mask version does; the tables are small.
const MASK_INPUTS = /** @type {const} */ (['labels', 'exclude', 'stack_offsets', 'stack_members']);
const TABLE_INPUTS = /** @type {const} */ (['objects', 'classes', 'settings', 'age_model', 'manual_indices']);
/** Buffers of sections that the engine keeps between analyses (card M8.4.2): total bytes and number of sections. */
export const RESIDENT_BYTES = 256 * 1048576, RESIDENT_SECTIONS = 16;
/** Working pixels of sections that the engine keeps (card M8.4.9): their own byte bound, at most RESIDENT_SECTIONS sections. Contract §3. */
export const RESIDENT_PIXEL_BYTES = 192 * 1048576;
/** Record tables that the engine keeps (card M8.4.10): their bytes as the engine charges them (a `utf8json` description 64 times) and
 * their number. With the inputs (256 MiB), the pixels (192 MiB) and the engine's reserve (16 MiB) they take 480 of the 512 MiB session
 * budget. The 3 buffers of 128 tables (one project request's family, contract §9.7) and the 11 of 16 sections are 560 of the engine's
 * 1,024 handles and of the bridge's 1,024 tokens per page. Contract §3. */
export const RESIDENT_TABLE_BYTES = 16 * 1048576, RESIDENT_TABLES = 128;
/** The largest text input of a method (`u8`, rank 1: the UTF-8 bytes of a string), the metadata cap of contract §3 (decision Z6). */
export const MAX_TEXT_BYTES = 4194304;
/** The buffers of one table (tablesnapshot.js), replaced together when its identity changes. */
const TABLE_BUFFERS = /** @type {const} */ (['meta', 'values', 'valid']);

/** @typedef {import('./residentstore.js').ResidentInput} ResidentInput @typedef {import('./residentstore.js').ResidentEntry} ResidentEntry */

/**
 * @param {{status: () => Promise<any>, beginBuffer: Function, appendBuffer: Function, commitBuffer: Function,
 *   analyzeSection: Function, cancel: Function, readBuffer: Function, release: Function, deriveBuffer?: Function, restart?: Function, runMethod?: Function,
 *   onProgress?: (cb: (key: string, progress: {stage: string, completed: number, total: number}) => void) => (() => void)}} bridge
 * @param {{readyTimeoutMs?: number, residentBytes?: number, residentSections?: number, pixelBytes?: number, tableBytes?: number, tables?: number}} [options]
 */
export function createEngineClient(bridge, { readyTimeoutMs = 60000, residentBytes = RESIDENT_BYTES, residentSections = RESIDENT_SECTIONS, pixelBytes = RESIDENT_PIXEL_BYTES,
  tableBytes = RESIDENT_TABLE_BYTES, tables: tableCount = RESIDENT_TABLES } = {}) {
  if (!LITTLE_ENDIAN) throw new Error('The engine transport requires a little-endian computer');

  /** @param {string[]} tokens */
  async function releaseTokens(tokens) {
    for (let i = 0; i < tokens.length; i += 64) await bridge.release(tokens.slice(i, i + 64)).catch(() => {});
  }
  const release = (/** @type {string[]} */ tokens) => { void releaseTokens(tokens); };
  // Inputs that stay in the engine between analyses of the same section ("owner", the section object). The mask buffers are valid
  // for one key (sectionanalysis.js::maskIdentity); each table is valid for the SHA-256 of its bytes (residentstore.js).
  const resident = createResidentStore({ maxBytes: residentBytes, maxOwners: residentSections, release });
  // Working pixels of sections (card M8.4.9), valid for one sectionpixels.js::describePixels identity, with a byte budget of their own.
  const pixels = createResidentStore({ maxBytes: pixelBytes, maxOwners: residentSections, release });
  /** Uploads of pixels still running, by owner, so that two requests for the same pixels share one upload. @type {WeakMap<object, {identity: string, promise: Promise<any>}>} */
  const pixelUploads = new WeakMap();
  // Record tables (card M8.4.10), valid for one tablesnapshot.js identity. The registry's owner is one slot per (owner, key): an owner
  // may hold several tables, and a slot lives exactly as long as its owner.
  const tables = createResidentStore({ maxBytes: tableBytes, maxOwners: tableCount, release });
  /** @type {WeakMap<object, Map<string, object>>} */
  const tableSlots = new WeakMap();
  /** Uploads of tables still running, by slot. @type {WeakMap<object, {identity: string, promise: Promise<any>}>} */
  const tableUploads = new WeakMap();
  /** How masks reached the engine so far (whole, or as the changed rows of what it held), and how often its budget was full (card M8.4.9). */
  const stats = { fullMaskUploads: 0, derivations: 0, budgetFull: 0 };
  /** Active `run` progress listeners keyed by `requestKey`; one bridge subscription dispatches to them. @type {Map<string, (progress: {stage: string, completed: number, total: number}) => void>} */
  const progressListeners = new Map();
  let progressSubscribed = false;
  function ensureProgressSubscription() {
    if (progressSubscribed || typeof bridge.onProgress !== 'function') return;
    progressSubscribed = true;
    bridge.onProgress((key, progress) => {
      const listener = progressListeners.get(key);
      if (!listener) return;
      try { listener(progress); } catch { /* a listener error is not the engine's */ }
    });
  }

  /** Waits until the engine process has started or failed; a failed engine is an error, never a fallback. */
  async function ready() {
    const deadline = Date.now() + readyTimeoutMs;
    for (;;) {
      const status = await bridge.status();
      if (status.state === 'ready') return status;
      if (status.state !== 'starting' && status.state !== 'stopped') throw new EngineError('ENGINE_UNAVAILABLE');
      if (Date.now() > deadline) throw new EngineError('ENGINE_UNAVAILABLE');
      await new Promise((resolve) => setTimeout(resolve, 100));
    }
  }

  /**
   * @param {Uint8Array} bytes @param {string} dtype @param {number[]} shape @param {AbortSignal | undefined} signal
   * @param {Set<string>} tokens receives the token as soon as it exists so a later failure still releases it
   * @param {string} [digest] SHA-256 of `bytes` when the caller has it already
   * @param {() => void} [makeSpace] called once when the engine reports that its budget is full, to free buffers of other sections
   */
  async function put(bytes, dtype, shape, signal, tokens, digest, makeSpace) {
    if (signal?.aborted) throw abortError();
    const descriptor = { dtype, shape, byte_length: bytes.length, sha256: digest ?? await sha256(bytes) };
    let begun = await bridge.beginBuffer(descriptor);
    if (isFailure(begun) && begun.error.code === 'LIMIT_EXCEEDED' && makeSpace) { stats.budgetFull++; makeSpace(); begun = await bridge.beginBuffer(descriptor); }
    const { token } = unwrap(begun);
    tokens.add(token);
    // The next chunk leaves while the previous one is still being written (card M8.5.8i2). Chunks leave in order of offset: each is sent
    // synchronously once its slot is taken, and the main process takes them in the order they were sent.
    /** @type {Promise<void>[]} */
    const sent = [];
    /** @type {unknown} */
    let failure = null;
    for (let offset = 0; offset < bytes.length && !failure; offset += CHUNK_BYTES) {
      if (signal?.aborted) { failure = abortError(); break; }
      await takeChunkSlot();
      if (failure) { freeChunkSlot(); break; }
      sent.push(sendChunk(token, offset, bytes.slice(offset, offset + CHUNK_BYTES)).catch((error) => { failure ??= error; }));
    }
    // The commit follows the last chunk without waiting for its answer: it arrives after every chunk, and the engine refuses it if a chunk
    // was refused (a missing byte), in which case the chunk's failure is the one reported.
    const committing = failure ? null : Promise.resolve(bridge.commitBuffer(token));
    committing?.catch(() => {});
    await Promise.all(sent);
    if (failure) throw failure;
    unwrap(await committing);
    return token;
  }

  // At most CHUNKS_IN_FLIGHT chunks of this client wait for their answer at a time, whatever buffers they belong to: contract §3 allows two
  // unacknowledged chunks per direction and the main process answers BUSY beyond that (card M8.5.8i2).
  let chunksInFlight = 0;
  /** @type {(() => void)[]} */
  const chunkWaiters = [];
  async function takeChunkSlot() {
    while (chunksInFlight >= CHUNKS_IN_FLIGHT) await new Promise((resolve) => { chunkWaiters.push(() => resolve(undefined)); });
    chunksInFlight++;
  }
  function freeChunkSlot() { chunksInFlight--; chunkWaiters.shift()?.(); }
  /** Sends one chunk in a slot taken with `takeChunkSlot` (the bridge is called before the first await) and frees the slot on the answer. */
  async function sendChunk(/** @type {string} */ token, /** @type {number} */ offset, /** @type {Uint8Array} */ bytes) {
    try { unwrap(await bridge.appendBuffer(token, offset, bytes)); }
    finally { freeChunkSlot(); }
  }

  /**
   * A mask that differs from the one the engine holds only in some rows: the engine copies `baseToken`, the changed rows are sent into
   * the copy, and the engine commits it only if the whole content has the SHA-256 the page computed from the real array. Any refusal is
   * reported as `DERIVE_FAILED`: the caller then sends the whole mask.
   * @param {string} baseToken @param {{dtype: string, shape: number[], derive: {first: number, end: number, bytes: Uint8Array, sha256: Promise<string>}}} spec
   * @param {AbortSignal | undefined} signal @param {Set<string>} tokens
   */
  async function putDerived(baseToken, spec, signal, tokens) {
    if (signal?.aborted) throw abortError();
    const { first, bytes } = spec.derive, width = spec.shape[1];
    const total = spec.shape.reduce((n, d) => n * d, 1) * (spec.dtype === 'i32le' ? 4 : 1);
    if (typeof bridge.deriveBuffer !== 'function') throw new EngineError('DERIVE_FAILED');
    const begun = await bridge.deriveBuffer(baseToken, { dtype: spec.dtype, shape: spec.shape, byte_length: total, sha256: await spec.derive.sha256 });
    if (isFailure(begun)) throw new EngineError('DERIVE_FAILED');
    const { token } = begun;
    tokens.add(token);
    const start = first * width * (spec.dtype === 'i32le' ? 4 : 1);
    try {
      for (let offset = 0; offset < bytes.length; offset += CHUNK_BYTES) {
        if (signal?.aborted) throw abortError();
        await takeChunkSlot();
        await sendChunk(token, start + offset, bytes.slice(offset, offset + CHUNK_BYTES));
      }
      unwrap(await bridge.commitBuffer(token));
    } catch (error) {
      if (error instanceof EngineError && error.code !== 'ENGINE_UNAVAILABLE') throw new EngineError('DERIVE_FAILED');
      throw error;
    }
    return token;
  }

  /**
   * The packed result buffer, read in ranges of at most 1 MiB and checked against the hash the engine reported. Two ranges are in flight
   * at a time (READS_IN_FLIGHT; contract §3 allows two unacknowledged chunks per direction), so the engine reads the next range while the
   * previous one crosses the bridge (card M8.5.8i2). The first failure stops both lanes and is the one reported.
   */
  async function download(/** @type {{token: string, byte_length: number, sha256: string}} */ output) {
    const bytes = new Uint8Array(output.byte_length);
    let next = 0, failed = false;
    const lane = async () => {
      while (!failed && next < bytes.length) {
        const offset = next, length = Math.min(CHUNK_BYTES, bytes.length - offset);
        next += length;
        try {
          const read = unwrap(await bridge.readBuffer(output.token, offset, length));
          if (read.offset !== offset || !(read.bytes instanceof Uint8Array) || read.bytes.length !== length) throw new EngineError('INTERNAL', 'result');
          bytes.set(read.bytes, offset);
        } catch (error) { failed = true; throw error; }
      }
    };
    await Promise.all(Array.from({ length: READS_IN_FLIGHT }, lane));
    if ((await sha256(bytes)) !== output.sha256) throw new EngineError('INTERNAL', 'result');
    return bytes;
  }

  /**
   * The columns of a packed result, cut up by its layout. The layout comes from another process, so every entry is checked against the
   * buffer before it is read: a known type, a shape that matches the length, a start that is a multiple of 8, and no overlap.
   * `allowEmpty` (results of `method.run`, contract §9.3): a column may have a 0 in its shape and a length of 0; empty columns sort before
   * a column that starts at the same offset, as the engine checks them.
   * `views` (card M8.5.8i2): each column is a typed-array view into `bytes` instead of a boxed `number[]` copy, so a caller that reads a
   * column once (a table output, `readTableResult`) does not pay for a second copy of the result.
   * @param {Uint8Array} bytes
   * @param {Record<string, {dtype: string, shape: number[], offset: number, byte_length: number}>} layout
   * @param {boolean} [allowEmpty] @param {boolean} [views]
   * @returns {Record<string, any>} name -> `number[]`, or the typed-array view when `views` is set
   */
  function unpack(bytes, layout, allowEmpty = false, views = false) {
    /** @type {Record<string, any>} */
    const columns = {};
    let end = 0;
    const order = allowEmpty ? (/** @type {any} */ a, /** @type {any} */ b) => a[1].offset - b[1].offset || a[1].byte_length - b[1].byte_length
      : (/** @type {any} */ a, /** @type {any} */ b) => a[1].offset - b[1].offset;
    for (const [name, part] of Object.entries(layout).sort(order)) {
      const Type = /** @type {Record<string, any>} */ (OUTPUT_TYPES)[part.dtype];
      const items = Array.isArray(part.shape) ? part.shape.reduce((n, d) => n * d, 1) : NaN;
      const sound = !!Type && Number.isSafeInteger(part.offset) && part.offset % 8 === 0 && part.offset >= end && Number.isSafeInteger(part.byte_length)
        && (part.byte_length > 0 || allowEmpty) && items * Type.BYTES_PER_ELEMENT === part.byte_length && part.offset + part.byte_length <= bytes.length;
      if (!sound) throw new EngineError('INTERNAL', 'result');
      end = part.offset + part.byte_length;
      const view = new Type(bytes.buffer, bytes.byteOffset + part.offset, items);
      columns[name] = views ? view : Array.from(view, Number);
    }
    return columns;
  }

  /** True when the engine already holds the mask buffers of `owner` for `maskKey` (so the snapshot may leave them out). */
  function hasMasks(/** @type {object} */ owner, /** @type {string} */ maskKey) {
    const entry = resident.get(owner);
    return !!entry && entry.key === maskKey && !!entry.inputs.labels && !!entry.inputs.exclude && !!entry.inputs.stack_offsets;
  }
  /** True when the engine holds complete masks of the size of `section`, so that a change of some rows can be sent instead of all of them. */
  function canDerive(/** @type {object} */ owner, /** @type {{w: number, h: number}} */ section) {
    const entry = resident.get(owner), area = section.w * section.h;
    return !!entry && entry.inputs.labels?.bytes === 4 * area && entry.inputs.exclude?.bytes === area;
  }
  /** Releases everything the engine holds for `owner`: its analysis inputs, its pixels and its tables. */
  function forget(/** @type {object} */ owner) {
    resident.forget(owner); pixels.forget(owner);
    for (const slot of tableSlots.get(owner)?.values() ?? []) tables.forget(slot);
    tableSlots.delete(owner);
  }
  /** Releases everything the engine holds for this page (a project is being replaced). */
  function releaseAll() { resident.releaseAll(); pixels.releaseAll(); tables.releaseAll(); }

  /**
   * The analysis succeeded: the freshly uploaded buffers replace the ones they supersede and stay in the engine, unless the section is
   * too large to be kept. Tokens that become resident leave `transient`; replaced ones join it.
   * @param {object} owner @param {ResidentEntry | undefined} entry @param {Record<string, ResidentInput>} fresh
   * @param {string | undefined} maskKey @param {Set<string>} transient
   */
  function keep(owner, entry, fresh, maskKey, transient) {
    const { kept, superseded } = resident.keep(owner, entry, fresh, { group: MASK_INPUTS, key: maskKey ?? null });
    if (!kept) return;
    for (const token of superseded) transient.add(token);
    for (const input of Object.values(fresh)) transient.delete(input.token);
  }

  /** True when the engine holds the working pixels of `owner` for `identity` (sectionpixels.js::describePixels). */
  function hasPixels(/** @type {object} */ owner, /** @type {string} */ identity) {
    const entry = pixels.get(owner);
    return !!entry && entry.key === identity && !!entry.inputs.rgba;
  }

  /**
   * Makes the working pixels of `section` resident in the engine for `owner` (card M8.4.9) and returns their tokens: `rgba`
   * (`u8[h,w,4]`) and, for a 16-bit image, `rgba16` (`u16le[h,w,4]`). Nothing is uploaded when the engine already holds pixels of the
   * same identity; otherwise the new buffers replace the old ones of this owner. The pixels must be in memory (`section.orig`).
   * Pixels larger than the pixel budget are never kept: the call rejects with `LIMIT_EXCEEDED` (field `pixels`) before uploading and
   * forgets older pixels of the owner (part C keeps large images in the tile store). The tokens stay valid until another section's
   * pixels push these out of the budget, `forget`, `releaseAll` or a restart; request the method that uses them right away.
   * @param {object} owner @param {any} section @param {{signal?: AbortSignal}} [options]
   * @returns {Promise<{identity: string, rgba: string, rgba16?: string}>}
   */
  async function ensurePixels(owner, section, { signal } = {}) {
    const described = await describePixels(section);
    for (;;) {
      const running = pixelUploads.get(owner);
      if (!running) break;
      if (running.identity === described.identity) return running.promise;
      await running.promise.catch(() => {});
    }
    pixels.pruneGone();
    const entry = pixels.get(owner);
    if (entry && entry.key === described.identity && entry.inputs.rgba && !!entry.inputs.rgba16 === !!described.buffers.rgba16) {
      pixels.touch(entry);
      return tokensOf(described.identity, entry);
    }
    const needed = Object.values(described.buffers).reduce((sum, buffer) => sum + buffer.data.byteLength, 0);
    if (needed > pixelBytes) { pixels.forget(owner); throw new EngineError('LIMIT_EXCEEDED', 'pixels'); }
    const promise = uploadPixels(owner, entry, described, needed, signal);
    pixelUploads.set(owner, { identity: described.identity, promise });
    try { return await promise; } finally { if (pixelUploads.get(owner)?.promise === promise) pixelUploads.delete(owner); }
  }
  /** @param {string} identity @param {ResidentEntry} entry */
  const tokensOf = (identity, entry) => ({ identity, rgba: entry.inputs.rgba.token, ...(entry.inputs.rgba16 ? { rgba16: entry.inputs.rgba16.token } : {}) });

  /**
   * @param {object} owner @param {ResidentEntry | undefined} entry
   * @param {Awaited<ReturnType<typeof describePixels>>} described @param {number} needed @param {AbortSignal | undefined} signal
   */
  async function uploadPixels(owner, entry, described, needed, signal) {
    await ready();
    const transient = /** @type {Set<string>} */ (new Set());
    try {
      pixels.makeRoom(entry, needed);
      // The engine's budget is full: drop the pixels of other sections (never their analysis inputs) and try once more.
      const makeSpace = () => pixels.makeRoom(pixels.get(owner), Infinity);
      /** @type {Record<string, ResidentInput>} */
      const fresh = {};
      for (const name of PIXEL_INPUTS) {
        const buffer = described.buffers[name];
        if (!buffer) continue;
        const token = await put(bytesOf(buffer.data), buffer.dtype, buffer.shape, signal, transient, buffer.sha256, makeSpace);
        fresh[name] = { token, identity: described.identity, bytes: buffer.data.byteLength };
      }
      const { kept, superseded } = pixels.keep(owner, pixels.get(owner) ?? entry, fresh, { group: PIXEL_INPUTS, key: described.identity });
      if (!kept) throw new EngineError('LIMIT_EXCEEDED', 'pixels');
      for (const token of superseded) transient.add(token);
      for (const input of Object.values(fresh)) transient.delete(input.token);
      return tokensOf(described.identity, /** @type {ResidentEntry} */ (pixels.get(owner)));
    } finally {
      void releaseTokens([...transient]);
    }
  }

  /** The registry slot of the table `key` of `owner`, made on first use when `create` is true. */
  function tableSlot(/** @type {object} */ owner, /** @type {string} */ key, create = false) {
    let slots = tableSlots.get(owner);
    if (!slots && create) tableSlots.set(owner, (slots = new Map()));
    let slot = slots?.get(key);
    if (!slot && create && slots) slots.set(key, (slot = {}));
    return slot;
  }
  /** True when the engine holds the table `key` of `owner` for `identity` (tablesnapshot.js::buildTableSnapshot). */
  function hasTable(/** @type {object} */ owner, /** @type {string} */ key, /** @type {string} */ identity) {
    const slot = tableSlot(owner, key), entry = slot && tables.get(slot);
    return !!entry && entry.key === identity && TABLE_BUFFERS.every((name) => !!entry.inputs[name]);
  }

  /**
   * Makes a record table resident in the engine as the table `key` of `owner` (card M8.4.10) and returns the tokens of its three buffers:
   * `meta` (`utf8json`), `values` (`f64le[columns, rows]`) and `valid` (`u8[columns, rows]`), which a method receives under the input
   * names of `tablesnapshot.js::tableInputNames`. `snapshot` comes from `buildTableSnapshot`. Nothing is uploaded when the engine already
   * holds this table with the same identity; otherwise the new buffers replace the old ones of that key. A table whose charge is larger
   * than the table budget is never kept (`LIMIT_EXCEEDED`, field `table`, before anything is sent). The tokens stay valid until other
   * tables push this one out of the budget, `forget(owner)`, `releaseAll` or a restart; request the method that uses them right away.
   * @param {object} owner @param {string} key @param {import('./tablesnapshot.js').TableSnapshot} snapshot @param {{signal?: AbortSignal}} [options]
   * @returns {Promise<{identity: string, meta: string, values: string, valid: string}>}
   */
  async function ensureTable(owner, key, snapshot, { signal } = {}) {
    if (!owner || typeof owner !== 'object' || typeof key !== 'string' || !key) throw new EngineError('INVALID_REQUEST', 'table');
    const { identity, buffers, chargedBytes } = snapshot ?? {};
    const sound = typeof identity === 'string' && /^[0-9a-f]{64}$/.test(identity) && Number.isSafeInteger(chargedBytes) && chargedBytes > 0
      && buffers?.meta?.dtype === 'utf8json' && buffers?.values?.dtype === 'f64le' && buffers?.valid?.dtype === 'u8'
      && buffers.meta.data instanceof Uint8Array && buffers.values.data instanceof Float64Array && buffers.valid.data instanceof Uint8Array;
    if (!sound) throw new EngineError('INVALID_REQUEST', 'table');
    const slot = /** @type {object} */ (tableSlot(owner, key, true));
    for (;;) {
      const running = tableUploads.get(slot);
      if (!running) break;
      if (running.identity === identity) return running.promise;
      await running.promise.catch(() => {});
    }
    tables.pruneGone();
    const entry = tables.get(slot);
    if (entry && entry.key === identity && TABLE_BUFFERS.every((name) => !!entry.inputs[name])) {
      tables.touch(entry);
      return tableTokens(identity, entry);
    }
    if (chargedBytes > tableBytes) { tables.forget(slot); throw new EngineError('LIMIT_EXCEEDED', 'table'); }
    const promise = uploadTable(slot, entry, snapshot, signal);
    tableUploads.set(slot, { identity, promise });
    try { return await promise; } finally { if (tableUploads.get(slot)?.promise === promise) tableUploads.delete(slot); }
  }
  /** @param {string} identity @param {ResidentEntry} entry */
  const tableTokens = (identity, entry) => ({ identity, meta: entry.inputs.meta.token, values: entry.inputs.values.token, valid: entry.inputs.valid.token });

  /**
   * @param {object} slot @param {ResidentEntry | undefined} entry @param {import('./tablesnapshot.js').TableSnapshot} snapshot
   * @param {AbortSignal | undefined} signal
   */
  async function uploadTable(slot, entry, snapshot, signal) {
    await ready();
    const transient = /** @type {Set<string>} */ (new Set());
    try {
      tables.makeRoom(entry, snapshot.chargedBytes);
      // The engine's budget is full: drop the other tables and the pixels of every section (both are sent again on demand), then try once more.
      const makeSpace = () => { tables.makeRoom(tables.get(slot), Infinity); pixels.makeRoom(undefined, Infinity); };
      /** @type {Record<string, ResidentInput>} */
      const fresh = {};
      // The three buffers travel together, so that one's answers overlap the others' requests (card M8.5.8i2). Every upload ends before the
      // first failure is reported, so each token it made is in `transient` when the `finally` below releases them.
      const settled = await Promise.allSettled(TABLE_BUFFERS.map((name) => {
        const buffer = snapshot.buffers[name];
        return put(bytesOf(buffer.data), buffer.dtype, buffer.shape, signal, transient, buffer.sha256, makeSpace);
      }));
      const failed = settled.find((outcome) => outcome.status === 'rejected');
      if (failed) throw /** @type {PromiseRejectedResult} */ (failed).reason;
      TABLE_BUFFERS.forEach((name, i) => {
        const buffer = snapshot.buffers[name], token = /** @type {PromiseFulfilledResult<string>} */ (settled[i]).value;
        fresh[name] = { token, identity: snapshot.identity, bytes: buffer.data.byteLength * (buffer.dtype === 'utf8json' ? TABLE_METADATA_CHARGE : 1) };
      });
      const { kept, superseded } = tables.keep(slot, tables.get(slot) ?? entry, fresh, { group: TABLE_BUFFERS, key: snapshot.identity });
      if (!kept) throw new EngineError('LIMIT_EXCEEDED', 'table');
      for (const token of superseded) transient.add(token);
      for (const input of Object.values(fresh)) transient.delete(input.token);
      return tableTokens(snapshot.identity, /** @type {ResidentEntry} */ (tables.get(slot)));
    } finally {
      void releaseTokens([...transient]);
    }
  }

  /**
   * Runs `section.intervals/1` on a snapshot of `buildIntervalSnapshot` and returns the decoded result columns.
   * Rejects with an `EngineError` (code and field), or with an `AbortError` when the signal fires first.
   *
   * With `owner` (the section) and `maskKey` the inputs stay in the engine afterwards: the next call reuses the masks when
   * `maskKey` is the same (the snapshot may then carry `null` masks, see `hasMasks`) and every table whose bytes did not change.
   * It rejects with `RESIDENT_LOST` when the snapshot has no masks and the engine no longer has them; the caller builds a full
   * snapshot and asks again.
   * @param {any} snapshot
   * @param {{signal?: AbortSignal, owner?: object, maskKey?: string}} [options]
   * @returns {Promise<{dimensions: {bins: number, classes: number, schemes: number}, columns: Record<string, {data: number[], valid?: number[]}>, provenance: any,
   *   timing: {upload_ms: number, engine_ms: number, download_ms: number}}>}
   */
  async function analyze(snapshot, { signal, owner, maskKey } = {}) {
    await ready();
    const started = performance.now();
    /** Tokens released when the call ends, except those that become resident. */
    const transient = /** @type {Set<string>} */ (new Set());
    const requestKey = crypto.randomUUID();
    const onAbort = () => { void bridge.cancel(requestKey); };
    signal?.addEventListener('abort', onAbort, { once: true });
    resident.pruneGone();
    const entry = owner ? resident.get(owner) : undefined;
    /** @type {Record<string, ResidentInput>} */
    const fresh = {};
    /** @type {Record<string, string>} */
    const inputs = {};
    // The engine's budget is full: drop the inputs and the pixels of other sections (pixels are only a reserve), then try once more.
    const makeSpace = owner ? () => { resident.makeRoom(entry, Infinity); pixels.makeRoom(pixels.get(owner), Infinity); } : undefined;
    let reused = false, derivedMasks = false;
    try {
      if (snapshot.labels === null) {
        if (!owner || !entry || entry.key !== maskKey || !entry.inputs.labels || !entry.inputs.exclude || !entry.inputs.stack_offsets) throw new EngineError('RESIDENT_LOST');
        for (const name of MASK_INPUTS) if (entry.inputs[name]) inputs[name] = entry.inputs[name].token;
        reused = true;
        resident.touch(entry);
      } else {
        const masks = MASK_INPUTS.filter((name) => snapshot[name]);
        const sizeOf = (/** @type {any} */ spec) => (spec.derive ? spec.shape.reduce((/** @type {number} */ n, /** @type {number} */ d) => n * d, 1) * (spec.dtype === 'i32le' ? 4 : 1) : bytesOf(spec.data).length);
        if (owner) resident.makeRoom(entry, masks.reduce((sum, name) => sum + sizeOf(snapshot[name]), 0));
        for (const name of masks) {
          const spec = snapshot[name];
          let token;
          if (spec.derive) {
            if (!owner || !entry?.inputs[name]) throw new EngineError('DERIVE_FAILED');
            token = await putDerived(entry.inputs[name].token, spec, signal, transient);
            derivedMasks = true;
          } else {
            token = await put(bytesOf(spec.data), spec.dtype, spec.shape, signal, transient, undefined, makeSpace);
          }
          inputs[name] = token;
          fresh[name] = { token, identity: maskKey ?? '', bytes: sizeOf(spec) };
        }
      }
      let settingsHash = '';
      for (const name of TABLE_INPUTS) {
        const bytes = new TextEncoder().encode(JSON.stringify(snapshot[name])), digest = await sha256(bytes);
        if (name === 'settings') settingsHash = digest;
        const resident = entry?.inputs[name];
        if (resident && resident.identity === digest) { inputs[name] = resident.token; reused = true; continue; }
        const token = await put(bytes, 'utf8json', [bytes.length], signal, transient, digest, makeSpace);
        inputs[name] = token;
        fresh[name] = { token, identity: digest, bytes: bytes.length };
      }
      if (signal?.aborted) throw abortError();
      const uploaded = performance.now();
      let result;
      try {
        result = unwrap(await bridge.analyzeSection({ requestKey, method: 'section.intervals/1', project: crypto.randomUUID(), section: crypto.randomUUID(),
          revision: 0, settings_hash: settingsHash, inputs }));
      } catch (error) {
        // The engine was restarted since the buffers were uploaded: it no longer knows them.
        if (reused && owner && error instanceof EngineError && error.code === 'INVALID_BUFFER') { forget(owner); throw new EngineError('RESIDENT_LOST'); }
        throw error;
      }
      if (result.cancelled) throw abortError();
      const analysed = performance.now();
      for (const output of Object.values(result.outputs)) transient.add(/** @type {any} */ (output).token);
      const packed = result.outputs?.result;
      if (!packed || Object.keys(result.outputs).length !== 1 || !result.layout || typeof result.layout !== 'object') throw new EngineError('INTERNAL', 'result');
      const cells = unpack(await download(packed), result.layout);
      if (signal?.aborted) throw abortError();
      /** @type {Record<string, {data: number[], valid?: number[]}>} */
      const columns = {};
      for (const name of Object.keys(cells)) {
        if (name.endsWith('_valid')) continue;
        columns[name] = { data: cells[name], ...(cells[`${name}_valid`] ? { valid: cells[`${name}_valid`] } : {}) };
      }
      const finished = performance.now();
      if (MASK_INPUTS.some((name) => fresh[name])) stats[derivedMasks ? 'derivations' : 'fullMaskUploads']++;
      if (owner) keep(owner, entry, fresh, maskKey, transient);
      return { dimensions: result.dimensions, columns, provenance: result.provenance,
        timing: { upload_ms: uploaded - started, engine_ms: analysed - uploaded, download_ms: finished - analysed } };
    } finally {
      signal?.removeEventListener('abort', onAbort);
      void releaseTokens([...transient]);   // the engine frees them in the background: the caller does not wait for it
    }
  }

  /**
   * Runs `method` of the engine's method table through `method.run` (contract §9, card M8.5.3) and returns its decoded result.
   * `inputs` maps each input name of the method to a committed token of this page (from `ensureTable`, `ensurePixels` or the caller's own
   * uploads), except `settings`, the method's settings as a plain JSON object, which `run` sends itself and whose SHA-256 is the request's
   * `settings_hash`. `revision` is the caller's counter of the scientific inputs of (method, target); `target` a session-local UUID.
   * The result: `dimensions`; `columns` (name -> `{data, shape, valid?}`, as `analyze` gives them, without the cells of table outputs);
   * `tables` (name -> the table's columns, `tablesnapshot.js::readTableResult`, `null` where a value is missing); `summary`; `provenance`;
   * `inputsKey` (equal for equal inputs whatever the revision, §9.3). Rejects with an `EngineError` (code and field), or with an
   * `AbortError` when `signal` fires first or the engine answers `cancelled` (a newer request of the same method and target superseded it).
   * Every token `run` made (settings, the packed result) is released when the call ends; the caller's input tokens are not.
   * @param {string} method
   * @param {{scope: string, target: string, revision: number, priority?: 'interactive' | 'batch', inputs: Record<string, any>}} request
   * @param {{signal?: AbortSignal, onProgress?: (progress: {stage: string, completed: number, total: number}) => void}} [options]
   * @returns {Promise<{dimensions: Record<string, number>, columns: Record<string, {data: number[], shape: number[], valid?: number[]}>,
   *   tables: Record<string, {name: string, unit: string, values: (number | null)[]}[]>, summary: Record<string, any>, provenance: any, inputsKey: string}>}
   */
  async function run(method, { scope, target, revision, priority = 'interactive', inputs }, { signal, onProgress } = {}) {
    if (typeof bridge.runMethod !== 'function') throw new EngineError('ENGINE_UNAVAILABLE');
    const settings = inputs?.settings;
    if (!settings || typeof settings !== 'object' || Array.isArray(settings)) throw new EngineError('INVALID_REQUEST', 'inputs.settings');
    await ready();
    const transient = /** @type {Set<string>} */ (new Set());
    const requestKey = crypto.randomUUID();
    const onAbort = () => { void bridge.cancel(requestKey); };
    signal?.addEventListener('abort', onAbort, { once: true });
    try {
      const bytes = new TextEncoder().encode(JSON.stringify(settings)), settingsHash = await sha256(bytes);
      const tokens = { ...inputs, settings: await put(bytes, 'utf8json', [bytes.length], signal, transient, settingsHash) };
      if (signal?.aborted) throw abortError();
      if (typeof onProgress === 'function') {
        ensureProgressSubscription();
        progressListeners.set(requestKey, onProgress);
      }
      const result = unwrap(await bridge.runMethod({ requestKey, method, scope, target, revision, priority, settings_hash: settingsHash, inputs: tokens }));
      if (result.cancelled) throw abortError();
      for (const output of Object.values(result.outputs ?? {})) transient.add(/** @type {any} */ (output).token);
      const packed = result.outputs?.result;
      if (!result.layout || typeof result.layout !== 'object' || !result.tables || typeof result.tables !== 'object') throw new EngineError('INTERNAL', 'result');
      // Typed views into the downloaded bytes: table cells are read once by readTableResult (no boxed copy, card M8.5.8i2); the other
      // columns are copied into plain arrays below, as `analyze` gives them.
      const cells = unpack(packed ? await download(packed) : new Uint8Array(0), result.layout, true, true);
      const boxed = (/** @type {ArrayLike<number | bigint>} */ view) => Array.from(view, Number);
      if (signal?.aborted) throw abortError();
      /** @type {Record<string, {name: string, unit: string, values: (number | null)[]}[]>} */
      const tables = {};
      const tableCells = new Set();
      for (const [name, description] of Object.entries(result.tables)) {
        const values = `${name}_values`, valid = `${name}_valid`, shape = [description?.columns?.length, description?.rows];
        const sound = [values, valid].every((cell) => cells[cell] && result.layout[cell].shape.length === 2 && result.layout[cell].shape.every((/** @type {number} */ n, /** @type {number} */ i) => n === shape[i]))
          && result.layout[values].dtype === 'f64le' && result.layout[valid].dtype === 'u8';
        if (!sound) throw new EngineError('INTERNAL', `tables.${name}`);
        try { tables[name] = readTableResult(description, cells[values], cells[valid]); }
        catch { throw new EngineError('INTERNAL', `tables.${name}`); }
        tableCells.add(values).add(valid);
      }
      /** @type {Record<string, {data: number[], shape: number[], valid?: number[]}>} */
      const columns = {};
      for (const name of Object.keys(cells)) {
        if (tableCells.has(name) || name.endsWith('_valid')) continue;
        columns[name] = { data: boxed(cells[name]), shape: [...result.layout[name].shape], ...(cells[`${name}_valid`] ? { valid: boxed(cells[`${name}_valid`]) } : {}) };
      }
      return { dimensions: result.dimensions, columns, tables, summary: result.summary, provenance: result.provenance, inputsKey: result.inputs_key };
    } finally {
      progressListeners.delete(requestKey);
      signal?.removeEventListener('abort', onAbort);
      void releaseTokens([...transient]);
    }
  }

  /**
   * `run` with text inputs (contract §9.11, decision Z6; card M8.5.8m): each entry of `texts` (input name -> string) is encoded with
   * `TextEncoder` and sent as a `u8` rank-1 buffer of 1 byte to `MAX_TEXT_BYTES`, then `method` runs with those tokens beside `inputs`.
   * An empty text is refused with `INVALID_REQUEST` and a longer one with `LIMIT_EXCEEDED`, naming the input, before anything is sent
   * (the caller does not send an empty text: it means no model). The text tokens live only for this call: they are released on every
   * exit (result, refusal, failure or abort).
   * @param {string} method
   * @param {{scope: string, target: string, revision: number, priority?: 'interactive' | 'batch', inputs: Record<string, any>, texts: Record<string, string>}} request
   * @param {{signal?: AbortSignal}} [options]
   * @returns {ReturnType<typeof run>}
   */
  async function runWithText(method, { texts, inputs, ...request }, { signal } = {}) {
    const encoded = Object.entries(texts ?? {}).map(([name, text]) => {
      if (typeof text !== 'string') throw new EngineError('INVALID_REQUEST', name);
      const bytes = new TextEncoder().encode(text);
      if (!bytes.length) throw new EngineError('INVALID_REQUEST', name);
      if (bytes.length > MAX_TEXT_BYTES) throw new EngineError('LIMIT_EXCEEDED', name);
      return /** @type {const} */ ([name, bytes]);
    });
    await ready();
    const transient = /** @type {Set<string>} */ (new Set());
    try {
      /** @type {Record<string, string>} */
      const tokens = {};
      for (const [name, bytes] of encoded) tokens[name] = await put(bytes, 'u8', [bytes.length], signal, transient);
      return await run(method, { ...request, inputs: { ...inputs, ...tokens } }, { signal });
    } finally {
      void releaseTokens([...transient]);
    }
  }

  /**
   * Starts a new engine session (card M8.4.7). Everything the old session held is gone, so every resident input is forgotten without
   * asking the engine to release it, and the next analysis of each section uploads its inputs whole. `automatic` marks the one restart per
   * program session that the interface may make by itself; the main process refuses a second one with `LIMIT_EXCEEDED`.
   * @param {{automatic?: boolean}} [options]
   */
  async function restart({ automatic = false } = {}) {
    if (typeof bridge.restart !== 'function') throw new EngineError('ENGINE_UNAVAILABLE');
    resident.invalidateAll();
    pixels.invalidateAll();
    tables.invalidateAll();
    unwrap(await bridge.restart({ automatic }));
    await ready();
  }

  return { analyze, run, runWithText, ready, restart, hasMasks, canDerive, forget, releaseAll, ensurePixels, hasPixels, ensureTable, hasTable,
    residentBytes: resident.bytes, residentSections: resident.owners, residentPixelBytes: pixels.bytes, residentPixelSections: pixels.owners,
    residentTableBytes: tables.bytes, residentTables: tables.owners,
    stats: () => ({ ...stats, residentBytes: resident.bytes(), residentPixelBytes: pixels.bytes(), residentPixelSections: pixels.owners(),
      residentTableBytes: tables.bytes(), residentTables: tables.owners() }) };
}
