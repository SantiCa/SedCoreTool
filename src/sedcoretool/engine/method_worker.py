"""Long-lived worker that runs scientific methods, one job at a time: ``python -I -B -u method_worker.py``.

Start-up (the interpreter and NumPy) costs about 0.7 s, so the coordinator keeps one worker and sends it jobs. Each job is the
absolute path of a ``job.json`` ({method, cancel_path, output_dir, inputs: {name: {path, dtype, shape, sha256[, derived_from]}}}) written on one line
to stdin; the coordinator never imports NumPy. Numeric inputs are mapped read-only and released before the answer is sent, so
the coordinator can delete them; metadata tables are decoded with the same strict JSON rules the transport uses. Results are
written, packed one after another, to ONE file ``<output_dir>/result.bin`` (little-endian, C order, each column starting at a multiple
of 8 bytes, the total a multiple of 8) and each job is answered by exactly one JSON frame on stdout:
``{"ok": true, "dimensions": {...}, "packed": {byte_length, sha256, layout: {name: {dtype, shape, offset, byte_length}}}, "tables": {...},
"summary": {...}}``, or ``{"error": {"code", "field"}}`` for a rejected input, or ``{"cancelled": true}``. ``tables`` describes the result's
table outputs (contract §9.3; their cells are the columns ``<name>_values`` and ``<name>_valid``) and ``summary`` is the method's small
summary object; both are ``{}`` for a method that has none. A column may be empty (an output table with no rows); when every column is,
``byte_length`` is 0. One file instead of one per column matters: every file open costs about 2 ms on Windows. Anything else (a crash, a killed process, an unexpected exception)
ends the process; the coordinator reports the job as an internal error and starts a new worker for the next one. End of input
(the coordinator is gone) ends the process at once, even in the middle of a job.
"""

import gc
import hashlib
import inspect
import json
import operator
import os
import queue
import sys
import threading
import time
import types
from pathlib import Path

ENGINE = Path(__file__).resolve().parent
PACKAGE = ENGINE.parent                                    # .../sedcoretool

if __package__:
    from .protocol import strict_json, write_json
    from .specs import CONTRACT_DTYPES, NUMPY_DTYPES
else:
    # Isolated Python excludes PYTHONPATH and the script directory; add only the engine folder (bare module names).
    sys.path.insert(0, str(ENGINE))
    from protocol import strict_json, write_json
    from specs import CONTRACT_DTYPES, NUMPY_DTYPES


def load_registry():
    """The method registry, without running ``sedcoretool/__init__.py``.

    That module imports pandas and Pillow (about 0.4 s) for the public API; a method worker needs only NumPy and
    the ``kernels`` and ``methods`` packages, so register the package as an empty parent when it is not loaded yet."""
    if 'sedcoretool' not in sys.modules:
        parent = types.ModuleType('sedcoretool')
        parent.__path__ = [str(PACKAGE)]
        sys.modules['sedcoretool'] = parent
    from sedcoretool.methods import registry
    return registry


def load_modules():
    """Import everything the worker needs. This must finish BEFORE the liveness watcher starts: on Windows a thread
    blocked in a synchronous read of the stdin pipe makes other calls on that handle wait, and importing NumPy in a
    clean environment then never returns (found by the GitHub Windows runner; invisible with Anaconda's NumPy)."""
    import numpy as np

    registry = load_registry()                                  # must come first: it makes ``sedcoretool.methods`` importable
    from sedcoretool.methods.errors import Cancelled, MethodError
    try:                                                        # libvips (tile store, card M8.4.14): about 70 ms, loaded here for the same reason
        from sedcoretool.store import pyramid, source
        source.configure_libvips(int(os.environ.get('OMP_NUM_THREADS', '1')))
    except ImportError:                                         # a development Python without pyvips: pyramid jobs then fail visibly
        pyramid = None
    global PYRAMID
    PYRAMID = pyramid
    return np, registry, Cancelled, MethodError


PYRAMID = None
PROGRESS_INTERVAL = 0.1                                         # seconds: the coordinator sends at most ten events per second


