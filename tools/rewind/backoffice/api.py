"""The back office's JSON API (back-office design 3): one function per endpoint, JSON in, JSON out, library and
service calls only. `ROUTES` maps (method, path) to a function: a GET's takes the query ({name: value}), a POST's the
body (a dict); each returns (status, JSON-able answer). Reads take no lock.

A request the page got wrong is a 422 with `{"problems": [{"field", "message"}]}`, so the page shows each beside its
field; a reason not tied to one field (no such item) is a problem on the field it came from.
"""
import json
import threading
import time
from dataclasses import replace

from ..library import link_titles, select
from ..library.link_requests import KINDS, Problem, check, parse_link
from ..library.profiles import all_profile_ids, read_profile
from ..library.schedulable import describe, view
from ..library.sources.archive import download_url
from ..library.sources.fetch import Unavailable
from ..library.sources.tmdb import tmdb_search_movie
from ..library.sources.tvmaze import tvmaze_search
from ..library.steps import resolve, tag
from ..library.steps.find_links import Divert, item, linked_file
from ..library.tags import ESTIMATE_MARK, expand
from ..library.text import name_key
from ..library.title_values import BadValues
from ..services import backup, link_request, quiz_strikes, viewer_reports
from ..services import request as request_service
from ..services import title_values as values_service
from ..services import upload_excludes as excludes_service
from ..store import copies, lock, lookups, owner_requests, title_values, titles, upload_excludes
from ..store.titles import event_fold
from .forms import SEARCH_SKIPS, from_request, problems_json, to_request, to_search_request
from .jobs import JOBS, Already, Full, NotWaiting, Refused

CHOICES = ("first_shown_on_channels", "countries", "ratings", "audiences", "formats", "seasonal_kinds")
LISTING_PAGE = {"tvmaze": "https://www.tvmaze.com/shows/{}", "tmdb-movie": "https://www.themoviedb.org/movie/{}",
                "tmdb-tv": "https://www.themoviedb.org/tv/{}"}


def problem(field, message, status=422):
    return status, {"problems": [{"field": field, "message": message}]}


def _year(text):
    text = (text or "").strip()
    return int(text) if text.isdigit() else None


# ---------- GET /api/lookups ----------

def get_lookups(query):
    """Every choice list (R2.1), from the database's lookup tables: the kinds a link can be asked for as, genres
    nested as the genre table nests them (a genre, then its sub-genres), and the rest by name."""
    genres = []
    for g in lookups.genre_table():
        if g["parent"] is None:
            genres.append({"name": g["name"], "subs": []})
        else:
            next(x for x in genres if x["name"] == g["parent"])["subs"].append(g["name"])
    kinds = [k for k in lookups.names("title_kinds") if k in KINDS]
    return 200, {"kinds": kinds, "genres": genres, **{name: lookups.names(name) for name in CHOICES}}


# ---------- GET /api/item ----------

def get_item(query):
    """The item a link names and its playable videos (R3.1): title, description, date, each video's file, original,
    length and download link, and `selected`, the file a download link (or a one-video item) settles."""
    try:
        identifier, named = parse_link(query.get("link"))
    except ValueError as e:
        return problem("link", str(e))
    excluded = upload_excludes.of(identifier)
    if excluded:
        return problem("link", upload_excludes.refusal(excluded["reason"]))
    it = item(identifier)
    if isinstance(it, Divert):
        return problem("link", it.reason)
    videos = [{"file": v["file"]["name"], "original": v["original"]["name"], "length": v["length"],
               "link": download_url(identifier, v["file"]["name"])} for v in it.videos]
    chosen = linked_file(it, named)
    if named and isinstance(chosen, Divert):
        return problem("file", chosen.reason)
    return 200, {"identifier": identifier, "title": it.title, "description": it.description,
                 "date": it.metadata.get("date"), "videos": videos,
                 "selected": None if isinstance(chosen, Divert) else chosen["file"],
                 "why_not_selected": chosen.reason if isinstance(chosen, Divert) else None}


# ---------- GET /api/file-checks ----------

def get_file_checks(query):
    """Plays? English? (R3.2) on the chosen file, nothing saved."""
    identifier, file_name = (query.get("identifier") or "").strip(), (query.get("file") or "").strip()
    if not identifier or not file_name:
        return problem("file", "choose a file")
    it = item(identifier)
    if isinstance(it, Divert):
        return problem("link", it.reason)
    if not any(file_name in (v["file"]["name"], v["original"]["name"]) for v in it.videos):
        return problem("file", f"no playable file {file_name} in {identifier}")
    found = link_request.file_checks(it, file_name)
    return 200, {"plays": found["plays"], "language": found["language"], "mismatch": found["mismatch"],
                 "ok": found["why"] is None, "why": found["why"]}


# ---------- GET /api/listings ----------

def _held(key):
    t = titles.title(key)
    return (key, len(copies.of_title(key))) if t else (None, 0)


def _shows(name, window, widen=False):
    out = []
    for c in resolve.show_candidates(name, window, tvmaze_search, widen=widen):
        key, n = _held(f"tvmaze:{c['id']}")
        out.append({"source": "tvmaze", "id": c["id"], "name": c["name"], "years": [c["year"], c.get("end")],
                    "country": c.get("country"), "exact": c["exact"], "url": LISTING_PAGE["tvmaze"].format(c["id"]),
                    "held": key, "copies": n})
    return out


def _films(name, window, kind, widen=False):
    out = []
    for c in resolve.film_candidates(name, window, lambda q: tmdb_search_movie(q, None), widen=widen):
        key = f"tmdb-film:{c['id']}" if kind == "film" else link_titles.event_key(c["name"], c["year"])
        held, n = _held(key)
        out.append({"source": "tmdb-movie", "id": c["id"], "name": c["name"], "years": [c["year"], c["year"]],
                    "country": None, "exact": c["exact"], "url": LISTING_PAGE["tmdb-movie"].format(c["id"]),
                    "held": held, "copies": n})
    return out


