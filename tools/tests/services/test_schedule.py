from collections import Counter

import pytest

from rewind.library.copies import copies as build_copies
from rewind.library.copies import episode_order
from rewind.library.layout import no_watershed
from rewind.library.tags import ANY_TIME
from rewind.services.schedule import DAY, airtime_shares, compact, daypart, film_fits, parts_for

H = 3600


def episode(programme="Countdown", summary="", title="Countdown", file="countdown.mp4", **extra):
    return {"kind": "episode", "programme": programme, "title": title, "file": file, "id": extra.pop("id", "item"),
            "chapters": [{"at": 0, "title": programme, "summary": summary, **extra.pop("chapter", {})}], **extra}


@pytest.mark.parametrize("hour, part", [
    (0, "night"), (5.99, "night"), (6, "morning"), (12, "lunch"), (13.5, "lunch"), (14, "afternoon"),
    (18, "evening"), (21.99, "evening"), (22, "night"), (23.99, "night"),
])
def test_daypart(hour, part):
    assert daypart(hour * H) == part
    assert daypart(hour * H + 3 * DAY) == part   # the same every day of the loop


def test_parts_for_episodes():
    assert parts_for(episode(summary="GMTV is a British breakfast television programme.")) == {"morning"}
    assert parts_for(episode(summary="A daytime quiz show.")) == {"morning", "lunch", "afternoon"}  # first rule wins
    assert parts_for(episode(summary="A British game show.")) == {"afternoon", "evening"}
    assert parts_for(episode(summary="A British sitcom.")) == {"evening", "night"}
    assert parts_for(episode(programme="Byker Grove", summary="A children's drama.")) == {"morning", "afternoon"}
    assert parts_for(episode(summary="")) == ANY_TIME


def test_parts_for_tapes():
    def tape(title):
        return {"kind": "tape", "title": title}
    assert parts_for(tape("ITV GMTV 12 May 1995")) == {"morning"}
    assert parts_for(tape("BBC1 overnight closedown 1996")) == {"night"}
    assert parts_for(tape("CITV 1993 afternoon")) == {"morning", "afternoon"}
    assert parts_for(tape("ITV 1994 adverts")) == ANY_TIME


def test_episode_order():
    assert episode_order(episode(title="Only Fools and Horses S02E05")) == (2, 5, "", "item")
    assert episode_order(episode(file="Blackadder_3x04.mp4")) == (3, 4, "", "item")
    assert episode_order(episode(title="Bread series 2, episode 7")) == (2, 7, "", "item")
    assert episode_order(episode(chapter={"episode": "Part 3"}, date="1995-05-12")) == (0, 3, "1995-05-12", "item")
    assert episode_order(episode(file="07 - The Pilot.mp4")) == (0, 7, "", "item")
    # Nothing to go on: the air date, then the upload's key with numbers compared as numbers
    a = episode(id="show-2", date="1990-01-01")
    b = episode(id="show-10", date="1990-01-01")
    assert episode_order(a) == (0, 0, "1990-01-01", "show-000002")
    assert sorted([b, a], key=episode_order) == [a, b]


def test_airtime_shares_in_proportion():
    shares = airtime_shares({"a": 1, "b": 3}, 0.9)
    assert shares == pytest.approx({"a": 0.25, "b": 0.75})


def test_airtime_shares_caps_the_giants_and_shares_out_the_rest():
    sizes = {"giant": 1000, **{f"p{i}": 10 for i in range(20)}}
    shares = airtime_shares(sizes, 0.06)
    assert shares["giant"] == 0.06
    assert shares["p0"] == pytest.approx(0.94 / 20)
    assert sum(shares.values()) == pytest.approx(1)


def test_airtime_shares_cap_is_at_least_an_equal_share():
    assert airtime_shares({"a": 5, "b": 1}, 0.1) == {"a": 0.5, "b": 0.5}
    assert airtime_shares({}, 0.1) == {}


def test_compact():
    ep = {"id": "x", "title": "Countdown", "duration": 1800}
    film = {"id": "f", "title": "Film: Zulu (1964)", "duration": 1500}
    items = [ep, {**film, "start": 0}, {**film, "start": 1500.004}, dict(ep, duration=1799.999)]
    assert compact(items) == {
        "version": 2,
        "media": [{"id": "x", "title": "Countdown"}, {"id": "f", "title": "Film: Zulu (1964)"}],
        "slots": [[0, 1800], [1, 1500], [1, 1500, 1500.0], [0, 1800.0]],
    }


