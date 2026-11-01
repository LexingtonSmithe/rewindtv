"""The crawl: find new uploads, sort every known item into the catalogue, add summaries, check links."""
import json
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

from .archive import FILM_QUERY, QUERIES, cached_identifiers, check_link, search
from .channels import ON_AIR
from .classify import apply_override, classify
from .config import CATALOGUE, OVERRIDES, ROOT, load_json
from .films import CHANNEL_GENRES, film_details
from .programmes import load_programmes, programme_search
from .summaries import add_summaries

RECHECK_DAYS = 14         # how often a playable video's link is checked again


def hours(tapes):
    return sum(t["duration"] for t in tapes) / 3600


def crawl(full=False, quick=False):
    old = load_json(CATALOGUE, {})
    old_items = old.get("items", old.get("tapes", []))
    known = {t.get("key", t["id"]): t for t in old_items}
    by_item = {}
    for t in old_items:
        by_item.setdefault(t["id"], []).append(t)
    overrides = {k: v for k, v in load_json(OVERRIDES, {}).items() if not k.startswith("_")}
    progs = load_programmes()
    today = date.today().isoformat()
    ids = cached_identifiers() | set(by_item) | set(overrides)
    searched = old.get("searched")
    searched_names = set(old.get("programmes_searched", []))
    if not quick:
        since = None if full or not searched else (date.fromisoformat(searched) - timedelta(days=3)).isoformat()
        new = search(since, set(old.get("queries_searched", QUERIES[:3] + [FILM_QUERY])))
        # Programmes added to the list since the last crawl are searched for across the whole archive.
        fresh = [p for p in progs if p["name"] not in searched_names]
        new |= programme_search([p for p in progs if p["name"] in searched_names], since) | programme_search(fresh)
        new -= ids
        print(f"Searched {'since ' + since if since else 'the whole archive'} ({len(fresh)} programmes in full): "
              f"{len(new)} new items", file=sys.stderr)
        ids |= new
        searched = today
        searched_names = {p["name"] for p in progs if not p.get("failed")}

    sorted_ids = sorted(ids)
    with ThreadPoolExecutor(12) as ex:
        results = ex.map(lambda i: classify(i, overrides.get(i, {}), progs), sorted_ids)
        entries = [e for i, res in zip(sorted_ids, results) for e in (res if res is not None else by_item.get(i, []))]

    for t in entries:  # one at a time: TVmaze and Wikipedia are free services
        if t["status"] == "ok" and t["kind"] == "film":
            film_details(t)
        elif t["status"] == "ok" and t["kind"] == "tape":
            add_summaries(t)
        if t["status"] == "ok":
            apply_override(t, overrides.get(t["id"], {}))
    ok = [t for t in entries if t["status"] == "ok"]
    for e in entries:
        prev = known.get(e.get("key", e["id"]), {})
        e["added"] = prev.get("added", today)
        if e["status"] == "ok" and prev.get("file") == e["file"]:
            for k in ("playable", "checked", "fails"):
                if k in prev:
                    e[k] = prev[k]

    if not quick:
        stale = (date.today() - timedelta(days=RECHECK_DAYS)).isoformat()
        due = [t for t in ok if t.get("playable") is not True or t.get("checked", "") < stale]
        print(f"Checking {len(due)} video links...", file=sys.stderr)
        with ThreadPoolExecutor(8) as ex:
            for i, _ in enumerate(ex.map(check_link, due), 1):
                if i % 500 == 0:
                    print(f"  {i} of {len(due)} checked", file=sys.stderr)

    CATALOGUE.parent.mkdir(parents=True, exist_ok=True)
    queries_searched = old.get("queries_searched", QUERIES[:3] + [FILM_QUERY]) if quick else QUERIES + [FILM_QUERY]
    CATALOGUE.write_text(json.dumps({"updated": today, "searched": searched, "programmes_searched": sorted(searched_names),
                                     "queries_searched": queries_searched,
                                     "items": entries}, indent=1, ensure_ascii=False), encoding="utf-8")

    good = [t for t in ok if t.get("playable") is not False]
    print(f"\n{len(entries)} items known, {len(ok)} accepted -> {CATALOGUE.relative_to(ROOT)}", file=sys.stderr)
    tapes = [t for t in good if t["kind"] == "tape"]
    for timing in ("exact", "estimated", "none"):
        tier = [t for t in tapes if t["timing"] == timing]
        print(f"  {timing:9} {len(tier):4} tapes {hours(tier):6.1f}h", file=sys.stderr)
    print(f"  {sum(1 for t in tapes for c in t['chapters'] if c.get('summary'))} programmes with summaries", file=sys.stderr)
    films = [t for t in good if t["kind"] == "film"]
    print(f"  films     {len(films):4}: "
          + ", ".join(f"{ch} {sum(1 for t in films if ch in t['channels'])}" for ch in CHANNEL_GENRES), file=sys.stderr)
    episodes = [t for t in good if t["kind"] == "episode"]
    print(f"  episodes  {len(episodes):4}:", file=sys.stderr)
    for ch in ON_AIR:
        mine = [t for t in episodes if t["channel"] == ch]
        top = Counter(t["programme"] for t in mine).most_common(6)
        print(f"    {ch:10} {len(mine):5} {hours(mine):6.1f}h  {len({t['programme'] for t in mine}):3} programmes, "
              f"most: {', '.join(f'{n} {c}' for n, c in top)}", file=sys.stderr)
    print(f"  broken    {len(ok) - len(good):4}", file=sys.stderr)
    print(f"  unchecked {sum(1 for t in good if 'playable' not in t):4}", file=sys.stderr)
    print("Rejected:", file=sys.stderr)
    for reason, n in Counter(e["reason"] for e in entries if e["status"] == "rejected").most_common():
        print(f"  {n:5}  {reason}", file=sys.stderr)
