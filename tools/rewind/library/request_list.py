"""A request list's lines: one title per line, other names after a "|", years in brackets. The `request` command
reads a flat list of these, and a profile's `include` and `exclude` lines are the same syntax (select)."""
import re

from .text import fold, name_key, norm

YEARS = (1900, 2005)   # a listed programme's default years: anything up to 2005, after that it's a reboot
# A trailing year on a line: a single year "(1988)", an open range "(1988-)", or a full range "(1988-1999)".
# The separator and second year are optional, so a lone year parses (group 2 is None -> the default upper year).
LINE_YEARS = re.compile(r"\s*\((\d{4})(?:\s*[-–]\s*(\d{4})?)?\)\s*$")


def parse_line(line):
    """One line of a list -> {"name", "aliases", "years"}, or None for a blank line or a # comment."""
    line = line.strip().lstrip("-*").strip()
    if not line or line.startswith("#"):
        return None
    years = YEARS
    m = LINE_YEARS.search(line)
    if m:
        years = (int(m.group(1)), int(m.group(2) or YEARS[1]))
        line = line[:m.start()]
    names = [n.strip() for n in line.split("|") if norm(n)]
    if not names:
        return None
    aliases = []
    for n in names:
        for v in (n, fold(n)):
            if norm(v) and norm(v) not in {norm(a) for a in aliases}:
                aliases.append(v)
    return {"name": names[0], "aliases": aliases, "years": years}


def parse_list(lines):
    """A channel's shows, each once (a name listed twice counts once)."""
    shows, seen = [], set()
    for line in lines:
        show = parse_line(line)
        if show and norm(show["name"]) not in seen:
            seen.add(norm(show["name"]))
            shows.append(show)
    return shows


def read_list(path):
    """A flat list file -> [{"name", "aliases", "years"}], one per line (alternates after "|", # comments and blank
    lines skipped), each name once. A file that isn't there is an empty list."""
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    out, seen = [], set()
    for line in lines:
        entry = parse_line(line)
        if entry and name_key(entry["name"]) not in seen:
            seen.add(name_key(entry["name"]))
            out.append(entry)
    return out


def keys_for(entries, names):
    """(title keys, names not found): the titles whose name or alias is a name on the list."""
    index = {}
    for key, name in names.items():
        index.setdefault(name_key(name), []).append(key)
    keys, missing = [], []
    for entry in entries:
        found = [k for n in [entry["name"], *entry.get("aliases", [])] for k in index.get(name_key(n), [])]
        if found:
            keys += [k for k in dict.fromkeys(found) if k not in keys]
        else:
            missing.append(entry["name"])
    return keys, missing
