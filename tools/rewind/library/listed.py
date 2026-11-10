"""What the programme lists say of a title (retire-programmes-json R3, R4): its entry in Wikipedia's
popular-programme list (store.wikipedia, one per show), or the hand programmes list's own entry.

This is what `programme_match.load_programmes` gave, keyed by name, before the list moved into the database; the
answer is the same for every title except those the move set right (a film, or the second show of a shared name,
no longer gets a programme's entry). The news and soap lists are retired (retire-hand-lists): what they said is the
owner's values on each title now (migration 24). The hand programmes list stays a file:

- a title with a Wikipedia entry gets its channel, children's flag, views, summary and link;
- a title with none takes the hand programmes list's entry of its name (its channel and years, views unknown);
- otherwise {}.
"""
from ..store import wikipedia
from .programme_match import hand_programmes
from .text import name_key


def hand_entries():
    """{name key: entry} from the hand programmes list."""
    return {name_key(p["name"]): p for p in hand_programmes()}


def entry_of(title, stored=None, hand=None):
    """What the lists say of one title ({} if nothing). `stored` is its Wikipedia entry if the caller has already
    read it (site reads them all at once): None means read it here. `hand` is hand_entries(), likewise."""
    listed = wikipedia.entry(title["key"]) if stored is None else stored
    from_hand = (hand_entries() if hand is None else hand).get(name_key(title["name"]))
    if listed:
        return dict(listed)
    return dict(from_hand) if from_hand else {}
