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
    from rewind.library.steps.tag import completeness
    from rewind.services import schedule
    from rewind.store import bridge, connect
    from rewind.store import copies as store_copies

    f2.show(episodes=[(1, 1)])
    keep = f2.place("tvmaze:1", f2.file("a", "a.mp4"), 1, 1, checks=())
    spare = f2.place("tvmaze:1", f2.file("b", "a.mp4"), 1, 1, checks=())
    with connect.transaction() as conn:
        store_copies.displace_extras(conn, keep, [spare])

    monkeypatch.setattr(schedule, "SCHEDULES", tmp_path / "schedules")
    items = bridge.legacy_items()
    titles = bridge.legacy_titles(completeness=completeness)
    cat = {"items": items, "updated": None}
    copies = build_copies(bridge.legacy_matches(), {t.get("key", t["id"]): t for t in items})
    settings = {"max_share": 0.06, "max_per_day": 4, "repeat_gap": 3, "min_film_gap": 6, "max_loop_days": 365}
    folder = schedule.profile_folder("preset_0")
    schedule.schedule_profile(cat, folder, [], 1997, None, {}, None, 0, items, titles, copies, settings)

    import json
    stats = json.loads((folder / "preset_0_stats.json").read_text(encoding="utf-8"))
    assert stats["episodes"] == 1 and stats["programmes"] == 1   # only the live copy's file is an item


def test_schedule_writes_a_build_stamp_that_changes_on_a_rebuild(f2, tmp_path, monkeypatch):
    """The stats file carries a `built` stamp (R6), distinct from `updated`; rebuilding writes a newer one, which
    the web client reads to wipe a preset's stale favourites."""
    import json

    from rewind.library.steps.tag import completeness
    from rewind.services import schedule
    from rewind.store import bridge

    f2.show(episodes=[(1, 1)])
    f2.place("tvmaze:1", f2.file("a", "a.mp4"), 1, 1, checks=())

    monkeypatch.setattr(schedule, "SCHEDULES", tmp_path / "schedules")
    items = bridge.legacy_items()
    titles = bridge.legacy_titles(completeness=completeness)
    cat = {"items": items, "updated": "2026-01-01"}
    copies = build_copies(bridge.legacy_matches(), {t.get("key", t["id"]): t for t in items})
    settings = {"max_share": 0.06, "max_per_day": 4, "repeat_gap": 3, "min_film_gap": 6, "max_loop_days": 365}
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


def test_listings_merge_the_same_film_across_channels(tmp_path):
    import json

    from rewind.services.schedule import write_listings
    film = {"key": "Film: Rio Lobo (1970)", "name": "Rio Lobo", "kind": "film", "year": 1970, "episodes": 1}
    show = {"key": "Sharpe", "name": "Sharpe", "kind": "show", "year": 1993, "episodes": 14}
    write_listings(tmp_path / "listings.json", {3: [{**film, "channels": [3]}, {**show, "channels": [3]}],
                                                4: [{**film, "channels": [4]}]})
    out = json.loads((tmp_path / "listings.json").read_text(encoding="utf-8"))
    assert [(e["name"], e["channels"]) for e in out["entries"]] == [("Rio Lobo", [3, 4]), ("Sharpe", [3])]
