"""Loudness.

Uploads were recorded at all sorts of levels. archive.org's video servers don't allow a web page to process
their audio, so the player can't level it live; instead each video's loudness is measured here (EBU R128,
from a 30-second sample) and the player sets its volume to match.
"""
import json
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

from .archive import video_url
from .config import CACHE, CATALOGUE, load_json

LOUDNESS = CACHE / "loudness.json"
LOUDNESS_SAMPLE = 30


def measure_loudness(t):
    """Integrated loudness (LUFS) of a sample from a third of the way in, or None if it can't be read."""
    url = video_url(t)
    at = min(300, max(0, t["duration"] / 3 - LOUDNESS_SAMPLE / 2))
    try:
        out = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-ss", str(int(at)), "-t", str(LOUDNESS_SAMPLE), "-i", url,
                              "-vn", "-af", "ebur128=framelog=quiet", "-f", "null", "-"],
                             capture_output=True, text=True, timeout=180, encoding="utf-8", errors="replace").stderr
    except Exception:
        return None
    m = re.findall(r"^\s+I:\s+(-?[\d.]+) LUFS", out, re.M)
    return float(m[-1]) if m and float(m[-1]) > -70 else None   # -70 is silence


def measure_all():
    cat = load_json(CATALOGUE, None)
    known = load_json(LOUDNESS, {})
    todo = {f"{t['id']}/{t['file']}": t for t in cat["items"]
            if t["status"] == "ok" and t.get("playable") is not False and f"{t['id']}/{t['file']}" not in known}
    print(f"Measuring the loudness of {len(todo)} videos ({len(known)} already done)...", file=sys.stderr)
    with ThreadPoolExecutor(8) as ex:
        for i, (key, lufs) in enumerate(zip(todo, ex.map(measure_loudness, todo.values())), 1):
            known[key] = lufs
            if i % 100 == 0 or i == len(todo):
                LOUDNESS.write_text(json.dumps(known), encoding="utf-8")   # saved as it goes: safe to stop and rerun
                print(f"  {i} of {len(todo)}", file=sys.stderr)
    found = sorted(v for v in known.values() if v is not None)
    if found:
        print(f"{len(found)} measured, {len(known) - len(found)} unreadable; quietest {found[0]:.1f}, median "
              f"{found[len(found) // 2]:.1f}, loudest {found[-1]:.1f} LUFS", file=sys.stderr)