def get_listings(query):
    """The candidates for a name (R3.4), with `held` (the catalogue's title key, if it has it) and its copy count. A
    show from TVmaze; a film from TMDB; an event from both (a stand-up special TMDB lists as a film, a series of
    nights TVmaze lists as a show)."""
    kind, name = query.get("kind"), (query.get("name") or "").strip()
    if kind not in KINDS:
        return problem("kind", "choose TV show, film or event")
    if len(name) < 2:
        return 200, {"candidates": []}
    year = _year(query.get("year"))
    window = (year, year) if year else None
    try:
        found = (_shows(name, window) if kind in ("show", "event") else []) + \
                (_films(name, window, kind) if kind in ("film", "event") else [])
    except Unavailable as e:
        return problem("listing", f"a listing service isn't answering just now ({e})", 503)
    return 200, {"candidates": sorted(found, key=lambda c: (not c["exact"], c["years"][0] or 9999))}


# ---------- GET /api/find (R7.1, R7.2) ----------

KIND_OF_SOURCE = {"tvmaze": "show", "tmdb-movie": "film", "tmdb-tv": "show"}


def _held_as_event(c):
    """A TMDB film the catalogue holds as an event (a stand-up special saved as one): (key, copies) or (None, 0)."""
    return _held(link_titles.event_key(c["name"], c["years"][0]))


def get_find(query):
    """The page's first step (R7.1): TVmaze's shows and TMDB's films for a name together, each with the kind its source
    implies (R7.2), held ones marked with their copy count (a TMDB film held as an event too); the held titles whose
    name holds it that no listing matched (an unlisted title); and the held events. Names under 2 letters ask nothing.
    `searched` says a search ran, so the page can offer to add manually when nothing came back."""
    name = (query.get("name") or "").strip()
    if len(name) < 2:
        return 200, {"candidates": [], "held": [], "events": [], "searched": False}
    year = _year(query.get("year"))
    window = (year, year) if year else None
    try:
        found = _shows(name, window, widen=True) + _films(name, window, "film", widen=True)
    except Unavailable as e:
        return problem("name", f"a listing service isn't answering just now ({e})", 503)
    for c in found:
        c["kind"] = KIND_OF_SOURCE[c["source"]]
        if c["source"] == "tmdb-movie" and not c["held"]:
            key, n = _held_as_event(c)
            if key:
                c.update(held=key, copies=n, kind="event")
    # TVmaze's shows before TMDB's films (TMDB lists a show's specials and video releases as films, and they buried
    # the show itself); each exact names first, then oldest first
    candidates = sorted(found, key=lambda c: (c["source"] != "tvmaze", not c["exact"], c["years"][0] or 9999))
    matched = {c["held"] for c in candidates if c["held"]}
    wanted = event_fold(name)
    kinds = titles.kinds()
    held = [{"key": key, "name": n, "kind": kinds.get(key), "copies": len(copies.of_title(key))}
            for key, n in titles.names().items()
            if key not in matched and kinds.get(key) in ("show", "film") and wanted in event_fold(n)]
    return 200, {"candidates": candidates, "held": sorted(held, key=lambda h: h["name"].lower()),
                 "events": titles.event_titles(name), "searched": True}


# ---------- GET /api/events ----------

def get_events(query):
    """The held event titles whose name holds `q` (R3.6), for choosing an existing tournament."""
    return 200, {"events": titles.event_titles(query.get("q") or "")}


# ---------- GET /api/backup ----------

def get_backup(query):
    """When the last backup was made, and how many back-office saves have been made since (R4.3)."""
    when = backup.latest()
    return 200, {"latest": when, "saves_since": len(owner_requests.since(when or "")),
                 "folder_set": backup.folder() is not None}


# ---------- POST /api/preview ----------

PREVIEW_FOR = 300            # seconds a preview is kept (the same form asked again doesn't fetch again)
_previews, _previews_lock = {}, threading.Lock()
SUGGEST_EVENT = {"Stand-up", "Live Music"}   # a TMDB film of these is an event here (owner, 8 Nov 2026; R3.5b)
LABEL_FIELDS = ("genres", "subjects", "countries", "rating", "audience", "first_shown_on", "format", "animated",
                "dayparts")


def _labels_of(title):
    """A built title's labels as the page shows them, the rating marked `*` when guessed."""
    t = view(title)
    labels = title.get("labels") or {}
    out = {f: t.get(f) for f in LABEL_FIELDS if f in t or f in labels}
    out["subjects"] = [g["name"] for g in labels.get("genres") or [] if g.get("role") == "subject"]
    out["dayparts"] = labels.get("dayparts") or []
    out["rating_guessed"] = labels.get("rating_source") == "guess"
    out["rating_shown"] = (t.get("rating") or "") + (ESTIMATE_MARK if out["rating_guessed"] else "")
    out["year"] = title.get("year")
    out["after_watershed"] = False   # (the rules never say it: it's only ever the owner's value, retire-hand-lists R1)
    return out


def selectable(title):
    """A built (store-shaped) title as select reads it: flat labels, episodes as (season, number, aired), seasons
    with their first year, and every episode counted as there to watch (the save brings the copy). Completeness isn't
    known until the copy is saved and measured, so a channel with a minimum completeness may turn it away here."""
    t = view(title)
    episodes = [{"season": e.get("season_number"), "number": e.get("episode_number"), "aired": e.get("aired"),
                 "special": bool(e.get("special")), "available": True, "rating": e.get("rating")}
                for e in title.get("episodes") or []]
    seasons = {}
    for e in episodes:
        year = int(e["aired"][:4]) if (e.get("aired") or "")[:4].isdigit() else None
        if e["season"] is not None and year is not None:
            seasons[e["season"]] = min(year, seasons.get(e["season"], year))
    return {**t, "episodes": episodes, "seasons": [{"number": n, "year": y} for n, y in sorted(seasons.items())],
            "episodes_available": len(episodes), "available": True, "completeness": None,
            "renown": title.get("renown") or {}}


