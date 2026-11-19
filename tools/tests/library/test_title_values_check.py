"""Checking the owner's values before they're written (title-values spec, design 4, task 3): each field's good and bad
values, the problems named by field, and nothing written when any is bad."""
import pytest

from rewind.library import title_values
from rewind.store import title_values as store

GOOD = {"genres": ["Sitcom"], "genres+": ["Satire"], "genres-": ["Drama"], "subjects": ["Sport"], "rating": "15",
        "first_shown_on": "BBC Two", "countries": ["GB"], "format": "series", "animated": True, "audience": "adult",
        "seasons": {"3": {"rating": "12"}}, "special": {"0x2": True}}


@pytest.mark.parametrize("field", GOOD)
def test_each_fields_good_value_passes(f2, field):
    assert title_values.check(field, GOOD[field]) is None


@pytest.mark.parametrize("field", ["subjects", "genres-"])
def test_an_empty_list_is_fine_where_it_means_none(f2, field):
    """A quiz with no subject (`"subjects": []`, eight of titles.json's entries), or nothing taken away."""
    assert title_values.check(field, []) is None


@pytest.mark.parametrize("field, value", [
    ("genres", []), ("genres+", []), ("countries", []),
    ("genres", ["Not A Genre"]), ("genres", "Sitcom"), ("subjects", ["Nope"]), ("rating", "R"),
    ("first_shown_on", "Pay-per-view Planet"), ("countries", ["FRA"]), ("countries", ["ZZ"]), ("format", "miniseries"),
    ("animated", "yes"), ("audience", "grown-ups"), ("seasons", {"3": {"rating": "R"}}), ("special", {"zz": True}),
    ("wanted", False),
])
def test_a_bad_value_is_refused_naming_it(f2, field, value):
    assert title_values.check(field, value)


def test_nothing_is_written_when_any_value_is_bad(f2):
    f2.show()
    with pytest.raises(title_values.BadValues) as refused:
        title_values.write("tvmaze:1", {"rating": "15", "audience": "grown-ups"})
    assert [f for f, _ in refused.value.problems] == ["audience"]
    assert store.of_title("tvmaze:1") == {}


def test_good_values_are_written_with_their_notes(f2):
    f2.show()
    title_values.write("tvmaze:1", {"rating": "15", "first_shown_on": "BBC Two"}, notes={"rating": "the uncut tapes"})
    assert store.of_title("tvmaze:1") == {"rating": "15", "first_shown_on": "BBC Two"}
    assert store.details_of("tvmaze:1")["rating"]["note"] == "the uncut tapes"
