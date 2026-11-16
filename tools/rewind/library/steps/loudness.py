"""Measuring one video's loudness with ffmpeg (EBU R128, from a 30-second sample). The `loudness` command measures
whatever needs it and keeps the levels; viewers' reports measure again around the moment reported.

The same run says how long the file really is (ffmpeg's "Duration:" line), so a file far shorter than archive.org
lists it (Robot Wars S01E06: 28.8 seconds, listed as 29 minutes) is found here, before it airs, rather than by the
player failing on air (`short_by`)."""
import re
import subprocess

from ...store import connect
from ..sources.archive import video_url

LOUDNESS_SAMPLE = 30
METHOD_VERSION = "1"   # the rules stamp stored with a measured level (foundations R13)
SHORT_SHARE = 0.5      # a file running under half its listed length is cut short, not a different edit
SHORT_MARK = "short:"  # how a file marked broken for its length is told apart from a viewer's mark
DURATION = re.compile(r"^\s*Duration:\s*(\d+):(\d\d):(\d\d(?:\.\d+)?)", re.M)


def _ffmpeg(t, at):
    """ffmpeg's report on a 30-second sample from `at` seconds in, or None if it couldn't be run."""
    connect.no_transaction("measuring loudness")
    try:
        return subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-ss", str(int(at)), "-t", str(LOUDNESS_SAMPLE),
                               "-i", video_url(t), "-vn", "-af", "ebur128=framelog=quiet", "-f", "null", "-"],
                              capture_output=True, text=True, timeout=180, encoding="utf-8", errors="replace").stderr
    except Exception:
        return None


def level_in(report):
    """The integrated loudness (LUFS) in an ffmpeg report, or None (unreadable, or silence)."""
    m = re.findall(r"^\s+I:\s+(-?[\d.]+) LUFS", report or "", re.M)
    return float(m[-1]) if m and float(m[-1]) > -70 else None   # -70 is silence


def length_in(report):
    """How long the file runs (seconds), from an ffmpeg report's "Duration:" line, or None."""
    m = DURATION.search(report or "")
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else None


def sample_start(t, around=None):
    if around is None:
        return min(300, max(0, t["duration"] / 3 - LOUDNESS_SAMPLE / 2))
    return max(0, min(around, t["duration"] - LOUDNESS_SAMPLE) - LOUDNESS_SAMPLE / 2)


def measure_loudness(t, around=None):
    """Integrated loudness (LUFS) of a sample from a third of the way in (or `around` that many seconds in), or None
    if it can't be read."""
    return level_in(_ffmpeg(t, sample_start(t, around)))


def measure_file(t):
    """(LUFS or None, the file's length in seconds or None): what `loudness` keeps for each file."""
    report = _ffmpeg(t, sample_start(t))
    return level_in(report), length_in(report)


def short_by(seconds, listed):
    """Why a file is too short to air ("short: measured 29s of 1740s listed"), or None: it runs under SHORT_SHARE of
    what archive.org lists, so it would stop part-way. Unknown either way is never short."""
    if not seconds or not listed or seconds >= SHORT_SHARE * listed:
        return None
    return f"{SHORT_MARK} measured {seconds:.0f}s of {listed:.0f}s listed"
