"""Threads that can be stopped."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from queue import Empty, SimpleQueue

@contextmanager
def worker_pool(max_workers, on_stop):
    """A thread pool. On Ctrl+C or an error it calls on_stop(), drops the waiting work and lets the running work end"""
    executor = ThreadPoolExecutor(max_workers=max_workers)
    try:
        yield executor
    except BaseException:
        on_stop()
        executor.shutdown(wait=True, cancel_futures=True)
        raise
    finally:
        executor.shutdown(wait=True)

def as_finished(futures):
    """
    Like as_completed(), but wakes up regularly: Windows doesn't notice Ctrl+C while it waits.
    as_completed() and wait() also lock all futures for a moment. After Ctrl+C in that moment they stay locked,
    and the threads never end
    """
    finished = SimpleQueue()
    for future in futures:
        future.add_done_callback(finished.put)
    left = len(futures)
    while left:
        try:
            future = finished.get(timeout=0.5)
        except Empty:
            continue
        left -= 1
        yield future
