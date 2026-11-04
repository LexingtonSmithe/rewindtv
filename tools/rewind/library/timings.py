"""How long each name of a long run took: the shared timing log, a row per item per run."""
import time
from contextlib import contextmanager
from datetime import datetime, timezone

from ..config import FUNCTION_REPORTS
from .progress import clock, say


class Timings:
    """Appends a row per name to reports/function_reports/request_timings.tsv — how long its metadata and tape
    search took, how many uploads it sorted through and copies it kept, and how it ended (a crash included) — so the
    slow titles can be found and a sensible timeout picked. Kept across runs; each row is stamped with when it ran."""
    COLUMNS = ("when", "source", "name", "status", "metadata_s", "tapes_s", "total_s", "uploads", "copies")

    def __init__(self, source, path=None):
        self.source, self.path, self.rows = source, path or FUNCTION_REPORTS / "request_timings.tsv", []

    @contextmanager
    def timed(self, name):
        times, started = {}, time.monotonic()
        try:
            yield times
        except BaseException as e:   # still recorded: a name that crashes or is stopped is the one to know about
            times["status"] = f"failed ({type(e).__name__})"
            raise
        finally:
            when = datetime.now(timezone.utc).replace(microsecond=0).isoformat()   # its own clock, not now_iso's
            row = {"when": when, "source": self.source, "name": name, "status": times.get("status", ""),
                   "metadata_s": times.get("metadata"), "tapes_s": times.get("tapes"),
                   "total_s": time.monotonic() - started, "uploads": times.get("uploads"),
                   "copies": times.get("copies")}
            self.rows.append(row)
            self._write(row)

    def _write(self, row):
        try:
            new = not self.path.exists()
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as f:
                if new:
                    f.write("\t".join(self.COLUMNS) + "\n")
                f.write("\t".join("" if row[c] is None else (f"{row[c]:.1f}" if isinstance(row[c], float)
                                                             else str(row[c])) for c in self.COLUMNS) + "\n")
        except OSError as e:   # a timings log is a nicety: never let it stop the run
            say(f"  couldn't write {self.path}: {e}")

    def slowest(self, k=5):
        rows = sorted(self.rows, key=lambda r: r["total_s"], reverse=True)[:k]
        if rows:
            say(f"Slowest ({self.path}):")
            for r in rows:
                say(f"  {clock(r['total_s']):>7}  {r['name']}"
                    + (f"  ({r['uploads']} uploads)" if r.get("uploads") is not None else ""))