def test_no_watershed():
    # A channel with the watershed off still keeps a film viewers reported NSFW to the night; nothing else is held.
    assert no_watershed({"nsfw": True}) == "light"
    assert no_watershed({"nsfw": False}) is None
    assert no_watershed({"rating": "18"}) is None   # the watershed being off, an 18 isn't held back
    assert no_watershed({}) is None


@pytest.mark.parametrize("length, nudity, start, fits", [
    (2 * H, None, 12 * H, True),          # no nudity: any time
    (2 * H, "light", 20 * H, False),      # before 9pm
    (2 * H, "light", 21 * H, True),
    (2 * H, "heavy", 21 * H, False),      # heavy waits until 11pm
    (2 * H, "heavy", 23 * H, True),
    (2 * H, "light", 2 * H, True),        # after midnight, over by 04:30
    (2 * H, "light", 3 * H, False),       # ...but not if it runs past 04:30
    (6 * H, "light", 23 * H, False),      # past 04:30 the next morning
    (2 * H, "heavy", 23 * H + 5 * DAY, True),
])
def test_film_fits(length, nudity, start, fits):
    assert film_fits(length, nudity, start) is fits


def test_a_catalogue_with_displaced_copies_builds_its_stats_without_a_keyerror(f2, tmp_path, monkeypatch):
    """The stats block once crashed with KeyError: 'programme' when consolidation displaced a copy: the displaced
    file flowed through load_items with no `programme`. With the live-copy filter it never reaches the stats, and
    the guarded comprehension couldn't crash on it anyway. Drive the stats build (empty channel list) over a
    catalogue that has a displaced episode copy."""
    from rewind.library.catalogue import titles as catalogue_titles
    from rewind.library.steps.tag import completeness
    from rewind.services import schedule
    from rewind.store import connect
    from rewind.store import copies as store_copies
    from rewind.store.archive import catalogue_files
    from rewind.store.copies import placements

    f2.show(episodes=[(1, 1)])
    keep = f2.place("tvmaze:1", f2.file("a", "a.mp4"), 1, 1, checks=())
    spare = f2.place("tvmaze:1", f2.file("b", "a.mp4"), 1, 1, checks=())
    with connect.transaction() as conn:
        store_copies.displace_extras(conn, keep, [spare])

    monkeypatch.setattr(schedule, "SCHEDULES", tmp_path / "schedules")
    items = catalogue_files()
    titles = catalogue_titles(completeness=completeness)
    cat = {"items": items, "updated": None}
    copies = build_copies(placements(), {t.get("key", t["id"]): t for t in items})
    settings = {"max_share": 0.06, "max_per_day": 4, "repeat_gap": 3, "min_film_gap": 6, "max_loop_days": 365,
                "double_bills": 0.0}
    folder = schedule.profile_folder("preset_0")
    schedule.schedule_profile(cat, folder, [], 1997, None, {}, None, 0, items, titles, copies, settings)

    import json
    stats = json.loads((folder / "preset_0_stats.json").read_text(encoding="utf-8"))
    assert stats["episodes"] == 1 and stats["programmes"] == 1   # only the live copy's file is an item


