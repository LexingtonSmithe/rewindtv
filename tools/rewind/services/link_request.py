"""Saving one request by link (link-request design 9): the back office's way in. There is no command and no list
file: the back office calls `save_one` for each request the owner makes, holding the write lock for the one save.

    1. `link_requests.check` (no network): any problem diverts.
    2. The network, nothing written: the item and its one file (`find_links`), the kept checks (it plays, it's in
       English), the title (`link_titles.build`: labels, renown, Wikipedia), the schedulability check.
    3. One transaction: the archive item and file (a file the store already has keeps what it knows), the link
       state, the title (`titles.save`), the copy with its checks (method `hand-link`), `loudness_check = false` on an
       added or moved copy's file, and the `owner_requests` row.

It never runs `retire`, `request`, `schedule` or `site` (R3.6): the schedule picks the title up on its next build.
"""
from dataclasses import asdict, dataclass
from datetime import datetime, timezone

from ..library.language import detect as detect_language
from ..library.link_requests import check
from ..library.link_titles import Built, build, stored_labels
from ..library.schedulable import describe
from ..library.steps import link_check, place
from ..library.steps.find_links import Divert, item, linked_file
from ..library.title_values import write as write_values
from ..store import archive, connect, copies, lookups, owner_requests, titles, upload_excludes

CHECKED_LOOKUPS = ("title_kinds", "first_shown_on_channels", "countries", "ratings", "audiences", "formats")

HOW = "hand-link"   # the copy's match method: placed by the owner's link, not by a search (owner, 8 Nov 2026)


@dataclass(frozen=True)
class Saved:
    title_key: str
    spot: tuple            # (season, number) of the copy; (None, None) for a film
    copy_id: int
    outcome: str           # "added": a new copy (or one moved to this spot); "held": it was already there


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def file_checks(it, file_name):
    """The kept checks on one file of an item, nothing saved (link-request design 6; the back office shows them as
    soon as the file is chosen): `{plays, why, language, mismatch, state, known}`. `plays` is True, False (archive.org
    says it isn't there) or None (couldn't tell); a file the store confirmed lately isn't probed again. `language` is
    what the item's language field, title and description say (None: nothing does)."""
    key = (it.identifier, file_name)
    known = archive.files([key]).get(key)
    if known and not link_check.is_due(known, link_check.stale_before()):
        state = {"playable": known["playable"], "checked_at": known["checked_at"], "fail_count": known["fail_count"]}
    else:
        f = known or {"identifier": key[0], "file_name": key[1], "playable": None, "fail_count": 0}
        state = link_check.check(f, _now())
    plays = True if state["playable"] is True else False if state.get("dropped") or state["playable"] is False \
        else None
    language, mismatch = detect_language(it.metadata.get("language"), it.title, it.description)
    why = None
    if plays is False:
        why = f"{file_name} doesn't play (archive.org says it isn't there)"
    elif plays is None:
        why = f"couldn't tell whether {file_name} plays: archive.org isn't answering, try again later"
    elif language and language != "English":
        why = f"{it.identifier} is in {language}, not English"
    return {"plays": plays, "why": why, "language": language, "mismatch": mismatch, "state": state, "known": known}


def _kept_checks(it, chosen):
    """It plays and it's in English: (link state, language, mismatch, the stored file or None), or a Divert."""
    found = file_checks(it, chosen["file"])
    if found["why"]:
        return Divert(found["why"])
    return found["state"], found["language"], found["mismatch"], found["known"]


def _entry(it, chosen, language, built):
    """The upload as the copy checks read it (place.checks_for)."""
    return {"id": it.identifier, "file": chosen["file"], "title": it.title, "description": it.description,
            "duration": chosen["length"] or None, "kind": "film" if built.title["kind"] == "film" else "episode",
            "year": built.title.get("year"), "language": language, "chapters": []}


def file_names(title, episode):
    """What a linked file is called (the title as the owner named it on the add page) and its one chapter, as the copy
    search writes them for an upload it finds: the programme's name, and for an event's night who played as its
    episode ("FA Cup Final", "England vs Argentina"). A film's parts are named by the schedule, so it gets no chapter.
    The channel's cards and the guide read the chapter."""
    name = title["name"]
    if title["kind"] == "film":
        return name, []
    chapter = {"at": 0, "title": name}
    if episode and episode.get("title"):
        chapter["episode"] = episode["title"]
    return name, [chapter]


def _stored_item(it, chosen, built, language, mismatch):
    """The store's ArchiveItem and MediaFile for the linked upload (for a file the store doesn't have yet)."""
    md = it.metadata
    year = built.title.get("year")
    name, chapters = file_names(built.title, built.episode)
    item_row = {"identifier": it.identifier, "title": it.title, "description": it.description,
                "date": None, "year": year if isinstance(year, int) else None, "region": None,
                "added_at": (md.get("addeddate") or "")[:10] or None, "status": "ok", "reason": None,
                "recorded_from": None}
    file_row = {"identifier": it.identifier, "file_name": chosen["file"],
                "kind": "film" if built.title["kind"] == "film" else "episode", "title": name,
                "year": item_row["year"], "duration": chosen["length"] or None, "chapters": chapters,
                "timing": "exact" if chapters else None,
                "nudity": None, "language": language, "language_mismatch": mismatch}
    return item_row, file_row


