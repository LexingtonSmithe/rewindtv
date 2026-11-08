"""The owner of the owner's own values (title-values spec, design 1): a title's values set, read, cleared and deleted
with it; only known fields and JSON; sources; listing pins by name."""
import sqlite3

import pytest

from rewind.store import connect, title_values, titles


def test_each_field_is_set_read_back_and_cleared(f2):
    f2.show()
    values = {"genres": ["Sitcom"], "genres+": ["Satire"], "genres-": ["Drama"], "subjects": ["Science"],
              "rating": "15", "first_shown_on": "BBC Two", "countries": ["GB"], "format": "series",
              "animated": False, "audience": "adult", "seasons": {"3": {"rating": "12"}}, "special": {"0x2": True}}
    for field, value in values.items():
        title_values.set("tvmaze:1", field, value, note=f"why {field}")
    assert title_values.of_title("tvmaze:1") == values
    assert title_values.details_of("tvmaze:1")["rating"]["note"] == "why rating"
    title_values.clear("tvmaze:1", "rating")
    assert "rating" not in title_values.of_title("tvmaze:1")
    assert title_values.all_values() == {"tvmaze:1": {k: v for k, v in values.items() if k != "rating"}}


def test_a_value_set_again_replaces_it(f2):
    f2.show()
    title_values.set("tvmaze:1", "rating", "PG")
    title_values.set("tvmaze:1", "rating", "15", source="hand-link", request_id=None)
    assert title_values.of_title("tvmaze:1") == {"rating": "15"}
    assert title_values.sources_of("tvmaze:1") == {"rating": "hand-link"}


def test_an_unknown_field_source_or_title_is_refused(f2):
    f2.show()
    with pytest.raises(ValueError, match="isn't a title value"):
        title_values.set("tvmaze:1", "wanted", False)
    with pytest.raises(ValueError, match="source"):
        title_values.set("tvmaze:1", "rating", "15", source="guess")
    with pytest.raises(KeyError):
        title_values.set("tvmaze:999", "rating", "15")


def test_the_table_refuses_a_field_or_value_it_doesnt_know(f2):
    f2.show()
    conn = connect.connection()
    tid = conn.execute("SELECT id FROM titles WHERE key = 'tvmaze:1'").fetchone()[0]
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO title_values (title_id, field, value, source_id, set_at) VALUES (?, 'wanted', 'true', "
                     "1, 'now')", (tid,))
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO title_values (title_id, field, value, source_id, set_at) VALUES (?, 'rating', "
                     "'not json', 1, 'now')", (tid,))


def test_a_titles_values_go_with_it(f2):
    f2.show()
    title_values.set("tvmaze:1", "rating", "15")
    assert titles.delete("tvmaze:1", force=True)
    assert title_values.all_values() == {}


def test_pins_by_name(f2):
    assert title_values.pins("sherlock holmes") == {}
    title_values.set_pin("sherlock holmes", "tvmaze", 3255, "Granada's series")
    title_values.set_pin("sherlock holmes", "tmdb", None)
    assert title_values.pins("sherlock holmes") == {"tmdb": None, "tvmaze": 3255}
    title_values.set_pin("sherlock holmes", "tvmaze", 3256)
    assert title_values.pins("sherlock holmes")["tvmaze"] == 3256
    with pytest.raises(ValueError):
        title_values.set_pin("x", "imdb", 1)
