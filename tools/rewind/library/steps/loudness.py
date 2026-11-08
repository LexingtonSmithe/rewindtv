"""Measuring one video's loudness with ffmpeg (EBU R128, from a 30-second sample). The `loudness` command measures
whatever needs it and keeps the levels; viewers' reports measure again around the moment reported."""
import re
import subprocess

from ...store import connect
from ..sources.archive import video_url

LOUDNESS_SAMPLE = 30
METHOD_VERSION = "1"   # the rules stamp stored with a measured level (foundations R13)


def measure_loudness(t, around=None):
    """Integrated loudness (LUFS) of a sample from a third of the way in (or `around` that many seconds in), or None
    if it can't be read."""
    url = video_url(t)
    if around is None:
        at = min(300, max(0, t["duration"] / 3 - LOUDNESS_SAMPLE / 2))
    else:
        at = max(0, min(around, t["duration"] - LOUDNESS_SAMPLE) - LOUDNESS_SAMPLE / 2)
    connect.no_transaction("measuring loudness")
    try:
        out = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-ss", str(int(at)), "-t", str(LOUDNESS_SAMPLE), "-i", url,
                              "-vn", "-af", "ebur128=framelog=quiet", "-f", "null", "-"],
                             capture_output=True, text=True, timeout=180, encoding="utf-8", errors="replace").stderr
    except Exception:
        return None
    m = re.findall(r"^\s+I:\s+(-?[\d.]+) LUFS", out, re.M)
    return float(m[-1]) if m and float(m[-1]) > -70 else None   # -70 is silence
