"""Viewers' reports: what viewers flagged with "Report Issue" on the TV page or the VCR, pulled from the site and
resolved by the owner. Nothing is changed by a report on its own: the owner reviews each upload's reports on the back
office's Reports page and chooses what to do.

The site's Pages Function (web/functions/api/report.ts) keeps reports in a D1 database. `viewer-reports` (or "Get new
reports" on the Reports page) pulls the new ones with wrangler (logged in to the Cloudflare account) and keeps them in
the local database; that's all it does. A report is a reason and what exactly ("broken:freezes", see REASONS).

On the Reports page the owner sees the open reports by upload and reason (`review`), may look first (`check_file`:
does archive.org serve it, is it as long as listed; `measure`: its sound around the moments reported), then resolves
one upload's reports of one reason with one of `RESOLUTIONS` (`resolve`): remove the file, mark it NSFW, set its sound
level from a measurement, mark one of its copies wrong, or dismiss. The change and the reports' outcome are one
transaction. Run `schedule` afterwards for a change to go out.
"""
import json
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import datetime, timezone

from ..config import ROOT, UA
from ..library.sources.archive import video_url
from ..library.steps.loudness import METHOD_VERSION, measure_loudness
from ..store import archive, connect, copies, loudness
from ..store import viewer_reports as kept_reports
from ._run import writing

D1_DATABASE = "rewind-reports"   # see web/wrangler.toml and web/reports-schema.sql
WEB = ROOT / "web"
REPORTS_DIR = ROOT / "reports"
PULL_AT_ONCE = 5000
SHORT = 0.9          # a file under 90% of its listed length (and a minute or more short) is broken
# What viewers can report, as web/src/lib/reports.ts has it: a reason, then what exactly, sent as "reason:detail"
REASONS = {
    "broken": ("Broken", {"no_video": "No video", "no_sound": "No sound", "freezes": "Freezes",
                          "never_loads": "Never loads", "errors": "Errors"}),
    "incorrect_data": ("Incorrect data", {"title": "Title", "description": "Description", "tags": "Tags",
                                          "rating": "Rating"}),
    "quality": ("Quality", {"sound": "Sound", "image": "Image", "data": "Data"}),
    "nsfw": ("NSFW", {"nudity": "Nudity", "swearing": "Swearing", "gore": "Gore", "horror": "Horror"}),
    "site": ("Site", {"player": "Player", "controls": "Controls", "navigation": "Navigation", "profiles": "Profiles"}),
}
KINDS = {f"{r}:{d}": f"{label}: {dl}" for r, (label, details) in REASONS.items() for d, dl in details.items()}


FIELDS = ("n", "id", "file", "profile", "channel", "report", "video_timestamp", "report_timestamp", "reporter")


# ---------- pulling them from the site ----------

def wrangler():
    """How to run the web project's wrangler: its own copy through node (no shell), or npx."""
    js = WEB / "node_modules" / "wrangler" / "bin" / "wrangler.js"
    node = shutil.which("node")
    if js.exists() and node:
        return [node, str(js)]
    return [shutil.which("npx") or "npx", "wrangler"]


def parse_d1(out):
    """The rows from `wrangler d1 execute --json`: a list of results, each with its rows."""
    data = json.loads(out[out.index("["):])
    return [{k: row.get(k) for k in FIELDS} for result in data for row in result.get("results", [])]


class PullFailed(RuntimeError):
    """wrangler couldn't read the site's reports: the message says why."""