def test_schedule_writes_a_build_stamp_that_changes_on_a_rebuild(f2, tmp_path, monkeypatch):
    """The stats file carries a `built` stamp (R6), distinct from `updated`; rebuilding writes a newer one, which
    the web client reads to wipe a preset's stale favourites."""
    import json

    from rewind.library.catalogue import titles as catalogue_titles
    from rewind.library.steps.tag import completeness
    from rewind.services import schedule
    from rewind.store.archive import catalogue_files
    from rewind.store.copies import placements

    f2.show(episodes=[(1, 1)])
    f2.place("tvmaze:1", f2.file("a", "a.mp4"), 1, 1, checks=())

    monkeypatch.setattr(schedule, "SCHEDULES", tmp_path / "schedules")
    items = catalogue_files()
    titles = catalogue_titles(completeness=completeness)
    cat = {"items": items, "updated": "2026-01-01"}
    copies = build_copies(placements(), {t.get("key", t["id"]): t for t in items})
    settings = {"max_share": 0.06, "max_per_day": 4, "repeat_gap": 3, "min_film_gap": 6, "max_loop_days": 365,
                "double_bills": 0.0}
    folder = schedule.profile_folder("preset_0")
    stats_path = folder / "preset_0_stats.json"

    schedule.schedule_profile(cat, folder, [], 1997, None, {}, None, 0, items, titles, copies, settings, "stamp-1")
    first = json.loads(stats_path.read_text(encoding="utf-8"))
    assert first["built"] == "stamp-1"
    assert first["built"] != first["updated"]   # not the catalogue timestamp

    # A rebuild with a new run stamp changes `built` even though the catalogue hasn't changed
    schedule.schedule_profile(cat, folder, [], 1997, None, {}, None, 0, items, titles, copies, settings, "stamp-2")
    assert json.loads(stats_path.read_text(encoding="utf-8"))["built"] == "stamp-2"

    # A single-channel rebuild (built=None) keeps the existing stamp rather than dropping it
    schedule.schedule_profile(cat, folder, [], 1997, None, {}, None, 0, items, titles, copies, settings)
    assert json.loads(stats_path.read_text(encoding="utf-8"))["built"] == "stamp-2"


def _film(n, duration=90 * 60):
    """A film media item as the plan resolves it: a crawl item carrying its title on `info["show"]`."""
    return {"kind": "film", "id": f"film{n}", "file": f"film{n}.mp4", "title": f"Film {n}", "year": 1990,
            "duration": duration, "chapters": [], "info": {"show": f"Film {n}"}}


def _show_queue(name, episodes=6, duration=30 * 60):
    return [{"kind": "episode", "id": f"{name}{i}", "file": f"{name}{i}.mp4", "programme": name, "title": name,
             "duration": duration, "chapters": [{"at": 0, "title": name, "summary": ""}], "info": {"show": name}}
            for i in range(episodes)]


def _plan(films_mode, films=(), queues=None, number=4, max_loop_days=365):
    """A minimal channel plan of the shape `schedule()` reads, for driving the layout directly without a database."""
    from rewind.library.layout import BREAK_LEN, no_watershed
    queues = dict(queues or {})
    return {
        "by_prog": dict(queues), "tapes": [], "films": list(films), "news": [],
        "queues": queues, "pieces": [], "commercial": False,
        "opens": 0, "closes": DAY, "news_hours": (0, 0), "news_gap": 36 * H,
        "rating": no_watershed, "break_len": BREAK_LEN,
        "films_mode": films_mode,
        "knobs": {"max_share": 0.06, "max_per_day": 4, "repeat_gap": 3 * H, "max_loop_days": max_loop_days,
                  "films_per_day": 1.5, "min_film_gap": 6 * H, "double_bills": 0.0,
                  "long_from": 90 * 60, "long_per_day": 2, "min_long_gap": 6 * H},
        "watershed": False,
        "number": number, "label": "Movies", "profile": "preset_test",
        "closed_text": "This channel has closed down. Transmission resumes shortly.",
        "segments": [], "children": False, "themed": False,
    }


def _run_schedule(monkeypatch, tmp_path, built_plan):
    """Drive `schedule()` against a crafted plan, writing to the test's own folder, and read the loop back."""
    import json

    from rewind.services import schedule as schedule_mod

    monkeypatch.setattr(schedule_mod, "SCHEDULES", tmp_path / "schedules")
    monkeypatch.setattr(schedule_mod, "ROOT", tmp_path)   # the progress line prints the loop's path relative to ROOT
    monkeypatch.setattr(schedule_mod.plan, "build_plan", lambda *a, **k: built_plan)
    result = schedule_mod.schedule({"items": []}, {"number": built_plan["number"]})
    out = schedule_mod.profile_folder(built_plan["profile"]) / f"{built_plan['profile']}_schedule_{built_plan['number']}.json"
    return result, json.loads(out.read_text(encoding="utf-8"))


