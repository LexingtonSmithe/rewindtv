"""The `trivia` command (teletext-games R9, design 5.1): gather questions from The Trivia API for the tags it's given,
and keep the ones that suit the era. Nothing else: `quiz` puts them in the site's data.

For each tag (the list in), it asks for 50 questions at a time (the API gives a random sample each time) until
`draws` answers in a row bring nothing new, or CAP have been looked at. Each question is judged by
`library.quiz.suits_era` and a kept one saved as it comes (a repeat changes nothing). A failed request is noted and the
run moves on to the next tag; the report (reports/function_reports/trivia.txt) is written however the run ends.
"""
import http.client
import urllib.error
from collections import Counter
from datetime import datetime, timezone

from ..config import FUNCTION_REPORTS
from ..library import quiz as rules
from ..library.progress import say
from ..library.sources import trivia_api
from ..store import quiz as store
from ..store.connect import transaction
from ._run import writing

REPORT = FUNCTION_REPORTS / "trivia.txt"
DRAWS = 20
CAP = 5000   # questions looked at for one tag, at most
FETCH_FAILED = (urllib.error.URLError, OSError, http.client.HTTPException, ValueError, KeyError)
WHY = {"type": "not four answers", "niche": "marked niche", "era": "tagged after 2009",
       "year": "names a year after 2005"}


def parse_tags(text):
    """'era:1990s,topic:british-tv' -> the tags, in order, each once. An empty list is refused."""
    tags = list(dict.fromkeys(t.strip() for t in str(text or "").split(",") if t.strip()))
    if not tags:
        raise ValueError("--tags takes one or more of The Trivia API's tags, like era:1990s,topic:british-tv")
    return tags


def run(tags, draws=DRAWS, fetch=trivia_api.questions, now=None):
    """Gather and keep. `fetch(tag)` stands in for the API in tests. Returns {tag: {"new", "seen", "turned": Counter,
    "failed"}}."""
    stamp = (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")
    log = {}
    try:
        with writing("trivia"):
            for tag in tags:
                got = log[tag] = {"new": 0, "seen": 0, "turned": Counter(), "failed": None}
                dry = 0
                while dry < draws and got["seen"] < CAP:
                    try:
                        answer = fetch(tag)
                    except FETCH_FAILED as e:
                        got["failed"] = str(e) or type(e).__name__
                        say(f"Trivia {tag}: a request failed ({got['failed']}); on to the next tag")
                        break
                    new = 0
                    for q in answer:
                        got["seen"] += 1
                        why = rules.suits_era(q)
                        if why:
                            got["turned"][why] += 1
                            continue
                        try:
                            with transaction() as conn:
                                new += store.save_trivia(conn, q, stamp)
                        except ValueError:
                            got["turned"]["type"] += 1
                    got["new"] += new
                    dry = 0 if new else dry + 1
                    if not answer:
                        break
                say(f"Trivia {tag}: {got['new']} new, {got['seen']} looked at")
    finally:
        _report(tags, log, stamp)
    say(f"Trivia: {sum(g['new'] for g in log.values())} new questions kept, {store.trivia_count()} held -> {REPORT}")
    return log


def _report(tags, log, stamp):
    lines = [f"trivia --tags {','.join(tags)}", f"Run {stamp}", ""]
    for tag in tags:
        got = log.get(tag)
        if got is None:
            lines.append(f"{tag}: not reached")
            continue
        lines.append(f"{tag}: {got['new']} new kept, {got['seen']} looked at")
        lines += [f"  turned away, {WHY.get(why, why)}: {n}" for why, n in sorted(got["turned"].items())]
        if got["failed"]:
            lines.append(f"  failed: {got['failed']} (run again for this tag)")
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