def make_progress_reporter(progress_path):
    """Build a throttled atomic writer for ``progress_path`` (at most one write per ``PROGRESS_INTERVAL`` unless stage changes or finishes)."""
    path = Path(progress_path)
    last = {'time': 0.0, 'stage': None}

    def report(stage, completed, total):
        if not isinstance(stage, str) or isinstance(completed, bool) or isinstance(total, bool):
            return
        try:
            completed_int, total_int = operator.index(completed), operator.index(total)
        except TypeError:
            return
        if completed_int < 0 or total_int < 0:
            return
        now = time.monotonic()
        if stage == last['stage'] and now - last['time'] < PROGRESS_INTERVAL and completed_int < total_int:
            return
        temporary = path.with_name(path.name + '.tmp')
        try:
            temporary.write_text(json.dumps({'stage': stage, 'completed': completed_int, 'total': total_int}), encoding='utf-8')
            os.replace(temporary, path)
        except OSError:
            # On Windows the file cannot be replaced while the coordinator is reading it: skip this update, the next one follows.
            # (Uncaught, this ended the worker in about one build in four when libvips ran with four threads.)
            return
        last.update(time=now, stage=stage)

    return report


def run_pyramid(job, Cancelled, MethodError):
    """``pyramid.build`` (contract §8.4): build or reuse a pyramid; progress goes to ``progress_path`` as JSON, replaced atomically."""
    if PYRAMID is None:
        return {'error': {'code': 'UNSUPPORTED_METHOD', 'field': 'pyramid'}}
    progress = make_progress_reporter(job['progress_path'])

    try:
        result = PYRAMID.build(Path(job['path']), Path(job['root']), name=job['name'], budget=job['budget'], compressor=job['compressor'],
                               keep=job['keep'], cancelled=Path(job['cancel_path']).exists, progress=progress,
                               expect=job.get('expect'))
    except Cancelled:
        return {'cancelled': True}
    except MethodError as error:
        return {'error': {'code': error.code, 'field': error.field}}
    return {'ok': True, 'pyramid': result}


TABLE_CACHE_ENTRIES = 64


def decoded_table(path, sha256, tables):
    """A metadata table, decoded with the transport's strict rules. A table whose verified hash was decoded before comes from
    `tables` (hash -> value; methods only read their inputs): reading a file costs about 2 ms on Windows."""
    if tables is not None and sha256 in tables:
        return tables[sha256]
    value = strict_json(path.read_bytes(), metadata=True)
    if tables is not None and sha256:
        if len(tables) >= TABLE_CACHE_ENTRIES:
            tables.pop(next(iter(tables)))
        tables[sha256] = value
    return value


