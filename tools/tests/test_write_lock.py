"""One writer at a time, as the services take it (foundations R4.1, R4.2, R17.2): `services._run.writing`."""
import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest

from rewind.services._run import writing
from rewind.store.f2 import connect, lock

TOOLS = Path(__file__).resolve().parent.parent


def test_a_writer_holds_the_lock_for_its_run_and_gives_it_back(f2):
    with writing("request"):
        held = lock.holder()
        assert (held["command"], held["pid"], held["host"]) == ("request", os.getpid(), socket.gethostname())
    assert lock.holder() is None


def test_a_second_writer_exits_at_once_naming_the_holder(f2):
    """A writer in another process holds it: this one exits before doing anything, saying who has it."""
    holder = subprocess.Popen(
        [sys.executable, "-c",
         "import sys, time; sys.path.insert(0, sys.argv[1]);"
         "from rewind.store.f2 import lock; lock.acquire('loudness'); print('held', flush=True); time.sleep(60)",
         str(TOOLS)],
        env={**os.environ, "REWIND_DATABASE": str(f2.path)}, stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline().strip() == "held"
        ran = []
        with pytest.raises(SystemExit) as refused:
            with writing("request"):
                ran.append(True)
        message = str(refused.value)
        assert ran == [] and "`loudness`" in message and f"pid {holder.pid}" in message
        assert lock.holder()["command"] == "loudness"   # left alone
    finally:
        holder.kill()
        holder.wait()


def test_a_dead_writers_lock_is_taken_over_saying_so(f2, capsys):
    gone = subprocess.Popen([sys.executable, "-c", "pass"])
    gone.wait()
    with connect.transaction() as conn:
        conn.execute("INSERT INTO write_lock (id, command, pid, host, since) VALUES (1, 'tag', ?, ?, '2026-01-01')",
                     (gone.pid, socket.gethostname()))
    with writing("request"):
        assert lock.holder()["command"] == "request"
    assert "Taking over the write lock from `tag`" in capsys.readouterr().err
    assert lock.holder() is None


def test_the_lock_is_given_back_when_the_run_fails(f2):
    with pytest.raises(RuntimeError):
        with writing("request"):
            raise RuntimeError("the run failed")
    assert lock.holder() is None