def pull():
    """Keep the reports made since the last one pulled. Returns how many."""
    after = int(kept_reports.last_report())
    sql = (f"SELECT {', '.join(FIELDS)} FROM reports WHERE n > {after} ORDER BY n LIMIT {PULL_AT_ONCE}")
    run = subprocess.run([*wrangler(), "d1", "execute", D1_DATABASE, "--remote", "--json", "--command", sql],
                         cwd=WEB, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    if run.returncode:
        sys.exit(f"Couldn't pull reports from D1 (is wrangler logged in? `npx wrangler login` in web/):\n"
                 f"{run.stderr.strip() or run.stdout.strip()}")
    rows = parse_d1(run.stdout)
    kept_reports.save_reports(rows)
    print(f"Pulled {len(rows)} new reports", file=sys.stderr)
    return len(rows)


# ---------- checks ----------

def fmt(seconds):
    s = int(seconds or 0)
    return f"{s // 3600}:{s % 3600 // 60:02}:{s % 60:02}" if s >= 3600 else f"{s // 60}:{s % 60:02}"


def probe_length(url):
    """The video's real length in seconds, from ffprobe; None if it can't be read."""
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
                              "default=noprint_wrappers=1:nokey=1", url],
                             capture_output=True, text=True, timeout=180, encoding="utf-8", errors="replace").stdout
        return float(out.strip().splitlines()[0])
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None


def verify_broken(t):
    """("broken" | "plays" | None, why): whether a reported-broken file really is. None: couldn't tell this time."""
    try:
        req = urllib.request.Request(video_url(t), headers={**UA, "Range": "bytes=0-1023"})
        with urllib.request.urlopen(req, timeout=60) as r:
            r.read(1024)
    except urllib.error.HTTPError as e:
        if e.code < 500:
            return "broken", f"archive.org answers {e.code}"
        return None, f"archive.org answered {e.code}"
    except Exception as e:   # timeouts, connection errors: archive.org's odd bad minute
        return None, f"archive.org didn't answer ({type(e).__name__})"
    length = probe_length(video_url(t))
    if length is None:
        return None, "couldn't read the file's length (is ffprobe installed?)"
    listed = t.get("duration") or 0
    if length < listed * SHORT and listed - length >= 60:
        return "broken", f"the file is {fmt(length)} long, listed as {fmt(listed)}"
    return "plays", f"it loads and is {fmt(length)} long, as listed"


def louder_reading(t, moments):
    """The loudest of samples around the moments reported (and the usual one), or None if none could be read."""
    readings = [measure_loudness(t, around) for around in [None, *sorted(set(moments))[:3]]]
    readings = [r for r in readings if r is not None]
    return max(readings) if readings else None


# ---------- changes ----------

def file_entry(identifier, file):
    """The file a report is about, as the checks want it ({id, file, title, duration}); None if the store hasn't it."""
    f = archive.file(identifier, file)
    if f is None:
        return None
    item = archive.item(identifier) or {}
    return {"id": identifier, "file": file, "title": f.get("title") or item.get("title") or file,
            "duration": f.get("duration") or 0}


REVIVED_COLUMNS = ("when", "copy_id", "why", "spot", "revived")


def revived_file():
    """Where revives are logged (read fresh from REPORTS_DIR, which conftest monkeypatches, so tests never write the
    real reports/). One row per mark-wrong: when, the copy marked wrong, why, the spot, the revived copy ids."""
    return REPORTS_DIR / "function_reports" / "copy_revives.tsv"


def log_revive(copy_id, why, spot, revived):
    """Append a row to copy_revives.tsv so a revive is auditable and reversible by id (R1.4). A nicety that never
    stops the run (the mark+revive itself already committed); the log is a file written after commit."""
    path = revived_file()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        new = not path.exists()
        with path.open("a", encoding="utf-8") as f:
            if new:
                f.write("\t".join(REVIVED_COLUMNS) + "\n")
            f.write("\t".join([now_iso(), str(copy_id), why or "", f"{spot[0]} {spot[1]}",
                               ",".join(str(i) for i in revived)]) + "\n")
    except OSError:
        pass


def now_iso():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _spot_text(spot):
    kind, spot_id = spot
    return f"episode {spot_id}" if kind == "episode" else f"film {spot_id}"


