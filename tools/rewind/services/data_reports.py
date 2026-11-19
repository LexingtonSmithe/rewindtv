"""The `data-reports` command: answer one named, fixed question about the catalogue from the database alone (no network,
no writes to it), writing reports/user_reports/<name>.md and, where the answer is a set of titles, a re-feedable list
beside it (reports/user_reports/<name>.txt, the request-list format) so the answer can be acted on.

    data-reports                  lists the questions
    data-reports matches          how each title was matched to TVmaze and TMDB and its copies placed; the list is the
                                  titles to check and those not on TVmaze
    data-reports tags             each title's labels; the list is the titles whose labels the rules are least sure of
                                  (feed it to `tag`)
    data-reports missing          what's wanted and not there: the shows with nothing found or episodes missing (feed
                                  it to `request --source recheck`)

    data-reports low-confidence   the copies whose checks are weak or disagree, and the episodes held only by one
                                  (feed it to `request --source recheck`)
    data-reports language         the files whose stored text pointed to a different language than archive.org's
                                  field (both kept, the field standing)
    data-reports compare --before PATH
                                  what the checks back-fill and the single pick change (title-matching R7.3): the
                                  titles whose picked copy changes, episodes gaining/losing a copy, and every
                                  profile's channel queues, this database compared with the one at PATH
    data-reports enrichment-gaps [--field F]
                                  the shows and films we would display that lack an episode summary, a show or film
                                  summary or a Wikipedia link (F is episode-summary, title-summary or wikipedia-link);
                                  the list is the titles missing F (feed it to `enrich`). With no field, the counts
                                  for every field and an empty list.
    data-reports cast-missing     the shows and films the games may use (teletext-games R5.2) with a TMDB id whose
                                  cast hasn't been looked up; the list is them (feed it to `cast`)
    data-reports loudness-unreadable
                                  the files on live copies `loudness` measured with neither a level nor a length; the
                                  list is them, one identifier/file a line (feed it to `loudness --files`)

A new question is added as its own entry here, not as an option on another. Every question takes the command's options
(`ask(md, **options)`) and reads the ones it needs.
"""
import sys

from ..config import USER_REPORTS
from ..library import (
    catalogue,
    enrichment_report,
    low_confidence_report,
    matches_report,
    missing_report,
    tag_report,
)
from ..library.steps.tag import completeness
from ..store import archive, copies, gaps, titles

LIST_HEADER = "# Re-feedable list (one name per line, the request-list format). Written with {md}.\n"


def _titles():
    return catalogue.titles(completeness=completeness)


def _matches(out, **options):
    items = catalogue.files_by_key()
    return matches_report.write_report(items, _titles(), copies.placements(), out)


def _tags(out, **options):
    titles = _titles()
    tag_report.write_report(titles, out)
    return tag_report.names_to_check(titles)


def _missing(out, **options):
    titles = _titles()
    missing_report.write_report(titles, out)
    return missing_report.names(titles)


def _low_confidence(out, **options):
    review = copies.review()
    by_key = titles.names()
    low_confidence_report.write_report(review, by_key, out)
    return low_confidence_report.names(review, by_key)


def _language(out, **options):
    """The files whose stored text disagreed with archive.org's language field (title-matching R4.4). Returns the
    titles holding such a file, for the re-feedable list."""
    mismatches = archive.language_mismatches()
    by_file = copies.titles_of_files(list(mismatches))
    lines = ["# Language mismatches", "",
             f"{len(mismatches)} files whose title or description pointed to a different language than archive.org's "
             "field. The field stands; both answers are kept.", ""]
    for (identifier, file_name), (language, mismatch) in mismatches.items():
        who = ", ".join(by_file.get((identifier, file_name), [])) or "(no live copy)"
        lines.append(f"- {identifier}/{file_name}: {language} — {mismatch} [{who}]")
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    by_key = titles.names()
    keys = sorted({k for ks in by_file.values() for k in ks})
    return [by_key.get(k, k) for k in keys]


def _enrichment_gaps(out, field=None, **options):
    if field is not None and field not in gaps.FIELDS:
        sys.exit(f"No field called {field!r}. It can report: {', '.join(gaps.FIELDS)}")
    return enrichment_report.write_report(out, gaps.counts(), field, gaps.missing(field) if field else ())