def channels_for(title):
    """Every channel of every profile, and whether it would take the title: [{profile, profile_name, number, name,
    takes, why}] (R3.9). `why` is select.why_not_shown's phrase for one that wouldn't (its films setting, then
    the label filters)."""
    t = selectable(title)
    out = []
    for pid in all_profile_ids():
        profile = read_profile(pid)
        for ch in profile["channels"]:
            why = select.why_not_shown(t, ch)
            out.append({"profile": pid, "profile_name": profile["name"], "number": ch["number"],
                        "name": ch.get("name") or f"Channel {ch['number']}", "takes": why is None, "why": why})
    return out


def suggested_kind(request, worked):
    """The kind the listing suggests (R3.5b): a TMDB film whose worked-out genres are stand-up or a concert is an
    event here. (kind, why) or (None, None)."""
    if request.kind == "film" and request.listing and request.listing.source == "tmdb-movie" \
            and SUGGEST_EVENT & expand(worked.get("genres") or []):
        return "event", "TMDB lists this as a film; stand-up and concerts are events here"
    return None, None


def _episodes(title):
    return [{"season": e.get("season_number"), "number": e.get("episode_number"), "title": e.get("title"),
             "aired": e.get("aired"), "special": bool(e.get("special"))} for e in title.get("episodes") or []]


def post_preview(body):
    """The title as it would be saved, without writing (R3.5, R3.8, R3.9): its labels (and, for a listed title, the
    values worked out before the owner changed any), its episodes, what the schedule still lacks, the channels that
    would take it and why the rest wouldn't, and the kind the listing suggests. A form that breaks a rule, or a value
    not in the lookups, is a 422 naming its field."""
    request, problems = to_request(body, preview=True)
    if not problems:
        problems = check(request, {name: lookups.names(name) for name in link_request.CHECKED_LOOKUPS})
        if request.kind == "show" and request.spot is None:   # (the episode is chosen from this preview's list)
            problems = [p for p in problems if p.field != "spot"]
        if not request.link:   # (no link yet: asked for last, or a search finds the copies)
            problems = [p for p in problems if p.field not in ("link", "file")]
    if problems:
        return 422, {"problems": problems_json(problems)}
    cache_key = json.dumps(body, sort_keys=True, default=str)
    with _previews_lock:
        hit = _previews.get(cache_key)
        if hit and time.monotonic() - hit[0] < PREVIEW_FOR:
            return 200, hit[1]
    built = link_titles.build(request)
    if isinstance(built, Divert):
        return problem("listing" if request.listing else "title", built.reason)
    worked = _labels_of(built.title)
    if request.listing and request.labels:   # the values before the owner's changes, for "worked out: …"
        plain = link_titles.build(replace(request, labels={}, overrides={}))
        if not isinstance(plain, Divert):
            worked = _labels_of(plain.title)
    kind, why = suggested_kind(request, worked)
    answer = {"title": {"key": built.title["key"], "kind": built.title["kind"], "name": built.title["name"],
                        "year": built.title.get("year"), "summary": built.title.get("summary"),
                        "wikipedia_link": built.title.get("wikipedia_link"), "held": built.held,
                        "renown": (built.title.get("renown") or {}).get("score")},
              "labels": _labels_of(built.title), "worked_out": worked, "episodes": _episodes(built.title),
              "spot": list(built.spot) if built.spot else None, "episode": built.episode,
              "missing": built.missing, "channels": channels_for(built.title),
              "suggested_kind": kind, "suggested_why": why}
    with _previews_lock:
        now = time.monotonic()
        for k in [k for k, (at, _) in _previews.items() if now - at >= PREVIEW_FOR]:
            del _previews[k]
        _previews[cache_key] = (now, answer)
    return 200, answer


# ---------- POST /api/save and /api/replace ----------

_saving = threading.Lock()   # one save at a time in this server, as well as the write lock between processes


def _checked(form):
    """(request, None) for a form that passes every check, else (None, a 422 answer)."""
    request, problems = to_request(form)
    if not problems:
        problems = check(request, {name: lookups.names(name) for name in link_request.CHECKED_LOOKUPS})
    if problems:
        return None, (422, {"problems": problems_json(problems)})
    return request, None


def _schema_command_running():
    """A 409 answer if `migrate-schema` is running (it runs alone: write-lock R1.3), else None."""
    busy = next((h for h in lock.holders() if h["command"] in lock.EXCLUSIVE), None)
    if busy is None:
        return None
    return 409, {"error": f"`{busy['command']}` is running (pid {busy['pid']} on {busy['host']}, since "
                          f"{busy['since']}): wait for it to finish.",
                 "holder": {"command": busy["command"], "since": busy["since"]}}


def _locked_save(request, replacing=None):
    """save_one, one save at a time in this server. No run guard: the save is one short transaction, and other
    commands running alongside don't stop it (write-lock R2.3); only a schema command does (409). The page keeps the
    form."""
    refused = _schema_command_running()
    if refused:
        return refused
    with _saving:
        saved = link_request.save_one(request, replacing=replacing)
    if isinstance(saved, Divert):
        return problem("save", saved.reason)
    with _previews_lock:
        _previews.clear()   # (what's held has changed)
    return 200, {"title_key": saved.title_key, "name": (titles.title(saved.title_key) or {}).get("name"),
                 "spot": list(saved.spot), "copy_id": saved.copy_id, "outcome": saved.outcome}


