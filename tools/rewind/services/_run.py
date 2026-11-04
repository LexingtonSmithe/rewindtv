"""What every service that writes does around its run: take the database-wide write lock (foundations R4), and give
it back at the end. A second writer exits at once, naming who holds it; a lock whose process is gone is taken over,
saying so (store.f2.lock). Services that only read (`site`, `data-reports`, `schedule`) do not use this.

    with writing("request"):
        ...
"""
import sys
from contextlib import contextmanager

from ..store.f2 import lock


@contextmanager
def writing(command):
    """Hold the write lock for the run of `command`. Exits (SystemExit, the holder named) if a live process has it."""
    try:
        lock.acquire(command)
    except lock.Locked as e:
        sys.exit(str(e))
    try:
        yield
    finally:
        lock.release()
