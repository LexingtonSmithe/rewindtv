"""The schedulability check (link-request design 7, task 10): each field missing in turn; a complete show, film
and event pass, in select's shape and the store's; and every title field select's filters read is checked here or
named as not needed."""
import ast
import inspect

import pytest

from rewind.library import schedulable, select
from rewind.library.schedulable import FIELDS, NOT_NEEDED, describe, missing, view

COMMON = {"genres": ["Sport"], "countries": ["GB"], "rating": "U", "audience": "family"}
SHOW = {"kind": "show", "name": "Grandstand", "year": 1958, "first_shown_on": "BBC One", "format": "series", **COMMON}
FILM = {"kind": "film", "name": "Escape to Victory", "year": 1981, **COMMON}
EVENT = {"kind": "event", "name": "1998 FIFA World Cup", "year": 1998, "first_shown_on": "ITV", "format": "series",
         **COMMON}


@pytest.mark.parametrize("title", [SHOW, FILM, EVENT])
def test_a_complete_show_film_and_event_pass(title):
    assert missing(title, has_copy=True) == []


@pytest.mark.parametrize("field, title, change", [
    ("kind", SHOW, {"kind": "segment"}),
    ("genres", SHOW, {"genres": []}),
    ("first_shown_on", EVENT, {"first_shown_on": None}),
    ("countries", FILM, {"countries": []}),
    ("year", FILM, {"year": None}),
    ("rating", EVENT, {"rating": None}),
    ("rating", EVENT, {"rating": "R"}),
    ("audience", SHOW, {"audience": None}),
    ("format", EVENT, {"format": None}),
])
def test_each_field_missing_in_turn(field, title, change):
    assert missing({**title, **change}, has_copy=True) == [field]


def test_no_playable_copy_is_missing_too():
    assert missing(SHOW, has_copy=False) == ["copy"]


def test_a_film_needs_no_channel_or_format():
    assert missing({**FILM, "first_shown_on": None, "format": None}, has_copy=True) == []


def test_a_title_with_episodes_takes_its_year_from_them():
    undated = {**EVENT, "year": None}
    assert missing(undated, True) == ["year"]
    assert missing({**undated, "episodes": [{"title": "Final", "aired": "1998-07-12"}]}, True) == []
    assert missing({**undated, "seasons": [{"number": 1, "year": 1998}]}, True) == []


def test_everything_missing_comes_in_order_and_reads_plainly():
    got = missing({"kind": "event"}, has_copy=False)
    assert got == [f for f in FIELDS if f != "kind"]
    assert describe(["countries", "rating"]) == "missing for the schedule: countries, rating"
    assert describe(["first_shown_on", "copy"]) == "missing for the schedule: first shown on, a playable copy"
    assert describe([]) == ""


def test_the_stores_shape_is_read_through_its_labels():
    stored = {"key": "event:x", "kind": "event", "name": "x", "year": 1998, "labels": {
        "genres": [{"name": "Football", "role": "genre", "source": "hand-link"},
                   {"name": "News", "role": "subject", "source": "words"}],
        "countries": [{"name": "GB", "source": "hand-link"}], "rating": "U", "audience": "family",
        "first_shown_on": "ITV", "format": "series", "animated": False}}
    assert view(stored)["genres"] == ["Football"] and view(stored)["countries"] == ["GB"]
    assert missing(stored, True) == []
    assert missing({**stored, "labels": {**stored["labels"], "countries": []}}, True) == ["countries"]


def _title_fields_read(func):
    """The title fields a function reads: `title["x"]`, `title.get("x")` and `t.get("x")`-style reads."""
    found = set()
    for node in ast.walk(ast.parse(inspect.getsource(func))):
        if isinstance(node, ast.Subscript) and getattr(node.value, "id", None) == "title" \
                and isinstance(node.slice, ast.Constant):
            found.add(node.slice.value)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "get" \
                and getattr(node.func.value, "id", None) == "title" and node.args \
                and isinstance(node.args[0], ast.Constant):
            found.add(node.args[0].value)
    return found


def test_every_field_selects_filters_read_is_checked_or_named_as_not_needed():
    """A new filter in select.passes_filters (or a new title field in the years check) fails here until
    schedulable checks it, or NOT_NEEDED says why a title may lack it."""
    read = set()
    for func in (select.passes_filters, select.qualifies_by_year, select.genre_matches):
        read |= _title_fields_read(func)
    covered = set(FIELDS) | set(NOT_NEEDED) | {"seasons", "episodes", "date", "subjects", "key", "name"}
    assert read, "the filters read no title fields: the reader is broken"
    assert read <= covered, f"select reads {sorted(read - covered)}: check it in schedulable.missing or NOT_NEEDED"
    assert {"genres", "countries", "first_shown_on", "format", "audience", "animated", "completeness", "renown",
            "kind", "year"} <= read   # the reader finds what's there today


def test_not_needed_says_why():
    assert all(schedulable.NOT_NEEDED.values())
