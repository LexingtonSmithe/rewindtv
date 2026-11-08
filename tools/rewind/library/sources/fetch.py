"""What TVmaze and TMDB say, fetched one request at a time, trimmed, and cached for good.

TVmaze (api.tvmaze.com, no key) and TMDB (api.themoviedb.org, a free key in the TMDB_API_KEY environment variable)
are asked through `get`: each answer is trimmed to what's used and kept in the database's web cache, so a show is only
ever asked about once (`refresh` asks again). Requests go one at a time with a pause: TVmaze allows 20 in 10 seconds
and TMDB about 40, and we stay well under both. `tvmaze` and `tmdb` hold the questions; this holds how they're asked.
`cached` is the same idea for the summaries' lookups (TVmaze and Wikipedia by name).
"""
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.parse

from ...store import caches, connect
from .archive import fetch_json

TVMAZE = "https://api.tvmaze.com"
TMDB = "https://api.themoviedb.org/3"
PAUSE = {"tvmaze": 0.6, "tmdb": 0.3}        # seconds between requests to each

_lock = threading.Lock()                    # one request at a time, whichever thread asks
_last = {}
_warned = set()


def tmdb_key():
    """The TMDB key: the environment variable, or on Windows the user's saved one (set after this shell started)."""
    key = os.environ.get("TMDB_API_KEY")
    if not key and os.name == "nt":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
                key = winreg.QueryValueEx(k, "TMDB_API_KEY")[0]
        except OSError:
            key = None
    return key or None


class Unavailable(Exception):
    """A listing couldn't be had just now (no key, the service is down): try again another time."""


def get(source, path, params=None, trim=lambda r: r, refresh=False):
    """An answer from TVmaze or TMDB, trimmed, from the cache if it's been asked before. A 404 is cached as None
    ("nothing there"); other failures aren't cached and raise Unavailable."""
    params = dict(params or {})
    cache_key = f"{source}:{path}?{urllib.parse.urlencode(sorted(params.items()))}"   # (never the key)
    if not refresh:
        cached = caches.web_cache_get(cache_key)
        if cached is not caches.MISSING:
            return cached
    connect.no_transaction(f"asking {source} for {path}")
    if source == "tmdb":
        key = tmdb_key()
        if not key:
            if "tmdb" not in _warned:
                _warned.add("tmdb")
                print("  No TMDB_API_KEY: TMDB lookups skipped", file=sys.stderr)
            raise Unavailable("no TMDB key")
        params["api_key"] = key
    url = (TVMAZE if source == "tvmaze" else TMDB) + path + ("?" + urllib.parse.urlencode(params) if params else "")
    with _lock:
        wait = PAUSE[source] - (time.monotonic() - _last.get(source, 0))
        if wait > 0:
            time.sleep(wait)
        try:
            value = trim(fetch_json(url, 60))
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise Unavailable(f"{source} {path}: HTTP {e.code}") from None
            value = None
        except Exception as e:   # (the URL isn't in the message: it can hold the TMDB key)
            raise Unavailable(f"{source} {path}: {type(e).__name__}") from None
        finally:
            _last[source] = time.monotonic()
    caches.web_cache_put(cache_key, value)
    return value


def cache_key(key):
    """The key as it was when each answer was a file of this name, so the answers carried over."""
    return re.sub(r"[^\w.-]+", "_", key)[:150]


def cached(key, fn):
    """`fn()`'s answer for `key`, from the web cache if it's been asked before (a failure is not remembered)."""
    key = cache_key(key)
    value = caches.web_cache_get(key)
    if value is not caches.MISSING:
        return value
    connect.no_transaction(f"fetching {key}")
    time.sleep(0.5)  # be polite to free APIs
    try:
        value = fn()
    except urllib.error.HTTPError as e:
        if e.code != 404:
            return None  # rate limited or down: don't remember it as "nothing found"
        value = None     # TVmaze's answer for "no such show"
    except Exception:
        return None
    caches.web_cache_put(key, value)
    return value
