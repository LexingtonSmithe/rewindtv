"""An event is a title with episodes (link-request design 11, task 6): it passes select's filters (first shown on,
format and completeness included), its episodes are chosen by their own dates, and it reaches the plan, the layout,
the catalogue pages and a real profile's channels; the TVmaze-listing reports leave it out without falling over."""
import json

import pytest

from rewind.config import ROOT
from rewind.library import kinds, matches_report, missing_report, select, site_catalogue
from rewind.library.catalogue import titles as catalogue_titles
from rewind.library.copies import copies as build_copies
from rewind.library.layout import programme_names
from rewind.library.profile_v2 import read as read_profile
from rewind.library.steps.tag import completeness
from rewind.services import schedule
from rewind.store.archive import catalogue_files
from rewind.store.copies import placements

LABELS = {
    "genres": [{"name": "Sport", "role": "genre", "source": "hand-link"}],
    "rating": "U", "rating_source": "guess", "audience": "family", "audience_source": "guess",
    "first_shown_on": "ITV", "first_shown_on_source": "hand-link", "format": "series", "format_source": "guess",
    "countries": [{"name": "GB", "source": "hand-link"}], "dayparts": ["evening"], "seasonal": [],
}
MATCHES = [("Argentina v England (round of 16)", "1998-06-30"), ("England v Tunisia (group G)", "1998-06-15")]
KEY = "event:1998-fifa-world-cup"


def profile(pid):
    path = ROOT / "catalogue" / "profiles" / f"{pid}_profile.json"
    return read_profile(pid, json.loads(path.read_text(encoding="utf-8")))


def channel(pid, name):
    return next(c for c in profile(pid)["channels"] if c["name"] == name)


def world_cup(f2, labels=LABELS):
    """A stored event with two matches, each with a playable copy placed by hand-link."""
    from rewind.store import titles
    titles.save({"key": KEY, "kind": "event", "name": "1998 FIFA World Cup", "year": 1998, "summary": "Football",
                 "stamps": {"resolve": "1", "tag": "1"}, "labels": labels, "origin": "requested",
                 "requested_via": "link", "episodes": [{"title": who, "aired": aired} for who, aired in MATCHES]})
    for n, ident in ((1, "england-v-tunisia-1998"), (2, "argentina-v-england-1998")):
        f2.place(KEY, f2.file(ident, f"{ident}.mp4", duration=6300.0, item={"year": 1998}), 1, n, how="hand-link")


def loaded():
    items = catalogue_files()
    titles = catalogue_titles(completeness=completeness)
    copies = build_copies(placements(), {t.get("key", t["id"]): t for t in items})
    return items, titles, copies


def event_title(**fields):
    t = {"key": KEY, "kind": "event", "name": "1998 FIFA World Cup", "year": 1998, "genres": ["Sport"],
         "first_shown_on": "ITV", "format": "series", "countries": ["GB"], "audience": "family", "completeness": 1.0,
         "episodes_available": 2, "renown": {"score": 0},
         "seasons": [{"number": 1, "year": 1966}],
         "episodes": [{"season": 1, "number": 1, "title": "England v West Germany (final)", "aired": "1966-07-30",
                       "available": True},
                      {"season": 1, "number": 2, "title": "Argentina v England", "aired": "1998-06-30",
                       "available": True},
                      {"season": 1, "number": 3, "title": "Brazil v Germany (final)", "aired": "2002-06-30",
                       "available": True}]}
    t.update(fields)
    return t


def test_show_and_event_have_episodes_and_nothing_else_does():
    assert [k for k in ("show", "film", "segment", "event") if kinds.episodic(k)] == ["show", "event"]


# ---------- select ----------

def ch(**fields):
    base = channel("preset_1", "Sport, Motors & Games")
    return {**base, **fields}


def test_an_event_passes_the_sport_channel_and_first_shown_on_rules_it_out_elsewhere():
    assert select.passes_filters(event_title(), ch())
    uk4 = ch(first_shown_on=["BBC One", "BBC Two", "ITV", "Channel 4"])
    assert select.passes_filters(event_title(), uk4)
    assert not select.passes_filters(event_title(first_shown_on="Other"), uk4)    # applied to events (R2b.7)
    assert not select.passes_filters(event_title(format="one-off"), ch(format=["series"]))
    assert not select.passes_filters(event_title(completeness=0.5), ch(min_completeness=0.9))
    assert select.watchable(event_title()) and not select.watchable(event_title(episodes_available=0))


