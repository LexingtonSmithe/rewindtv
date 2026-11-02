"""Loudness.

Uploads were recorded at all sorts of levels. archive.org's video servers don't allow a web page to process
their audio, so the player can't level it live; instead each video's loudness is measured here (EBU R128,
from a 30-second sample) and the player sets its volume to match.

Each measurement is mostly spent waiting on archive.org (finding and seeking into the file), so they run many
at once, in the order things go out: whatever is on air soonest, across every channel, first. A first pass
measures one file per upload and uses it for the upload's other files (a series upload is usually recorded at
one level), marked as estimates; a second pass then measures those files individually.
"""
import json
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from . import db
from .archive import video_url
from .config import SCHEDULES

LOUDNESS_SAMPLE = 30
AT_ONCE = 16
# The schedule loops from the start of 2026, as in the player (web/src/lib/schedule.ts)
EPOCH = 1767225600   # 2026-01-01T00:00:00Z


def measure_loudness(t, around=None):
    """Integrated loudness (LUFS) of a sample from a third of the way in (or `around` that many seconds in), or None
    if it can't be read."""
    url = video_url(t)
    if around is None:
        at = min(300, max(0, t["duration"] / 3 - LOUDNESS_SAMPLE / 2))
    else:
        at = max(0, min(around, t["duration"] - LOUDNESS_SAMPLE) - LOUDNESS_SAMPLE / 2)
    try:
        out = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-ss", str(int(at)), "-t", str(LOUDNESS_SAMPLE), "-i", url,
                              "-vn", "-af", "ebur128=framelog=quiet", "-f", "null", "-"],
                             capture_output=True, text=True, timeout=180, encoding="utf-8", errors="replace").stderr
    except Exception:
        return None
    m = re.findall(r"^\s+I:\s+(-?[\d.]+) LUFS", out, re.M)
    return float(m[-1]) if m and float(m[-1]) > -70 else None   # -70 is silence


def airing_order(now=None):
    """Every "id/file" in the schedules, in the order they next go out from `now`, the channels taken in turn."""
    now = time.time() if now is None else now
    runs = []
    # Every profile's channels: Classic's in web/public, the others' in a folder each (web/public/alex)
    for path in sorted([*SCHEDULES.glob("schedule-*.json"), *SCHEDULES.glob("*/schedule-*.json")]):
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


def _measure(jobs, label):
    """Measure each (key, entry, siblings) job, saving each result as it arrives (safe to stop and rerun).
    The result also goes, as an estimate, to the sibling files that have no measurement of their own."""
    if not jobs:
        return
    print(f"{label}: {len(jobs)} to measure, {AT_ONCE} at a time...", file=sys.stderr)
    started = time.time()
    with ThreadPoolExecutor(AT_ONCE) as ex:
        futures = {ex.submit(measure_loudness, t): (key, siblings) for key, t, siblings in jobs}
        for i, f in enumerate(as_completed(futures), 1):
            key, siblings = futures[f]
            lufs = f.result()
            db.save_loudness(key, lufs)
            for s in siblings:
                db.save_loudness(s, lufs, estimated=True)
            if i % 100 == 0 or i == len(jobs):
                rate = i / max(1, time.time() - started) * 60
                print(f"  {i} of {len(jobs)} ({rate:.0f} a minute)", file=sys.stderr)


def measure_all():
    entries = {f"{t['id']}/{t['file']}": t for t in db.load_items() if t["status"] == "ok" and t.get("playable") is not False}
    rank = {k: i for i, k in enumerate(airing_order())}
    keys = sorted(entries, key=lambda k: (rank.get(k, len(rank)), k))   # soonest on air first; unscheduled last
    known = db.loudness(with_estimates=True)

    # First pass: one file per upload that has none measured, its level also used for the upload's other files.
    uploads = {}
    for k in keys:
        uploads.setdefault(entries[k]["id"], []).append(k)
    first = []
    for files in uploads.values():
        if any(k in known and not known[k][1] for k in files):
            continue   # one is measured already
        first.append((files[0], entries[files[0]], [k for k in files[1:] if k not in known]))
    first.sort(key=lambda job: rank.get(job[0], len(rank)))
    _measure(first, "One file per upload")

    # Second pass: every file measured for itself, replacing the estimates.
    known = db.loudness(with_estimates=True)
    rest = [(k, entries[k], []) for k in keys if k not in known or known[k][1]]
    _measure(rest, "The rest, file by file")

    levels = sorted(v for v, _ in db.loudness(with_estimates=True).values() if v is not None)
    if levels:
        print(f"{len(levels)} levels known; quietest {levels[0]:.1f}, median {levels[len(levels) // 2]:.1f}, "
              f"loudest {levels[-1]:.1f} LUFS", file=sys.stderr)