def run(job_file, modules, memos=None):
    """Run one job and return the frame that answers it. Every mapping of an input is gone when this returns.

    ``memos`` (method name -> the method's ``new_memo()``, plus the decoded tables under ``'tables'``) belongs to the worker process.
    It remembers, by the SHA-256 of the input buffers (which the coordinator verified when it committed them), the masks that were
    validated and counted before and the tables that were decoded before, so a job that changes only the settings skips all three."""
    np, registry, Cancelled, MethodError = modules

    job = json.loads(Path(job_file).read_text(encoding='utf-8'))
    if job.get('kind') == 'pyramid.build':
        return run_pyramid(job, Cancelled, MethodError)
    cancel_path, output = Path(job['cancel_path']), Path(job['output_dir'])
    method = registry.get(job['method'])
    memo = None
    if memos is not None and hasattr(method, 'new_memo'):
        memo = memos.setdefault(job['method'], method.new_memo())
    tables = memos.setdefault('tables', {}) if memos is not None else None
    inputs = {name: None for name in method.INPUT_NAMES}        # an optional input that was not supplied stays None; family members are added
    hashes = {name: spec.get('sha256') for name, spec in job['inputs'].items()}
    derived = {name: spec['derived_from'] for name, spec in job['inputs'].items() if spec.get('derived_from')}
    for name, spec in job['inputs'].items():
        path = Path(spec['path'])
        if spec['dtype'] == 'utf8json':
            inputs[name] = decoded_table(path, spec.get('sha256'), tables)
        else:
            inputs[name] = np.memmap(path, dtype=NUMPY_DTYPES[spec['dtype']], mode='r', shape=tuple(spec['shape']))
    progress = make_progress_reporter(job['progress_path']) if job.get('progress_path') else None
    run_kwargs = {'cancelled': cancel_path.exists, 'memo': memo}
    if progress is not None:
        params = inspect.signature(method.run).parameters
        if 'report' in params or any(parameter.kind is inspect.Parameter.VAR_KEYWORD for parameter in params.values()):
            run_kwargs['report'] = progress
    try:
        result = method.run(method.parse(inputs, hashes=hashes, memo=memo, derived=derived), **run_kwargs)
    except Cancelled:
        return {'cancelled': True}
    except MethodError as error:
        return {'error': {'code': error.code, 'field': error.field}}
    tables = getattr(result, 'tables', None) or {}
    for name in tables:
        if not missing_slots_hold_zero(np, result.columns.get(f'{name}_values'), result.columns.get(f'{name}_valid')):
            return {'error': {'code': 'INTERNAL', 'field': name}}
    layout, offset, parts = {}, 0, []
    for name, array in result.columns.items():
        array = np.ascontiguousarray(array)
        layout[name] = {'dtype': CONTRACT_DTYPES[array.dtype.str], 'shape': list(array.shape), 'offset': offset, 'byte_length': int(array.nbytes)}
        parts.append((offset, array))
        offset += -(-int(array.nbytes) // 8) * 8
    packed = np.zeros(offset, dtype='u1')
    for start, array in parts:
        packed[start:start + array.nbytes] = array.reshape(-1).view('u1')
    output.mkdir(parents=True, exist_ok=True)
    packed.tofile(output / 'result.bin')
    # Table outputs and the summary of `method.run` methods (contract §9.3); the coordinator checks both against the method table.
    return {'ok': True, 'dimensions': result.dimensions,
            'packed': {'byte_length': offset, 'sha256': hashlib.sha256(packed.data).hexdigest(), 'layout': layout},
            'tables': tables, 'summary': getattr(result, 'summary', None) or {}}


def missing_slots_hold_zero(np, values, valid) -> bool:
    """The cells of a table output use the input format of contract §4 "Tables": validity holds only 0 and 1, and a missing slot holds
    0. The coordinator checks the shapes and the validity bytes itself; this is the part it cannot check without NumPy."""
    if values is None or valid is None or np.shape(values) != np.shape(valid):
        return False
    valid = np.asarray(valid)
    return bool(np.all((valid == 0) | (valid == 1)) and not np.any(np.asarray(values)[valid == 0]))


def private_stdin():
    """The command pipe, moved off file descriptor 0 for the reader thread alone; descriptor 0 and the Windows standard input handle
    then point to the null device.

    On Windows a thread blocked in a read of the stdin pipe made libvips crash with an access violation (exit code 0xC0000005) in
    about one pyramid build in fourteen through the coordinator, and in every process of a stress test (card M8.4.14, 17 November 2026);
    it is also what made importing NumPy hang (``load_modules``). With the pipe on a private descriptor, no library call can touch it."""
    private = os.dup(0)
    null = os.open(os.devnull, os.O_RDONLY)
    os.dup2(null, 0)
    os.close(null)
    if sys.platform == 'win32':
        import ctypes
        import msvcrt
        ctypes.windll.kernel32.SetStdHandle(-10, msvcrt.get_osfhandle(0))   # STD_INPUT_HANDLE
    return os.fdopen(private, 'rb', buffering=0)


def read_commands(commands, stream):
    """Queue the job paths the coordinator sends. End of input means the coordinator is gone: stop at once, as the one-job
    workers did when the liveness pipe closed (the Windows Job Object normally ends the whole tree first)."""
    while (line := stream.readline()):
        commands.put(line.decode('utf-8').strip())
    os._exit(1)


def serve(modules):
    """Answer jobs until the process is killed. The reader thread starts only after the imports (see ``load_modules``)."""
    commands = queue.Queue()
    threading.Thread(target=read_commands, args=(commands, private_stdin()), daemon=True).start()
    memos = {}                                                  # per-method memory; lives and dies with this process
    while True:
        job_file = commands.get()
        frame = run(job_file, modules, memos)
        gc.collect()                                            # unmap the inputs before the coordinator may delete them
        write_json(sys.stdout.buffer, frame)


if __name__ == '__main__':
    loaded = load_modules()
    serve(loaded)
