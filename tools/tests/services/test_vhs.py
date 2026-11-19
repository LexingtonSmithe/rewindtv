"""Rewind Video (rewind-video spec): the weeks (R1.2), the shelves planned ahead (R1.1, R1.3–R1.5, design 4), the
pre-roll pool (R5.5, R5.8, design 5), the two store owners (design 2) and the `vhs-schedule` service (design 6)."""
import json
from collections import Counter
from datetime import date, datetime, timedelta, timezone

import pytest

from rewind.library import vhs
from rewind.services import vhs_schedule
from rewind.store import trailers, vhs_shelves
from rewind.store.connect import transaction


def utc(*args):
    return datetime(*args, tzinfo=timezone.utc)


NOW = utc(2026, 11, 18, 12)   # a Wednesday: the week began on Friday 13 November


def films(**counts):
    """{key: rating} with `counts` films of each rating (U=…, PG=…, R12=…, R15=…, R18=…)."""
    out = {}
    for name, n in counts.items():
        rating = name.lstrip("R")
        out.update({f"film:{rating}-{i}": rating for i in range(n)})
    return out


def friday(row):
    return str(vhs.friday_of(row["week_start"]))


def by_week(rows):
    out = {}
    for r in rows:
        out.setdefault(r["week_start"], []).append(r)
    return out


# ---------- weeks (R1.2) ----------

@pytest.mark.parametrize("friday, start", [
    (date(2026, 11, 13), "2026-11-13T00:00:00Z"),   # GMT
    (date(2026, 6, 5), "2026-06-04T23:00:00Z"),     # BST: an hour earlier in UTC
    (date(2026, 3, 27), "2026-03-27T00:00:00Z"),    # the Friday before the clocks go forward (29 March)
    (date(2026, 10, 23), "2026-10-22T23:00:00Z"),   # the Friday before they go back (25 October)
    (date(2026, 10, 30), "2026-10-30T00:00:00Z"),
])
def test_a_week_starts_at_friday_midnight_uk_time(friday, start):
    assert vhs.iso(vhs.friday_start(friday)) == start


@pytest.mark.parametrize("now, friday", [
    (utc(2026, 11, 18, 12), date(2026, 11, 13)),
    (utc(2026, 11, 13, 0, 0), date(2026, 11, 13)),
    (utc(2026, 11, 12, 23, 59), date(2026, 11, 6)),
    (utc(2026, 6, 4, 23, 30), date(2026, 6, 5)),    # already Friday in the UK
    (utc(2026, 6, 4, 22, 59), date(2026, 5, 29)),
])
def test_the_current_week_is_the_latest_begun(now, friday):
    assert vhs.current_friday(now) == friday


# ---------- the shelves (R1) ----------

def test_each_rating_has_slots_for_its_stock_and_none_twice():
    first, rows = vhs.plan_weeks(films(U=10, PG=155, R12=208, R15=340, R18=86), [], NOW)
    assert first == "2026-11-13T00:00:00Z"
    for week in by_week(rows).values():
        assert Counter(r["rating"] for r in week) == {"U": 2, "PG": 3, "12": 4, "15": 7, "18": 2}
        assert len({r["title_key"] for r in week}) == 18


@pytest.mark.parametrize("count, slots", [(0, 0), (1, 1), (2, 2), (10, 2), (104, 2), (105, 3), (340, 7)])
def test_a_ratings_slots_show_its_films_in_a_year(count, slots):
    assert vhs.per_week(count) == slots


def test_the_site_carries_a_year_and_a_cycle_covers_every_film_once():
    many = films(U=4, R15=340)
    _, rows = vhs.plan_weeks(many, [], NOW)
    assert len(by_week(rows)) == vhs.YEAR   # the current week not begun: it's planned too
    first_cycle = [r["title_key"] for r in rows if r["rating"] == "15" and r["cycle"] == 0]
    assert sorted(first_cycle) == sorted(k for k, r in many.items() if r == "15")
    _, again = vhs.plan_weeks(many, rows, NOW + timedelta(days=1))
    assert len(by_week(again)) == vhs.YEAR - 1   # the current week has begun: a year with it


def test_a_new_cycle_never_puts_a_film_twice_in_a_week():
    _, rows = vhs.plan_weeks(films(U=3), [], NOW)   # 3 films, 2 a week: weeks cross a cycle's end
    for week in by_week(rows).values():
        assert len({r["title_key"] for r in week}) == 2
    assert {r["cycle"] for r in rows} >= {0, 1, 2}


# ---------- seasons ----------

