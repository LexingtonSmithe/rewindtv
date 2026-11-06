"""A request list's lines: one title per line, other names after a "|", years in brackets, and an optional kind tag,
`[TV]` or `[FILM]` (request-kind-tag R1), best put at the end: `Zulu (1964) [FILM]`. The `request` command reads a
flat list of these, and a profile's `include` and `exclude` lines are the same syntax (select; a tag isn't read
there)."""
import re

from .progress import say
from .text import fold, name_key, norm

YEARS = (1900, 2005)   # a listed programme's default years: anything up to 2005, after that it's a reboot
# A trailing year on a line: a single year "(1988)", an open range "(1988-)", or a full range "(1988-1999)".
# The separator and second year are optional, so a lone year parses (group 2 is None -> the default upper year).
LINE_YEARS = re.compile(r"\s*\((\d{4})(?:\s*[-–]\s*(\d{4})?)?\)\s*$")

# A kind tag anywhere on a line, any case, spaces allowed inside the brackets (R1.1, R1.2). Other bracketed text
# ("[HD]") is no tag and stays in the name (R1.5).
KIND_TAG = re.compile(r"\s*\[\s*(tv|film)\s*\]\s*", re.IGNORECASE)
KINDS = {"tv": "show", "film": "film"}
TAGS = {"show": "[TV]", "film": "[FILM]"}


class BadLine(ValueError):
    """A line that can't be read, e.g. one with two kind tags (R1.4). Its message says what's wrong."""


def tag_of(kind):
    """The tag that asks for `kind` ("show" -> "[TV]"), or "" for an untagged line's None."""
    return TAGS.get(kind, "")


def parse_line(line):
    """One line of a list -> {"name", "aliases", "years", "kind", "line"}, or None for a blank line or a # comment.
    `kind` is "show" for a `[TV]` line, "film" for a `[FILM]` one, None untagged; `line` the line as written. A line
    with more than one tag raises BadLine (R1.4)."""
    line = line.strip().lstrip("-*").strip()
    if not line or line.startswith("#"):
        return None
    tags = KIND_TAG.findall(line)
    if len(tags) > 1:
        bare = KIND_TAG.sub(" ", line).strip()
        raise BadLine(f"more than one [TV]/[FILM] tag on one line: {bare}")
    kind = KINDS[tags[0].lower()] if tags else None
    written = line
    line = KIND_TAG.sub(" ", line).strip()
    years = YEARS
    m = LINE_YEARS.search(line)
    if m:
        first = int(m.group(1))
        lone = not m.group(2) and not re.search(r"[-–]", m.group(0))
        # A lone year is a run from that year for TV ("(1988)" = 1988 on), but a film's release year on a [FILM]
        # line (request-kind-tag R2.7): "Fluke (1995) [FILM]" is the 1995 film, not anything up to 2005.
        years = (first, first if lone and kind == "film" else int(m.group(2) or YEARS[1]))
        line = line[:m.start()]
    names = [n.strip() for n in line.split("|") if norm(n)]
    if not names:
        return None
    aliases = []
    for n in names:
        for v in (n, fold(n)):
            if norm(v) and norm(v) not in {norm(a) for a in aliases}:
                aliases.append(v)
    # `line` is the line as written, so a diverted one goes back to the owner whole: years, aliases and tag
    return {"name": names[0], "aliases": aliases, "years": years, "kind": kind, "line": written}


def readable(line):
    """parse_line, but a line it can't read is named in the run's output and skipped (R1.4)."""
    try:
        return parse_line(line)
    except BadLine as e:
        say(f"Skipping a line: {e}")
        return None


def parse_list(lines):
    """A channel's shows, each name and kind once (a name listed twice counts once)."""
    shows, seen = [], set()
    for line in lines:
        show = readable(line)
        if show and (norm(show["name"]), show["kind"]) not in seen:
            seen.add((norm(show["name"]), show["kind"]))
            shows.append(show)
    return shows


def read_list(path):
    """A flat list file -> [{"name", "aliases", "years", "kind"}], one per line (alternates after "|", # comments and
    blank lines skipped), each name and kind once: `Fargo [TV]` and `Fargo [FILM]` are two lines (R1.7). A line that
    can't be read is named and skipped. A file that isn't there is an empty list."""
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    out, seen = [], set()
    for line in lines:
        entry = readable(line)
        if entry and (name_key(entry["name"]), entry["kind"]) not in seen:
            seen.add((name_key(entry["name"]), entry["kind"]))
            out.append(entry)
    return out


def keys_for(entries, names, kinds=None):
    """(title keys, names not found): the titles whose name or alias is a name on the list. A `[TV]` or `[FILM]`
    line names only titles of its kind (request-kind-tag R6.2): `kinds` is {title key: kind}, read from the store
    when not given and a line is tagged."""
    index = {}
    for key, name in names.items():
        index.setdefault(name_key(name), []).append(key)
    if kinds is None and any(e.get("kind") for e in entries):
        # (read only when a line is tagged; the store owns the kinds)
        from ..store import titles
        kinds = titles.kinds()
    keys, missing = [], []
    for entry in entries:
        found = [k for n in [entry["name"], *entry.get("aliases", [])] for k in index.get(name_key(n), [])
                 if not entry.get("kind") or kinds.get(k) == entry["kind"]]
        if found:
            keys += [k for k in dict.fromkeys(found) if k not in keys]
        else:
            missing.append(entry["name"])
    return keys, missing
