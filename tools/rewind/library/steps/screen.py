"""Screening the uploads found for a title, before anything is fetched about them: the ones a human has turned away
(an `exclude` in catalogue/corrections/uploads.json) are not looked at again, and, for a title sharing its name with
siblings, an upload whose title names a sibling and not it is another series' (title-matching R2.4). The quality
rules (language, length, a dub, a re-upload) belong to classifying an upload, which has its metadata in hand."""
from ..text import fold, norm


def named(text, markers):
    """The markers whose words are in `text` as words, without those only there as part of a longer one that is
    ("duel monsters" inside "duel monsters gx" is GX's)."""
    t = f" {norm(fold(text or ''))} "
    there = [m for m in markers if m and f" {norm(m)} " in t]
    return {m for m in there if not any(o != m and f" {norm(m)} " in f" {norm(o)} " for o in there)}


def judge(title, family):
    """What an upload's title says it is, of a title's `family` (resolve.family): ("another", sibling) when it names a
    sibling's marker and not the chosen title's, ("it", None) when it names the chosen title's, ("unspecified",
    None) when it names none."""
    own = family.get("marker") or ""
    by_marker = {s["marker"]: s for s in family["siblings"]}
    found = named(title, [own, *by_marker])
    if own and own in found:
        return "it", None
    others = [by_marker[m] for m in found if m in by_marker]
    if others:
        return "another", max(others, key=lambda s: len(s["marker"]))
    return "unspecified", None


def screen(hits, overrides, family=None):
    """(kept identifiers, {turned away identifier: why}). `hits` are the search's identifiers, or {identifier: upload
    title} (find's), so a `family` can judge them by title; `overrides` the hand corrections (by identifier)."""
    titles = hits if isinstance(hits, dict) else dict.fromkeys(hits)
    kept, away = [], {}
    for identifier, title in titles.items():
        why = (overrides.get(identifier) or {}).get("exclude")
        if why:
            away[identifier] = f"excluded by hand: {why}"
            continue
        if family and title and not (overrides.get(identifier) or {}).get("include"):
            verdict, sibling = judge(title, family)
            if verdict == "another":
                away[identifier] = f"another series: {sibling['name']}"
                continue
        kept.append(identifier)
    return kept, away
