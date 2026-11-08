"""What every service that writes does around its run: take its own run guard (write-lock spec), and give it back
at the end. A second run of the same command exits at once, naming who holds it; a guard whose process is gone is taken
over, saying so (store.lock). Different commands run together: each save is its own short transaction. Services that
only read (`site`, `data-reports`, `schedule`) do not use this.

    with writing("request"):
        ...
"""
import sys
from contextlib import contextmanager

from ..store import lock


@contextmanager
def writing(command):
    """Hold `command`'s run guard for its run. Exits (SystemExit, the holder named) if `command` runs elsewhere."""
    try:
        lock.acquire(command)
    except lock.Locked as e:
        sys.exit(str(e))
    try:
        yield
    finally:
        lock.release(command)
