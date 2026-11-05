"""Screening the uploads found for a title, before anything is fetched about them: the ones a human has turned away
(an `exclude` in catalogue/corrections/uploads.json) are not looked at again, and, for a title sharing its name with
siblings, an upload whose title names a sibling and not it is another series' (title-matching R2.4). The quality
rules (language, length, a dub, a re-upload) belong to classifying an upload, which has its metadata in hand."""
import re

from ..programme_match import is_special
from ..text import fold, name_key, norm


def named(text, markers):
    """The markers whose words are in `text` as words, without those only there as part of a longer one that is
    ("duel monsters" inside "duel monsters gx" is GX's)."""
    t = f" {norm(fold(text or ''))} "
    there = [m for m in markers if m and f" {norm(m)} " in t]
    return {m for m in there if not any(o != m and f" {norm(m)} " in f" {norm(o)} " for o in there)}


ROMAN = {"i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix"}   # (not "x": "BEYBLADE X" is a series)


def is_numeral(word):
    """A part or sequel number: "2", "III"."""
    return word.isdigit() or word in ROMAN


def episode_words(title):
    """An episode title's words, and the ones an upload of it must carry: without what's in brackets ("Monster Blood
    (1)", "Big Day at Dream Acres (1987 Christmas Special)") or its part ("Dark Frontier, Part I")."""
    every = set(name_key(re.sub(r"\([^)]*\)", " ", title or "")).split())
    return every, {w for w in every if w not in ("part", "pt") and not is_numeral(w)}


def own_episode_named(text, marker, family):
    """Whether `text` names one of the chosen title's own episodes whose title takes in `marker` (resolve.family's
    `episode_titles`): then the marker is the episode's ("Goosebumps S03E05 Click", "The Bill - Moving Target"),
    not a sibling's."""
    have = set(name_key(text).split())
    need = set(marker.split())
    for t in family.get("episode_titles") or ():
        every, core = episode_words(t)
        if core and need <= every and core <= have:
            return True
    return False


def judge(title, family):
    """What an upload's title says it is, of a title's `family` (resolve.family): ("another", sibling) when it names a
    sibling's marker and not the chosen title's, ("it", None) when it names the chosen title's, ("unspecified",
    None) when it names none. A marker the upload only carries as part of one of the chosen title's own episode
    titles doesn't count."""
    own = family.get("marker") or ""
    by_marker = {s["marker"]: s for s in family["siblings"]}
    found = named(title, [own, *by_marker])
    if own and own in found:
        return "it", None
    others = [by_marker[m] for m in found if m in by_marker and not own_episode_named(title, m, family)]
    if others:
        return "another", max(others, key=lambda s: len(s["marker"]))
    return "unspecified", None


def screen(hits, overrides, family=None, prog=None):
    """(kept identifiers, {turned away identifier: why}). `hits` are the search's identifiers, or {identifier: upload
    title} (find's), so a `family` can judge them by title; `overrides` the hand corrections (by identifier). With
    `prog` (the programme the uploads are classified under), an upload kept as a special (a favourite's Smeg Ups, a
    making-of: programme_match.is_special) isn't judged by the family: TMDB lists "Red Dwarf: Smeg Ups" as a film."""
    titles = hits if isinstance(hits, dict) else dict.fromkeys(hits)
    kept, away = [], {}
    for identifier, title in titles.items():
        why = (overrides.get(identifier) or {}).get("exclude")
        if why:
            away[identifier] = f"excluded by hand: {why}"
            continue
        if prog and title and is_special(title, prog):
            kept.append(identifier)
            continue
        if family and title and not (overrides.get(identifier) or {}).get("include"):
            verdict, sibling = judge(title, family)
            if verdict == "another":
                away[identifier] = f"another series: {sibling['name']}"
                continue
        kept.append(identifier)
    return kept, away