def post_save(body):
    """Check the form again and save it (R3.10): the title, its copy and the request record, in one transaction."""
    request, refused = _checked(body)
    return refused or _locked_save(request)


def what_would_go(key):
    """A held title as the replace prompt shows it: what deleting it removes (files and archive items stay)."""
    t = titles.title(key)
    if t is None:
        return None
    return {"key": key, "name": t["name"], "kind": t["kind"], "year": t.get("year"),
            "episodes": len(t.get("episodes") or []), "copies": len(copies.of_title(key)),
            "genres": [g["name"] for g in (t.get("labels") or {}).get("genres") or [] if g.get("role") == "genre"],
            "origin": t.get("origin")}


def post_replace(body):
    """A wrong held title (R5.2): `{replace, form, confirm}`. Without `confirm: true`, what would go and nothing
    deleted; with it, the title deleted and the form saved in the same transaction."""
    key = body.get("replace")
    going = what_would_go(key) if isinstance(key, str) else None
    if going is None:
        return problem("replace", f"no title {key!r} to replace")
    request, refused = _checked(body.get("form") or {})
    if refused:
        return refused
    if body.get("confirm") is not True:
        return 200, {"would_delete": going, "deleted": False}
    status, answer = _locked_save(request, replacing=key)
    if status == 200:
        answer = {**answer, "deleted": going}
    return status, answer


# ---------- POST /api/request and GET /api/jobs (R7.4, R7.5); the queue (R7.10) ----------

def _name_of(body):
    """The title's name as the page knows it, for the queue's list only (the job puts the listing's in once it has it)."""
    name = body.get("name") if isinstance(body, dict) else None
    return name.strip()[:120] or None if isinstance(name, str) else None


def _start_job(label, work, name):
    """Start a job, or queue it behind the one running (R7.10): 202 with its id, and its place in the queue while it
    waits. The same work running or waiting already: 202 with that job's id (`already`). 409 when the queue is full,
    or when nothing runs and another command holds the write lock (nothing started or queued)."""
    try:
        job = JOBS.start(label, work, name)
    except Already as e:
        return 202, {"job": e.job.id, "already": True, "position": JOBS.view(e.job)["position"]}
    except Full as e:
        return 409, {"error": str(e)}
    except lock.Locked as e:
        return 409, {"error": str(e), "holder": {"command": e.holder["command"], "since": e.holder["since"]}}
    return 202, {"job": job.id, "position": JOBS.view(job)["position"]}


def _search_problems(request):
    return [p for p in check(request, {name: lookups.names(name) for name in link_request.CHECKED_LOOKUPS})
            if p.field not in SEARCH_SKIPS]


def post_request(body):
    """Save a show's or film's information and search archive.org for its copies, as a background job (R7.4): the
    form checked (422 by field), then the job started, or queued behind the one running (R7.10), and its id answered
    (`_start_job`). The body may carry the title's `name`, shown in the queue."""
    request, problems = to_search_request(body)
    if not problems:
        problems = _search_problems(request)
    if problems:
        return 422, {"problems": problems_json(problems)}
    record = {**from_request(request), "labels": {**link_titles.stored_labels(request.labels),
                                                  **({"year": request.labels["year"]} if "year" in request.labels
                                                     else {})}}

    def work(job):
        job.say("Getting the listing")
        built = link_titles.build(request)
        if isinstance(built, Divert):
            raise Refused(built.reason)
        if built.missing:
            raise Refused(describe(built.missing))
        job.name = built.title["name"]
        job.say(f"Saving {built.title['name']} and searching archive.org for its copies")
        out = request_service.request_one(built.title, record, job.step)
        with _previews_lock:
            _previews.clear()   # (what's held has changed)
        job.say("Done")
        return {**out, "name": built.title["name"], "kind": built.title["kind"]}

    return _start_job(f"{request.kind} {request.listing.source} {request.listing.id}", work, _name_of(body))


def post_recheck(body):
    """Search archive.org again for a held show's or film's copies (R7.8, "Search for more copies?"), as a background
    job: `{key}`. 422 for a title the catalogue doesn't hold or an event (nothing searches for events); queued as a
    request."""
    key = body.get("key")
    title = titles.title(key) if isinstance(key, str) else None
    if title is None:
        return problem("key", f"no title {key!r} held")
    if title["kind"] not in ("show", "film"):
        return problem("key", f"{title['name']} is a {title['kind']}: only a TV show or a film is searched for")

    def work(job):
        job.say(f"Searching archive.org for more copies of {title['name']}")
        out = request_service.recheck_one(key, job.step)
        with _previews_lock:
            _previews.clear()
        job.say("Done")
        return {**out, "name": title["name"], "kind": title["kind"]}

    return _start_job(f"recheck {key}", work, title["name"])


def get_jobs(query):
    """A job's state (queued with its place, running, done, failed or cancelled), its lines, where it's got to, and
    its result or error; with no id, the running job (or none) and the queue, first to run first."""
    if not query.get("id"):
        running = JOBS.running()
        return 200, {"job": JOBS.view(running) if running else None,
                     "queue": [JOBS.view(job) for job in JOBS.waiting()]}
    job = JOBS.get(query["id"])
    if job is None:
        return problem("job", f"no job {query['id']}", 404)
    return 200, {"job": JOBS.view(job)}


def post_job_cancel(body):
    """`{id}`: take a waiting job out of the queue (R7.10). 409 for one already running or ended: a running search
    isn't stopped part way."""
    job_id = body.get("id")
    if JOBS.get(job_id) is None:
        return problem("id", f"no job {job_id}", 404)
    try:
        job = JOBS.cancel(job_id)
    except NotWaiting as e:
        return 409, {"error": str(e)}
    return 200, {"job": JOBS.view(job)}