@pytest.mark.parametrize("friday, season", [
    (date(2027, 2, 12), "valentines"), (date(2027, 2, 19), None),
    (date(2027, 3, 26), "easter"),                                   # Good Friday; Easter Sunday 28 March
    (date(2028, 4, 14), "easter"),                                   # Easter Sunday 16 April 2028
    (date(2027, 7, 16), None), (date(2027, 7, 23), "summer"), (date(2027, 8, 27), "summer"),
    (date(2027, 9, 24), None), (date(2027, 10, 1), "spooktober"), (date(2027, 10, 29), "spooktober"),
    (date(2026, 10, 30), "spooktober"),                              # Monday 2 November, but it holds the 31st
    (date(2026, 11, 27), None), (date(2026, 12, 4), "christmas"), (date(2026, 12, 25), "christmas"),
    (date(2027, 1, 1), None),
])
def test_the_weeks_in_season(friday, season):
    got = vhs.season_of(friday)
    assert (got.id if got else None) == season


def test_easter():
    assert [vhs.easter(y) for y in (2026, 2027, 2028, 2029)] == [
        date(2026, 4, 5), date(2027, 3, 28), date(2028, 4, 16), date(2029, 4, 1)]


def test_a_film_held_for_christmas_shows_only_in_december_once_a_season():
    many = {**films(PG=40), "film:PG-xmas": "PG"}
    labels = {"film:PG-xmas": {"genres": ["Comedy"], "seasonal": ["Christmas"]}}
    _, rows = vhs.plan_weeks(many, [], NOW, labels, weeks=60)
    shown = [r for r in rows if r["title_key"] == "film:PG-xmas"]
    assert [friday(r) for r in shown] == ["2026-12-04", "2027-12-03"]
    assert all(r["position"] == 0 for r in shown)   # first on the shelf


def test_spooktober_fills_the_shelves_with_horror_brought_forward():
    many = films(R15=200)
    horror = {k for k in list(many)[:60]}
    labels = {k: {"genres": ["Horror"] if k in horror else ["Comedy"], "seasonal": []} for k in many}
    _, rows = vhs.plan_weeks(many, [], NOW, labels)
    october = [r for r in rows if "2027-10-01" <= friday(r) <= "2027-10-29"]
    assert len(october) == 5 * 4 and all(r["title_key"] in horror for r in october)
    for k in horror:   # never twice within the season
        assert len([r for r in october if r["title_key"] == k]) <= 1


def test_summer_gives_half_the_shelf_to_blockbusters():
    many = films(R12=208)
    action = {k for k in list(many)[:100]}
    labels = {k: {"genres": ["Action & Adventure"] if k in action else ["Drama"]} for k in many}
    _, rows = vhs.plan_weeks(many, [], NOW, labels)
    week = [r for r in rows if friday(r) == "2027-07-30"]
    assert len(week) == 4 and sum(r["title_key"] in action for r in week[:2]) == 2


def test_the_same_catalogue_plans_the_same_weeks():
    many = films(U=7, PG=9, R12=11, R15=13, R18=5)
    assert vhs.plan_weeks(many, [], NOW) == vhs.plan_weeks(dict(reversed(many.items())), [], NOW)


def test_a_week_that_has_begun_never_changes_and_the_rest_keep_their_order():
    many = films(U=12, R15=30)
    _, rows = vhs.plan_weeks(many, [], NOW)
    later = NOW + timedelta(days=7)
    first, again = vhs.plan_weeks(many, rows, later)
    assert first == "2026-11-27T00:00:00Z"
    planned = by_week(rows)
    assert by_week(again)[first] == planned[first]   # the next week as planned, now it's the first to come
    # Nothing replanned before `first`: the two weeks begun stay as stored
    assert all(r["week_start"] >= first for r in again)


def test_a_new_film_joins_the_end_of_its_ratings_queue():
    many = films(R15=30)
    _, rows = vhs.plan_weeks(many, [], NOW)
    _, again = vhs.plan_weeks({**many, "film:15-new": "15"}, rows, NOW + timedelta(days=7))
    order = [r["title_key"] for r in again if r["cycle"] == 0]
    assert order[-1] == "film:15-new"
    assert order[:-1] == [r["title_key"] for r in rows if r["week_start"] >= again[0]["week_start"] and r["cycle"] == 0]


def test_a_film_that_can_no_longer_be_shown_leaves_the_weeks_to_come():
    many = films(R15=30)
    _, rows = vhs.plan_weeks(many, [], NOW)
    gone = rows[-1]["title_key"]
    _, again = vhs.plan_weeks({k: r for k, r in many.items() if k != gone}, rows, NOW + timedelta(days=7))
    assert gone not in {r["title_key"] for r in again}


# ---------- the store owners (design 2) ----------

def row(week, key, position=0, rating="U", cycle=0):
    return {"week_start": week, "rating": rating, "position": position, "title_key": key, "cycle": cycle}


