"""Saving one request by link (link-request design 9, task 13), on the test database with the network stubbed: an
unlisted match makes its title, episode and copy; a second upload of it adds a copy, not an episode; a stand-up
special is saved as an event; a show episode and a film by id; a repeat changes nothing; every refusal writes nothing;
provenance set on a new title and left alone on a held one; the request kept with its overrides; and it never reaches
for retire, request, schedule or site."""
import ast
import inspect
import json
from pathlib import Path

import pytest

from rewind.library import link_titles
from rewind.library.link_requests import LinkRequest, Listing, Spot
from rewind.library.steps import find_links, link_check, resolve, tag
from rewind.library.steps.find_links import Divert
from rewind.services import link_request
from rewind.services.link_request import Saved, save_one
from rewind.store import archive, connect, copies, owner_requests, title_values, titles

DATA = Path(__file__).parent.parent / "data"
ITEMS = json.loads((DATA / "archive_link_events.json").read_text(encoding="utf-8"))
SHOWS = json.loads((DATA / "tvmaze_shows.json").read_text(encoding="utf-8"))
MOVIES = json.loads((DATA / "tmdb_link_events.json").read_text(encoding="utf-8"))["movies"]
FILM = {"id": 879, "title": "Hook", "release_date": "1991-12-11", "genres": ["Adventure", "Family"],
        "origin_country": ["US"], "ratings": {"GB": "U"}, "keywords": [], "vote_count": 5000, "runtime": 142,
        "overview": "Peter Pan grows up."}
BARE_FILM = {**FILM, "id": 880, "title": "Nowhere Film", "genres": [], "origin_country": []}
ONE_VIDEO = lambda name, **md: {"metadata": {"title": name, "mediatype": "movies", **md},  # noqa: E731
                                "files": [{"name": f"{name}.mp4", "source": "original", "length": "1800"}]}
LOOKUPS = {"title_kinds": ["show", "film", "segment", "event"],
           "first_shown_on_channels": ["BBC One", "BBC Two", "ITV", "Channel 4", "Channel 5", "Sky One", "Other"],
           "countries": ["GB", "US"], "ratings": ["U", "PG", "12", "15", "18"],
           "audiences": ["pre-school", "children", "teen", "family", "adult"],
           "formats": ["series", "serial", "one-off", "short"]}
ENGLAND_ARGENTINA = "england-vs-argentina-fifa-world-cup-1998-full-match-itv-central"
CLASSICS = "11-world-cup-classics-s-1.-e-11-england-vs-argentina-1998"
F1 = "f1-1994-full-race-replys-grand-prix-highlights-and-reviews"


@pytest.fixture
def web(f2, monkeypatch):
    """archive.org, TVmaze, TMDB and Wikipedia answered from the saved fixtures; every link plays."""
    items = {**ITEMS, "red-dwarf-s01e02": ONE_VIDEO("red-dwarf-s01e02", language="eng"),
             "hook-1991": ONE_VIDEO("hook-1991"), "nowhere-film": ONE_VIDEO("nowhere-film"),
             "das-boot-tv": ONE_VIDEO("das-boot-tv", language="ger")}
    monkeypatch.setattr(link_request, "item", lambda i: find_links.item(i, fetch=lambda x: items.get(
        x, {"metadata": {}, "files": []})))
    probes = {}   # file name -> what the probe says ("ok" unless set): the real check's rules, without the network
    real_check = link_check.check
    monkeypatch.setattr(link_check, "check", lambda f, at: real_check(
        f, at, probe=lambda identifier, file_name: probes.get(file_name, "ok")))
    show = lambda i, refresh=False: SHOWS.get(str(i))  # noqa: E731
    for module in (resolve, link_titles, tag):
        monkeypatch.setattr(module, "tvmaze_show", show)
    monkeypatch.setattr(resolve, "tvmaze_search", lambda name, refresh=False: [])
    monkeypatch.setattr(resolve, "choose_tmdb", lambda *a, **k: None)
    movies = {**MOVIES, "879": FILM, "880": BARE_FILM}
    for module in (link_titles, tag):
        monkeypatch.setattr(module, "tmdb_movie", lambda i: movies.get(str(i)))
    monkeypatch.setattr(tag, "details", lambda t: movies.get(str(t["tmdb"])) if t["kind"] == "film" else None)
    monkeypatch.setattr(link_titles, "wikipedia", lambda *a, **k: None)
    return probes