# ---------- GET /api/title and POST /api/title-values (title-values R4.2) ----------

def _values_of(key):
    return {f: {"value": d["value"], "source": d["source"], "set_at": d["set_at"], "note": d["note"],
                "from_request": d["request_id"] is not None} for f, d in title_values.details_of(key).items()}


def _rated_episodes(title):
    """The title's episodes with each one's own rating (a season rated by hand rates its episodes)."""
    return [{**e, "rating": t.get("rating")} for e, t in zip(_episodes(title), title.get("episodes") or [])]


def get_titles(query):
    """Every held title as a row of the Titles report (title-values R4.2), sorted by name: the page filters and
    sorts them itself, as the site's catalogue page does. Each row: key, name, kind, year, copies, rating (`*` when
    guessed), first shown on, genres and subjects, the fields the owner has set, `added` (when it was requested, else
    when its first copy was placed; worked out, nothing stored) and `last_copy` (when its newest copy was placed)."""
    names = titles.names()
    keys = sorted(names, key=lambda k: (name_key(names[k]), k))
    loaded, values, placed = titles.titles(keys), title_values.all_values(), copies.placed_dates()
    rows = []
    for key in keys:
        t = loaded.get(key)
        if t is None:
            continue
        labels = _labels_of(t)
        rows.append({"key": key, "name": t["name"], "kind": t["kind"], "year": t.get("year"),
                     "copies": len(copies.of_title(key)), "rating": labels.get("rating_shown") or None,
                     "first_shown_on": labels.get("first_shown_on"), "genres": labels.get("genres") or [],
                     "subjects": labels.get("subjects") or [], "values": sorted(values.get(key, {})),
                     "added": t.get("requested_at") or placed.get(key, (None, None))[0],
                     "last_copy": placed.get(key, (None, None))[1],
                     "after_watershed": values.get(key, {}).get("after_watershed") is True})
    return 200, {"rows": rows}


def _copies_of(key):
    """A title's copies for the Titles page: each one's id, where it goes (series and episode, or none), its
    archive.org item and file with their links, and its state (plays, marked wrong, displaced by a better copy)."""
    out = []
    for c in copies.of_title(key):
        identifier, file_name = c["file_key"]
        f = c.get("file") or {}
        out.append({"id": c["id"], "season": c.get("season_number"), "episode": c.get("episode_number"),
                    "identifier": identifier, "file": file_name,
                    "item_url": f"https://archive.org/details/{identifier}", "file_url": download_url(identifier,
                                                                                                       file_name),
                    "playable": f.get("playable"), "wrong": c.get("wrong_reason"),
                    "replaced_by": c.get("replaced_by"), "how": c.get("how")})
    return out


def get_title(query):
    """A held title for the values page: its name, kind and year; each label as stored now and as the rules alone
    work it out (clearing a value puts that back); the owner's values with their source, note and when set; its
    episodes and seasons (for season ratings and specials)."""
    key = query.get("key")
    t = titles.title(key) if key else None
    if t is None:
        return problem("key", f"no title {key!r} held", 404)
    worked = tag.worked_out(key)
    return 200, {"title": {"key": key, "kind": t["kind"], "name": t["name"], "year": t.get("year"),
                           "copies": len(copies.of_title(key)), "wikipedia_link": t.get("wikipedia_link")},
                 "copies": _copies_of(key),
                 "labels": _labels_of(t), "worked_out": _labels_of(worked) if worked else None,
                 "values": _values_of(key), "episodes": _rated_episodes(t)}


def post_title_values(body):
    """`{key, set: {field: value}, clear: [field], notes: {field: note}}`: each value checked (422 by field), then
    written, cleared and the title tagged again in one transaction. Answers the new labels and values. No run guard
    (as a save): refused only while a schema command runs (409)."""
    key = body.get("key")
    if not isinstance(key, str) or titles.title(key) is None:
        return problem("key", f"no title {key!r} held", 404)
    set_values, clear, notes = body.get("set") or {}, body.get("clear") or [], body.get("notes") or {}
    if not isinstance(set_values, dict) or not isinstance(clear, list) or not isinstance(notes, dict):
        return problem("values", "set and notes should be objects, clear a list")
    refused = _schema_command_running()
    if refused:
        return refused
    try:
        with _saving:
            saved = values_service.save(key, set_values, clear, notes)
    except BadValues as e:
        return 422, {"problems": [{"field": f, "message": m} for f, m in e.problems]}
    with _previews_lock:
        _previews.clear()
    return 200, {"labels": _labels_of(saved), "values": _values_of(key), "episodes": _rated_episodes(saved),
                 "wikipedia_link": saved.get("wikipedia_link"), "copies": _copies_of(key)}


# ---------- POST /api/copy-wrong and /api/copy-replace (the Titles page's copies) ----------

def _copy_of(key, copy_id):
    return next((c for c in copies.of_title(key) if c["id"] == copy_id), None) if isinstance(key, str) else None


def _mark_wrong(copy_id, why):
    """Mark a copy wrong and revive its spot's displaced siblings, in one transaction (the mark-wrong path); logged."""
    spot, revived = viewer_reports.mark_copy_wrong(copy_id, why)
    viewer_reports.log_revive(copy_id, why, spot, revived)
    return revived


def post_copy_wrong(body):
    """`{key, copy_id, reason}`: mark one of a title's copies wrong (it stops playing; reversible), reviving any copy
    of the same spot it displaced. Answers the title's copies as they are now."""
    key, copy_id = body.get("key"), body.get("copy_id")
    copy = _copy_of(key, copy_id)
    if copy is None:
        return problem("copy", f"no copy {copy_id!r} of {key!r}", 404)
    if copy.get("wrong_reason"):
        return problem("copy", f"copy {copy_id} is already marked wrong ({copy['wrong_reason']})")
    refused = _schema_command_running()
    if refused:
        return refused
    reason = (body.get("reason") or "").strip()
    with _saving:
        revived = _mark_wrong(copy_id, f"hand: {reason or 'deleted on the Titles page'}")
    with _previews_lock:
        _previews.clear()
    return 200, {"revived": revived, "copies": _copies_of(key)}


