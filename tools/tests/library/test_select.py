from rewind.library.profile_v2 import read_channel
from rewind.library.select import select


def channel(**kw):
    return read_channel({"number": 1, **kw}, "test")


def show(name, **kw):
    t = {"key": f"show:{name}", "kind": "show", "name": name, "genres": [], "subjects": [], "episodes_available": 3}
    t.update(kw)
    return t


GRANDSTAND = show("Grandstand", genres=["Sport"])
BOXING = show("Fight Night", genres=["Boxing"])
QUESTION_OF_SPORT = show("A Question of Sport", genres=["Quiz"], subjects=["Sport"])
RED_DWARF = show("Red Dwarf", genres=["Sitcom", "Science Fiction"], countries=["GB"],
                 first_shown_on="BBC Two", completeness=0.15, renown={"score": 60})
ONLY_FOOLS = show("Only Fools and Horses", genres=["Sitcom"], countries=["GB"], first_shown_on="BBC One")
SIMPSONS = show("The Simpsons", genres=["Sitcom"], animated=True, countries=["US"], first_shown_on="Sky One")
ALL = [GRANDSTAND, BOXING, QUESTION_OF_SPORT, RED_DWARF, ONLY_FOOLS, SIMPSONS]


def names(titles):
    return sorted(t["name"] for t in titles)


def test_a_genre_takes_everything_under_it():
    assert names(select(channel(genres=["Sport"]), ALL)) == ["Fight Night", "Grandstand"]
    assert names(select(channel(genres=["Boxing"]), ALL)) == ["Fight Night"]
    assert names(select(channel(genres=["Comedy"]), ALL)) == ["Only Fools and Horses", "Red Dwarf", "The Simpsons"]


def test_a_subject_is_not_the_genre():
    assert "A Question of Sport" not in names(select(channel(genres=["Sport"]), ALL))
    assert names(select(channel(genres=["Quiz: Sport"]), ALL)) == ["A Question of Sport"]


def test_exclude_genres_wins():
    assert "Red Dwarf" not in names(select(channel(genres=["Comedy"], exclude_genres=["Sci-Fi & Fantasy"]), ALL))
    assert "Only Fools and Horses" in names(select(channel(genres=["Comedy"], exclude_genres=["Sci-Fi & Fantasy"]), ALL))
    # excluding Sport keeps A Question of Sport (Sport is only its subject)
    assert names(select(channel(genres=["Quiz"], exclude_genres=["Sport"]), ALL)) == ["A Question of Sport"]
    assert names(select(channel(genres=["Quiz"], exclude_genres=["Quiz: Sport"]), ALL)) == []


def test_label_filters():
    assert names(select(channel(countries=["US"]), ALL)) == ["The Simpsons"]
    assert names(select(channel(first_shown_on=["BBC One", "BBC Two"]), ALL)) == ["Only Fools and Horses", "Red Dwarf"]
    assert names(select(channel(animated=True), ALL)) == ["The Simpsons"]
    assert "The Simpsons" not in names(select(channel(animated=False), ALL))


def test_minimum_completeness_and_renown():
    popular = show("Popular", genres=["Sitcom"], completeness=0.9, renown={"score": 80})
    low = show("Obscure", genres=["Sitcom"], completeness=0.02, renown={"score": 5})
    pool = [popular, low]
    assert names(select(channel(min_completeness=0.1), pool)) == ["Popular"]
    assert names(select(channel(min_renown=50), pool)) == ["Popular"]   # min_renown is the 0–100 score


def test_no_filters_takes_everything_watchable():
    # An empty genres list is "no genre constraint": with no filter set at all, every watchable title passes.
    # Intent to take nothing-by-filter is declared with exclude_genres=["All"], never inferred from an empty list.
    assert len(select(channel(), ALL)) == len(ALL)


def test_exclude_genres_all_makes_an_includes_only_channel():
    # exclude_genres=["All"] rules every title out by filter, so only the named includes come through — an
    # explicit includes-only channel. The rest of the catalogue never leaks in.
    assert names(select(channel(exclude_genres=["All"], include=["Red Dwarf", "The Simpsons"]), ALL)) == [
        "Red Dwarf", "The Simpsons"]
    # with no includes, exclude_genres=["All"] selects nothing
    assert select(channel(exclude_genres=["All"]), ALL) == []