def req(identifier, file=None, **f):
    link = f"https://archive.org/details/{identifier}" + (f"/{file}" if file else "")
    return LinkRequest(link=link, identifier=identifier, file=file, **f)


MATCH = dict(kind="event", title="1998 FIFA World Cup", spot=Spot(who="Argentina v England (round of 16)",
                                                                 date="1998-06-30"),
             labels={"genres": ["Football"], "first_shown_on": "Central", "countries": ["gb"]})


def save(request):
    return save_one(request, LOOKUPS)


def rows():
    conn = connect.connection()
    return {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            for t in ("titles", "episodes", "copies", "media_files", "archive_items", "owner_requests")}


def test_an_unlisted_match_makes_its_title_episode_and_copy(web):
    got = save(req(ENGLAND_ARGENTINA, **MATCH))
    assert got == Saved("event:1998-fifa-world-cup", (1, 1), got.copy_id, "added")
    t = titles.title("event:1998-fifa-world-cup")
    assert (t["kind"], t["origin"], t["requested_via"]) == ("event", "requested", "link")
    assert [(e["season_number"], e["episode_number"], e["title"]) for e in t["episodes"]] == [
        (1, 1, "Argentina v England (round of 16)")]
    assert t["labels"]["first_shown_on"] == "ITV"   # Central, folded
    [copy] = copies.of_title(t["key"])
    assert (copy["how"], copy["file_key"], copy["episode_number"]) == ("hand-link", (ENGLAND_ARGENTINA, ITEMS[
        ENGLAND_ARGENTINA]["files"][0]["name"]), 1)
    f = archive.files([copy["file_key"]])[copy["file_key"]]
    assert (f["playable"], f["loudness_check"]) == (True, False)
    [kept] = owner_requests.of_title(t["key"])
    assert kept["outcome"] == "added" and kept["request"]["labels"] == {"genres": ["Football"],
                                                                        "first_shown_on": "ITV", "countries": ["GB"]}


def test_an_events_file_is_named_by_the_event_and_who_played(web):
    # The channel's cards and the guide read the file's chapter: the event as the owner named it, who played as its
    # episode (an upload added by link once had neither, and showed as a blank).
    got = save(req(ENGLAND_ARGENTINA, **MATCH))
    [copy] = copies.of_title(got.title_key)
    f = archive.files([copy["file_key"]])[copy["file_key"]]
    assert f["title"] == "1998 FIFA World Cup"
    assert f["chapters"] == [{"at": 0, "title": "1998 FIFA World Cup", "episode": "Argentina v England (round of 16)"}]


def test_a_film_by_link_is_named_but_takes_no_chapter():
    # a film's parts are named by the schedule ("Film: Hook (1991)")
    assert link_request.file_names({"name": "Hook", "kind": "film"}, None) == ("Hook", [])
    assert link_request.file_names({"name": "Crystal Tipps", "kind": "show"}, None) == (
        "Crystal Tipps", [{"at": 0, "title": "Crystal Tipps"}])


def test_a_second_upload_of_the_same_match_adds_a_copy_not_an_episode(web):
    save(req(ENGLAND_ARGENTINA, **MATCH))
    got = save(req(CLASSICS, **{**MATCH, "spot": Spot(who="argentina v england (Round of 16)", date="1998-06-30")}))
    assert got.outcome == "added" and got.spot == (1, 1)
    assert len(titles.title("event:1998-fifa-world-cup")["episodes"]) == 1
    assert len(copies.of_title("event:1998-fifa-world-cup")) == 2


