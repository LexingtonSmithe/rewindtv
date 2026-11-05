"""What the programme lists say of a title (retire-programmes-json R3, R4): its entry in Wikipedia's
popular-programme list (store.wikipedia, one per show) with the hand lists' flags, or a hand list's own entry.

This is what `programme_match.load_programmes` gave, keyed by name, before the list moved into the database; the
answer is the same for every title except those the move set right (a film, or the second show of a shared name,
no longer gets a programme's entry). The hand lists (catalogue/lists/: news, soaps, hand programmes) stay files:

- a title with a Wikipedia entry gets its channel, children's flag, views, summary and link, flagged news or soap
  when a hand list names it too (Newsround is on both);
- a title with none takes a hand list's entry of its name, as the hand list gives it (its channel, years, a CBBC
  news bulletin counting as children's, views unknown);
- otherwise {}.
"""
from ..store import wikipedia
from .programme_match import hand_programmes, news_programmes, soap_programmes
from .text import name_key

FLAGS = ("news", "soap")


def hand_entries():
    """{name key: entry} from the hand lists, in the order the merge read them (news, soaps, hand programmes)."""
    return {name_key(p["name"]): p for p in news_programmes() + soap_programmes() + hand_programmes()}


def entry_of(title, stored=None, hand=None):
    """What the lists say of one title ({} if nothing). `stored` is its Wikipedia entry if the caller has already
    read it (site reads them all at once): None means read it here. `hand` is hand_entries(), likewise."""
    listed = wikipedia.entry(title["key"]) if stored is None else stored
    from_hand = (hand_entries() if hand is None else hand).get(name_key(title["name"]))
    if listed:
        return {**listed, **{f: True for f in FLAGS if from_hand and from_hand.get(f)}}
    return dict(from_hand) if from_hand else {}
