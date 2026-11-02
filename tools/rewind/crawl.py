"""The crawl: find new uploads, sort every known item into the catalogue, add summaries, check links."""
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

from . import db
from .archive import FILM_QUERY, QUERIES, cached_identifiers, check_link, failed_queries, search
from .channels import ON_AIR
from .classify import apply_override, classify
from .config import DATABASE, OVERRIDES, load_json
from .films import CHANNEL_GENRES, film_details
from .profiles import is_profile_item, load_profile_programmes, search_key
from .programmes import load_programmes, programme_search
from .summaries import add_summaries

RECHECK_DAYS = 14         # how often a playable video's link is checked again
LINK_CHECKS_AT_ONCE = 4   # each is a 1 KB request, but there are thousands: a few at a time, politely


def hours(tapes):
    return sum(t["duration"] for t in tapes) / 3600


def crawl(full=False, quick=False):
    old_items = db.load_items()
    known = {t.get("key", t["id"]): t for t in old_items}
    by_item = {}
    for t in old_items:
        by_item.setdefault(t["id"], []).append(t)
    overrides = {k: v for k, v in load_json(OVERRIDES, {}).items() if not k.startswith("_")}
    progs = load_programmes()
    picked = load_profile_programmes()   # the profiles' hand-picked programmes (see profiles)
    today = date.today().isoformat()
    ids = cached_identifiers() | set(by_item) | set(overrides)
    searched = db.get_state("searched")
    searched_names = set(db.get_state("programmes_searched", []))
    picked_searched = set(db.get_state("profile_programmes_searched", []))
    if not quick:
        since = None if full or not searched else (date.fromisoformat(searched) - timedelta(days=3)).isoformat()
        new = search(since, set(db.get_state("queries_searched", QUERIES[:3] + [FILM_QUERY])))
        # Programmes added to the list since the last crawl are searched for across the whole archive.
        fresh = [p for p in progs if p["name"] not in searched_names]
        new |= programme_search([p for p in progs if p["name"] in searched_names], since) | programme_search(fresh)
        fresh_picked = [p for p in picked if search_key(p) not in picked_searched]
        new |= (programme_search([p for p in picked if search_key(p) in picked_searched], since)
                | programme_search(fresh_picked))
        new -= ids
        print(f"Searched {'since ' + since if since else 'the whole archive'} ({len(fresh)} programmes and "
              f"{len(fresh_picked)} profile names in full): {len(new)} new items", file=sys.stderr)
        ids |= new
        searched = today
        searched_names = {p["name"] for p in progs if not p.get("failed")}
        picked_searched = {search_key(p) for p in picked if not p.get("failed")}

    sorted_ids = sorted(ids)
    with ThreadPoolExecutor(12) as ex:
        results = ex.map(lambda i: classify(i, overrides.get(i, {}), progs, picked), sorted_ids)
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
        e["source"] = "archive.org"   # every item is a copy found somewhere (see copies)
        if e["status"] == "ok" and prev.get("file") == e["file"]:
            for k in ("playable", "checked", "fails"):
                if k in prev:
                    e[k] = prev[k]

    db.save_items(entries)
    db.set_state("updated", today)
    db.set_state("searched", searched)
    db.set_state("programmes_searched", sorted(searched_names))
    db.set_state("profile_programmes_searched", sorted(picked_searched))
    if not quick:
        db.set_state("queries_searched", [q for q in QUERIES + [FILM_QUERY] if q not in failed_queries])

    if not quick:
        stale = (date.today() - timedelta(days=RECHECK_DAYS)).isoformat()
        due = [t for t in ok if t.get("playable") is not True or t.get("checked", "") < stale]
        print(f"Checking {len(due)} video links...", file=sys.stderr)

        def check(t):
            check_link(t)
            db.update_item(t)   # saved as it goes: a crawl stopped here keeps the checks it made

        with ThreadPoolExecutor(LINK_CHECKS_AT_ONCE) as ex:
            for i, _ in enumerate(ex.map(check, due), 1):
                if i % 500 == 0:
                    print(f"  {i} of {len(due)} checked", file=sys.stderr)

    good = [t for t in ok if t.get("playable") is not False]
    print(f"\n{len(entries)} items known, {len(ok)} accepted -> {DATABASE.path}", file=sys.stderr)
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
    ads = [t for t in good if t["kind"] == "advert"]
    print(f"  adverts   {len(ads):4} files {hours(ads):6.1f}h from {len({t['id'] for t in ads})} uploads: "
          + ", ".join(f"{k} {n}" for k, n in Counter(t["category"] for t in ads).most_common(8))
          + f"; children's {sum(t['audience'] == 'children' for t in ads)}, "
          + ", ".join(f"{k} {n}" for k, n in Counter(t.get("country") or "?" for t in ads).most_common()), file=sys.stderr)
    mine = [t for t in episodes if is_profile_item(t)]
    print(f"    {'profiles':10} {len(mine):5} {hours(mine):6.1f}h  {len({t['programme'] for t in mine}):3} programmes "
          "(catalogued for a profile only)", file=sys.stderr)
    print(f"  broken    {len(ok) - len(good):4}", file=sys.stderr)
    print(f"  unchecked {sum(1 for t in good if 'playable' not in t):4}", file=sys.stderr)
    print("Rejected:", file=sys.stderr)
    for reason, n in Counter(e["reason"] for e in entries if e["status"] == "rejected").most_common():
        print(f"  {n:5}  {reason}", file=sys.stderr)