def test_an_earlier_match_renumbers_and_the_copies_follow(web):
    first = save(req(ENGLAND_ARGENTINA, **MATCH))
    later = save(req(CLASSICS, **{**MATCH, "spot": Spot(who="England v Tunisia (group G)", date="1998-06-15")}))
    assert later.spot == (1, 1)
    held = {c["id"]: c["episode_number"] for c in copies.of_title("event:1998-fifa-world-cup")}
    assert held[first.copy_id] == 2


def test_a_stand_up_special_is_saved_as_an_event_and_the_override_kept(web):
    got = save(req("0708-1_202607", kind="event", listing=Listing("tmdb-movie", 24491),
                   labels={"first_shown_on": "Channel 4"},
                   overrides={"kind": {"worked_out": "film", "owner": "event"}}))
    assert got.outcome == "added" and got.title_key.startswith("event:billy-connolly")
    t = titles.title(got.title_key)
    assert (t["kind"], t["tmdb_movie_id"], t["labels"]["format"]) == ("event", 24491, "one-off")
    [kept] = owner_requests.of_title(got.title_key)
    assert kept["request"]["overrides"] == {"kind": {"worked_out": "film", "owner": "event"}}


def test_a_show_episode_by_its_tvmaze_listing(web):
    got = save(req("red-dwarf-s01e02", kind="show", listing=Listing("tvmaze", 368), spot=Spot(season=1, episode=2)))
    assert got == Saved("tvmaze:368", (1, 2), got.copy_id, "added")
    [copy] = copies.of_title("tvmaze:368")
    assert (copy["season_number"], copy["episode_number"], copy["how"]) == (1, 2, "hand-link")


def test_a_film_by_its_tmdb_id(web):
    got = save(req("hook-1991", kind="film", listing=Listing("tmdb-movie", 879)))
    assert got == Saved("tmdb-film:879", (None, None), got.copy_id, "added")
    assert titles.title("tmdb-film:879")["origin"] == "requested"


def test_a_repeat_changes_nothing(web):
    first = save(req(ENGLAND_ARGENTINA, **MATCH))
    before = {k: v for k, v in rows().items() if k != "owner_requests"}
    again = save(req(ENGLAND_ARGENTINA, **MATCH))
    assert again == Saved(first.title_key, first.spot, first.copy_id, "held")
    assert {k: v for k, v in rows().items() if k != "owner_requests"} == before
    assert [r["outcome"] for r in owner_requests.of_title(first.title_key)] == ["added", "held"]


def test_a_held_title_keeps_its_provenance(web, f2):
    f2.show(key="tvmaze:368", name="Red Dwarf", episodes=((1, 1), (1, 2)), origin="discovered")
    save(req("red-dwarf-s01e02", kind="show", listing=Listing("tvmaze", 368), spot=Spot(season=1, episode=2)))
    t = titles.title("tvmaze:368")
    assert t["origin"] == "discovered" and t["requested_via"] is None


@pytest.mark.parametrize("request_, why", [
    (req("https://www.youtube.com/x", kind="film", listing=Listing("tmdb-movie", 879)), "link"),
    (req(ENGLAND_ARGENTINA, **{**MATCH, "spot": Spot(who="x", date="1998-06")}), "date"),
    (req(ENGLAND_ARGENTINA, **{**MATCH, "labels": {**MATCH["labels"], "first_shown_on": "Pay-per-view Planet"}}),
     "first_shown_on"),
    (req(F1, kind="film", listing=Listing("tmdb-movie", 879)), "link the file"),
    (req(F1, "S1994E99 - nowhere.mp4", kind="film", listing=Listing("tmdb-movie", 879)), "no file"),
    (req("hook-1991", kind="film", listing=Listing("tmdb-movie", 879)), "doesn't play"),
    (req("das-boot-tv", kind="film", listing=Listing("tmdb-movie", 879)), "in German"),
    (req("nowhere-film", kind="film", listing=Listing("tmdb-movie", 880)), "missing for the schedule"),
])
def test_each_refusal_writes_nothing(web, request_, why):
    if why == "doesn't play":
        web["hook-1991.mp4"] = "gone"
    before = rows()
    got = save(request_)
    assert isinstance(got, Divert) and why in got.reason, got
    assert rows() == before


