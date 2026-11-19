from rewind.library import select
from rewind.library.profile_v2 import read_channel


def channel(**kw):
    return read_channel({"number": 1, **kw}, "test")


def tng():
    """Star Trek: TNG, seasons 1987–1993, every regular episode available."""
    seasons = [{"number": n, "year": 1986 + n} for n in range(1, 8)]
    episodes = [{"season": n, "number": 1, "available": True, "special": False} for n in range(1, 8)]
    episodes.append({"season": 0, "number": 1, "available": True, "special": True})
    return {"key": "tng", "kind": "show", "name": "TNG", "genres": ["Science Fiction"], "subjects": [],
            "seasons": seasons, "episodes": episodes, "episodes_available": 7}


def kept_seasons(title, **ch_kw):
    ch = channel(**ch_kw)
    return {e["season"] for e in select.episodes_for(title, ch)}


def test_the_four_year_modes():
    # 1990-1999: seasons that began in range are 4-7 (1990-1993)
    assert kept_seasons(tng(), year_from=1990, year_to=1999, years_mode="exclusive") == {4, 5, 6, 7}
    assert kept_seasons(tng(), year_from=1990, year_to=1999, years_mode="inclusive") == {1, 2, 3, 4, 5, 6, 7}
    assert kept_seasons(tng(), year_from=1990, year_to=1999, years_mode="inclusive-pre") == {1, 2, 3, 4, 5, 6, 7}
    assert kept_seasons(tng(), year_from=1990, year_to=1999, years_mode="inclusive-post") == {4, 5, 6, 7}
    # 1987-1989 inclusive-post keeps the later seasons too
    assert kept_seasons(tng(), year_from=1987, year_to=1989, years_mode="inclusive-post") == {1, 2, 3, 4, 5, 6, 7}
    assert kept_seasons(tng(), year_from=1987, year_to=1989, years_mode="exclusive") == {1, 2, 3}


def test_qualifies_by_year():
    assert select.qualifies_by_year(tng(), [1990, 1999], "exclusive")          # has seasons in range
    assert not select.qualifies_by_year(tng(), [2000, 2005], "inclusive")      # none began then
    assert select.qualifies_by_year(tng(), None, None)                         # no range: always
    film = {"kind": "film", "year": 1964}
    assert select.qualifies_by_year(film, [1960, 1969], "exclusive")
    assert not select.qualifies_by_year(film, [1990, 1999], "exclusive")
    seg = {"kind": "segment", "year": None, "date": "1994-03-14"}
    assert select.qualifies_by_year(seg, [1990, 1995], "exclusive")


def test_a_soap_takes_only_its_in_range_episodes_whatever_the_mode():
    episodes = [{"season": 1, "number": y - 1989, "aired": f"{y}-06-01", "available": True, "special": False}
                for y in range(1985, 2001)]
    soap = {"key": "c", "kind": "show", "name": "Corrie", "genres": ["Soap"], "subjects": [],
            "seasons": [{"number": 1, "year": 1960}], "episodes": episodes, "episodes_available": len(episodes)}
    got = select.episodes_for(soap, channel(year_from=1990, year_to=1995, years_mode="inclusive"))
    years = sorted(select.year_of(e["aired"]) for e in got)
    assert years == [1990, 1991, 1992, 1993, 1994, 1995]   # only in-range, though inclusive would keep seasons


def test_specials_and_max_rating_drop_episodes():
    assert 0 not in kept_seasons(tng())                    # specials off by default
    assert 0 in kept_seasons(tng(), specials=True)
    strong = tng()
    strong["rating"] = "18"
    assert select.episodes_for(strong, channel(max_rating="15")) == []   # whole show over the cap
    strong["episodes"][0]["rating"] = "PG"                 # one episode under the cap
    assert [e["season"] for e in select.episodes_for(strong, channel(max_rating="15"))] == [1]


def test_min_rating_drops_weak_episodes():
    # min_rating is a floor, the mirror of max_rating's cap: a show below the floor is dropped whole, an episode
    # at or above the floor is kept. An unrated show is kept (the band is about known ratings). min == max keeps
    # only that exact rating.
    weak = tng()
    weak["rating"] = "U"
    assert select.episodes_for(weak, channel(min_rating="12")) == []   # whole show below the floor
    weak["episodes"][0]["rating"] = "15"               # one episode at/above the floor
    assert [e["season"] for e in select.episodes_for(weak, channel(min_rating="12"))] == [1]
    unrated = tng()
    assert len(select.episodes_for(unrated, channel(min_rating="12"))) == 7   # unrated kept under a floor
    # min == max: only that exact rating passes
    band = tng()
    for e in band["episodes"]:
        e["rating"] = {1: "PG", 2: "15", 3: "15"}.get(e["season"], "18")
    kept = {e["season"] for e in select.episodes_for(band, channel(min_rating="15", max_rating="15"))}
    assert kept == {2, 3}   # only the 15-rated seasons, PG below and 18 above both dropped


def test_only_available_episodes_come():
    show = tng()
    for e in show["episodes"]:
        e["available"] = e["season"] in (1, 2)
    assert kept_seasons(show) == {1, 2}
