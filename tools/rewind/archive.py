"""archive.org: searching it, fetching (and caching) item metadata, and checking a video still loads."""
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date

from .config import CACHE, UA

ITV = '(ITV OR ITV1 OR Granada OR Carlton OR "Tyne Tees" OR "Central Television" OR "Central TV" OR LWT OR "Thames Television" OR Meridian OR Anglia OR HTV OR "Yorkshire Television" OR GMTV OR CITV OR Westcountry OR "Border Television" OR "Scottish Television" OR Grampian OR "Ulster Television" OR TVS OR TSW)'  # noqa: E501
YEARS = " OR ".join(str(y) for y in range(1990, 2006))
QUERIES = [
    f"mediatype:movies AND (title:{ITV} OR description:{ITV}) AND (year:[1990 TO 2005] OR title:({YEARS}))",
    'mediatype:movies AND description:("recorded in the London area" OR "recorded in the East Midlands" OR "recorded in the North" OR "recorded in England" OR "recorded in Scotland" OR "recorded in Wales" OR "region of England")',  # noqa: E501
    f'mediatype:movies AND title:{ITV} AND description:(recording OR VHS OR "off air" OR tape)',
]
# The other channels' off-air tapes (children's from 1984)
OTHERS = '("BBC1" OR "BBC 1" OR "BBC One" OR "BBC2" OR "BBC 2" OR "BBC Two" OR CBBC OR "Children\'s BBC" OR "Channel 4" OR "Channel Four")'  # noqa: E501
YEARS_84 = " OR ".join(str(y) for y in range(1984, 2006))
QUERIES += [
    f"mediatype:movies AND title:{OTHERS} AND (year:[1984 TO 2005] OR title:({YEARS_84}))",
    f'mediatype:movies AND title:{OTHERS} AND description:(recording OR VHS OR "off air" OR tape OR continuity)',
]
FILM_QUERY = "collection:feature_films AND mediatype:movies AND year:[1960 TO 2005]"


def fetch_json(url, timeout=60):
    for attempt in range(4):
        try:
            return json.load(urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout))
        except urllib.error.HTTPError as e:
            if e.code != 429 or attempt == 3:
                raise
            time.sleep(int(e.headers.get("Retry-After") or 0) or 20 * (attempt + 1))  # rate limited


def search(since=None, done=()):
    """Identifiers matching the queries; with `since`, only items added to the archive after that date.
    Queries not in `done` (new since the last crawl) search the whole archive."""
    found = {}
    for q in QUERIES + [FILM_QUERY]:
        if since and q in done:
            q += f" AND addeddate:[{since} TO 2100-01-01]"
        page = 1
        while True:
            url = ("https://archive.org/advancedsearch.php?q=" + urllib.parse.quote(q)
                   + f"&fl[]=identifier&rows=1000&page={page}&output=json")
            r = fetch_json(url, 120)["response"]
            found.update((d["identifier"], True) for d in r["docs"])
            if page * 1000 >= r["numFound"]:
                break
            page += 1
    return set(found)


def meta_path(identifier):
    return CACHE / "meta" / (re.sub(r"[^\w.-]+", "_", identifier) + ".json")


def cached_identifiers():
    out = set()
    for path in (CACHE / "meta").glob("*.json"):
        ident = json.loads(path.read_text(encoding="utf-8")).get("metadata", {}).get("identifier")
        if ident:
            out.add(ident)
    return out


def item_metadata(identifier):
    # Cached on disk forever: the crawl re-sorts thousands of items on every run.
    path = meta_path(identifier)
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    meta = fetch_json("https://archive.org/metadata/" + identifier)
    meta = {"metadata": meta.get("metadata", {}), "files": meta.get("files", [])}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(meta), encoding="utf-8")
    return meta


def video_url(t):
    return f"https://archive.org/download/{urllib.parse.quote(t['id'])}/{urllib.parse.quote(t['file'])}"


def check_link(t):
    """Fetch the first KB of the video. A 4xx means it's gone; anything else gets three tries over
    separate crawls before the tape is dropped, because archive.org has the odd bad day."""
    url = video_url(t)
    try:
        req = urllib.request.Request(url, headers={**UA, "Range": "bytes=0-1023"})
        with urllib.request.urlopen(req, timeout=45) as r:
            r.read(1024)
        t.update(playable=True, fails=0)
    except urllib.error.HTTPError as e:
        t["fails"] = t.get("fails", 0) + 1
        if e.code < 500 or t["fails"] >= 3:
            t["playable"] = False
    except Exception:
        t["fails"] = t.get("fails", 0) + 1
        if t["fails"] >= 3:
            t["playable"] = False
    t["checked"] = date.today().isoformat()
