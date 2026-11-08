"""Progress lines for a command with stages, on stderr. It only observes: the command still runs in the order it
always did and just says what it is doing as it goes. Bulk stages (done once over everything) get one
"label ........ done" line; per-item stages get a timed line each (`step`), with a bar when there's a count.

On a terminal a step's line redraws in place (the clock keeps running while it waits on the network) and is left
as its final line when the step ends:
    Looking for tapes 258/571 [#####.....] 12/40 uploads 1m 25s
Piped, only the final line is printed."""
import shutil
import sys
import threading
import time

DOTS = 34    # the column "done" lines up in
BAR = 12     # the width of a step's bar


def say(message):
    print(message, file=sys.stderr, flush=True)


def done(label):
    """The one-line finish of a bulk stage: `Validating ................ done`."""
    say(f"{label} ".ljust(DOTS, ".") + " done")


def clock(seconds):
    """1.4 -> "1s", 85 -> "1m 25s", 3700 -> "1h 1m"."""
    s = int(seconds)
    if s < 60:
        return f"{s}s"
    if s < 3600:
        return f"{s // 60}m {s % 60:02d}s"
    return f"{s // 3600}h {s % 3600 // 60}m"


class step:
    """A timed, single-line step: `with step("Looking for tapes 258/571") as s: ...`. Inside, `s.phase("searching")`
    names what it's waiting on, `s.count(40, "uploads")` starts a bar and `s.tick()` moves it. `s.seconds` is the
    time it took, once it's over; `s.note` is appended to the final line."""

    def __init__(self, label, stream=None, quiet=False):
        self.label = label
        self.stream = stream or sys.stderr
        self.quiet = quiet   # time it, but draw nothing
        self.tty = not quiet and self.stream.isatty()
        self.what, self.total, self.done, self.note = "", None, 0, ""
        self.seconds = 0.0
        self.uploads = 0   # set by whatever the step is doing, if it counts uploads
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._width = 0

    def phase(self, what):
        with self._lock:
            self.what, self.total, self.done = what, None, 0
        self._draw()

    def count(self, total, what):
        with self._lock:
            self.what, self.total, self.done = what, total, 0
        self._draw()

    def tick(self, n=1):
        with self._lock:
            self.done = min(self.total or 0, self.done + n)
        self._draw()

    def snapshot(self):
        """Where the step has got to, for something watching it from another thread (the back office's search job):
        {what, done, total, uploads, note, seconds}."""
        with self._lock:
            started = getattr(self, "_started", None)
            return {"what": self.what, "done": self.done, "total": self.total, "uploads": self.uploads,
                    "note": self.note, "seconds": round(time.monotonic() - started, 1) if started else 0.0}

    def _line(self):
        parts = [self.label]
        if self.total:   # a bar only when there's something to count
            filled = BAR * self.done // self.total
            parts.append(f"[{'#' * filled}{'.' * (BAR - filled)}] {self.done}/{self.total} {self.what}")
        elif self.what:
            parts.append(self.what)
        parts.append(clock(time.monotonic() - self._started))
        if self.note:
            parts.append(self.note)
        return " ".join(parts)

    def _draw(self, final=False):
        if self.quiet:
            return
        if not self.tty:
            if final:
                print(self._line(), file=self.stream, flush=True)
            return
        with self._lock:
            # Never wider than the terminal: a wrapped line can't be redrawn in place with \r
            line = self._line()[:max(20, shutil.get_terminal_size().columns - 1)]
            self.stream.write("\r" + line.ljust(self._width) + ("\n" if final else ""))
            self._width = 0 if final else len(line)
            self.stream.flush()

    def _keep_time(self):
        while not self._stop.wait(1):   # redraw each second, so a slow wait still shows the clock moving
            self._draw()

    def __enter__(self):
        self._started = time.monotonic()
        if self.tty:
            self._draw()
            self._timer = threading.Thread(target=self._keep_time, daemon=True)
            self._timer.start()
        return self

    def __exit__(self, kind, error, trace):
        self._stop.set()
        if self.tty:
            self._timer.join()
        self.seconds = time.monotonic() - self._started
        if kind is not None:
            self.note = f"failed ({kind.__name__})"
        self._draw(final=True)
        return False
