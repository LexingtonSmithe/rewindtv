"""The `tag` command: work out the labels (genres, rating, audience, ...) and renown of exactly the titles it is given,
and save them. Nothing else: no reports, no catalogue page (the owner runs `data-reports` and `site` when they want
them).

    tag LIST                a flat list of names (the request-list format; aliases after |)
    tag --keys KEY ...      the same by title key (what retrieval uses)
    tag --all --confirmed NAME
                            every title: only for a confirmed correction (steering: historic-data-changes), named
                            by NAME. It says how many titles it will rewrite before it starts.

Tagging rewrites a title's labels and renown with today's rules, so it changes stored data: the rules change that
needs it comes with a proposal naming the titles (a `data-reports` list), and is run here on that list.
"""
import sys

from ..library.corrections import hand_corrections
from ..library.programme_match import load_programmes
from ..library.progress import say, step
from ..library.request_list import keys_for, read_list
from ..library.steps import tag
from ..library.text import name_key
from ..store.f2 import titles
from ._run import writing


def run(list_path=None, keys=None, everything=False, confirmed=None):
    """Tag the titles of `list_path` (names), or `keys` (title keys), or - with `everything` and the name of a
    `confirmed` correction - every title. Returns the keys of the titles whose labels or renown changed."""
    if sum(bool(x) for x in (list_path, keys, everything)) != 1:
        sys.exit("tag takes exactly one of: a list, --keys KEY ..., or --all --confirmed NAME")
    names = titles.names()
    missing = []
    if everything:
        if not confirmed:
            sys.exit("tag --all rewrites every title's labels and renown, which changes stored data: it runs only for "
                     "a confirmed correction (steering: historic-data-changes). Name it: --all --confirmed NAME")
        wanted = sorted(names)
        say(f"Confirmed correction {confirmed!r}: rewriting the labels and renown of all {len(wanted)} titles")
    elif keys:
        wanted = list(dict.fromkeys(keys))
        missing = [k for k in wanted if k not in names]
        wanted = [k for k in wanted if k in names]
    else:
        wanted, missing = keys_for(read_list(list_path), names)
    if missing:
        say(f"Not in the catalogue, skipped ({len(missing)}): " + ", ".join(missing))
    hand = hand_corrections()
    problems = tag.check_all_hand(hand)
    if problems:
        for k, v in problems.items():
            print(f"catalogue/corrections/titles.json, {k!r}:", *(f"\n  {p}" for p in v), file=sys.stderr)
        sys.exit("Fix catalogue/corrections/titles.json, then tag again")
    changed = []
    with writing("tag"):
        programmes = {name_key(p["name"]): p for p in load_programmes()}
        for i, key in enumerate(wanted, 1):
            before = titles.title(key)
            with step(f"Tagging {i}/{len(wanted)} {names[key]}", quiet=len(wanted) == 1):
                tag.tag_stored(key, None, programmes, hand)
            after = titles.title(key)
            if any(before.get(k) != after.get(k) for k in ("labels", "renown", "episodes", "language")):
                changed.append(key)
    say(f"Tagged {len(wanted)} titles, {len(changed)} changed")
    for key in changed:
        print(f"{key}\t{names[key]}")
    return changed