def test_shelves_replace_only_the_weeks_from_the_first_not_begun(f2):
    with transaction() as conn:
        vhs_shelves.replace_from(conn, "2026-11-06T00:00:00Z",
                                 [row("2026-11-06T00:00:00Z", "a"), row("2026-11-13T00:00:00Z", "b")])
    with transaction() as conn:
        vhs_shelves.replace_from(conn, "2026-11-13T00:00:00Z", [row("2026-11-13T00:00:00Z", "c", rating="18")])
    assert [(r["week_start"][:10], r["title_key"], r["rating"]) for r in vhs_shelves.weeks()] == [
        ("2026-11-06", "a", "U"), ("2026-11-13", "c", "18")]
    with pytest.raises(ValueError, match="has begun"), transaction() as conn:
        vhs_shelves.replace_from(conn, "2026-11-13T00:00:00Z", [row("2026-11-06T00:00:00Z", "d")])


def test_a_trailer_is_saved_and_pooled_and_a_bad_one_refused(f2):
    f2.file("trl", "t.mp4", kind="trailer", duration=120.0)
    from rewind.store.connect import connection
    fid = connection().execute("SELECT id FROM media_files WHERE file_name = 't.mp4'").fetchone()[0]
    with transaction() as conn:
        trailers.save(conn, fid, "Hook", 1991, "PG", "tmdb-gb", film_tmdb_id=879)
    assert trailers.pool() == [{"id": "trl", "file": "t.mp4", "length": 120.0, "film_name": "Hook", "film_year": 1991,
                                "rating": "PG", "rating_source": "tmdb-gb"}]
    for args in (("  ", 1991, "PG", "title"), ("Hook", None, "PG", "title"), ("Hook", 1991, "PG", "guess")):
        with pytest.raises(ValueError), transaction() as conn:
            trailers.save(conn, fid, *args)


# ---------- the pre-roll pool (R5.5, R5.8) ----------

def advert(key, year, duration=30, **kw):
    return {"id": key, "file": f"{key}.mp4", "kind": "advert", "status": "ok", "country": "uk", "year": year,
            "duration": duration, "title": kw.pop("title", "Advert"), "category": kw.pop("category", "general"),
            "audience": kw.pop("audience", "general"), "playable": True, **kw}


def test_the_advert_pool_takes_single_british_adverts_that_play():
    items = [advert("ok", 1994), advert("reel", 1994, duration=600), advert("us", 1994, country="us"),
             advert("dead", 1994, playable=False), advert("toys", 1995, category="toys"),
             advert("beer", 1995, category="alcohol")]
    pool = {p["id"]: p for p in vhs.advert_pool(items, {"ok/ok.mp4": -20.0})}
    assert set(pool) == {"ok", "toys", "beer"}
    assert pool["ok"]["lufs"] == -20.0 and pool["ok"]["year"] == 1994
    assert (pool["toys"]["children"], pool["beer"]["children"]) == (True, False)


def looney(episodes):
    return {"key": "tvmaze:4533", "kind": "show", "name": "Looney Tunes", "year": 1929, "rating": "U",
            "seasons": [], "episodes": episodes}


def test_cartoons_are_looney_tunes_before_1985_of_ten_minutes_or_less_that_play():
    eps = [{"season": 1, "number": n, "title": f"Short {n}", "aired": aired} for n, aired in
           [(1, "1950-01-01"), (2, "1990-01-01"), (3, "1951-01-01"), (4, "1952-01-01")]]
    items = {f"lt{n}": {"id": f"lt{n}", "file": "a.mp4", "duration": d, "playable": True}
             for n, d in [(1, 420), (2, 420), (3, 1500), (4, 400)]}
    items["lt4"]["playable"] = False   # (a copy carries its file's playable, as library.copies.copy_of gives it)
    found = {"tvmaze:4533": {(1, n): [{"item": f"lt{n}", "playable": items[f"lt{n}"]["playable"], "score": None}]
                             for n in (1, 2, 3, 4)},
             "tvmaze:9": {(1, 1): [{"item": "lt1", "playable": True}]}}
    other = {**looney(eps), "key": "tvmaze:9", "name": "Popeye"}
    pool = vhs.cartoon_pool([looney(eps), other], found, items, {})
    assert pool == [{"id": "lt1", "file": "a.mp4", "length": 420, "rating": "U", "year": 1950, "show": "Looney Tunes"}]


