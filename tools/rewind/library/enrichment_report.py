"""reports/user_reports/enrichment-gaps.md (enrichment-display R3): for each field, how many of the titles we would
display are missing it, and, for the field asked about, which titles. Pure rendering: the service reads the gaps from
the store and hands them in."""

WHAT = {
    "episode-summary": ("an episode's own summary", "shows"),
    "title-summary": ("the show's or film's summary", "shows and films"),
    "wikipedia-link": ("the link to the title's Wikipedia page", "shows and films"),
}


def names(gaps):
    """The titles' names, each once, in order: the re-feedable list `enrich` reads."""
    return list(dict.fromkeys(g.name for g in gaps))


def render(counts, field=None, gaps=()):
    """The report's markdown. `counts` is `{field: (missing, displayable)}`; `gaps` the Gaps of `field` (none when no
    field was asked for)."""
    lines = ["# Enrichment gaps", "",
             "Titles we would display (a usable copy that isn't marked nsfw) that are missing a piece of what the "
             "panel shows. Read from the database alone.", "",
             "| Field | What it is | Missing | Of displayable |", "|---|---|---:|---:|"]
    for name, (missing, total) in counts.items():
        what, of = WHAT[name]
        lines.append(f"| `{name}` | {what} | {missing:,} | {total:,} {of} |")
    lines.append("")
    if field is None:
        lines += ["No field was asked for, so no list was written. Ask for one:",
                  "`data-reports enrichment-gaps --field episode-summary` (or `title-summary`, `wikipedia-link`). "
                  "Its list can be fed to `enrich`.", ""]
        return "\n".join(lines)
    missing, total = counts[field]
    lines += [f"## `{field}`: {missing:,} of {total:,} {WHAT[field][1]} missing it", ""]
    if not gaps:
        lines += ["None.", ""]
    for g in gaps:
        lines.append(f"- **{g.name}** ({g.kind})" + (f": {g.detail}" if g.detail else ""))
    if gaps:
        lines += ["", f"The list beside this report names them: `enrich enrichment-gaps.txt --field {field}`.", ""]
    return "\n".join(lines)


def write_report(out, counts, field=None, gaps=()):
    """Write the markdown to `out`; returns the names for the list."""
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render(counts, field, gaps), encoding="utf-8")
    return names(gaps)