def test_films_only_channel_lays_out_its_whole_pool(monkeypatch, tmp_path):
    """A films:"only" channel shows its whole film pool back-to-back across a multi-day loop, not one film. The old
    bug collapsed it to a single film on a one-day loop (the films_per_day/min_film_gap pacing meant for mixed
    channels throttled an all-films channel; the loop length ignored the pool)."""
    films = [_film(n) for n in range(40)]
    result, loop = _run_schedule(monkeypatch, tmp_path, _plan("only", films=films))

    film_media = [m for m in loop["media"] if (m.get("title") or "").startswith("Film:")]
    # Many distinct films laid out (on the order of the pool), not one, across a multi-day loop.
    assert result["films"] == 40
    assert result["films_shown"] >= 35
    assert len(film_media) >= 35
    assert result["loop_days"] > 1


def test_films_only_pacing_does_not_throttle_to_one_film(monkeypatch, tmp_path):
    """Regression guard for the specific bug: with films_per_day=1.5 and min_film_gap=6h the old path put one film
    on a one-day loop (film_gap=16h), showing ~1. The 'only' path ignores that pacing and shows films back-to-back,
    so a single day holds many of them (24h / 1.5h per film, not one)."""
    films = [_film(n) for n in range(10)]
    result, _ = _run_schedule(monkeypatch, tmp_path, _plan("only", films=films))
    # ~16 film starts in a day of 1.5h films, not 1-2 the old pacing allowed.
    assert result["films_shown"] >= 10


def test_films_yes_and_no_layout_unchanged(monkeypatch, tmp_path):
    """films:"yes" keeps the paced gap (films spaced among shows, roughly films_per_day), and films:"no" shows no
    films at all. Only the 'only' path changed."""
    queues = {"Show A": _show_queue("Show A"), "Show B": _show_queue("Show B")}

    # films:"no" — the plan carries no film pool (plan.py empties it for mode "no"), so the layout shows only shows.
    result_no, _ = _run_schedule(monkeypatch, tmp_path, _plan("no", films=[], queues=queues))
    assert result_no["films_shown"] == 0 and result_no["episodes"] > 0

    # films:"yes" — films are paced among the shows (films_per_day=1.5), not back-to-back: far fewer film starts
    # than the pool size would give if the throttle were gone.
    films = [_film(n) for n in range(10)]
    result_yes, _ = _run_schedule(monkeypatch, tmp_path, _plan("yes", films=films, queues=queues))
    # Paced at ~1.5/day; over its loop that's well under one-per-film-length back-to-back. The shows carry the loop.
    assert result_yes["films_shown"] <= 3 * result_yes["loop_days"]
    assert result_yes["episodes"] > 0


def test_listings_merge_the_same_film_across_channels(tmp_path):
    import json

    from rewind.services.schedule import write_listings
    film = {"key": "Film: Rio Lobo (1970)", "name": "Rio Lobo", "kind": "film", "year": 1970, "episodes": 1}
    show = {"key": "Sharpe", "name": "Sharpe", "kind": "show", "year": 1993, "episodes": 14}
    write_listings(tmp_path / "listings.json", {3: [{**film, "channels": [3]}, {**show, "channels": [3]}],
                                                4: [{**film, "channels": [4]}]})
    out = json.loads((tmp_path / "listings.json").read_text(encoding="utf-8"))
    assert [(e["name"], e["channels"]) for e in out["entries"]] == [("Rio Lobo", [3, 4]), ("Sharpe", [3])]


# Double bills (spec double-bills, stage 2)

def _double_bill_plan(chance, long_episodes=30, **long_extra):
    """A channel of one long-runner ("Long") among sixteen 5-episode shows, so Long is over twice the median. Enough
    shows to fill a day within max_per_day, so nothing goes out back to back unless it's a double bill."""
    queues = {"Long": [{**e, **long_extra} for e in _show_queue("Long", long_episodes)]}
    queues.update({f"Short {i}": _show_queue(f"Short {i}", 5) for i in range(16)})
    built = _plan("no", queues=queues)
    built["knobs"]["double_bills"] = chance
    return built


def _running_order(loop):
    """The programmes in the loop as (start, show, episode number), skipping breaks and closedowns."""
    order, clock = [], 0.0
    for s in loop["slots"]:
        m = loop["media"][s[0]]
        if not m.get("closedown") and not m.get("break"):
            show = m["chapters"][0]["title"]
            order.append((clock, show, int(m["id"][len(show):])))
        clock += s[1]
    return order


def _pairs(order):
    """Back-to-back showings of one show: (start of the first, show, first episode, second episode)."""
    return [(a[0], a[1], a[2], b[2]) for a, b in zip(order, order[1:]) if a[1] == b[1]]