def test_an_unlisted_events_values_are_written_as_hand_link_with_their_request(web):
    """Title-values R4.1: the owner's own values for an unlisted title are `hand-link`, naming the request."""
    got = save(req(ENGLAND_ARGENTINA, **MATCH))
    [kept] = owner_requests.of_title(got.title_key)
    values = title_values.details_of(got.title_key)
    assert set(values) == set(MATCH["labels"]) - {"year"}
    assert {(v["source"], v["request_id"]) for v in values.values()} == {("hand-link", kept["id"])}


def test_a_refused_save_writes_no_values(web):
    save(req("nowhere-film", kind="film", listing=Listing("tmdb-movie", 880), labels={"rating": "15"}))
    assert title_values.all_values() == {}


def test_a_link_check_that_cant_tell_refuses_and_says_try_again(web):
    web["hook-1991.mp4"] = "failed"
    got = save(req("hook-1991", kind="film", listing=Listing("tmdb-movie", 879)))
    assert isinstance(got, Divert) and "try again later" in got.reason


def test_it_never_reaches_for_retire_request_schedule_or_site():
    tree = ast.parse(inspect.getsource(link_request))
    imported = {(n.module or "") + ":" + a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)
                for a in n.names}
    assert not [i for i in imported if any(w in i for w in ("retire", "schedule", "site", "services"))
                or i.endswith(":request")], imported


# ---------- added by hand: an unlisted show or film (back-office R7.7, design 11.3) ----------

HAND = {"genres": ["Comedy"], "first_shown_on": "BBC One", "countries": ["GB"], "year": 1974}


def test_an_unlisted_show_episode_is_saved_with_its_link_and_a_second_adds_an_episode(web):
    got = save(req("red-dwarf-s01e02", kind="show", title="Crystal Tipps and Alistair",
                   spot=Spot(season=1, episode=3), labels=HAND))
    assert got == Saved("name:crystal tipps and alistair", (1, 3), got.copy_id, "added")
    t = titles.title(got.title_key)
    assert (t["kind"], t["tvmaze_id"], t["matched"], t["year"], t["origin"]) == ("show", None, "none", 1974,
                                                                                 "requested")
    assert [(e["season_number"], e["episode_number"]) for e in t["episodes"]] == [(1, 3)]
    assert t["labels"]["first_shown_on"] == "BBC One" and [g["name"] for g in t["labels"]["genres"]] == ["Comedy"]
    again = save(req("hook-1991", kind="show", title="Crystal Tipps and Alistair", spot=Spot(season=1, episode=4),
                     labels=HAND))
    assert again.spot == (1, 4)
    assert [(e["season_number"], e["episode_number"]) for e in titles.title(got.title_key)["episodes"]] == [(1, 3),
                                                                                                         (1, 4)]
    assert len(copies.of_title(got.title_key)) == 2


def test_an_unlisted_film_is_saved_with_its_link(web):
    labels = {k: v for k, v in HAND.items() if k != "first_shown_on"}
    got = save(req("hook-1991", kind="film", title="Nowhere Film", labels={**labels, "year": 1999}))
    assert got == Saved("film:nowhere-film-1999", (None, None), got.copy_id, "added")
    t = titles.title(got.title_key)
    assert (t["kind"], t["tmdb_id"], t["year"]) == ("film", None, 1999)


@pytest.mark.parametrize("request_, why", [
    (req("hook-1991", kind="show", spot=Spot(season=1, episode=3), labels=HAND), "title"),
    (req("hook-1991", kind="show", title="x", labels=HAND), "spot"),
    (req("hook-1991", kind="film", title="x", labels={"genres": ["Comedy"], "countries": ["GB"]}), "year"),
])
def test_an_unlisted_show_or_film_without_its_title_episode_or_year_writes_nothing(web, request_, why):
    before = rows()
    got = save(request_)
    assert isinstance(got, Divert) and why in got.reason
    assert rows() == before
