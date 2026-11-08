"""archive.org: fetching (and keeping) an upload's metadata, where a video is, and whether it still loads."""
import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from ...config import UA
from ...store import archive as archive_store
from ...store import connect

METADATA_AT_ONCE = threading.BoundedSemaphore(4)   # asked for 4 at a time at most...
METADATA_PAUSE = 0.25                              # ...each with a moment's pause after


def fetch_json(url, timeout=60):
    for attempt in range(4):
        try:
            return json.load(urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout))
        except urllib.error.HTTPError as e:
            if e.code != 429 or attempt == 3:
                raise
            time.sleep(int(e.headers.get("Retry-After") or 0) or 20 * (attempt + 1))  # rate limited


def item_metadata(identifier):
    """archive.org's metadata for an upload: kept for good with the item (it doesn't change), asked for once. An
    empty answer (archive.org's for an identifier it doesn't have) is returned but not kept: a mistyped link
    mustn't leave an item behind."""
    meta = archive_store.raw_metadata(identifier)
    if meta is None:
        connect.no_transaction(f"archive.org's metadata for {identifier}")
        with METADATA_AT_ONCE:
            meta = fetch_json("https://archive.org/metadata/" + identifier)
            time.sleep(METADATA_PAUSE)
        meta = {"metadata": meta.get("metadata", {}), "files": meta.get("files", [])}
        if meta["metadata"] or meta["files"]:
            archive_store.save_raw_metadata(identifier, meta)
    return meta


def download_url(identifier, file_name):
    return f"https://archive.org/download/{urllib.parse.quote(identifier)}/{urllib.parse.quote(file_name)}"


def video_url(t):
    """Where an entry's video is (`t` has the upload's `id` and the `file`)."""
    return download_url(t["id"], t["file"])


def probe_link(identifier, file_name):
    """Fetch the first KB of the video: "ok" if it loads, "gone" if archive.org answers with a 4xx (it's not there),
    "failed" for anything else (a 5xx, a timeout: archive.org has the odd bad day, so one doesn't condemn it)."""
    connect.no_transaction(f"checking {identifier}/{file_name} plays")
    try:
        req = urllib.request.Request(download_url(identifier, file_name), headers={**UA, "Range": "bytes=0-1023"})
        with urllib.request.urlopen(req, timeout=45) as r:
            r.read(1024)
        return "ok"
    except urllib.error.HTTPError as e:
        return "gone" if e.code < 500 else "failed"
    except Exception:
        return "failed"
