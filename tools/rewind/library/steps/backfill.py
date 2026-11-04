"""The confirmed corrections worked out from stored data alone (title-matching R4.4, R6.8), with no network: the
language of the files already held, and the checks of the copies the import brought across with none. Each is the
evidence half of a data-changing migration (migrations 4 and 5); the store owners do the writing. A step over an
explicit connection: it reads the stored items, files, titles and copies, and returns what would change (for the
plan) or writes it (for the apply). Nothing here reaches the network.

The import's copies have no `family` (D9): their `marker` check is left out, as `checks_for` does with no family.
"""
import collections

from ...store import archive, bridge, copies
from ...store import titles as store_titles
from ..language import detect
from ..text import name_key
from . import place

CONFIDENCE_VERSION = copies.CONFIDENCE_VERSION


# ---------- migration 4: the files' language ----------


def language_answers(conn):
    """{file id: (language, mismatch)} for every file with no language yet, from its item's stored metadata (the
    archive.org `language` field) and the item's stored title and description (text cues). No network: the metadata
    was fetched when the upload was classified. A file whose item has no stored metadata is read from its own title
    and description only."""
    items = {}
    for identifier, title, description in conn.execute(
            "SELECT identifier, title, description FROM archive_items"):
        items[identifier] = (title, description)
    meta_field = {}   # identifier -> archive.org's `language` field, when the raw metadata holds one
    for (identifier,) in conn.execute("SELECT identifier FROM archive_items WHERE raw IS NOT NULL"):
        meta = bridge.archive_meta(conn, identifier) or {}
        field = (meta.get("metadata") or {}).get("language") if isinstance(meta, dict) else None
        if field:
            meta_field[identifier] = field
    out = {}
    for fid, identifier, _file_name in archive.files_without_language(conn):
        title, description = items.get(identifier, (None, None))
        out[fid] = detect(meta_field.get(identifier), title, description)
    return out


def apply_language(conn):
    """Migration 4: fill the files' language (title-matching R4.4)."""
    return archive.fill_language(conn, language_answers(conn))


def plan_language(conn):
    """What migration 4 would fill, without writing: how many files, the spread of languages and of mismatches, and
    a sample."""
    answers = language_answers(conn)
    named = {fid: lm for fid, lm in answers.items() if lm[0] is not None}
    by_language = collections.Counter(lang for lang, _ in named.values())
    mismatches = sum(1 for _, m in named.values() if m)
    lines = [f"{len(answers):,} files with no language yet; {len(named):,} get one from the stored metadata."]
    lines.append("By language: " + (", ".join(f"{lang} {n:,}" for lang, n in by_language.most_common()) or "none"))
    lines.append(f"Mismatches (field and text disagree, field stands, both kept): {mismatches:,}.")
    sample = [(fid, lm) for fid, lm in named.items()][:10]
    if sample:
        lines.append("Sample:")
        for fid, (lang, mismatch) in sample:
            lines.append(f"  file {fid}: {lang}" + (f"  [{mismatch}]" if mismatch else ""))
    return "\n".join(lines)


# ---------- migration 5: the copies' checks ----------


def _names(title):
    """The folded names an upload's episode title is compared against (the title's name and its TVmaze name), as
    request.match_names builds them without a family (the import's copies have none, D9)."""
    names = [title["name"], title.get("tvmaze_name")]
    return list(dict.fromkeys(f" {name_key(n)} " for n in names if n))


def check_rows(conn):
    """{copy id: [CopyCheck]} the checks each copy with none would get, from stored data alone (title-matching R6.8,
    R3.7). The copy's `placing` is its stored match method; `link` is its file's stored `playable`; `language` is the
    file's column (filled by migration 4); the rest are `place.checks_for` over the stored title, episode and item.
    No family (D9): the `marker` check is left out."""
    rows = copies.without_checks(conn)
    titles = store_titles.titles_on(conn, {title_key for _, title_key, *_ in rows})
    entries = {e.get("key", e["id"]): e for e in bridge.load_items(conn)}
    if archive._has_language_column(conn):
        languages = {(identifier, file_name): language for identifier, file_name, language in conn.execute(
            "SELECT a.identifier, f.file_name, f.language FROM media_files f "
            "JOIN archive_items a ON a.id = f.item_id")}
    else:
        languages = {}   # a plan run before the schema migrations: language is unknown until migration 4 fills it
    out = {}
    for copy_id, title_key, file_key, season, number, how in rows:
        title = titles.get(title_key)
        entry = entries.get(file_key[0] + "/" + file_key[1]) or entries.get(file_key[0])
        if title is None or entry is None:
            continue   # a copy whose title or item has gone: nothing to score it from
        entry = {**entry, "language": languages.get(file_key)}
        out[copy_id] = place.checks_for(title, entry, season, number, how, family=None,
                                        playable=entry.get("playable"), names=_names(title))
    return out


def apply_checks(conn):
    """Migration 5: fill the copies' checks (title-matching R6.8)."""
    return copies.fill_checks(conn, check_rows(conn), CONFIDENCE_VERSION)


def plan_checks(conn):
    """What migration 5 would fill, without writing: how many copies, the spread by match method and by the level the
    computed score falls in (under the current LEVELS), and a sample of the scores."""
    rows = check_rows(conn)
    strengths = {name: strength for name, strength in conn.execute("SELECT name, strength FROM match_methods")}
    by_how = collections.Counter()
    by_level = collections.Counter()
    sample = []
    for copy_id, checks in rows.items():
        how = next((c["detail"] for c in checks if c["check"] == "placing"), None) or "?"
        by_how[how] += 1
        score = copies.score_from_checks(checks, strengths.get(how, 1.0))
        by_level[copies.level_of(score)] += 1
        if len(sample) < 10:
            sample.append((copy_id, copies.label(score), copies.level_of(score),
                           "".join(c["result"][0] for c in checks)))
    lines = [f"{len(rows):,} copies with no checks get them."]
    lines.append("By placing method: " + ", ".join(f"{how} {n:,}" for how, n in by_how.most_common()))
    lines.append("By level (under the current LEVELS): "
                 + ", ".join(f"{level} {by_level.get(level, 0):,}"
                             for level in ("strong", "weak", "disagreeing", "unscored")))
    lines.append(f"Settled floor is {copies.LEVELS['settled']}; placed floor is {copies.LEVELS['placed']}.")
    if sample:
        lines.append("Sample (score, level, results agrees/unknown/disagrees by check order):")
        for copy_id, label, level, results in sample:
            lines.append(f"  copy {copy_id}: {label} {level} [{results}]")
    return "\n".join(lines)


def level_spread(conn, levels=None):
    """The spread of the computed scores by level, for a given `levels` map (default store.copies.LEVELS): used to
    set R6.5's values from the real catalogue. Returns {level: count}. Reads, writes nothing."""
    rows = check_rows(conn)
    strengths = {name: strength for name, strength in conn.execute("SELECT name, strength FROM match_methods")}
    settled = (levels or copies.LEVELS)["settled"]
    counts = collections.Counter()
    for checks in rows.values():
        how = next((c["detail"] for c in checks if c["check"] == "placing"), None) or "?"
        score = copies.score_from_checks(checks, strengths.get(how, 1.0))
        if score["total"] == 0:
            counts["unscored"] += 1
        elif score["disagrees"]:
            counts["disagreeing"] += 1
        elif copies.meets(score, settled):
            counts["strong"] += 1
        else:
            counts["weak"] += 1
    return dict(counts)
