"""The back office's background jobs (back-office design 11.2, R7.4, R7.10): a copy search takes minutes, so it runs
in a thread of the server while the page asks how it's going. One runs at a time; any asked for meanwhile wait in a
queue and run in the order asked, so the owner can carry on adding titles.

A running job holds the write lock (its run guard) for its whole run and gives it back when it ends, whatever happens.
The first job takes it before it starts, so a refusal (a schema command running) is answered at once and nothing is
queued. A queued job takes it when its turn comes; if a schema command started in between, that job fails with the
reason and the next one tries. Each job has its own database connection (one per thread), closed when it ends.
"""
import collections
import itertools
import threading
import time
import traceback

from ..library.progress import step
from ..store import connect, lock

LOCK_NAME = "back office search"
KEEP = 20    # finished jobs remembered, for a page that asks after one late
LIMIT = 50   # jobs waiting at once

WAITING, RUNNING = "queued", "running"
ENDED = ("done", "failed", "cancelled")


class Already(RuntimeError):
    """The same work is already running or waiting: `job` is it."""

    def __init__(self, job):
        self.job = job
        super().__init__(f"already {'running' if job.state == RUNNING else 'waiting'} ({job.name})")


class Full(RuntimeError):
    """The queue holds LIMIT jobs already."""

    def __init__(self):
        super().__init__(f"the queue is full ({LIMIT} waiting): add more once some have run")


class NotWaiting(RuntimeError):
    """Only a waiting job can be cancelled."""


class Refused(RuntimeError):
    """The work stopped for a reason the owner should read (not a fault): shown as the job's error."""


class Job:
    def __init__(self, number, label, name, state):
        self.id = str(number)
        self.label = label   # what the work is, for telling one job from the same again
        self.name = name     # what the owner reads: the title's name
        self.state = state
        self.lines = []
        self.result = None
        self.error = None
        self.asked = time.time()
        self.started = None
        self.ended = None
        self.step = step(label, quiet=True)

    def say(self, line):
        """A line for the page: what the job is doing now ("Getting the listing", "Searching archive.org")."""
        self.lines.append(line)

    def view(self, position=None):
        """What the page shows: the state (and its place in the queue while waiting), the lines so far, where the step
        has got to, and the result or error."""
        live = self.step.snapshot()
        seconds = round((self.ended or time.time()) - self.started, 1) if self.started else 0
        return {"id": self.id, "label": self.label, "name": self.name, "state": self.state, "position": position,
                "lines": list(self.lines), "progress": {k: live[k] for k in ("what", "done", "total", "uploads")},
                "seconds": seconds, "result": self.result, "error": self.error}


class Jobs:
    def __init__(self):
        self._lock = threading.Lock()
        self._numbers = itertools.count(1)
        self._jobs = {}                        # every job not ended, and the last KEEP ended
        self._running = None
        self._waiting = collections.deque()    # (job, work), in the order asked

    def running(self):
        with self._lock:
            return self._running

    def waiting(self):
        """The jobs waiting, first to run first."""
        with self._lock:
            return [job for job, _ in self._waiting]

    def get(self, job_id):
        with self._lock:
            return self._jobs.get(str(job_id))

    def view(self, job):
        """The job's view, with its place in the queue (1 = next) while it waits."""
        with self._lock:
            ids = [j.id for j, _ in self._waiting]
            return job.view(ids.index(job.id) + 1 if job.id in ids else None)

    def start(self, label, work, name=None):
        """Run `work(job)` in a thread under the write lock, now if nothing runs, else after the jobs waiting; returns
        the Job. Raises Already if the same work (by label) runs or waits, Full if LIMIT wait, or lock.Locked if
        nothing runs and the write lock can't be had (nothing started or queued in any of these)."""
        with self._lock:
            same = next((j for j in [self._running, *(j for j, _ in self._waiting)] if j and j.label == label), None)
            if same is not None:
                raise Already(same)
            if self._running is None:
                lock.acquire(LOCK_NAME)   # (raises Locked: nothing started)
                job = self._add(label, name, RUNNING)
                self._launch(job, work, locked=True)
            else:
                if len(self._waiting) >= LIMIT:
                    raise Full()
                job = self._add(label, name, WAITING)
                self._waiting.append((job, work))
            return job

    def cancel(self, job_id):
        """Take a waiting job out of the queue; returns it. Raises NotWaiting for one running or ended (or unknown)."""
        with self._lock:
            for i, (job, _) in enumerate(self._waiting):
                if job.id == str(job_id):
                    del self._waiting[i]
                    job.state, job.ended = "cancelled", time.time()
                    self._trim()
                    return job
        raise NotWaiting(f"job {job_id} isn't waiting: only a job in the queue can be cancelled")

    def _add(self, label, name, state):
        job = Job(next(self._numbers), label, name or label, state)
        self._jobs[job.id] = job
        self._trim()
        return job

    def _trim(self):
        ended = [i for i, j in self._jobs.items() if j.state in ENDED]
        for old in ended[:-KEEP]:
            del self._jobs[old]

    def _launch(self, job, work, locked):
        """(Under self._lock.) `job` becomes the one running, in a thread of its own."""
        job.state, job.started = RUNNING, time.time()
        self._running = job
        threading.Thread(target=self._run, args=(job, work, locked), daemon=True, name=f"job {job.id}").start()

    def _run(self, job, work, locked):
        state, result, error = "failed", None, None
        try:
            if not locked:
                lock.acquire(LOCK_NAME)   # (a queued job's turn: a schema command may have started meanwhile)
                locked = True
            with job.step:
                result = work(job)
            state = "done"
        except lock.Locked as e:
            error = str(e)
        except Refused as e:
            error = str(e)
        except Exception as e:   # (a fault: logged to the console, its message shown)
            traceback.print_exc()
            error = str(e) or e.__class__.__name__
        finally:
            try:
                if locked:
                    lock.release(LOCK_NAME)
            finally:
                connect.close()   # (this thread's connection)
                # (only now does the page see it end: the lock is back, and the next job starts)
                job.ended, job.result, job.error = time.time(), result, error
                with self._lock:
                    self._running = None
                    job.state = state
                    self._trim()
                    if self._waiting:
                        following, follow_work = self._waiting.popleft()
                        self._launch(following, follow_work, locked=False)

    def wait(self, job, timeout=10.0):
        """Wait for a job to end (for tests and the command line): True if it did."""
        end = time.time() + timeout
        while job.state not in ENDED and time.time() < end:
            time.sleep(0.01)
        return job.state in ENDED


JOBS = Jobs()
