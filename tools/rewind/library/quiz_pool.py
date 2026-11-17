"""Every question there is now (teletext-games design 5.2, 7): the trivia questions held and the questions the catalogue
makes, read from the store. Shared by the `quiz` service (which writes the site's data) and the back office's Quiz
page (which strikes and lifts), so they can't disagree about what a question is.
"""
from ..store import cast as cast_store
from ..store import copies as copy_store
from ..store import quiz as store
from ..store import wikipedia
from . import catalogue, hangman, listed
from . import quiz as rules
from .copies import copies as build_copies
from .steps.tag import completeness
from .text import strip_html


def summaries(titles):
    """Each title's summary text: what its Wikipedia list entry says, else TVmaze's (as its page shows)."""
    stored, hand = wikipedia.entries(), listed.hand_entries()
    out = {}
    for t in titles:
        programme = listed.entry_of(t, stored.get(t["key"], {}), hand)
        text = programme.get("summary") or (strip_html(t["summary"]) if t.get("summary") else None)
        if text:
            out[t["key"]] = text
    return out


def titles_and_copies():
    """{"titles": every title, measured; "found": its copies by title key}: what the games are made from."""
    items = catalogue.files_by_key()
    found = build_copies(copy_store.placements(), items)
    return {"titles": catalogue.titles(completeness=completeness, files=items), "found": found}


def gather():
    """{"trivia": [question], "catalogue": [question], "refused": {kind: n}, "puzzles": [No Signal's puzzle],
    "puzzles_refused": {why: n}, "titles": [...], "found": {...}}, every question and puzzle as shown, struck or
    not."""
    both = titles_and_copies()
    titles, found = both["titles"], both["found"]
    made, refused = rules.catalogue_questions(titles, found, summaries(titles))
    puzzles, puzzles_refused = hangman.puzzles(titles, found, cast_store.cast())
    return {"trivia": [rules.from_trivia(r) for r in store.trivia()], "catalogue": made, "refused": refused,
            "puzzles": puzzles, "puzzles_refused": puzzles_refused, "titles": titles, "found": found}