def test_exclude_genres_all_with_a_year_window_still_only_includes():
    # Brother's Corner: a year window plus exclude_genres=["All"] and an include list. "All" excludes every title
    # by filter, so the year window can pull nothing in; the includes come regardless of the year.
    in_window = show("In Window", genres=["Sport"], seasons=[{"number": 1, "year": 2000}])
    out_window = show("Out Of Window", genres=["Sport"], seasons=[{"number": 1, "year": 1970}])
    pool = [in_window, out_window]
    picked = names(select(channel(exclude_genres=["All"], year_from=1992, year_to=2005,
                                  include=["Out Of Window"]), pool))
    assert picked == ["Out Of Window"]   # only the include; the year-window title is excluded by "All"


def test_an_include_outside_the_year_window_is_still_returned():
    # Includes bring back all requested titles regardless of year: an include outside the channel's year window
    # comes anyway (included is never gated by passes_filters).
    old = show("Old Show", genres=["Sport"], seasons=[{"number": 1, "year": 1970}])
    picked = names(select(channel(exclude_genres=["All"], year_from=1992, year_to=2005,
                                  include=["Old Show"]), [old]))
    assert picked == ["Old Show"]


def test_a_filter_driven_channel_without_all_is_unchanged():
    # A normal filter-driven channel (genres or first_shown_on set, no "All") selects by its filters as before.
    assert names(select(channel(genres=["Comedy"]), ALL)) == ["Only Fools and Horses", "Red Dwarf", "The Simpsons"]
    # empty genres but a first_shown_on (or year) filter stays filter-driven: the Classic/kids regression guard
    assert names(select(channel(first_shown_on=["BBC One", "BBC Two"]), ALL)) == ["Only Fools and Horses", "Red Dwarf"]
    classic = show("Classic Show", genres=[], first_shown_on="BBC One",
                   seasons=[{"number": 1, "year": 1985}])
    assert names(select(channel(year_from=1980, year_to=1990), [classic])) == ["Classic Show"]


def test_includes_always_add_on_top_of_a_filter_driven_channel():
    # include adds its named titles over the filter result, for a filter-driven channel.
    picked = names(select(channel(genres=["Comedy"], include=["Grandstand"]), ALL))
    assert "Grandstand" in picked          # added by include though it's Sport
    assert "Only Fools and Horses" in picked   # still taken by the genre filter


def test_excludes_then_includes_by_name():
    assert "Red Dwarf" not in names(select(channel(genres=["Comedy"], exclude=["Red Dwarf"]), ALL))
    # an include comes whatever the filters
    assert "Grandstand" in names(select(channel(genres=["Comedy"], include=["Grandstand"]), ALL))
    # an include's other names and years are stripped when matching
    assert "Red Dwarf" in names(select(channel(genres=["Sport"], include=["Red Dwarf | Red Dwarf USA (1988-1999)"]), ALL))


def test_nothing_to_watch_is_dropped_unless_an_include():
    empty = show("Wanted Not Found", genres=["Sitcom"], episodes_available=0)
    assert "Wanted Not Found" not in names(select(channel(genres=["Comedy"]), [empty]))
    assert "Wanted Not Found" in names(select(channel(include=["Wanted Not Found"]), [empty]))


def test_films_and_segments_are_watchable_by_a_copy():
    film = {"key": "f", "kind": "film", "name": "Zulu", "genres": ["War"], "subjects": [], "available": True}
    none = {"key": "g", "kind": "film", "name": "Lost Film", "genres": ["War"], "subjects": [], "available": False,
            "copies": 0}
    assert names(select(channel(genres=["War"]), [film, none])) == ["Zulu"]


def test_first_shown_on_does_not_rule_out_a_film():
    # A film has no broadcast channel (first_shown_on is show-only); a channel that sets first_shown_on for its
    # shows must still take films. The show behaviour is unchanged: a show without the channel still fails.
    zulu = {"key": "f", "kind": "film", "name": "Zulu", "genres": ["War"], "subjects": [], "available": True}
    ch = channel(first_shown_on=["BBC One"])
    assert names(select(ch, [zulu, RED_DWARF, ONLY_FOOLS])) == ["Only Fools and Horses", "Zulu"]  # Red Dwarf (BBC Two) still out
    assert names(select(ch, [zulu])) == ["Zulu"]


def test_format_and_completeness_are_show_only_and_keep_films():
    # Films carry no `format` and no episode `completeness`; neither filter may rule a film out.
    film = {"key": "f", "kind": "film", "name": "Zulu", "genres": ["War"], "subjects": [], "available": True}
    assert names(select(channel(format=["series"]), [film, RED_DWARF])) == ["Zulu"]   # Red Dwarf has no format set
    assert names(select(channel(min_completeness=0.5), [film])) == ["Zulu"]