def mark_copy_wrong(copy_id, why):
    """Mark one copy wrong for its title and, in the SAME transaction, revive its spot's displaced siblings minus it
    (wrong-copy-fallback R4.1), through the copies owner only (no service->service import, principle 7). The normal
    machinery then recovers: the usable_copies view recomputes, the pick re-chooses the best remaining usable copy,
    and if none remains usable the spot is "open" so recheck re-fetches. Returns (spot, revived_ids): `spot` is
    ("episode", id) or ("film", title_id), `revived_ids` the copies brought back. The report log is the caller's
    (so revive_spot stays a pure store write)."""
    with connect.transaction() as conn:
        episode_id, title_id = copies.spot_of(conn, copy_id)
        copies._set_wrong(conn, copy_id, why)
        if episode_id is not None:
            spot, revived = ("episode", episode_id), copies.revive_spot(conn, episode_id=episode_id,
                                                                        exclude_ids={copy_id})
        else:
            spot, revived = ("film", title_id), copies.revive_spot(conn, title_id=title_id, exclude_ids={copy_id})
    return spot, revived


def mark_wrong(copy_id, reason, out=sys.stderr):
    """The hand `mark-wrong COPY_ID --reason TEXT` path (R4.3): mark a copy wrong for its title and revive its spot's
    siblings in one transaction, a DB mark through a service (never a catalogue/ file, principle 6). Calls the copies
    owner only. Returns (spot, revived_ids)."""
    why = f"hand: {reason}" if reason else "hand: wrong copy"
    try:
        spot, revived = mark_copy_wrong(copy_id, why)
    except KeyError:
        sys.exit(f"No copy {copy_id} to mark wrong.")
    log_revive(copy_id, why, spot, revived)
    print(f"Marked copy {copy_id} wrong ({_spot_text(spot)}); revived {len(revived)} displaced "
          f"{'copy' if len(revived) == 1 else 'copies'}: {revived or 'none'}.", file=out)
    print("Run `python -I tools/catalogue.py schedule` (then deploy) for the change to go out.", file=out)
    return spot, revived


# ---------- going through them ----------

VHS_PROFILE = "vhs"   # Rewind Video's VCR (rewind-video R7): sent as profile "vhs", channel 0


def channel_name(profile, number):
    if profile == VHS_PROFILE:
        return "VHS"
    pid = "preset_0" if profile == "classic" else profile   # legacy reports stored Classic as "classic"
    try:
        from ..library.profiles import read_profile
        prof = read_profile(pid)
        ch = next(c for c in prof["channels"] if c["number"] == number)
        name = ch.get("name") or f"Channel {number}"
        # Classic's channels go by their network name alone (ITV); other profiles prefix the profile and number.
        return name if pid == "preset_0" else f"{prof['name']} {number}: {name}"
    except (StopIteration, SystemExit, OSError, KeyError):
        return f"{profile} {number}"


# ---------- the owner's review (the back office's Reports page) ----------

# What the owner can do about one upload's reports of one reason. Nothing else changes a file because of a report.
RESOLUTIONS = ("remove", "nsfw", "level", "wrong", "dismiss")
LOUDNESS_RANGE = (-70.0, 0.0)   # a measured level outside this is a misreading


class Unresolvable(ValueError):
    """The resolution can't be made as asked: `field` is the part of the request at fault."""

    def __init__(self, field, message):
        self.field = field
        super().__init__(message)


def reason_of(kind):
    """The reason a report gives ("broken" of "broken:freezes")."""
    return (kind or "").split(":", 1)[0]


def reason_label(reason):
    return REASONS[reason][0] if reason in REASONS else reason


def video_link(identifier, file, at=0):
    return (f"https://archive.org/download/{urllib.parse.quote(identifier)}/{urllib.parse.quote(file)}"
            f"#t={int(at or 0)}")


def _copies_of_file(identifier, file):
    """The file's live copies (not displaced or marked wrong), each with the title and spot it plays as."""
    return [{k: c[k] for k in ("id", "title_key", "title_name", "kind", "season", "episode", "episode_title")}
            for c in copies.live_copies_of_item(identifier) if c["file_name"] == file]


