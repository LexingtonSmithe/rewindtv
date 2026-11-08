"""The link request's shape and its offline checks (link-request design 3 and 4, task 7): every link form, each
kind's required fields, dates and years, genres, channel folding, and overrides."""
import pytest

from rewind.library.link_requests import LinkRequest, Listing, Spot, check, fold_channel, parse_link

LOOKUPS = {
    "title_kinds": ["show", "film", "segment", "event"],
    "genres": ["Comedy", "Stand-up", "Music", "Live Music", "Sport", "Football", "Boxing", "Motor Sport"],
    "first_shown_on_channels": ["BBC One", "BBC Two", "ITV", "Channel 4", "Channel 5", "CBBC", "Sky One", "Other"],
    "countries": ["GB", "IE", "US"],
    "ratings": ["U", "PG", "12", "15", "18"],
    "audiences": ["pre-school", "children", "teen", "family", "adult"],
    "formats": ["series", "serial", "one-off", "short"],
}
F1 = "f1-1994-full-race-replys"


# ---------- the link ----------

@pytest.mark.parametrize("text, want", [
    ("https://archive.org/details/holyfield-lewis-i", ("holyfield-lewis-i", None)),
    ("http://archive.org/details/holyfield-lewis-i/", ("holyfield-lewis-i", None)),
    ("https://www.archive.org/details/holyfield-lewis-i?tab=about#reviews", ("holyfield-lewis-i", None)),
    ("archive.org/details/holyfield-lewis-i", ("holyfield-lewis-i", None)),
    ("https://archive.org/metadata/holyfield-lewis-i", ("holyfield-lewis-i", None)),
    ("holyfield-lewis-i", ("holyfield-lewis-i", None)),
    ("  0708-1_202607  ", ("0708-1_202607", None)),
    (f"https://archive.org/download/{F1}/03%20Brazilian%20GP.mp4", (F1, "03 Brazilian GP.mp4")),
    (f"https://archive.org/download/{F1}/Races/03%20Brazilian%20GP.mp4", (F1, "Races/03 Brazilian GP.mp4")),
    (f"https://archive.org/details/{F1}/03%20Brazilian%20GP.mp4", (F1, "03 Brazilian GP.mp4")),
])
def test_every_link_form_gives_the_identifier_and_any_file(text, want):
    assert parse_link(text) == want


@pytest.mark.parametrize("text", ["https://www.youtube.com/watch?v=x", "https://archive.org/search?query=f1",
                                  "https://archive.org/details/", "https://notarchive.org/details/x", "", "a b",
                                  "https://ia800.us.archive.org/1/items/x/y.mp4"])
def test_a_link_that_isnt_to_an_archive_org_item_is_refused(text):
    with pytest.raises(ValueError, match="not an archive.org link"):
        parse_link(text)


# ---------- each kind's fields (design 4) ----------

def show(**f):
    base = dict(link="https://archive.org/details/up1", identifier="up1", file="a.mp4", kind="show",
                listing=Listing("tvmaze", 1), spot=Spot(season=1, episode=2))
    return LinkRequest(**{**base, **f})


def film(**f):
    base = dict(link="https://archive.org/details/up1", identifier="up1", file="a.mp4", kind="film",
                listing=Listing("tmdb-movie", 879))
    return LinkRequest(**{**base, **f})


def unlisted_event(**f):
    base = dict(link="https://archive.org/details/holyfield-lewis-i", identifier="holyfield-lewis-i", file="a.mp4",
                kind="event", title="Holyfield v Lewis", spot=Spot(who="Holyfield v Lewis I", date="1999-03-13"),
                labels={"genres": ["Boxing"], "first_shown_on": "Sky Box Office", "countries": ["GB"]})
    return LinkRequest(**{**base, **f})


def listed_event(**f):
    base = dict(link="https://archive.org/details/0708-1_202607", identifier="0708-1_202607", file="a.mp4",
                kind="event", listing=Listing("tmdb-movie", 24491))
    return LinkRequest(**{**base, **f})


def fields(problems):
    return sorted(p.field for p in problems)


@pytest.mark.parametrize("request_", [show(), film(), unlisted_event(), listed_event(),
                                      listed_event(spot=Spot(who="Live in Dublin", date="2002-02-10"))])
def test_a_complete_request_of_each_kind_passes(request_):
    assert check(request_, LOOKUPS) == []


