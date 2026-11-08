"""An archive item's files: which of its videos a browser can play (link-request design 5, spike recommendation 2).

archive.org keeps each uploaded video (`source: original`) and makes copies of it (`source: derivative`, naming
their `original`). The one to play is the original's derivative `.mp4` (h.264, plays everywhere), else the original
itself if it's already `.mp4`/`.m4v`. An original with neither has nothing a browser can play.
"""
import re

from ..text import seconds

VIDEO = re.compile(r"\.(mp4|m4v|mkv|avi|mpe?g|mov|wmv|webm|ts|flv|vob)$", re.I)
PLAYABLE_ORIGINAL = (".mp4", ".m4v")


def video_files(files):
    """The playable pick for each original video in `files` (an item's metadata `files`), in the item's order:
    [{"file": the file to play, "original": the uploaded file, "length": seconds}]. Length is the pick's, else the
    original's, else 0. Originals with no playable copy are left out."""
    videos = [f for f in files if VIDEO.search(f["name"])]
    out = []
    for orig in (f for f in videos if f.get("source") == "original"):
        pick = next((f for f in videos if f.get("source") == "derivative" and f.get("original") == orig["name"]
                     and f["name"].lower().endswith(".mp4")), None)
        if not pick and orig["name"].lower().endswith(PLAYABLE_ORIGINAL):
            pick = orig
        if pick:
            out.append({"file": pick, "original": orig, "length": seconds(pick.get("length") or orig.get("length") or 0)})
    return out