def spot_form(title, season, number, link, file_name):
    """The save-by-link form that puts `link` on one spot of a held title (item-links design 1): the title's listing
    (or, unlisted, its name and the labels it was given), and the spot's series and episode (an event's who and date;
    a film has none). A list of Problems for a spot that can't take a link here."""
    kind = title["kind"]
    if kind == "segment":
        return None, [Problem("copy", "an off-air tape can't take a link here")]
    form = {"link": link, "file": file_name or None, "kind": kind, "labels": {}, "overrides": {}}
    episode = next((e for e in title.get("episodes") or []
                    if e.get("season_number") == season and e.get("episode_number") == number), None)
    if kind == "show":
        if season is None or number is None or episode is None:
            return None, [Problem("spot", f"{title['name']} has no episode {season}x{number} listed")]
        form["spot"] = {"season": season, "episode": number}
        listing = {"source": "tvmaze", "id": title["tvmaze_id"]} if title.get("tvmaze_id") else None
    elif kind == "film":
        listing = {"source": "tmdb-movie", "id": title["tmdb_id"]} if title.get("tmdb_id") else None
    else:
        if episode is None:
            return None, [Problem("spot", f"{title['name']} has no match or night {season}x{number}")]
        form["spot"] = {"who": episode.get("title"), "date": episode.get("aired")}
        listing = ({"source": "tmdb-movie", "id": title["tmdb_movie_id"]} if title.get("tmdb_movie_id") else
                   {"source": "tmdb-tv", "id": title["tmdb_tv_id"]} if title.get("tmdb_tv_id") else
                   {"source": "tvmaze", "id": title["tvmaze_id"]} if title.get("tvmaze_id") else None)
    form["listing"] = listing
    if listing is None:   # (added by hand: its name, and the labels an unlisted title needs, as it holds them)
        labels = _labels_of(title)
        form["title"] = title["name"]
        form["labels"] = {k: v for k, v in {"genres": labels.get("genres"), "first_shown_on": labels.get("first_shown_on"),
                                            "countries": labels.get("countries"), "year": title.get("year")}.items()
                          if v not in (None, [], "")}
    return form, []


def replacement_form(title, copy, link, file_name):
    """The form that puts `link` where `copy` is (its spot: `spot_form`)."""
    if title["kind"] == "show" and (copy.get("season_number") is None or copy.get("episode_number") is None):
        return None, [Problem("copy", "this copy isn't on an episode: delete it, then add the right link")]
    form, problems = spot_form(title, copy.get("season_number"), copy.get("episode_number"), link, file_name)
    if problems and problems[0].field == "spot":
        return None, [Problem("copy", "this copy isn't on an episode: delete it, then add the right link")]
    return form, problems


def post_copy_add(body):
    """`{key, season, episode, link, file}`: give an episode (or, with no season and episode, a film) a copy from an
    archive.org link (item-links R1). Checked as the add page's links are; nothing is marked wrong. A refusal writes
    nothing. Answers the title's copies."""
    key = body.get("key")
    title = titles.title(key) if isinstance(key, str) else None
    if title is None:
        return problem("key", f"no title {key!r} held", 404)
    season, number = body.get("season"), body.get("episode")
    if title["kind"] == "film" and (season is not None or number is not None):
        return problem("spot", "a film has no series or episode")
    form, problems = spot_form(title, season, number, body.get("link"), body.get("file"))
    if problems:
        return 422, {"problems": problems_json(problems)}
    request, refused = _checked(form)
    if refused:
        return refused
    status, answer = _locked_save(request)
    if status != 200:
        return status, answer
    return 200, {"copy_id": answer["copy_id"], "outcome": answer["outcome"], "copies": _copies_of(key)}


def post_copy_replace(body):
    """`{key, copy_id, link, file}`: put another archive.org link where a copy is. The link is checked as the add page's
    are (plays, in English, the right file) and saved as a copy of the same spot, then the old copy is marked wrong.
    A refusal writes nothing and leaves the old copy as it was."""
    key, copy_id = body.get("key"), body.get("copy_id")
    copy = _copy_of(key, copy_id)
    if copy is None:
        return problem("copy", f"no copy {copy_id!r} of {key!r}", 404)
    title = titles.title(key)
    form, problems = replacement_form(title, copy, body.get("link"), body.get("file"))
    if problems:
        return 422, {"problems": problems_json(problems)}
    request, refused = _checked(form)
    if refused:
        return refused
    status, answer = _locked_save(request)
    if status != 200:
        return status, answer
    if answer["copy_id"] != copy_id:
        with _saving:
            _mark_wrong(copy_id, f"hand: replaced on the Titles page by copy {answer['copy_id']}")
    return 200, {"copy_id": answer["copy_id"], "outcome": answer["outcome"], "copies": _copies_of(key)}


# ---------- GET /api/item-preview and POST /api/item-save (item-links R2, R3) ----------

def _item_of(link):
    """The identifier an archive.org link names (a link to one file still means its whole item), or a 422."""
    try:
        identifier, _ = parse_link(link)
    except ValueError as e:
        return None, problem("link", str(e))
    return identifier, None


def get_item_preview(query):
    """Where each video of an archive.org item would go on a held show or film, and what would happen there (nothing
    written): `request.item_preview`."""
    identifier, refused = _item_of(query.get("link"))
    if refused:
        return refused
    try:
        return 200, request_service.item_preview(query.get("key") or "", identifier)
    except KeyError as e:
        return problem("key", str(e).strip("'\""), 404)
    except request_service.ItemRefused as e:
        return problem("link", str(e))
    except Unavailable as e:
        return problem("link", f"archive.org isn't answering just now ({e})", 503)