def test_a_show_needs_its_tvmaze_listing_and_its_episode():
    # (with no listing, it's added by hand: its title and labels are needed instead, back-office R7.7)
    assert fields(check(show(listing=None), LOOKUPS)) == ["countries", "first_shown_on", "genres", "title", "year"]
    assert fields(check(show(listing=Listing("tmdb-movie", 3)), LOOKUPS)) == ["listing"]
    assert fields(check(show(spot=None), LOOKUPS)) == ["spot"]
    assert fields(check(show(spot=Spot(season=1)), LOOKUPS)) == ["spot"]
    assert fields(check(show(spot=Spot(season=1, episode=0)), LOOKUPS)) == ["spot"]
    assert check(show(spot=Spot(season=0, episode=3)), LOOKUPS) == []   # a special


def test_a_film_needs_its_tmdb_listing_and_names_no_episode():
    assert fields(check(film(listing=None), LOOKUPS)) == ["countries", "genres", "title", "year"]
    assert fields(check(film(listing=Listing("tvmaze", 3)), LOOKUPS)) == ["listing"]
    assert fields(check(film(spot=Spot(season=1, episode=1)), LOOKUPS)) == ["spot"]
    assert fields(check(film(labels={"format": "one-off"}), LOOKUPS)) == ["format"]


def test_an_unlisted_event_needs_its_title_who_date_genre_channel_and_countries():
    assert fields(check(unlisted_event(title=" "), LOOKUPS)) == ["title"]
    assert fields(check(unlisted_event(spot=None), LOOKUPS)) == ["date", "who"]
    assert fields(check(unlisted_event(spot=Spot(who="x", date="1999-03")), LOOKUPS)) == ["date"]
    assert fields(check(unlisted_event(spot=Spot(who="x", date="1999-02-30")), LOOKUPS)) == ["date"]
    assert fields(check(unlisted_event(spot=Spot(season=1, episode=1, who="x", date="1999-03-13")), LOOKUPS)) == [
        "spot"]
    assert fields(check(unlisted_event(labels={}), LOOKUPS)) == ["countries", "first_shown_on", "genres"]


def test_a_listed_event_takes_any_listing_and_its_episode_defaults():
    assert check(listed_event(listing=Listing("tvmaze", 5)), LOOKUPS) == []
    assert check(listed_event(listing=Listing("tmdb-tv", 5)), LOOKUPS) == []
    assert fields(check(listed_event(spot=Spot(date="10 Feb 2002")), LOOKUPS)) == ["date"]
    assert fields(check(listed_event(listing=Listing("imdb", 5)), LOOKUPS)) == ["listing"]


def test_segment_and_unknown_kinds_are_refused():
    assert fields(check(film(kind="segment"), LOOKUPS)) == ["kind"]
    assert fields(check(film(kind="concert"), LOOKUPS)) == ["kind"]


def test_the_link_must_be_to_the_item_and_file_asked_for():
    assert fields(check(show(link="https://youtube.com/x"), LOOKUPS)) == ["link"]
    assert fields(check(show(identifier="up2"), LOOKUPS)) == ["link"]
    assert fields(check(show(link="https://archive.org/download/up1/b.mp4"), LOOKUPS)) == ["file"]


# ---------- the labels ----------

def labelled(**labels):
    return check(unlisted_event(labels={"genres": ["Boxing"], "first_shown_on": "ITV", "countries": ["GB"], **labels}),
                 LOOKUPS)


@pytest.mark.parametrize("genres", [["Stand-up"], ["Live Music"], ["Football"], ["Comedy", "Stand-up"]])
def test_genres_from_the_table_pass(genres):
    assert labelled(genres=genres) == []


@pytest.mark.parametrize("genres", [["Wrestling Comedy"], [], "Boxing"])
def test_a_genre_not_in_the_table_or_none_is_refused(genres):
    assert fields(labelled(genres=genres)) == ["genres"]


@pytest.mark.parametrize("value, want", [("Sky Box Office", "Sky One"), ("BBC1", "BBC One"), ("Granada", "ITV"),
                                         ("ITV", "ITV"), ("Other", "Other"), ("Pay-per-view Planet", None)])
def test_channels_fold_into_the_closed_list(value, want):
    assert fold_channel(value) == want


