"""retire-programmes-json stage 1: the wikipedia_entries table, its owner, and migration 11's seed (R1, R2).

Each entry of the popular-programme list goes onto the one show it describes, never onto every title of its name: a
film of the name gets nothing, two shows of the name are told apart by years then network, and what can't be told
apart is reported, never guessed."""
import json

import pytest

from rewind.library.steps import wikipedia_seed
from rewind.store import connect, titles, wikipedia
from rewind.store.connect import transaction


def entry(name, channel="BBC One", start=1990, end=1995, **fields):
    return {"name": name, "page": name, "channel": channel, "start": start, "end": end, "kids": False, "views": 1000,
            "summary": f"{name} is a British television programme.", "link": f"https://en.wikipedia.org/wiki/{name}",
            **fields}


@pytest.fixture
def listed(f2, tmp_path, monkeypatch):
    """Write `entries` as the list file the seed reads; returns a function doing that."""
    path = tmp_path / "programmes.json"
    monkeypatch.setattr(wikipedia_seed, "PROGRAMMES", path)
    monkeypatch.setattr(wikipedia_seed, "REPORT", tmp_path / "seed.md")

    def write(*entries):
        path.write_text(json.dumps(list(entries)), encoding="utf-8")
    return write


def seed():
    with transaction() as conn:
        return wikipedia_seed.apply_seed(conn)


def test_an_entry_goes_onto_the_one_show_of_its_name(f2, listed):
    f2.show("tvmaze:1", "Grange Hill", first_year=1978, last_year=2008, network="BBC One")
    listed(entry("Grange Hill", start=1978, end=2008, kids=True, views=50000))
    assert seed() == (1, 1)
    got = wikipedia.entry("tvmaze:1")
    assert got == {"channel": "BBC One", "kids": True, "views": 50000, "page": "Grange Hill",
                   "summary": "Grange Hill is a British television programme.", "start_year": 1978, "end_year": 2008,
                   "link": "https://en.wikipedia.org/wiki/Grange Hill"}
    assert titles.title("tvmaze:1")["wikipedia_link"] == "https://en.wikipedia.org/wiki/Grange Hill"


def test_a_film_of_the_name_never_gets_the_entry(f2, listed):
    f2.film("tmdb-film:6548", "Driving School")
    listed(entry("Driving School", start=1997, end=1997))
    assert seed() == (0, 0)
    assert wikipedia.entries() == {}
    assert "## Only a film of the name" in wikipedia_seed.REPORT.read_text(encoding="utf-8")


def test_two_shows_of_one_name_are_told_apart_by_years(f2, listed):
    f2.show("tvmaze:2355", "Pride and Prejudice", first_year=1995, last_year=1995, network="BBC One")
    f2.show("tvmaze:18881", "Pride and Prejudice", first_year=1980, last_year=1980, network="BBC Two")
    listed(entry("Pride and Prejudice", start=1995, end=1995))
    seed()
    assert set(wikipedia.entries()) == {"tvmaze:2355"}
    assert "by years" in wikipedia_seed.REPORT.read_text(encoding="utf-8")


def test_then_by_network_when_both_runs_fit(f2, listed):
    f2.show("tvmaze:1", "The Word", first_year=1990, last_year=1995, network="Channel 4")
    f2.show("tvmaze:2", "The Word", first_year=1990, last_year=1990, network="CBS")
    listed(entry("The Word", channel="Channel 4", start=1990, end=1995))
    seed()
    assert set(wikipedia.entries()) == {"tvmaze:1"}


def test_shows_it_cant_tell_apart_get_nothing_and_are_reported(f2, listed):
    f2.show("tvmaze:1", "Jericho", first_year=2005, last_year=2005, network="ITV")
    f2.show("tvmaze:2", "Jericho", first_year=2006, last_year=2008, network="ITV")
    listed(entry("Jericho", channel="ITV", start=2005, end=2008))
    assert seed() == (0, 0)
    assert wikipedia.entries() == {}
    report = wikipedia_seed.REPORT.read_text(encoding="utf-8")
    assert "## Several shows, none told apart" in report and "tvmaze:1" in report and "tvmaze:2" in report


def test_an_entry_with_no_title_is_listed(f2, listed):
    listed(entry("Food and Drink", channel="BBC Two", start=1982, end=2002))
    seed()
    assert "## No title of the name" in wikipedia_seed.REPORT.read_text(encoding="utf-8")
    assert "Food and Drink" in wikipedia_seed.REPORT.read_text(encoding="utf-8")