def _record(request, built):
    """The request as kept in owner_requests: as made, its labels as stored (what tag reads back), and its year."""
    out = asdict(request)
    year = (request.labels or {}).get("year")
    out["labels"] = {**stored_labels(request.labels), **({"year": year} if year else {})}
    return out


def current_lookups():
    """The lookups a request is checked against, as the store holds them now (genres are checked against the genre
    table by tag's rules)."""
    return {name: lookups.names(name) for name in CHECKED_LOOKUPS}


def _with_stored(title):
    """A show built before the network wait, laid onto the show as stored now (write-lock R3): an episode another
    writer added meanwhile is kept, since saving a show's episode list drops the episodes left out of it that have no
    copy. Labels and renown stay the build's (worked out from the same inputs). An event needs nothing: its episodes
    are found by who and the date, and never dropped by a save."""
    if title["kind"] != "show":
        return title
    stored = titles.title(title["key"])
    if stored is None:
        return title
    built = {(e["season_number"], e["episode_number"]): e for e in title.get("episodes") or []}
    for e in stored.get("episodes") or []:
        built.setdefault((e["season_number"], e["episode_number"]), e)
    return {**title, "episodes": sorted(built.values(), key=lambda e: (e["season_number"], e["episode_number"]))}


def save_one(request, lookup_values=None, replacing=None):
    """Save one request by link: `Saved`, or a `Divert` with the reason (nothing written). `lookup_values` {lookup
    name: [names]} for the checks (the store's, if not given). The request's labels are written to `title_values`
    with the save (title-values R4.1): an unlisted title's or event's own values as `hand-link`, overrides as `hand`.
    `replacing` is the key of a wrong title the owner confirmed should go (back-office R5.2): it's deleted (title,
    episodes, labels, copies; files and archive items stay) in the same transaction as this save, after the network
    work; it can't be the title this request makes."""
    problems = check(request, lookup_values if lookup_values is not None else current_lookups())
    if problems:
        return Divert("; ".join(f"{p.field}: {p.message}" for p in problems))
    excluded = upload_excludes.of(request.identifier)
    if excluded:   # (upload-excludes R4.5: one rule everywhere, until the owner lifts it)
        return Divert(upload_excludes.refusal(excluded["reason"]))
    it = item(request.identifier)
    if isinstance(it, Divert):
        return it
    chosen = linked_file(it, request.file)
    if isinstance(chosen, Divert):
        return chosen
    kept = _kept_checks(it, chosen)
    if isinstance(kept, Divert):
        return kept
    state, language, mismatch, known = kept
    built = build(request)
    if isinstance(built, Divert):
        return built
    assert isinstance(built, Built)
    if built.missing:
        return Divert(describe(built.missing))
    if replacing and replacing == built.title["key"]:
        return Divert(f"that's the same title ({replacing}): pick the right listing to replace it with")
    file_key = (it.identifier, chosen["file"])
    entry = _entry(it, chosen, language, built)

    with connect.transaction():
        if replacing:
            titles.delete(replacing, force=True)
        if known is None:   # (a file the store already has keeps its description, marks and loudness)
            item_row, file_row = _stored_item(it, chosen, built, language, mismatch)
            archive.save_classified(item_row, [file_row])
        archive.set_link_state(file_key, state["playable"], state["checked_at"], state["fail_count"])
        copies.record_link(file_key, state["playable"])
        titles.save(_with_stored(built.title))   # (read again here: nothing another writer added is lost)
        key = built.title["key"]
        if built.episode is not None:   # an event's episode: numbered by the store, found by who and the date
            season, number = titles.event_episode(key, built.episode["title"], built.episode["aired"])
        else:
            season, number = built.spot or (None, None)
        held = copies.of_title(key)
        here = next((c for c in held if c["file_key"] == file_key), None)
        if here and (here["season_number"], here["episode_number"]) == (season, number):
            outcome, copy_id = "held", here["id"]   # a repeat: nothing changes (R3.3)
        else:
            copy = place.new_copy(key, entry, season, number, HOW, _now())
            checks = place.checks_for(built.title, entry, season, number, HOW, None, state["playable"])
            # The owner's link is their word: it adds a copy even where the episode has one (a second upload of the
            # same match), and moves the file's copy if it sat at another spot of this title.
            copy_id = copies.replace(here["id"], copy, checks) if here else copies.add(copy, checks)
            archive.set_loudness_check(file_key, False)   # loudness is measured by its own command
            outcome = "added"
        request_id = owner_requests.record(_now(), "link", _record(request, built), key, copy_id, outcome)
        mine = stored_labels(request.labels)
        if mine and outcome == "added":
            write_values(key, mine, "hand-link" if request.listing is None else "hand", request_id)
    return Saved(key, (season, number), copy_id, outcome)