def post_item_save(body):
    """`{key, link, rows}`: save the owner's chosen rows of an item as copies, as a background job (each video
    link-checked first: R3.1). Each row `{file, season, episode, how, replaces, instead}`: `instead` is a copy the
    owner chose to replace with this one ("use this instead"), marked wrong once the new copy is saved. 202 with the
    job's id; queued behind a running search (R7.10), as a request is."""
    key = body.get("key")
    title = titles.title(key) if isinstance(key, str) else None
    if title is None:
        return problem("key", f"no title {key!r} held", 404)
    identifier, refused = _item_of(body.get("link"))
    if refused:
        return refused
    rows = body.get("rows")
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        return problem("rows", "rows should be a list of the videos chosen")
    refused = _schema_command_running()
    if refused:
        return refused
    held_ids = {c["id"] for c in copies.of_title(key)}
    instead = {r["file"]: r["instead"] for r in rows if r.get("instead") is not None}
    if any(i not in held_ids for i in instead.values()):
        return problem("rows", "a copy to replace isn't one of this title's")
    service_rows = [{k: r.get(k) for k in ("file", "season", "episode", "how", "replaces")} for r in rows]

    def work(job):
        job.say(f"Checking {len(service_rows)} videos from {identifier}")
        try:
            out = request_service.item_save(key, identifier, service_rows, job.step)
        except request_service.ItemRefused as e:
            raise Refused(str(e)) from None
        marked = []
        saved_files = {x["file"] for x in out["saved"]}
        for file_name, copy_id in instead.items():
            if file_name in saved_files:
                with _saving:
                    _mark_wrong(copy_id, f"hand: replaced on the Titles page by {identifier}/{file_name}")
                marked.append(copy_id)
        with _previews_lock:
            _previews.clear()
        job.say("Done")
        return {**out, "marked_wrong": marked, "name": title["name"], "copies": _copies_of(key)}

    return _start_job(f"item {identifier} for {key}", work, f"{title['name']}: {identifier}")


# ---------- upload excludes (upload-excludes design 4) ----------

def _identifier(given):
    """(identifier, None) from an archive.org link or a bare identifier, else (None, a 422 answer)."""
    try:
        identifier, _ = parse_link(given.get("identifier") or given.get("link"))
    except ValueError:
        return None, problem("identifier", "give an archive.org link or identifier")
    return identifier, None


def get_excludes(query):
    """Every exclude, newest first, for the Excluded page."""
    return 200, {"rows": upload_excludes.rows()}


def get_exclude_copies(query):
    """`?identifier=` (or `link=`): the upload's live copies, which excluding it would mark wrong, and the exclude
    already held, if any."""
    identifier, refused = _identifier(query)
    if refused:
        return refused
    return 200, {"identifier": identifier, "copies": excludes_service.copies_of(identifier),
                 "excluded": upload_excludes.of(identifier)}


def post_exclude(body):
    """`{identifier | link, reason, note}`: never use this upload. Its live copies are marked wrong (their spots
    revived) in the same transaction. No run guard, as with every save; refused only while a schema command runs."""
    identifier, refused = _identifier(body)
    if refused:
        return refused
    reason = (body.get("reason") or "").strip()
    if not reason:
        return problem("reason", "say why it's never to be used")
    refused = _schema_command_running()
    if refused:
        return refused
    with _saving:
        done = excludes_service.exclude(identifier, reason, body.get("note"))
    with _previews_lock:
        _previews.clear()   # (what's held has changed)
    return 200, {"identifier": identifier, **done}


def post_exclude_lift(body):
    """`{identifier}`: lift an exclude, so later searches may find the upload again. No copy changes."""
    identifier, refused = _identifier(body)
    if refused:
        return refused
    refused = _schema_command_running()
    if refused:
        return refused
    with _saving:
        lifted = excludes_service.lift(identifier)
    if not lifted:
        return problem("identifier", f"{identifier} isn't excluded", 404)
    return 200, {"identifier": identifier, "lifted": True}


# ---------- the quiz's questions (the Quiz page, teletext-games R8) ----------

def get_quiz(query):
    """Every question there is now, trivia and the catalogue's, each with whether it's struck."""
    return 200, {"rows": quiz_strikes.questions()}


def _question_id(body):
    qid = body.get("id")
    if not isinstance(qid, str) or not qid.strip():
        return None, problem("id", "say which question")
    return qid.strip(), None


def post_quiz_strike(body):
    """`{id, why}`: strike a question, left out of the days not yet begun and the practice pool at the next `quiz`."""
    qid, refused = _question_id(body)
    if refused:
        return refused
    why = body.get("why")
    if not isinstance(why, str) or not why.strip():
        return problem("why", "say why it's struck")
    refused = _schema_command_running()
    if refused:
        return refused
    with _saving:
        quiz_strikes.strike(qid, why)
    return 200, {"id": qid, "struck": True}


def post_quiz_lift(body):
    """`{id}`: lift a strike; the next `quiz` may ask it again."""
    qid, refused = _question_id(body)
    if refused:
        return refused
    refused = _schema_command_running()
    if refused:
        return refused
    with _saving:
        lifted = quiz_strikes.lift(qid)
    if not lifted:
        return problem("id", f"{qid} isn't struck", 404)
    return 200, {"id": qid, "lifted": True}


# ---------- viewers' reports (the Reports page) ----------

_measured, _measured_lock = {}, threading.Lock()   # {(identifier, file): LUFS measured here}, for "Set the level"