def _cast_missing(out, **options):
    """teletext-games R14.1: the titles the games may use (held, something to watch, not rated 18) with a TMDB id and
    no cast looked up yet, tagged by kind so `cast` takes exactly them."""
    from ..library import quiz_pool
    from ..library.quiz import askable
    from ..store import cast
    everything = quiz_pool.titles_and_copies()
    asked = cast.looked_up()
    wanted = sorted((t for t in everything["titles"] if askable(t, everything["found"]) and t.get("tmdb")
                     and t["key"] not in asked), key=lambda t: (t["name"].casefold(), t["key"]))
    lines = ["# Cast not yet looked up", "",
             f"{len(wanted)} shows and films the games may use have a TMDB id and no cast looked up "
             f"({len(asked)} looked up already). Feed the list to `cast`.", ""]
    lines += [f"- {t['name']} ({t['kind']}, {t.get('year') or 'no year'})" for t in wanted]
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return [f"{t['name']} [{'FILM' if t['kind'] == 'film' else 'TV'}]" for t in wanted]


def _loudness_unreadable(out, **options):
    """The files a live copy plays that `loudness` measured with neither a level nor a length (ffmpeg couldn't open
    them), as identifier/file lines for `loudness --files`, which measures exactly those again."""
    from ..store import loudness
    found = loudness.unreadable_on_live_copies()
    lines = ["# Files loudness couldn't read", "",
             f"{len(found)} files on live copies were measured with neither a level nor a length: ffmpeg couldn't "
             "open them (archive.org out of reach, a timeout, a file gone). They play at the default volume. "
             "`loudness` doesn't try them again on its own: feed the list to `loudness --files`.", ""]
    lines += [f"- {i}/{f}" for i, f in found]
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return [f"{i}/{f}" for i, f in found]


FILES_HEADER = "# Re-feedable list (one identifier/file per line, for `loudness --files`). Written with {md}.\n"

QUESTIONS = {
    "matches": (_matches, "how each title was matched to TVmaze and TMDB, and its copies placed"),
    "tags": (_tags, "each title's labels, and the ones the rules are least sure of"),
    "missing": (_missing, "the shows with nothing found, and the episodes missing from those with some"),
    "low-confidence": (_low_confidence, "the copies whose checks are weak or disagree, and the episodes held only by one"),
    "language": (_language, "the files whose text pointed to a different language than archive.org's field"),
    "enrichment-gaps": (_enrichment_gaps, "the titles we would display that lack a summary or a Wikipedia link "
                                          "(--field says which)"),
    "cast-missing": (_cast_missing, "the shows and films the games may use whose cast hasn't been looked up "
                                    "(feed it to `cast`)"),
    "loudness-unreadable": (_loudness_unreadable, "the files on live copies loudness couldn't read (feed it to "
                                                  "`loudness --files`)"),
}
# Questions whose list is of files (identifier/file lines), not titles
FILE_LISTS = {"loudness-unreadable"}


def questions():
    return {name: about for name, (_, about) in QUESTIONS.items()}


def run(name=None, **options):
    """Answer `name` (`options`, such as `field` or `before`, go to the question that reads them). Returns the paths
    written (the report, and its list). With no name, prints the questions."""
    if name is None:
        print("Questions data-reports can answer:", file=sys.stderr)
        for q, about in questions().items():
            print(f"  data-reports {q:16} {about}", file=sys.stderr)
        return []
    if name not in QUESTIONS:
        sys.exit(f"No question called {name!r}. It can answer: {', '.join(QUESTIONS)}")
    ask, _ = QUESTIONS[name]
    md = USER_REPORTS / f"{name}.md"
    md.parent.mkdir(parents=True, exist_ok=True)
    names = ask(md, **options)
    txt = USER_REPORTS / f"{name}.txt"
    files = name in FILE_LISTS
    header = FILES_HEADER if files else LIST_HEADER
    txt.write_text(header.format(md=md.name) + "".join(f"{n}\n" for n in names), encoding="utf-8")
    print(f"Report -> {md}\nList ({len(names)} {'files' if files else 'titles'}) -> {txt}", file=sys.stderr)
    return [md, txt]