def test_double_bills_off_lays_none(monkeypatch, tmp_path):
    result, loop = _run_schedule(monkeypatch, tmp_path, _double_bill_plan(0.0))
    assert result["double_bills"] == 0
    assert not _pairs(_running_order(loop))


def test_a_long_runner_gets_back_to_back_episodes_in_run_order(monkeypatch, tmp_path):
    result, loop = _run_schedule(monkeypatch, tmp_path, _double_bill_plan(1.0))
    order = _running_order(loop)
    pairs = _pairs(order)
    assert result["double_bills"] == len(pairs) > 0
    assert {show for _, show, _, _ in pairs} == {"Long"}            # the short shows are never doubled
    assert all(second == first + 1 for _, _, first, second in pairs)  # in run order, never the finale then episode 1
    assert {n for _, show, n in order if show == "Long"} == set(range(30))   # the whole run is seen through


def test_double_bills_once_a_show_a_day_and_the_pair_counts_as_one_showing(monkeypatch, tmp_path):
    _, loop = _run_schedule(monkeypatch, tmp_path, _double_bill_plan(1.0))
    order = _running_order(loop)
    per_day = Counter(int(start // DAY) for start, *_ in _pairs(order))
    assert per_day and max(per_day.values()) == 1
    episodes = Counter(int(start // DAY) for start, show, _ in order if show == "Long")
    assert max(episodes.values()) <= 4 + 1   # max_per_day showings, one of them a pair


def test_double_bills_shorten_the_loop(monkeypatch, tmp_path):
    off, _ = _run_schedule(monkeypatch, tmp_path, _double_bill_plan(0.0))
    on, _ = _run_schedule(monkeypatch, tmp_path, _double_bill_plan(1.0))
    assert on["loop_days"] < off["loop_days"]


def test_double_bills_starve_no_small_show(monkeypatch, tmp_path):
    """The free second episode stays out of the total as well as the show's airtime. Counting it in the total alone
    put every show behind its share by a growing amount, the big ones most, so they took every pick and small shows
    never aired, and the loop ran to the cap (365 days here, against 59). Enough long-runners to fill every day
    (24 × 5 episodes a day), as on preset_0's BBC One, so the free airtime is large."""
    queues = {f"Long {i}": _show_queue(f"Long {i}", 80) for i in range(24)}
    queues.update({f"Short {i}": _show_queue(f"Short {i}", 3) for i in range(40)})
    built = _plan("no", queues=queues)
    built["knobs"]["double_bills"] = 0.4
    result, loop = _run_schedule(monkeypatch, tmp_path, built)
    aired = Counter(show for _, show, _ in _running_order(loop))
    assert result["double_bills"] > 0
    assert result["loop_days"] < 120                                  # nowhere near the 365-day cap
    assert min(aired[f"Short {i}"] for i in range(40)) >= 3          # every small show's run is seen through


def test_a_soap_is_never_doubled(monkeypatch, tmp_path):
    # (a soap already runs back to back in its evening slot when nothing else suits; that's today's layout, not a
    # double bill, so the count is what's checked)
    result, _ = _run_schedule(monkeypatch, tmp_path, _double_bill_plan(1.0, soap=True))
    assert result["double_bills"] == 0


def test_a_show_held_to_the_night_starts_both_episodes_at_night(monkeypatch, tmp_path):
    built = _double_bill_plan(1.0, rating="18")
    built["watershed"] = True
    result, loop = _run_schedule(monkeypatch, tmp_path, built)
    assert result["double_bills"] > 0
    assert all(daypart(start % DAY) == "night" for start, show, _ in _running_order(loop) if show == "Long")


def test_a_show_the_owner_made_after_the_watershed_goes_out_at_night_only(monkeypatch, tmp_path, f2):
    """retire-hand-lists R1.3: the owner's after_watershed value (once the hand list) holds a show, rated 12 or not,
    to the night with the watershed on; with it off, it goes anywhere."""
    import json

    from rewind.services import schedule as schedule_mod
    from rewind.store import title_values
    f2.show("tvmaze:31384", "Long", episodes=((1, 1),))
    title_values.set("tvmaze:31384", "after_watershed", True)
    titles = schedule_mod.with_owner_flags([{"key": "tvmaze:31384", "name": "Long"}, {"key": "tvmaze:2", "name": "X"}])
    assert [t.get("after_watershed") for t in titles] == [True, None]
    monkeypatch.setattr(schedule_mod, "SCHEDULES", tmp_path / "schedules")
    monkeypatch.setattr(schedule_mod, "ROOT", tmp_path)
    for watershed, night_only in ((True, True), (False, False)):
        built = _double_bill_plan(0.0)
        built["watershed"] = watershed
        monkeypatch.setattr(schedule_mod.plan, "build_plan", lambda *a, **k: built)  # noqa: B023
        schedule_mod.schedule({"items": []}, {"number": built["number"]}, titles=titles)
        out = schedule_mod.profile_folder(built["profile"]) / f"{built['profile']}_schedule_{built['number']}.json"
        parts = {daypart(start % DAY) for start, show, _ in _running_order(json.loads(out.read_text(encoding="utf-8")))
                 if show == "Long"}
        assert (parts == {"night"}) is night_only, (watershed, parts)


def test_a_double_bill_never_runs_past_the_close(monkeypatch, tmp_path):
    built = _double_bill_plan(1.0)
    built["opens"], built["closes"] = 6 * H, 18 * H
    result, loop = _run_schedule(monkeypatch, tmp_path, built)
    assert result["double_bills"] > 0
    order = _running_order(loop)
    lengths = {(show, n): 30 * 60 for _, show, n in order}
    assert all(6 * H <= start % DAY and start % DAY + lengths[(show, n)] <= 18 * H for start, show, n in order)


def test_an_episode_with_no_chapters_is_laid_out_with_the_watershed_on(monkeypatch, tmp_path):
    """The watershed reads an episode's summary from its first chapter; an episode with none has nothing to read (it
    stopped `schedule` on preset_0 once tagging brought such a title onto a channel)."""
    queue = _show_queue("Bare", 3)
    for e in queue:
        e["chapters"] = []
    built = _plan("no", queues={"Bare": queue})
    built["watershed"] = True
    result, loop = _run_schedule(monkeypatch, tmp_path, built)
    assert {show for _, show, _ in _running_order(loop)} == {"Bare"}


def test_a_tape_with_no_title_is_listed_by_its_key():
    """An archive.org item with no title stopped the listings file (sorting by name) once."""
    from rewind.services.schedule import listing
    got = listing({}, [], [{"id": "20.12.2005", "title": None, "year": 2005}], [], [], 1)
    assert [(e["key"], e["name"]) for e in got] == [("20.12.2005", "20.12.2005")]



def test_preset_totals_count_each_thing_once_with_events_and_tapes_as_specials():
    from rewind.services.schedule import merge_listings, preset_totals
    show = {"key": "S", "name": "S", "kind": "show", "episodes": 10, "hours": 5.0}
    event = {"key": "E", "name": "E", "kind": "show", "episodes": 2, "hours": 4.0, "event": True}
    news = {"key": "N", "name": "N", "kind": "news", "episodes": 3, "hours": 1.5}
    tape = {"key": "t", "name": "t", "kind": "tape", "episodes": 1, "hours": 1.0}
    film = {"key": "Film: F", "name": "F", "kind": "film", "episodes": 1, "hours": 2.0}
    reel = {"key": "r", "name": "r", "kind": "reel", "episodes": 1, "hours": 0.1}
    entries = merge_listings({1: [show, event, news, tape, film], 2: [show, film, reel]})
    assert preset_totals(entries) == {"films": 1, "programmes": 2, "episodes": 13, "specials": 3, "hours": 14}


# Long programmes (a match, a pay-per-view) are paced like films

def _long_plan(**knobs):
    """Twelve short shows and one event of 3-hour nights, so there's always something else to show."""
    queues = {"PPV": [{**e, "info": {"show": "PPV", "kind": "event"}} for e in _show_queue("PPV", 20, 3 * H)]}
    queues.update({f"Short {i}": _show_queue(f"Short {i}", 10) for i in range(12)})
    built = _plan("no", queues=queues)
    built["knobs"].update(knobs)
    return built


def _long_starts(loop):
    return [start for start, show, _ in _running_order(loop) if show == "PPV"]


def test_long_programmes_keep_the_gap_while_anything_else_will_do(monkeypatch, tmp_path):
    _, loop = _run_schedule(monkeypatch, tmp_path, _long_plan())
    starts = _long_starts(loop)
    assert len(starts) > 2
    assert min(b - a for a, b in zip(starts, starts[1:])) >= 12 * H   # 2 a day: DAY / 2 beats the 6h floor
    per_day = Counter(int(s // DAY) for s in starts)
    assert max(per_day.values()) <= 2


def test_the_long_gap_floor_wins_over_the_per_day_target(monkeypatch, tmp_path):
    _, loop = _run_schedule(monkeypatch, tmp_path, _long_plan(long_per_day=10, min_long_gap=8 * H))
    starts = _long_starts(loop)
    assert min(b - a for a, b in zip(starts, starts[1:])) >= 8 * H


def test_a_channel_of_only_long_programmes_still_fills_its_day(monkeypatch, tmp_path):
    queues = {"PPV": _show_queue("PPV", 10, 3 * H)}
    _, loop = _run_schedule(monkeypatch, tmp_path, _plan("no", queues=queues))
    on_air = sum(s[1] for s in loop["slots"] if not loop["media"][s[0]].get("closedown"))
    total = sum(s[1] for s in loop["slots"])
    assert on_air > 0.9 * total   # nothing else to show: they run, rather than the channel going off air


def test_long_programmes_are_never_double_billed(monkeypatch, tmp_path):
    built = _double_bill_plan(1.0, duration=3 * H)
    result, loop = _run_schedule(monkeypatch, tmp_path, built)
    assert not [p for p in _pairs(_running_order(loop)) if p[1] == "Long"]


def test_a_short_run_of_long_programmes_still_comes_round(monkeypatch, tmp_path):
    """Long programmes' shares are cut to what the pacing can carry, so they take turns: four cup finals among big
    runs of long nights aren't starved by the runs furthest behind their (unmeetable) shares."""
    queues = {f"Big {i}": [{**e, "info": {"kind": "event"}} for e in _show_queue(f"Big {i}", 15, 3 * H)]
              for i in range(4)}
    queues["Cup"] = [{**e, "info": {"kind": "event"}} for e in _show_queue("Cup", 4, 2 * H)]
    queues.update({f"Short {i}": _show_queue(f"Short {i}", 10) for i in range(12)})
    result, loop = _run_schedule(monkeypatch, tmp_path, _plan("no", queues=queues))
    shown = Counter(show for _, show, _ in _running_order(loop))
    assert shown["Cup"] >= 4                                   # the whole run seen through
    assert all(shown[f"Big {i}"] >= 15 for i in range(4))


def test_paced_shares_leave_a_fitting_channel_alone():
    from rewind.services.schedule import paced_shares
    queues = {"Long": _show_queue("Long", 2, 2 * H), "Short": _show_queue("Short", 40)}
    run = {n: sum(t["duration"] for t in q) for n, q in queues.items()}
    weight = {"Long": 0.1, "Short": 0.9}
    assert paced_shares(weight, run, queues, 90 * 60, 12 * H, DAY) == weight   # 2 a day carries a sixth: fits
    cut = paced_shares({"Long": 0.8, "Short": 0.2}, run, queues, 90 * 60, 12 * H, DAY)
    assert cut["Long"] == pytest.approx(4 * H / DAY) and sum(cut.values()) == pytest.approx(1)


def test_a_thin_channel_never_runs_a_show_back_to_back_while_anything_else_fits(monkeypatch, tmp_path):
    """Four short shows of one file each (held by the file gap) and one of hour-long episodes: the hour-long show
    is the only one free, but it never follows itself while another will fit, even one over max_per_day."""
    queues = {f"Short {i}": _show_queue(f"Short {i}", 1) for i in range(4)}
    queues["Takeaway"] = _show_queue("Takeaway", 30, 70 * 60)
    _, loop = _run_schedule(monkeypatch, tmp_path, _plan("no", queues=queues))
    order = [show for _, show, _ in _running_order(loop)]
    assert not [a for a, b in zip(order, order[1:]) if a == b]


def test_a_one_show_channel_still_runs_it(monkeypatch, tmp_path):
    _, loop = _run_schedule(monkeypatch, tmp_path, _plan("no", queues={"Only": _show_queue("Only", 10)}))
    assert len(_running_order(loop)) > 40
