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
A new question is added as its own entry here, not as an option on another.
"""
import sys

from ..config import USER_REPORTS
from ..library import low_confidence_report, matches_report, missing_report, tag_report
from ..library.steps.tag import completeness
from ..store import bridge, copies, titles

LIST_HEADER = "# Re-feedable list (one name per line, the request-list format). Written with {md}.\n"


def _titles():
    return bridge.legacy_titles(completeness=completeness)


def _matches(out):
    items = {t.get("key", t["id"]): t for t in bridge.legacy_items()}
    return matches_report.write_report(items, _titles(), bridge.legacy_matches(), out)


def _tags(out):
    titles = _titles()
    tag_report.write_report(titles, out)
    return tag_report.names_to_check(titles)


def _missing(out):
    titles = _titles()
    missing_report.write_report(titles, out)
    return missing_report.names(titles)


def _low_confidence(out):
    review = copies.review()
    by_key = titles.names()
    low_confidence_report.write_report(review, by_key, out)
    return low_confidence_report.names(review, by_key)
QUESTIONS = {
    "matches": (_matches, "how each title was matched to TVmaze and TMDB, and its copies placed"),
    "tags": (_tags, "each title's labels, and the ones the rules are least sure of"),
    "missing": (_missing, "the shows with nothing found, and the episodes missing from those with some"),
    "low-confidence": (_low_confidence, "the copies whose checks are weak or disagree, and the episodes held only by one"),
}


def questions():
    return {name: about for name, (_, about) in QUESTIONS.items()}


def run(name=None):
    """Answer `name`. Returns the paths written (the report, and its list). With no name, prints the questions."""
    if name is None:
        print("Questions data-reports can answer:", file=sys.stderr)
        for q, about in questions().items():
            print(f"  data-reports {q:14} {about}", file=sys.stderr)
        return []
    if name not in QUESTIONS:
        sys.exit(f"No question called {name!r}. It can answer: {', '.join(QUESTIONS)}")
    ask, _ = QUESTIONS[name]
    md = USER_REPORTS / f"{name}.md"
    md.parent.mkdir(parents=True, exist_ok=True)
    names = ask(md)
    txt = USER_REPORTS / f"{name}.txt"
    txt.write_text(LIST_HEADER.format(md=md.name) + "".join(f"{n}\n" for n in names), encoding="utf-8")
    print(f"Report -> {md}\nList ({len(names)} titles) -> {txt}", file=sys.stderr)
    return [md, txt]