def test_an_event_is_in_a_channels_years_by_its_episodes_dates_not_its_one_season():
    """World Cup classics: one season, 1966 to 2002. A 1990-2005 channel takes it (a match in range) and only the
    matches in range when exclusive; inclusive-pre the 1966 final too."""
    t = event_title()
    assert select.qualifies_by_year(t, (1990, 2005), "exclusive")
    assert not select.qualifies_by_year(t, (1970, 1980), "inclusive")
    pick = lambda mode: [e["number"] for e in select.episodes_for(t, ch(years=(1990, 2000), years_mode=mode))]  # noqa: E731
    assert pick("exclusive") == [2]
    assert pick("inclusive-pre") == [1, 2]
    assert pick("inclusive-post") == [2, 3]
    assert pick("inclusive") == [1, 2, 3]


def test_an_undated_episode_takes_the_events_year():
    t = event_title(year=1998, episodes=[{"season": 1, "number": 1, "title": "x", "aired": None, "available": True}])
    assert select.qualifies_by_year(t, (1990, 2005), "exclusive")
    assert [e["number"] for e in select.episodes_for(t, ch(years=(1990, 2005), years_mode="exclusive"))] == [1]


def test_a_tape_naming_an_event_names_a_programme():
    assert "1998 fifa world cup" in programme_names([event_title(), {"kind": "film", "name": "Hook"}])


# ---------- from the store: the catalogue reads, plan, layout, the site, the reports ----------

def test_the_catalogue_reads_an_event_with_its_labels_seasons_and_measures(f2):
    world_cup(f2)
    t = next(t for t in loaded()[1] if t["key"] == KEY)
    assert (t["kind"], t["first_shown_on"], t["format"], t["genres"]) == ("event", "ITV", "series", ["Sport"])
    assert [s["number"] for s in t["seasons"]] == [1]
    assert (t["episodes_listed"], t["episodes_available"], t["completeness"]) == (2, 2, 1.0)
    assert [e["available"] for e in t["episodes"]] == [True, True]


def test_an_event_reaches_preset_1s_sport_channel_through_the_plan_and_the_layout(f2):
    world_cup(f2)
    items, titles, copies = loaded()
    sport = channel("preset_1", "Sport, Motors & Games")
    assert [t["key"] for t in select.select(sport, titles)] == [KEY]
    from rewind.library import plan
    built = plan.build_plan({"items": items, "updated": None}, sport, titles=titles, copies=copies)
    assert [e["file"] for e in built["queues"]["1998 FIFA World Cup"]] == ["england-v-tunisia-1998.mp4",
                                                                           "argentina-v-england-1998.mp4"]
    laid = schedule.schedule({"items": items, "updated": None}, sport, titles=titles, copies=copies)
    assert any("1998 FIFA World Cup" in json.dumps(entry) for entry in laid["listing"])
    # The matches' uploads have no title or chapters of their own: the guide still names them after the event
    written = json.loads((schedule.profile_folder("preset_1") / "preset_1_schedule_1.json").read_text(encoding="utf-8"))
    matches = [m for m in written["media"] if m["id"] != "closedown" and not m.get("break")]
    assert matches and all(c["title"] == "1998 FIFA World Cup" for m in matches for c in m["chapters"])


@pytest.mark.parametrize("name, takes", [("ITV", True), ("BBC One", False), ("CBBC", False)])
def test_classic_takes_an_itv_event_on_its_itv_channel_only(f2, name, takes):
    world_cup(f2)
    titles = loaded()[1]
    classic = next(c for c in profile("preset_0")["channels"] if name.lower() in c["name"].lower())
    assert (KEY in [t["key"] for t in select.select(classic, titles)]) is takes


def test_the_catalogue_pages_give_an_event_its_episode_groups(f2):
    world_cup(f2)
    _, titles, copies = loaded()
    t = next(t for t in titles if t["key"] == KEY)
    found = copies.get(KEY, {})
    entry = site_catalogue.index_entry(t, found)
    assert (entry["type"], entry["completeness"], entry["playable"], entry["unplaced"]) == ("event", 100, True, 0)
    page = site_catalogue.title_page(t, found, {})
    assert [(g["label"], g["available"], g["total"]) for g in page["groups"]] == [("Series 1", 2, 2)]


def test_the_listing_reports_leave_an_event_out_and_still_write(f2, tmp_path):
    """The missing and matches reports are about TV series with a listing (and feed `request --source recheck`, a
    search by name): an event's episodes are made from its own copies, so it's never missing anything there."""
    world_cup(f2)
    # the missing report measures shows on TVmaze: a catalogue always has some
    f2.show(labels=LABELS, stamps={"resolve": "1", "tag": "1", "renown": None})
    items, titles, _ = loaded()
    assert "1998 FIFA World Cup" not in missing_report.names(titles)
    missing_report.write_report(titles, tmp_path / "missing.md")
    assert "1998 FIFA World Cup" not in (tmp_path / "missing.md").read_text(encoding="utf-8")
    matches_report.write_report({i.get("key", i["id"]): i for i in items}, titles, placements(),
                                tmp_path / "matches.md")
    assert "1998 FIFA World Cup" not in (tmp_path / "matches.md").read_text(encoding="utf-8")
