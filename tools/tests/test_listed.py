"""What the lists say of a title (retire-programmes-json R3, R4: `listed.entry_of`): its entry in
`wikipedia_entries` (owner `store.wikipedia`), else its hand-list entry, never another title's."""
from rewind.library import listed
from rewind.store import connect, titles, wikipedia
from rewind.store.connect import transaction


def entry(name, channel="BBC One", start=1990, end=1995, **fields):
    return {"name": name, "page": name, "channel": channel, "start": start, "end": end, "kids": False, "views": 1000,
            "summary": f"{name} is a British television programme.", "link": f"https://en.wikipedia.org/wiki/{name}",
            **fields}


def put(key, e):
    with transaction() as conn:
        tid = conn.execute("SELECT id FROM titles WHERE key = ?", (key,)).fetchone()[0]
        wikipedia.put(conn, tid, e, "then")


def test_a_show_reads_its_entry_and_no_flags(f2):
    f2.show("tvmaze:1", "Newsround", network="BBC One")
    put("tvmaze:1", entry("Newsround", channel="CBBC", kids=True, views=7))
    got = listed.entry_of(titles.title("tvmaze:1"))
    assert got["channel"] == "CBBC" and got["kids"] and got["views"] == 7
    assert "news" not in got   # (the news list is retired: News is Newsround's genre, as the owner's value)


def test_a_title_with_no_entry_takes_its_hand_list_entry(f2):
    f2.show("tvmaze:1", "Red Dwarf")
    f2.show("tvmaze:2", "EastEnders", network="BBC One")
    assert listed.entry_of(titles.title("tvmaze:1"))["channel"] == "BBC Two"      # the hand programmes list
    assert listed.entry_of(titles.title("tvmaze:2")) == {}                          # (the soaps list is retired)


def test_a_film_never_takes_a_programmes_entry(f2):
    f2.film("tmdb-film:6548", "Driving School")
    assert listed.entry_of(titles.title("tmdb-film:6548")) == {}


def test_an_entry_goes_with_its_title(f2):
    f2.show("tvmaze:1", "Grange Hill")
    put("tvmaze:1", entry("Grange Hill"))
    titles.delete("tvmaze:1", force=True)
    assert connect.connection().execute("SELECT COUNT(*) FROM wikipedia_entries").fetchone() == (0,)