def _marks(identifier, file):
    """What the store says of the file now: held at all, broken (why), NSFW, and its sound level."""
    f = archive.file(identifier, file)
    if f is None:
        return {"held": False, "broken": None, "nsfw": False, "lufs": None}
    level = loudness.levels([(identifier, file)]).get((identifier, file))
    return {"held": True, "broken": f.get("broken"), "nsfw": bool(f.get("nsfw")),
            "lufs": level[0] if level else None}


def review():
    """Every upload reported, for the Reports page: [{id, file, title, link, duration, marks, copies, open, latest,
    reasons}], those with open reports first (most open first), then the latest reported. Each reason: {reason, label,
    open, viewers, latest, outcome, handled, reports}; each report as kept, with where it was seen (the channel's
    name), the video time as text, a link to that moment, and what was done (`outcome`, `handled`; None while open)."""
    names = {}
    by_file = defaultdict(lambda: defaultdict(list))
    for r in kept_reports.all_reports():
        if not r.get("id") or not r.get("file"):
            continue
        where = (r.get("profile"), r.get("channel"))
        if where not in names:
            names[where] = channel_name(*where)
        at = r.get("video_timestamp") or 0
        by_file[(r["id"], r["file"])][reason_of(r.get("report"))].append({
            "n": r["n"], "report": r.get("report"), "said": KINDS.get(r.get("report"), r.get("report")),
            "channel": r.get("channel"), "where": names[where], "at": at, "at_text": fmt(at),
            "when": r.get("report_timestamp"), "video": video_link(r["id"], r["file"], at),
            "reporter": r.get("reporter"), "outcome": r.get("outcome"), "handled": r.get("handled")})
    uploads = []
    for (identifier, file), reasons in by_file.items():
        entry = file_entry(identifier, file)
        out_reasons = []
        for reason, rows in reasons.items():
            rows.sort(key=lambda x: x["when"] or "", reverse=True)
            done = [x for x in rows if x["handled"]]
            last = max(done, key=lambda x: x["handled"]) if done else None
            out_reasons.append({
                "reason": reason, "label": reason_label(reason), "open": sum(1 for x in rows if not x["handled"]),
                "viewers": len({x["reporter"] for x in rows}), "latest": rows[0]["when"],
                "outcome": last["outcome"] if last else None, "handled": last["handled"] if last else None,
                "reports": [{k: v for k, v in x.items() if k != "reporter"} for x in rows]})
        out_reasons.sort(key=lambda x: -x["open"])
        uploads.append({"id": identifier, "file": file, "title": (entry or {}).get("title") or file,
                        "link": f"https://archive.org/details/{urllib.parse.quote(identifier)}",
                        "duration": (entry or {}).get("duration") or 0,
                        "marks": _marks(identifier, file), "copies": _copies_of_file(identifier, file),
                        "open": sum(x["open"] for x in out_reasons),
                        "latest": max((x["latest"] or "") for x in out_reasons), "reasons": out_reasons})
    uploads.sort(key=lambda u: u["latest"], reverse=True)
    uploads.sort(key=lambda u: u["open"], reverse=True)
    return uploads


def _held_file(identifier, file):
    t = file_entry(identifier, file)
    if t is None:
        raise Unresolvable("file", f"{identifier}/{file} isn't held (dropped since?)")
    return t


def check_file(identifier, file):
    """Whether archive.org serves the file and it's as long as listed (network; nothing written): {verdict, why},
    verdict "broken", "plays" or "unknown" (couldn't tell this time)."""
    verdict, why = verify_broken(_held_file(identifier, file))
    return {"verdict": verdict or "unknown", "why": why}