def test_each_looney_tunes_copy_on_no_episode_is_a_cartoon_of_its_own():
    """Most of Looney Tunes' copies aren't put to an episode: each that plays and is short enough counts, dated and
    rated as the title."""
    items = {k: {"id": k, "file": "a.mp4", "title": f"Short {k}", "duration": d, "playable": p}
             for k, d, p in [("a", 400, True), ("b", 450, True), ("long", 1800, True), ("dead", 400, False)]}
    found = {"tvmaze:4533": {(None, None): [{"item": k, "playable": items[k]["playable"], "score": None}
                                            for k in items]}}
    pool = vhs.cartoon_pool([looney([])], found, items, {})
    assert sorted((p["id"], p["year"], p["rating"], p["show"]) for p in pool) == [
        ("a", 1929, "U", "Looney Tunes"), ("b", 1929, "U", "Looney Tunes")]
    assert all("name" not in p for p in pool)   # (the uploads' own names are too rough to show)


# ---------- the service (design 6) ----------

def film_title(key, rating, year=1980, **kw):
    return {"key": key, "kind": "film", "name": key.title(), "year": year, "rating": rating, "summary": "<p>A film</p>",
            "genres": ["Comedy"], "countries": ["GB"], "seasons": [], "episodes": [], **kw}


@pytest.fixture
def catalogue(f2, monkeypatch):
    titles = [film_title(f"film-{r}-{i}", r) for r in vhs.RATINGS for i in range(4)]
    titles.append(film_title("unrated", None))
    titles.append(film_title("no-copy", "U"))
    items = [{"id": t["key"], "file": "f.mp4", "kind": "film", "status": "ok", "duration": 5400.0, "playable": True}
             for t in titles if t["key"] != "no-copy"]
    items.append(advert("ad1", 1991))
    matches = {t["key"]: {"title": t["key"], "season": None, "number": None, "score": None}
               for t in titles if t["key"] != "no-copy"}
    monkeypatch.setattr(vhs_schedule.catalogue, "files_by_key", lambda: {i.get("key", i["id"]): i for i in items})
    monkeypatch.setattr(vhs_schedule.copy_store, "placements", lambda: matches)
    monkeypatch.setattr(vhs_schedule.catalogue, "titles", lambda **kw: titles)
    monkeypatch.setattr(vhs_schedule.loudness_store, "levels_by_path", lambda: {"film-U-0/f.mp4": -18.0})
    return titles


def test_the_service_saves_the_weeks_and_writes_the_shop(catalogue, tmp_path):
    out = tmp_path / "vhs"
    weeks = vhs_schedule.run(out=out, now=NOW)
    shelves = json.loads((out / "shelves.json").read_text(encoding="utf-8"))
    assert shelves["weeks"][0]["start"] == "2026-11-13T00:00:00Z" and len(shelves["weeks"]) == len(weeks) == 52
    assert {r: len(keys) for r, keys in shelves["weeks"][0]["films"].items()} == {r: 2 for r in vhs.RATINGS}
    december = next(w for w in shelves["weeks"] if w["start"].startswith("2026-12-04"))
    assert december["season"] == {"id": "christmas", "name": "Christmas"} and "season" not in shelves["weeks"][0]
    boxes = {b["key"]: b for b in json.loads((out / "films.json").read_text(encoding="utf-8"))["films"]}
    assert "unrated" not in boxes and "no-copy" not in boxes
    box = next(iter(boxes.values()))
    assert box["summary"] == "A film" and box["runtime"] == 90 and box["copy"]["file"] == "f.mp4"
    assert box["info"]["kind"] == "film"
    preroll = json.loads((out / "preroll.json").read_text(encoding="utf-8"))
    assert [a["id"] for a in preroll["adverts"]] == ["ad1"] and preroll["trailers"] == []
    assert preroll["opener"]["id"] == "piac_psa" and preroll["opener"]["file"] == "piracy.ia.mp4"
    assert preroll["loudness_target"] == -24.0
    assert len(vhs_shelves.weeks()) == 52 * 10
    report = vhs_schedule.REPORT.read_text(encoding="utf-8")
    assert "no rating, not planned (1):\n  Unrated" in report


def test_a_second_run_keeps_the_week_begun_and_marks_a_lost_film_out_of_stock(catalogue, tmp_path, monkeypatch):
    out = tmp_path / "vhs"
    first = vhs_schedule.run(out=out, now=NOW)
    lost = first[0]["films"]["15"][0]
    items = {k: i for k, i in vhs_schedule.catalogue.files_by_key().items() if i["id"] != lost}
    monkeypatch.setattr(vhs_schedule.catalogue, "files_by_key", lambda: items)
    again = vhs_schedule.run(out=out, now=NOW + timedelta(days=1))
    assert again[0]["films"] == first[0]["films"]
    assert again[0]["out_of_stock"] == [lost]
    assert all(lost not in keys for w in again[1:] for keys in w["films"].values())
    boxes = {b["key"]: b for b in json.loads((out / "films.json").read_text(encoding="utf-8"))["films"]}
    assert boxes[lost]["copy"] is None
