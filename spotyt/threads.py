"""Threads that can be stopped."""
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import contextmanager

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
    """Like as_completed(), but wakes up regularly: Windows doesn't notice Ctrl+C while it waits"""
    waiting = set(futures)
    while waiting:
        done, waiting = wait(waiting, timeout=0.5, return_when=FIRST_COMPLETED)
        yield from done