def _report_file(given):
    """(identifier, file, None) for a request naming an upload's file, else (None, None, a 422 answer)."""
    identifier, file_name = given.get("id"), given.get("file")
    if not isinstance(identifier, str) or not identifier.strip() or not isinstance(file_name, str) or not file_name:
        return None, None, problem("file", "say which upload's file")
    return identifier.strip(), file_name, None


def get_reports(query):
    """Every upload viewers reported, open ones first (`viewer_reports.review`), each with the level measured here
    since the back office started, if any (`measured`)."""
    uploads = viewer_reports.review()
    with _measured_lock:
        for u in uploads:
            u["measured"] = _measured.get((u["id"], u["file"]))
    return 200, {"uploads": uploads, "resolutions": list(viewer_reports.RESOLUTIONS)}


def post_reports_pull(body):
    """Pull the reports made since the last one kept, from the site (wrangler, up to a few minutes), as a background
    job queued like a search. Nothing is changed by them: they wait, open, for the owner."""
    def work(job):
        job.say("Getting new reports from the site")
        try:
            pulled = viewer_reports.pull()
        except viewer_reports.PullFailed as e:
            raise Refused(str(e)) from None
        job.say("Done")
        return {"pulled": pulled}

    return _start_job("pull viewers' reports", work, "New viewers' reports")


def post_report_check(body):
    """`{id, file}`: does archive.org serve the file, and is it as long as listed? A background job (network);
    nothing is written."""
    identifier, file_name, refused = _report_file(body)
    if refused:
        return refused

    def work(job):
        job.say(f"Checking {identifier}/{file_name}")
        try:
            return viewer_reports.check_file(identifier, file_name)
        except viewer_reports.Unresolvable as e:
            raise Refused(str(e)) from None

    return _start_job(f"check {identifier}/{file_name}", work, f"Check {file_name}")


def post_report_measure(body):
    """`{id, file}`: measure the file's sound around the moments reported (ffmpeg), as a background job; the reading is
    kept here for "Set the level", and nothing is written."""
    identifier, file_name, refused = _report_file(body)
    if refused:
        return refused

    def work(job):
        job.say(f"Measuring the sound of {identifier}/{file_name}")
        try:
            got = viewer_reports.measure(identifier, file_name)
        except viewer_reports.Unresolvable as e:
            raise Refused(str(e)) from None
        if got["lufs"] is not None:
            with _measured_lock:
                _measured[(identifier, file_name)] = got["lufs"]
        return got

    return _start_job(f"measure {identifier}/{file_name}", work, f"Measure {file_name}")


def post_report_resolve(body):
    """`{id, file, reason, action, why, copy_id}`: resolve one upload's open reports of one reason (`action` one of
    viewer_reports.RESOLUTIONS; `level` takes the level measured here). The change and the reports' outcome are one
    transaction; 422 by field for one that can't be made. Answers the outcome and every upload as it is now."""
    identifier, file_name, refused = _report_file(body)
    if refused:
        return refused
    how = body.get("action")
    copy_id = body.get("copy_id")
    if copy_id is not None and (isinstance(copy_id, bool) or not isinstance(copy_id, int)):
        return problem("copy_id", "choose one of the file's copies")
    why = body.get("why")
    if why is not None and not isinstance(why, str):
        return problem("why", "say why in words")
    refused = _schema_command_running()
    if refused:
        return refused
    with _measured_lock:
        lufs = _measured.get((identifier, file_name))
    try:
        with _saving:
            done = viewer_reports.resolve(identifier, file_name, body.get("reason"), how, why=why, copy_id=copy_id,
                                          lufs=lufs)
    except viewer_reports.Unresolvable as e:
        return problem(e.field, str(e))
    if how == "level":
        with _measured_lock:
            _measured.pop((identifier, file_name), None)
    if how in ("remove", "wrong"):
        with _previews_lock:
            _previews.clear()   # (what's held has changed)
    return 200, {**done, "uploads": get_reports({})[1]["uploads"]}


ROUTES = {
    ("GET", "/api/lookups"): get_lookups,
    ("GET", "/api/item"): get_item,
    ("GET", "/api/file-checks"): get_file_checks,
    ("GET", "/api/listings"): get_listings,
    ("GET", "/api/events"): get_events,
    ("GET", "/api/backup"): get_backup,
    ("GET", "/api/find"): get_find,
    ("POST", "/api/preview"): post_preview,
    ("POST", "/api/save"): post_save,
    ("POST", "/api/replace"): post_replace,
    ("POST", "/api/request"): post_request,
    ("POST", "/api/recheck"): post_recheck,
    ("GET", "/api/jobs"): get_jobs,
    ("POST", "/api/job-cancel"): post_job_cancel,
    ("GET", "/api/title"): get_title,
    ("GET", "/api/titles"): get_titles,
    ("POST", "/api/title-values"): post_title_values,
    ("POST", "/api/copy-wrong"): post_copy_wrong,
    ("POST", "/api/copy-replace"): post_copy_replace,
    ("POST", "/api/copy-add"): post_copy_add,
    ("GET", "/api/item-preview"): get_item_preview,
    ("POST", "/api/item-save"): post_item_save,
    ("GET", "/api/excludes"): get_excludes,
    ("GET", "/api/exclude-copies"): get_exclude_copies,
    ("POST", "/api/exclude"): post_exclude,
    ("POST", "/api/exclude-lift"): post_exclude_lift,
    ("GET", "/api/quiz"): get_quiz,
    ("POST", "/api/quiz-strike"): post_quiz_strike,
    ("POST", "/api/quiz-lift"): post_quiz_lift,
    ("GET", "/api/reports"): get_reports,
    ("POST", "/api/reports-pull"): post_reports_pull,
    ("POST", "/api/report-check"): post_report_check,
    ("POST", "/api/report-measure"): post_report_measure,
    ("POST", "/api/report-resolve"): post_report_resolve,
}
