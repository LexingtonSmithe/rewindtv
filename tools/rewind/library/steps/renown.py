"""Renown: how well known a title is, 0-100, from several outside sources on different scales (a retrieval step; it
reads nothing but the numbers it is given).

Each source is ranked among the titles that have it (a percentile, so the long tail and the different ranges don't
matter), then weighted by how much it rests on: Wikipedia pageviews are a big sample, so full weight; TMDB votes count
in proportion to how many, half-weight at VOTE_HALF. The score is the weighted mean of the sources a title has;
`renown_confidence` is how much weight they carried. A title with no source scores 0 at confidence 0.

The ranking is against the catalogue as it stands when the title is scored (`score`, over the stored titles' raw
sources), so a score moves only when its own title is tagged again, never because another was added.
"""
import bisect

VOTE_HALF = 30   # TMDB votes count for half their weight at this many


def raw_sources(details=None, programme=None):
    """A title's renown sources, kept per source: TMDB's vote count, and Wikipedia's pageviews where Classic's list
    has them. ("Popularity" is kept for the site's own viewers' votes.)"""
    return {"tmdb_votes": (details or {}).get("vote_count") if details else None,
            "wikipedia_views": (programme or {}).get("views") or None}   # (the hand lists' 0 means not known)


def _percentiles(values):
    """value -> its rank among `values` as 0-1 (the share of values at or below it). Ties share the higher rank."""
    ranked = sorted(values)
    n = len(ranked)
    return {v: bisect.bisect_right(ranked, v) / n for v in set(values)}


def _score(raw, view_pct, vote_pct):
    contributions = []   # (percentile 0-1, weight 0-1)
    if raw.get("wikipedia_views"):
        contributions.append((view_pct[raw["wikipedia_views"]], 1.0))   # a large sample: full weight
    if raw.get("tmdb_votes"):
        n = raw["tmdb_votes"]
        contributions.append((vote_pct[n], n / (n + VOTE_HALF)))
    weight = sum(w for _, w in contributions)
    return {"score": round(100 * sum(p * w for p, w in contributions) / weight) if weight else 0,
            "renown_confidence": round(weight / len(contributions), 2) if contributions else 0.0,
            "wikipedia_views": raw.get("wikipedia_views") or None, "tmdb_votes": raw.get("tmdb_votes") or None}


def score(raw, others):
    """One title's Renown (`score`, `renown_confidence` and its raw sources) from its `raw` sources
    (`wikipedia_views`, `tmdb_votes`), ranked among those of `others`: the other stored titles' (views, votes) pairs."""
    views = [v for v, _ in others if v] + ([raw["wikipedia_views"]] if raw.get("wikipedia_views") else [])
    votes = [n for _, n in others if n] + ([raw["tmdb_votes"]] if raw.get("tmdb_votes") else [])
    return _score(raw, _percentiles(views) if views else {}, _percentiles(votes) if votes else {})


def score_renown(titles):
    """Give every title in a list a consolidated renown `score` (0-100) and `renown_confidence` (0-1), in place, from
    the raw sources already on its `renown`, ranked across the whole list."""
    views = [t["renown"]["wikipedia_views"] for t in titles if (t.get("renown") or {}).get("wikipedia_views")]
    votes = [t["renown"]["tmdb_votes"] for t in titles if (t.get("renown") or {}).get("tmdb_votes")]
    view_pct = _percentiles(views) if views else {}
    vote_pct = _percentiles(votes) if votes else {}
    for t in titles:
        r = t.setdefault("renown", {"tmdb_votes": None, "wikipedia_views": None})
        r.update(_score(r, view_pct, vote_pct))
