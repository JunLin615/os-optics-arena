"""Process-parallel map for independent Engine runs (fields, tolerance builds).

Results come back in input order and each item is computed from the same shared state, so the output does not depend
on the number of processes. ``OSEVAL_WORKERS`` sets the process count (default: the CPU count); 1 runs inline.
Worker processes use fork where available, otherwise spawn with the same state initializer.
"""

from __future__ import annotations

import concurrent.futures
import multiprocessing
import os

_STATE: dict = {}


def workers(items: int) -> int:
    wanted = os.environ.get("OSEVAL_WORKERS")
    count = int(wanted) if wanted else (os.cpu_count() or 1)
    return max(1, min(count, items))


def _init(state):
    _STATE.clear()
    _STATE.update(state)


def _call(args):
    func, item = args
    return func(_STATE, item)


def run(func, items: list, state: dict) -> list:
    """``[func(state, item) for item in items]``, in processes when more than one worker is available.
    ``func`` must be a module-level function."""
    count = workers(len(items))
    if count == 1:
        return [func(state, item) for item in items]
    method = "fork" if "fork" in multiprocessing.get_all_start_methods() else "spawn"
    with concurrent.futures.ProcessPoolExecutor(count, mp_context=multiprocessing.get_context(method),
                                                initializer=_init, initargs=(state,)) as pool:
        return list(pool.map(_call, [(func, item) for item in items]))
