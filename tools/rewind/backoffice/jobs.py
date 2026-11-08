"""The back office's background jobs (back-office design 11.2, R7.4): a copy search takes minutes, so it runs in a
thread of the server while the page asks how it's going. One job at a time. A job holds the write lock for its whole
run, taken before it starts (so a refusal can be answered at once) and given back when it ends, whatever happens.
Each job has its own database connection (one per thread), closed when it ends.
"""
import itertools
import threading
import time
import traceback

from ..library.progress import step
from ..store import connect, lock

LOCK_NAME = "back office search"
KEEP = 20   # finished jobs remembered, for a page that asks after one late


class Busy(RuntimeError):
    """A job is already running: `job` is it."""

    def __init__(self, job):
        self.job = job
        super().__init__(f"a search is already running ({job.label})")


class Refused(RuntimeError):
    """The work stopped for a reason the owner should read (not a fault): shown as the job's error."""


class Job:
    def __init__(self, number, label):
        self.id = str(number)
        self.label = label
        self.state = "running"
        self.lines = []
        self.result = None
        self.error = None
        self.started = time.time()
        self.ended = None
        self.step = step(label, quiet=True)

    def say(self, line):
        """A line for the page: what the job is doing now ("Getting the listing", "Searching archive.org")."""
        self.lines.append(line)

    def view(self):
        """What the page shows: the state, the lines so far, where the step has got to, and the result or error."""
        live = self.step.snapshot()
        return {"id": self.id, "label": self.label, "state": self.state, "lines": list(self.lines),
                "progress": {k: live[k] for k in ("what", "done", "total", "uploads")},
                "seconds": round((self.ended or time.time()) - self.started, 1),
                "result": self.result, "error": self.error}


class Jobs:
    def __init__(self):
        self._lock = threading.Lock()
        self._numbers = itertools.count(1)
        self._jobs = {}
        self._running = None

    def running(self):
        with self._lock:
            return self._running

    def get(self, job_id):
        with self._lock:
            return self._jobs.get(str(job_id))

    def start(self, label, work):
        """Start `work(job)` in a thread under the write lock; returns the Job. Raises Busy if one is running, or
        lock.Locked if another command holds the write lock (nothing started either way)."""
        with self._lock:
            if self._running is not None:
                raise Busy(self._running)
            lock.acquire(LOCK_NAME)   # (raises Locked: nothing started)
            job = Job(next(self._numbers), label)
            self._running = job
            self._jobs[job.id] = job
            for old in list(self._jobs)[:-KEEP]:
                del self._jobs[old]
        threading.Thread(target=self._run, args=(job, work), daemon=True, name=f"job {job.id}").start()
        return job

    def _run(self, job, work):
        state, result, error = "failed", None, None
        try:
            with job.step:
                result = work(job)
            state = "done"
        except Refused as e:
            error = str(e)
        except Exception as e:   # (a fault: logged to the console, its message shown)
            traceback.print_exc()
            error = str(e) or e.__class__.__name__
        finally:
            try:
                lock.release(LOCK_NAME)
            finally:
                connect.close()   # (this thread's connection)
                # (only now does the page see it end: the lock is back and another job may start)
                job.ended, job.result, job.error = time.time(), result, error
                with self._lock:
                    self._running = None
                job.state = state

    def wait(self, job, timeout=10.0):
        """Wait for a job to end (for tests and the command line): True if it did."""
        end = time.time() + timeout
        while job.state == "running" and time.time() < end:
            time.sleep(0.01)
        return job.state != "running"


JOBS = Jobs()