def measure(identifier, file):
    """The file's sound, the loudest of samples around the moments viewers reported it (and the usual one), beside its
    level on file (ffmpeg; nothing written): {lufs, on_file}. lufs is None when the sound couldn't be read."""
    t = _held_file(identifier, file)
    moments = [r.get("video_timestamp") or 0 for r in kept_reports.pending_reports()
               if (r.get("id"), r.get("file")) == (identifier, file)]
    level = loudness.levels([(identifier, file)]).get((identifier, file))
    return {"lufs": louder_reading(t, moments), "on_file": level[0] if level else None}


def _open_reports(identifier, file, reason):
    return [r["n"] for r in kept_reports.pending_reports()
            if (r.get("id"), r.get("file")) == (identifier, file) and reason_of(r.get("report")) == reason]


def resolve(identifier, file, reason, how, why=None, copy_id=None, lufs=None):
    """The owner resolves one upload's open reports of one reason with one of RESOLUTIONS: `remove` marks the file
    broken (`why`), `nsfw` marks it NSFW, `level` keeps `lufs` as its sound level, `wrong` marks one of its copies wrong
    (`copy_id`; its spot's displaced copies revived), `dismiss` changes nothing (`why` noted). The change and the
    reports' outcome are one transaction. Returns {outcome, resolved: [report numbers], revived: [copy ids]}."""
    if how not in RESOLUTIONS:
        raise Unresolvable("action", f"no such resolution {how!r}")
    numbers = _open_reports(identifier, file, reason)
    if not numbers:
        raise Unresolvable("reason", f"no open {reason_label(reason)} reports of {identifier}/{file}")
    why = (why or "").strip()
    key = (identifier, file)
    revived, spot, live = [], None, {}
    if how != "dismiss":
        _held_file(identifier, file)
    if how == "level":
        try:
            lufs = float(lufs)
        except (TypeError, ValueError):
            raise Unresolvable("lufs", "measure the sound first") from None
        if not LOUDNESS_RANGE[0] <= lufs <= LOUDNESS_RANGE[1]:
            raise Unresolvable("lufs", f"{lufs:.1f} LUFS can't be right")
    if how == "wrong":
        live = {c["id"]: c for c in _copies_of_file(identifier, file)}
        if copy_id not in live:
            raise Unresolvable("copy_id", "choose which of the file's copies is wrong")
    wrong_why = f"viewers: {why or 'incorrect data'}"
    with connect.transaction():
        if how == "remove":
            archive.mark_broken(key, f"viewers: {why}" if why else "viewers: broken")
            outcome = f"removed: {why or 'broken'}"
        elif how == "nsfw":
            archive.mark_nsfw(key)
            outcome = "marked NSFW: off children's channels, and night only elsewhere"
        elif how == "level":
            level = loudness.levels([key]).get(key)
            loudness.save_level(key, lufs, False, METHOD_VERSION)
            was = "unmeasured" if not level else f"{level[0]:.1f} LUFS"
            outcome = f"level now {lufs:.1f} LUFS (was {was})"
        elif how == "wrong":
            spot, revived = mark_copy_wrong(copy_id, wrong_why)
            outcome = (f"copy {copy_id} ({live[copy_id]['title_name']}) marked wrong; {len(revived)} displaced "
                       f"{'copy' if len(revived) == 1 else 'copies'} revived")
        else:
            outcome = f"dismissed: {why}" if why else "dismissed"
        resolved = kept_reports.handle_reports(numbers, outcome)
    if spot is not None:
        log_revive(copy_id, wrong_why, spot, revived)
    return {"outcome": outcome, "resolved": resolved, "revived": revived}


def pull_reports(out=sys.stderr):
    """`viewer-reports`: pull the new reports from the site and keep them, nothing more."""
    with writing("viewer-reports"):
        try:
            n = pull()
        except PullFailed as e:
            sys.exit(str(e))
    print(f"{len(kept_reports.pending_reports())} reports open: review them on the back office's Reports page "
          "(`python -I tools/catalogue.py backoffice`).", file=out)
    return n
