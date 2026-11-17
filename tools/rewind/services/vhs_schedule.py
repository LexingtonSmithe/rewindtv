"""The `vhs-schedule` command (rewind-video design 4–6): plan the video shop's weekly shelves and write its site
data, and nothing else.

It reads the film titles and their copies, the adverts, the Looney Tunes cartoons and the trailers; plans the weeks
not yet begun (`library.vhs.plan_weeks`) and saves them in `vhs_shelves` (a week that has begun is never changed);
then writes web/public/vhs/ (shelves.json, films.json, preroll.json, none of them committed) and
reports/function_reports/vhs_schedule.txt. It doesn't run `schedule`, `site` or a deploy: the owner chains those.
"""
import json
import sys
from collections import Counter
from datetime import datetime, timezone

from ..config import FUNCTION_REPORTS, ROOT
from ..library import catalogue, vhs
from ..library.copies import copies as build_copies
from ..library.steps.tag import completeness
from ..store import copies as copy_store
from ..store import loudness as loudness_store
from ..store import trailers, vhs_shelves
from ..store.connect import transaction
from ._run import writing

OUT = ROOT / "web" / "public" / "vhs"
REPORT = FUNCTION_REPORTS / "vhs_schedule.txt"
VERSION = 1


def run(out=None, now=None):
    """Plan and write the shop. `now` (an aware datetime) for tests; the time of the run otherwise. Returns the weeks
    written to the site (the current one first)."""
    now = now or datetime.now(timezone.utc)
    out = out or OUT
    with writing("vhs-schedule"):
        items = catalogue.files_by_key()
        found = build_copies(copy_store.placements(), items)
        titles = catalogue.titles(completeness=completeness)
        loudness = loudness_store.levels_by_path()
        films = {t["key"]: t for t in titles if t["kind"] == "film"}
        media = {k: vhs.media_for(found.get(k, {}).get((None, None), []), items) for k in films}
        showable = {k: t["rating"] for k, t in films.items() if media[k] is not None and t.get("rating")}
        unrated = sorted(t["name"] for k, t in films.items() if media[k] is not None and not t.get("rating"))

        stored = vhs_shelves.weeks()
        first, rows = vhs.plan_weeks(showable, stored, now)
        with transaction() as conn:
            vhs_shelves.replace_from(conn, first, rows)

        current = vhs.iso(vhs.friday_start(vhs.current_friday(now)))
        planned = [r for r in stored if r["week_start"] < first] + rows
        weeks = _weeks([r for r in planned if r["week_start"] >= current], showable)
        shown = {k for w in weeks for keys in w["films"].values() for k in keys}
        boxes = [vhs.film_box(films[k], media[k] if k in showable else None, loudness)
                 for k in sorted(shown) if k in films]
        preroll = {"version": VERSION, "loudness_target": vhs.loudness_target(loudness),
                   "opener": vhs.opener(loudness),
                   "adverts": vhs.advert_pool(list(items.values()), loudness),
                   "cartoons": vhs.cartoon_pool(titles, found, items, loudness),
                   "trailers": vhs.trailer_pool(trailers.pool(), loudness)}

        out.mkdir(parents=True, exist_ok=True)
        _write(out / "shelves.json", {"version": VERSION, "weeks": weeks})
        _write(out / "films.json", {"version": VERSION, "films": boxes})
        _write(out / "preroll.json", preroll)
        _report(showable, unrated, weeks, rows, preroll, first)
    print(f"Rewind Video: {len(weeks)} weeks of shelves from {current}, {len(boxes)} films, "
          f"{len(preroll['adverts'])} adverts, {len(preroll['cartoons'])} cartoons, "
          f"{len(preroll['trailers'])} trailers -> {out}", file=sys.stderr)
    return weeks


def _weeks(rows, showable):
    """The rows as the site's weeks: {start, films: {rating: [keys in shelf order]}, out_of_stock: [keys]}."""
    by_week = {}
    for r in sorted(rows, key=lambda r: (r["week_start"], vhs.RATINGS.index(r["rating"]), r["position"])):
        w = by_week.setdefault(r["week_start"], {"start": r["week_start"], "films": {}, "out_of_stock": []})
        w["films"].setdefault(r["rating"], []).append(r["title_key"])
        if r["title_key"] not in showable:
            w["out_of_stock"].append(r["title_key"])   # (a film that has lost its last playable copy, R1.5)
    return list(by_week.values())


def _write(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def _report(showable, unrated, weeks, rows, preroll, first):
    counts = Counter(showable.values())
    cycles = {r: max((x["cycle"] for x in rows if x["rating"] == r), default=0) for r in vhs.RATINGS}
    lines = [f"vhs-schedule, {datetime.now(timezone.utc).isoformat(timespec='seconds')}", "",
             f"Weeks planned from {first}: {len({r['week_start'] for r in rows})} "
             f"(written to the site from the current week: {len(weeks)})", "",
             "Films that can be shown, by rating (cycle reached in the weeks planned):"]
    lines += [f"  {r}: {counts.get(r, 0)} (cycle {cycles[r]})" for r in vhs.RATINGS]
    stock = sorted({k for w in weeks for k in w["out_of_stock"]})
    lines += ["", f"Out of stock on a week already begun ({len(stock)}):"] + [f"  {k}" for k in stock]
    lines += ["", f"Films with a playable copy but no rating, not planned ({len(unrated)}):"]
    lines += [f"  {n}" for n in unrated]
    lines += ["", f"Pre-roll pool: {len(preroll['adverts'])} adverts, {len(preroll['cartoons'])} cartoons, "
                  f"{len(preroll['trailers'])} trailers"]
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