def test_a_name_listed_twice_takes_the_later_entry_as_readers_always_did(f2, listed):
    f2.show("tvmaze:522", "Top Gear", first_year=2002, last_year=2022, network="BBC Two")
    listed(entry("Top Gear", channel="BBC Two", start=1977, end=2001, views=1),
           entry("Top Gear", channel="BBC Two", start=2002, end=9999, views=2))
    seed()
    assert wikipedia.entry("tvmaze:522")["views"] == 2
    assert "## Listed again later in the file" in wikipedia_seed.REPORT.read_text(encoding="utf-8")


def test_names_fold_as_everywhere_else(f2, listed):
    f2.show("tvmaze:1", "Pokemon", network="ITV")
    listed(entry("Pokémon", channel="ITV"))
    seed()
    assert set(wikipedia.entries()) == {"tvmaze:1"}


def test_it_is_idempotent_and_keeps_a_link_already_set(f2, listed):
    f2.show("tvmaze:1", "Blue Peter", link=None)
    listed(entry("Blue Peter", start=1958, end=9999))
    with transaction() as conn:
        conn.execute("UPDATE titles SET wikipedia_link = 'https://example.org/kept' WHERE key = 'tvmaze:1'")
    assert seed() == (1, 0)
    assert seed() == (0, 0)   # a second run writes nothing
    assert titles.title("tvmaze:1")["wikipedia_link"] == "https://example.org/kept"


def test_the_plan_writes_nothing(f2, listed):
    f2.show("tvmaze:1", "Grange Hill")
    listed(entry("Grange Hill"))
    text = wikipedia_seed.plan_seed(connect.connection())
    assert "1 go onto a show" in text and "1 chosen shows have no Wikipedia link yet" in text
    assert wikipedia.entries() == {}


def test_with_the_file_gone_it_does_nothing_and_says_so(f2, listed):
    assert seed() == (0, 0)
    assert "nothing to seed" in wikipedia_seed.plan_seed(connect.connection())


def test_an_entry_goes_with_its_title(f2, listed):
    f2.show("tvmaze:1", "Grange Hill")
    listed(entry("Grange Hill"))
    seed()
    titles.delete("tvmaze:1", force=True)
    assert connect.connection().execute("SELECT COUNT(*) FROM wikipedia_entries").fetchone() == (0,)


# ---------- stage 2: what the lists say of a title (listed.entry_of, R3, R4) ----------

def test_a_seeded_show_reads_its_entry_and_no_flags(f2, listed):
    from rewind.library import listed as lists_say
    f2.show("tvmaze:1", "Newsround", network="BBC One")
    listed(entry("Newsround", channel="CBBC", kids=True, views=7))
    seed()
    got = lists_say.entry_of(titles.title("tvmaze:1"))
    assert got["channel"] == "CBBC" and got["kids"] and got["views"] == 7
    assert "news" not in got   # (the news list is retired: News is Newsround's genre, as the owner's value)


def test_a_title_with_no_entry_takes_its_hand_list_entry(f2, listed):
    from rewind.library import listed as lists_say
    f2.show("tvmaze:1", "Red Dwarf")
    f2.show("tvmaze:2", "EastEnders", network="BBC One")
    listed()
    assert lists_say.entry_of(titles.title("tvmaze:1"))["channel"] == "BBC Two"      # the hand programmes list
    assert lists_say.entry_of(titles.title("tvmaze:2")) == {}                          # (the soaps list is retired)


def test_a_title_no_list_names_has_nothing(f2, listed):
    from rewind.library import listed as lists_say
    f2.film("tmdb-film:6548", "Driving School")
    listed(entry("Driving School"))
    seed()
    assert lists_say.entry_of(titles.title("tmdb-film:6548")) == {}   # a film never takes a programme's entry


# ---------- migration 12: the fitting entry for three shows given another programme's ----------

def test_migration_12_puts_the_fitting_entry_on_a_show_holding_the_wrong_one_and_nothing_else(f2, listed):
    from rewind.store import migrations
    f2.show("tvmaze:19741", "Trust", first_year=2003, last_year=2003, network="BBC One")
    f2.show("tvmaze:24945", "Space Cadets", first_year=2005, last_year=2005, network="Channel 4")
    listed(entry("Trust", channel="ITV", start=1999, end=1999),           # the wrong programme's entry
           entry("Space Cadets", channel="Channel 4", start=2005, end=2005, views=9))   # already the fitting one
    seed()
    conn = connect.connection()
    assert "1 of 3 shows" in migrations._fit_entries_plan(conn)
    with transaction() as c:
        migrations._fit_entries(c)
    trust, cadets = wikipedia.entry("tvmaze:19741"), wikipedia.entry("tvmaze:24945")
    assert (trust["channel"], trust["start_year"], trust["views"]) == ("BBC One", 2003, 1646)
    assert "Simon Block" in trust["summary"]
    assert cadets["views"] == 9                                   # held the fitting entry already: untouched
    assert "0 of 3 shows" in migrations._fit_entries_plan(conn)   # idempotent
