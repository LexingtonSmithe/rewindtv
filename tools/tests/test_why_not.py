"""Why a channel turns a title away (back-office design 3, task 2): `select.why_not` gives the first failing filter as
a short phrase, in passes_filters' order, and agrees with passes_filters on every channel of every profile."""
import json

import pytest

from rewind.config import ROOT
from rewind.library import select
from rewind.library.profile_v2 import read as read_profile
from rewind.library.profiles import all_profile_ids

SHOW = {"key": "tvmaze:1", "kind": "show", "name": "Grandstand", "year": 1958, "genres": ["Sport"],
        "countries": ["GB"], "first_shown_on": "BBC One", "format": "series", "audience": "family",
        "animated": False, "completeness": 0.4, "renown": {"score": 60}, "episodes_available": 3,
        "seasons": [{"number": 1, "year": 1995}],
        "episodes": [{"season": 1, "number": 1, "aired": "1995-01-07", "available": True}]}
FILM = {"key": "tmdb-film:1", "kind": "film", "name": "Escape to Victory", "year": 1981, "genres": ["Action & Adventure"],
        "countries": ["US"], "audience": "family", "animated": False, "renown": {"score": 40}, "available": True}
EVENT = {"key": "event:1998-fifa-world-cup", "kind": "event", "name": "1998 FIFA World Cup", "year": 1998,
         "genres": ["Football"], "countries": ["GB"], "first_shown_on": "ITV", "format": "series",
         "audience": "family", "completeness": 1.0, "renown": {"score": 0}, "episodes_available": 1,
         "seasons": [{"number": 1, "year": 1998}],
         "episodes": [{"season": 1, "number": 1, "aired": "1998-06-30", "available": True}]}
CHILDRENS = {**SHOW, "key": "tvmaze:2", "name": "Byker Grove", "genres": ["Children's"], "audience": "children"}
OLD = {**SHOW, "key": "tvmaze:3", "name": "Z-Cars", "genres": ["Crime"], "seasons": [{"number": 1, "year": 1962}],
       "episodes": [{"season": 1, "number": 1, "aired": "1962-01-02", "available": True}]}

OPEN = {"exclude_genres": [], "genres": [], "countries": [], "first_shown_on": [], "format": [], "audience": [],
        "animated": None, "min_completeness": None, "min_renown": None, "years": None, "years_mode": None}


def ch(**f):
    return {**OPEN, **f}


@pytest.mark.parametrize("title, channel, why", [
    (SHOW, ch(), None),
    (SHOW, ch(exclude_genres=["Sport"]), "genre left out"),
    (SHOW, ch(genres=["Comedy"]), "genre"),
    (FILM, ch(countries=["GB"]), "country"),
    (EVENT, ch(first_shown_on=["BBC One"]), "first shown on"),
    (EVENT, ch(format=["one-off"]), "format"),
    (SHOW, ch(audience=["adult"]), "audience"),
    (SHOW, ch(animated=True), "not animated"),
    ({**SHOW, "animated": True}, ch(animated=False), "animated"),
    (SHOW, ch(min_completeness=0.9), "completeness under 0.9"),
    (FILM, ch(min_renown=50), "renown under 50"),
    (OLD, ch(years=(1990, 2005), years_mode="exclusive"), "years 1990–2005"),
    (FILM, ch(years=(1990, None), years_mode="exclusive"), "years from 1990"),
    (SHOW, ch(years=(None, 1980), years_mode="exclusive"), "years to 1980"),
])
def test_each_filter_says_why(title, channel, why):
    assert select.why_not(title, channel) == why


def test_the_first_failing_filter_is_the_one_given():
    assert select.why_not(SHOW, ch(genres=["Comedy"], audience=["adult"])) == "genre"


def test_a_film_is_never_turned_away_for_what_only_titles_with_episodes_carry():
    assert select.why_not(FILM, ch(first_shown_on=["BBC One"], format=["series"], min_completeness=0.9)) is None


def every_channel():
    for pid in all_profile_ids():
        path = ROOT / "catalogue" / "profiles" / f"{pid}_profile.json"
        for c in read_profile(pid, json.loads(path.read_text(encoding="utf-8")))["channels"]:
            yield pid, c


@pytest.mark.parametrize("title", [SHOW, FILM, EVENT, CHILDRENS, OLD], ids=lambda t: t["name"])
def test_why_not_and_passes_filters_agree_on_every_channel_of_every_profile(title):
    seen = 0
    for pid, c in every_channel():
        why = select.why_not(title, c)
        assert select.passes_filters(title, c) is (why is None), (pid, c["name"], why)
        assert why is None or isinstance(why, str) and why
        seen += 1
    assert seen > 5


@pytest.mark.parametrize("title, films, why", [
    (EVENT, "only", "films only"),
    (SHOW, "only", "films only"),
    (FILM, "only", None),
    (FILM, "no", "no films"),
    (EVENT, "no", None),
    (FILM, "yes", None),
    (EVENT, "yes", None),
])
def test_the_films_setting_is_checked_before_the_labels(title, films, why):
    """A films-only channel (preset 4's Family Films, no genre filter) passes every label filter, but the plan shows
    it nothing but films: the review must say so, not claim it would take an event."""
    assert select.why_not_shown(title, ch(films=films)) == why


def test_preset_4s_family_films_channel_wouldnt_take_an_event_but_would_a_film():
    family = next(c for pid, c in every_channel() if pid == "preset_4" and c["name"] == "Family Films")
    assert select.why_not_shown(EVENT, family) == "films only"
    assert select.why_not_shown(FILM, family) != "films only"


INCLUDES_ONLY = ch(exclude_genres=["All"], include=["Grandstand (1958)"], exclude=[])


def test_an_include_is_taken_whatever_the_labels_say():
    """Preset 3's Sci-Fi channel takes only its named includes: the review said no channel would take one."""
    assert select.why_not(SHOW, INCLUDES_ONLY) == "genre left out"
    assert select.why_not_shown(SHOW, INCLUDES_ONLY) is None
    assert select.why_not_shown(CHILDRENS, INCLUDES_ONLY) == "genre left out"


def test_an_exclude_rules_a_title_out_and_beats_an_include():
    assert select.why_not_shown(SHOW, ch(exclude=["Grandstand"], include=[])) == "left out by name"
    assert select.why_not_shown(SHOW, ch(exclude=["Grandstand"], include=["Grandstand"])) == "left out by name"


def test_an_include_still_keeps_to_the_films_setting():
    assert select.why_not_shown(FILM, ch(films="no", include=["Escape to Victory"])) == "no films"


def test_the_review_agrees_with_select_on_the_named_lists():
    for title in (SHOW, CHILDRENS, OLD):
        for channel in (INCLUDES_ONLY, ch(exclude=["Byker Grove"], include=["Z-Cars"])):
            assert (select.why_not_shown(title, channel) is None) == (title in select.select(channel, [title]))
