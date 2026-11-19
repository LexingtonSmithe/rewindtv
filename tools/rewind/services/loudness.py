"""Loudness.

Uploads were recorded at all sorts of levels. archive.org's video servers don't allow a web page to process
their audio, so the player can't level it live; instead each video's loudness is measured here (EBU R128,
from a 30-second sample) and the player sets its volume to match.

`loudness` is run by hand. It measures the files whose `loudness_check` is false (retrieval sets it on every copy it
adds or replaces, and never measures), or just those of the titles on a list of names, and sets it true as each is
done. Each measurement is mostly spent waiting on archive.org (finding and seeking into the file), so they run many at
once, in the order things go out: whatever is on air soonest, across every channel, first. Saved as it goes: safe to
stop and run again. It needs ffmpeg.
"""
import json
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from ..config import FUNCTION_REPORTS, SCHEDULES
from ..library.progress import say, step
from ..library.request_list import keys_for, read_list
from ..library.steps.loudness import METHOD_VERSION, SHORT_MARK, measure_file, short_by
from ..store import archive, copies, titles
from ..store import loudness as levels
from ._run import writing

AT_ONCE = 16
REPORT = FUNCTION_REPORTS / "loudness.md"
# The schedule loops from the start of 2026, as in the player (web/src/lib/schedule.ts)
EPOCH = 1767225600   # 2026-01-01T00:00:00Z


def airing_order(now=None):
    """Every "id/file" in the schedules, in the order they next go out from `now`, the channels taken in turn."""
    now = time.time() if now is None else now
    runs = []
    # Every profile's channels: a folder each under web/public/schedules (<id>/<id>_schedule_N.json)
    for path in sorted(SCHEDULES.glob("*/*_schedule_*.json")):
        s = json.loads(path.read_text(encoding="utf-8"))
        media = s.get("media", [])
        slots = s.get("slots", [])
        if not slots:
            continue
        total = sum(d for _, d, *_ in slots)
        pos = (now - EPOCH) % total
        start = 0
        while start < len(slots) - 1 and pos >= slots[start][1]:   # the slot on air now
            pos -= slots[start][1]
            start += 1
        order = slots[start:] + slots[:start]
        runs.append([f"{media[m]['id']}/{media[m]['file']}" for m, *_ in order if media[m].get("file")])
    seen, out = set(), []
    for i in range(max(map(len, runs), default=0)):
        for run in runs:
            if i < len(run) and run[i] not in seen:
                seen.add(run[i])
                out.append(run[i])
    return out


def read_files(path):
    """The files on a list of "identifier/file name" lines (blank lines and # comments skipped), each once, as
    (identifier, file_name): an identifier has no slash, a file name may."""
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            identifier, _, file_name = line.partition("/")
            if not file_name:
                raise ValueError(f"Not an identifier/file line: {line!r}")
            out.append((identifier, file_name))
    return list(dict.fromkeys(out))


def run(list_path=None, measure=None, files_path=None):
    """Measure the files that need it (of the list's titles, when given), saving each level and the file's length as
    they arrive. With `files_path` (a list of "identifier/file" lines, as `data-reports loudness-unreadable` writes),
    exactly those files are measured, whether measured before or not: the owner's confirmed re-measure. A file far
    shorter than its listing is marked broken as it's saved (`short_by`), so nothing schedules it. `measure` takes
    {id, file, duration} and gives (LUFS or None, seconds or None), or just LUFS: ffmpeg's, unless a test gives
    another. Returns how many files were measured and how many of those couldn't be read."""
    if measure is None:
        if not shutil.which("ffmpeg"):
            sys.exit("loudness needs ffmpeg on the PATH (nothing was changed)")
        measure = measure_file
    only = None
    if list_path is not None:
        keys, missing = keys_for(read_list(list_path), titles.names())
        if missing:
            say(f"Not in the catalogue, skipped ({len(missing)}): " + ", ".join(missing))
        only = sorted({c["file_key"] for held in copies.of_titles(keys).values() for c in held})
    listed = None
    if files_path is not None:
        wanted = read_files(files_path)
        found = archive.files(wanted)
        unknown = [f"{i}/{f}" for i, f in wanted if (i, f) not in found]
        if unknown:
            say(f"Not in the catalogue, skipped ({len(unknown)}): " + ", ".join(unknown[:20])
                + (" …" if len(unknown) > 20 else ""))
        listed = list(found.values())
    with writing("loudness"):
        rank = {k: i for i, k in enumerate(airing_order())}
        files = sorted(listed if listed is not None else archive.files_needing_loudness(only),
                       key=lambda f: (rank.get(f"{f['identifier']}/{f['file_name']}", len(rank)),
                                      f["identifier"], f["file_name"]))
        say(f"{len(files)} files to measure, {AT_ONCE} at a time")
        started, unreadable, short = time.time(), 0, []
        with ThreadPoolExecutor(AT_ONCE) as pool, step("Measuring") as s:
            s.count(len(files), "files")
            jobs = [{"id": f["identifier"], "file": f["file_name"], "duration": f["duration"] or 0} for f in files]
            for t, got in zip(jobs, pool.map(measure, jobs)):   # (in order, so a stop keeps the soonest first)
                lufs, seconds = got if isinstance(got, tuple) else (got, None)
                why = short_by(seconds, t["duration"])
                levels.save_level((t["id"], t["file"]), lufs, False, METHOD_VERSION, seconds, why, SHORT_MARK)
                unreadable += lufs is None
                if why:
                    short.append(f"{t['id']}/{t['file']}: {why}")
                s.tick()
        known = sorted(v for v, _ in levels.levels().values() if v is not None)
    summary = (f"{len(files)} measured ({unreadable} couldn't be read, {len(short)} far shorter than listed and marked "
               f"broken) in {time.time() - started:.0f}s")
    if known:
        summary += (f"; {len(known)} levels known: quietest {known[0]:.1f}, median {known[len(known) // 2]:.1f}, "
                    f"loudest {known[-1]:.1f} LUFS")
    say(summary)
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    too_short = "".join(f"- {line}\n" for line in short)
    REPORT.write_text(f"# Loudness\n\n{summary}\n" + (f"\n## Too short to air\n\n{too_short}" if short else ""),
                      encoding="utf-8")
    return len(files), unreadable
