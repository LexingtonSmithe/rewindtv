"""Screening the uploads found for a title, before anything is fetched about them: the ones a human has turned away
(an `exclude` in catalogue/corrections/uploads.json) are not looked at again. The quality rules (language, length, a
dub, a re-upload) belong to classifying an upload, which has its metadata in hand."""


def screen(identifiers, overrides):
    """(kept identifiers, {turned away identifier: why}), from the hand corrections `overrides` (by identifier)."""
    kept, away = [], {}
    for identifier in identifiers:
        why = (overrides.get(identifier) or {}).get("exclude")
        if why:
            away[identifier] = f"excluded by hand: {why}"
        else:
            kept.append(identifier)
    return kept, away