def test_an_unknown_channel_is_refused_and_a_folded_one_passes():
    assert labelled(first_shown_on="Sky Box Office") == []
    assert fields(labelled(first_shown_on="Pay-per-view Planet")) == ["first_shown_on"]


def test_countries_rating_audience_format_animated_and_year_are_checked():
    assert labelled(countries=["ie"], rating="15", audience="adult", format="one-off", animated=False, year=1999) == []
    assert fields(labelled(countries=["FRA"])) == ["countries"]
    assert fields(labelled(countries=["FR"])) == ["countries"]          # a code, but not in the lookup
    assert fields(labelled(rating="R")) == ["rating"]
    assert fields(labelled(audience="grown-ups")) == ["audience"]
    assert fields(labelled(format="miniseries")) == ["format"]
    assert fields(labelled(animated="no")) == ["animated"]
    assert fields(labelled(year=1899)) == ["year"]
    assert fields(labelled(year=2031)) == ["year"]
    assert fields(labelled(year="1999")) == ["year"]
    assert fields(labelled(colour="red")) == ["colour"]


def test_a_value_a_migration_adds_to_a_lookup_is_accepted():
    more = {**LOOKUPS, "countries": LOOKUPS["countries"] + ["FR"]}
    assert check(unlisted_event(labels={"genres": ["Boxing"], "first_shown_on": "ITV", "countries": ["FR"]}), more) == []


def test_a_wikipedia_article_must_be_an_english_wikipedia_link():
    assert check(listed_event(wikipedia="https://en.wikipedia.org/wiki/Billy_Connolly"), LOOKUPS) == []
    assert fields(check(listed_event(wikipedia="https://fr.wikipedia.org/wiki/X"), LOOKUPS)) == ["wikipedia"]


# ---------- overrides (back-office R3.5a) ----------

def test_a_film_listing_overridden_to_an_event_passes():
    r = listed_event(overrides={"kind": {"worked_out": "film", "owner": "event"}})
    assert check(r, LOOKUPS) == []


def test_a_valid_label_override_passes_and_an_invalid_one_is_refused():
    ok = listed_event(labels={"rating": "15"}, overrides={"rating": {"worked_out": "PG", "owner": "15"}})
    assert check(ok, LOOKUPS) == []
    bad = listed_event(labels={"rating": "R"}, overrides={"rating": {"worked_out": "PG", "owner": "R"}})
    assert fields(check(bad, LOOKUPS)) == ["rating"]


def test_an_override_must_be_one_the_request_carries_and_must_change_something():
    assert fields(check(listed_event(overrides={"kind": {"worked_out": "film", "owner": "show"}}), LOOKUPS)) == ["kind"]
    assert fields(check(listed_event(labels={"rating": "15"},
                                     overrides={"rating": {"worked_out": "15", "owner": "15"}}), LOOKUPS)) == ["rating"]
    assert fields(check(listed_event(overrides={"link": {"worked_out": "a", "owner": "b"}}), LOOKUPS)) == ["link"]
    assert fields(check(listed_event(overrides={"rating": "15"}), LOOKUPS)) == ["rating"]


def test_a_kind_override_must_still_fit_the_listing():
    """A TMDB film listing can be an event, never a show: the kind override is checked as the request's kind."""
    r = listed_event(kind="show", spot=Spot(season=1, episode=1),
                     overrides={"kind": {"worked_out": "film", "owner": "show"}})
    assert fields(check(r, LOOKUPS)) == ["listing"]


def test_a_show_or_film_added_by_hand_needs_its_title_labels_and_year():
    """back-office R7.7: no listing, so the owner gives what a listing would; a film no channel (it was in cinemas)."""
    hand = {"genres": ["Comedy"], "first_shown_on": "BBC One", "countries": ["GB"], "year": 1974}
    assert check(show(listing=None, title="Crystal Tipps and Alistair", labels=hand), LOOKUPS) == []
    no_channel = {k: v for k, v in hand.items() if k != "first_shown_on"}
    assert check(film(listing=None, title="Nowhere Film", labels=no_channel), LOOKUPS) == []
    assert fields(check(show(listing=None, title="x", labels=no_channel), LOOKUPS)) == ["first_shown_on"]
    assert fields(check(show(listing=None, title="x", labels=hand, spot=None), LOOKUPS)) == ["spot"]
