"""Waiting for threads. Stopping whole runs is tested in integration/test_stopping.py."""
import time
from concurrent.futures import ThreadPoolExecutor

from tests.support.modules import load

threads = load("threads")


def test_as_finished_gives_each_one_when_it_is_done():
    with ThreadPoolExecutor(3) as executor:
        futures = {executor.submit(lambda wait: time.sleep(wait) or wait, wait): wait for wait in (0.6, 0.3, 0)}
        assert [future.result() for future in threads.as_finished(futures)] == [0, 0.3, 0.6]
    assert len(list(threads.as_finished(futures))) == 3, "also if they were done before"
    assert list(threads.as_finished([])) == []


def test_as_finished_never_locks_the_futures():
    """Ctrl+C while they were locked made about one of five long runs hang. These futures can't be locked"""
    class Finished:
        def add_done_callback(self, call):
            call(self)

    futures = [Finished(), Finished()]
    assert list(threads.as_finished(futures)) == futures
