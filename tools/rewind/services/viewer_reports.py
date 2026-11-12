"""Viewers' reports: what viewers flagged with "Report Issue" on the TV page, and what's done about each.

The site's Pages Function (web/functions/api/report.ts) keeps reports in a D1 database. `viewer-reports` pulls the new
ones with wrangler (logged in to the Cloudflare account), keeps them in the local database, and goes through those
not yet dealt with, one video at a time. A report is a reason and what exactly ("broken:freezes", see REASONS):

    Broken: any    checked: if archive.org turns the file away or it's much shorter than listed, the file is dropped
                   (marked in the database at once); if it plays, it's for you to check
    NSFW: any      tagged ("nsfw" in the database): never on a children's channel, and only
                   at night elsewhere (see schedule)
    Quality: Sound measured again around the moments reported; if it's louder than its level on file, the level is
                   updated so the player turns it down; if not, it's for you to check
    the rest       (Incorrect data, Quality: Image or Data, Site) for you to check

Then reports/function_reports/reports.html is written: every report kept, by upload (most reported first) with its
total, opening to each reason's count and what was done, then each report's channel, video time and report time; it filters to the
last 1, 3 or 7 days, or all. Run `schedule` afterwards for the changes to go out. A check that couldn't be made
(archive.org having a bad day) is left for the next run.

Broken, NSFW and Quality: Sound only go ahead as above once more than AUTO_AFTER (10) different viewers have reported
the video for that reason (any of its details), over every report kept; with fewer, they're flagged for your
judgement on the page instead.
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
LOUDER_BY = 1.0      # dB louder than the level on file before it's turned down
AUTOMATIC = {"broken", "nsfw", "loudness", "wrong"}   # what's acted on by itself (see action)...
AUTO_AFTER = 10      # ...once more than this many different viewers have made them (one per sender per day)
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


def action(kind):
    """What a report sets going: "broken" (the file is checked), "nsfw" (tagged), "loudness" (measured again),
    "wrong" (the copy is marked wrong for its title and its spot re-opened, once enough viewers agree), or "check"
    (for you to look at). Every Broken detail is checked (a file that loads and is as long as listed is for you, as
    one that freezes or has no sound will be); every NSFW detail is tagged; Quality: Sound is measured (the player
    only ever turns a video down, so other sound complaints come to no harm); every Incorrect data detail is a
    "wrong" signal (the copy is the wrong episode / mislabelled / wrong-language-that-passed). Quality: Image and
    Data stay human-judgement "check"."""
    if kind == "quality:sound":
        return "loudness"
    reason = kind.split(":", 1)[0]
    if reason in ("broken", "nsfw"):
        return reason
    return "wrong" if reason == "incorrect_data" else "check"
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


def pull():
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


def mark_broken(identifier, file, why):
    """Viewers found the file broken: marked on the file in the database (it stops being a usable copy at once)."""
    archive.mark_broken((identifier, file), why)


def mark_nsfw(identifier, file):
    """Viewers found the file NSFW: marked on the file in the database."""
    archive.mark_nsfw((identifier, file))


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


def act(reports, kept=None):
    """Deal with each video's reports of each kind. Returns the summary's entries, each a dict with the video, its
    reports and what happened: `section` is "done", "check" or "later" (left pending for the next run).

    Broken, NSFW and Quality: Sound are only acted on by themselves once more than AUTO_AFTER different viewers have made
    that report of that video, counting every report kept (`kept`, all of the database's by default), so one person
    can't empty the catalogue. Until then they're flagged for judgement, and looked at again as more come in."""
    kept = kept_reports.all_reports() if kept is None else kept
    # Viewers are counted by what a report sets going, so "Broken: Freezes" and "Broken: Errors" add up
    viewers = defaultdict(set)
    for r in [*kept, *reports]:
        viewers[(r["id"], r["file"], action(r["report"]))].add(r["reporter"])
    by_video = defaultdict(list)
    for r in reports:
        by_video[(r["id"], r["file"], action(r["report"]))].append(r)
    known = loudness.levels()
    entries = []
    for (identifier, file, kind), group in by_video.items():
        t = file_entry(identifier, file)
        people = len(viewers[(identifier, file, kind)])
        entry = {"id": identifier, "file": file, "kind": kind, "reports": group, "title": (t or {}).get("title", file),
                 "viewers": people, "said": sorted({r["report"] for r in group})}
        if t is None:
            entry.update(section="check", outcome="not in the catalogue (dropped since?)")
        elif kind in AUTOMATIC and people <= AUTO_AFTER:
            entry.update(section="check", outcome=f"for your judgement: {people} viewer{'s' if people != 1 else ''} so "
                                                   f"far (acted on by itself after {AUTO_AFTER})")
        elif kind == "broken":
            verdict, why = verify_broken(t)
            if verdict == "broken":
                mark_broken(identifier, file, why)
                entry.update(section="done", outcome=f"removed: {why}")
            elif verdict == "plays":
                entry.update(section="check", outcome=why)
            else:
                entry.update(section="later", outcome=f"not checked yet: {why}")
        elif kind == "nsfw":
            mark_nsfw(identifier, file)
            entry.update(section="done", outcome="marked NSFW: off children's channels, and night only elsewhere")
        elif kind == "loudness":
            old = (known.get((identifier, file)) or (None, False))[0]
            new = louder_reading(t, [r["video_timestamp"] for r in group])
            if new is None:
                entry.update(section="later", outcome="not measured yet: couldn't read the sound")
            elif old is None or new >= old + LOUDER_BY:
                loudness.save_level((identifier, file), new, False, METHOD_VERSION)
                was = "unmeasured" if old is None else f"{old:.1f} LUFS"
                entry.update(section="done", outcome=f"level now {new:.1f} LUFS (was {was}): the player turns it down")
            else:
                entry.update(section="check", outcome=f"measures {new:.1f} LUFS, about its level on file ({old:.1f})")
        elif kind == "wrong":
            live = copies.live_copies_of_file((identifier, file))
            if len(live) == 1:
                copy_id = live[0][0]
                why = "viewers: incorrect data"
                spot, revived = mark_copy_wrong(copy_id, why)
                log_revive(copy_id, why, spot, revived)
                entry.update(section="done", outcome=f"marked wrong for its title ({_spot_text(spot)}); "
                             f"{len(revived)} displaced {'copy' if len(revived) == 1 else 'copies'} revived, "
                             "the spot re-opens for a better copy or a recheck")
            else:
                many = "none" if not live else f"{len(live)} titles"
                entry.update(section="check", outcome=f"couldn't pin one copy: the file has {many} to mark "
                             "(say which with `mark-wrong`)")
        else:
            entry.update(section="check", outcome="for you to look at")
        if entry["section"] != "later":
            for r in group:
                kept_reports.handle_report(r["n"], entry["outcome"])
        entries.append(entry)
    return entries


# ---------- the page to read them on ----------

def report_rows(rows, title_of):
    """Every report kept, as the page needs it: what it's about, where and when, and what was done."""
    names = {}
    out = []
    for r in rows:
        where = (r["profile"], r["channel"])
        if where not in names:
            names[where] = channel_name(*where)
        at = r.get("video_timestamp") or 0
        out.append({
            "id": r["id"], "title": title_of(r["id"]), "file": r["file"], "report": r["report"],
            "channel": r["channel"], "where": names[where], "at": at, "at_text": fmt(at),
            "when": r["report_timestamp"],
            "video": f"https://archive.org/download/{urllib.parse.quote(r['id'])}/{urllib.parse.quote(r['file'])}#t={int(at)}",
            "outcome": r.get("outcome") or "not dealt with yet",
        })
    return out


PAGE = """<!doctype html>
<html lang="en-GB">
<head>
<meta charset="utf-8">
<title>Rewind TV: viewer reports</title>
<style>
  body { background: #000; color: #fff; font: 18px/1.35 system-ui, sans-serif; margin: 0; padding: 16px 20px 40px; }
  h1 { color: #f0f000; background: #0000d0; font-size: 24px; font-weight: 600; padding: 4px 12px; margin: 0 0 12px; }
  .bar { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-bottom: 14px; color: #00e0e0; }
  .bar button { font: inherit; background: #0000a8; color: #fff; border: 0; padding: 3px 12px; cursor: pointer; }
  .bar button[aria-pressed="true"] { background: #f0f000; color: #000; }
  .bar button:focus-visible, summary:focus-visible { outline: 2px solid #f0f000; outline-offset: 2px; }
  details { margin: 4px 0; }
  summary { cursor: pointer; padding: 4px 8px; }
  .upload > summary { background: #0000a8; font-weight: 600; }
  .upload > summary .id { color: #00e0e0; font-weight: 400; font-size: 15px; margin-left: 6px; }
  .count { color: #f0f000; }
  .reason { margin-left: 22px; }
  .reason > summary { border-left: 4px solid #d000d0; }
  .outcome { color: #20e020; font-size: 15px; margin-left: 10px; }
  .outcome.pending { color: #e0a000; }
  table { margin: 4px 0 8px 48px; border-collapse: collapse; font-size: 16px; }
  th { text-align: left; color: #f0f000; font-weight: 400; border-bottom: 2px solid #0000d0; padding: 2px 14px 2px 0; }
  td { padding: 2px 14px 2px 0; color: #ddd; }
  a { color: #20e020; }
  .empty { color: #00e0e0; }
</style>
</head>
<body>
<h1>Rewind TV: viewer reports</h1>
<div class="bar" role="group" aria-label="Show reports from">
  Show:
  <button type="button" data-days="1">Last day</button>
  <button type="button" data-days="3">3 days</button>
  <button type="button" data-days="7">7 days</button>
  <button type="button" data-days="0">All</button>
  <span id="total"></span>
</div>
<div id="list"></div>
<p class="empty">Written __WRITTEN__. Run <code>python -I tools/catalogue.py viewer-reports</code> to update.</p>
<script type="application/json" id="data">__DATA__</script>
<script>
const DATA = JSON.parse(document.getElementById('data').textContent);
const LABELS = __LABELS__;
const node = (tag, text, cls) => {
  const e = document.createElement(tag);
  if (text !== undefined) e.textContent = text;
  if (cls) e.className = cls;
  return e;
};
const when = (iso) =>
  new Date(iso).toLocaleString('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
// Grouped, biggest first: Map of key -> rows
function groupBy(rows, key) {
  const m = new Map();
  for (const r of rows) (m.get(r[key]) ?? m.set(r[key], []).get(r[key])).push(r);
  return [...m.entries()].sort((a, b) => b[1].length - a[1].length);
}
function render(days) {
  const since = days ? Date.now() - days * 86400000 : -Infinity;
  const rows = DATA.filter((r) => Date.parse(r.when) >= since);
  const list = document.getElementById('list');
  list.replaceChildren();
  document.getElementById('total').textContent = `${rows.length} report${rows.length === 1 ? '' : 's'}`;
  if (!rows.length) list.append(node('p', 'No reports in this time.', 'empty'));
  for (const [id, ofUpload] of groupBy(rows, 'id')) {
    const upload = node('details', undefined, 'upload');
    const head = node('summary', ofUpload[0].title);
    head.append(node('span', id, 'id'), ' ', node('span', `- ${ofUpload.length}`, 'count'));
    upload.append(head);
    for (const [reason, ofReason] of groupBy(ofUpload, 'report')) {
      const latest = ofReason.reduce((a, b) => (b.when > a.when ? b : a));
      const box = node('details', undefined, 'reason');
      const s = node('summary', `${LABELS[reason] ?? reason} `);
      s.append(node('span', `- ${ofReason.length}`, 'count'),
               node('span', latest.outcome, latest.outcome === 'not dealt with yet' ? 'outcome pending' : 'outcome'));
      box.append(s);
      const table = node('table');
      const hr = node('tr');
      for (const h of ['Channel', 'Video time', 'Report time', 'File']) hr.append(node('th', h));
      table.append(hr);
      for (const r of [...ofReason].sort((a, b) => (a.when < b.when ? 1 : -1))) {
        const tr = node('tr');
        const ch = node('td', String(r.channel));
        ch.title = r.where;
        const at = node('td');
        const link = node('a', r.at_text);
        link.href = r.video;
        link.target = '_blank';
        link.rel = 'noopener';
        at.append(link);
        tr.append(ch, at, node('td', when(r.when)), node('td', r.file));
        table.append(tr);
      }
      box.append(table);
      upload.append(box);
    }
    list.append(upload);
  }
}
const buttons = document.querySelectorAll('.bar button');
function choose(days) {
  buttons.forEach((b) => b.setAttribute('aria-pressed', String(Number(b.dataset.days) === days)));
  render(days);
}
buttons.forEach((b) => b.addEventListener('click', () => choose(Number(b.dataset.days))));
choose(7);
</script>
</body>
</html>
"""


def page(rows):
    """The HTML page: uploads by number of reports, opening to each reason's count and then each report. The data
    goes in as JSON (with `<` escaped, so no title can close the script) and is shown as text, never as HTML."""
    safe = lambda v: json.dumps(v, ensure_ascii=False).replace("<", "\\u003c")   # noqa: E731
    written = datetime.now(timezone.utc).strftime("%d %b %Y %H:%M UTC")
    return PAGE.replace("__DATA__", safe(rows)).replace("__LABELS__", safe(KINDS)).replace("__WRITTEN__", written)


def process_reports(do_pull=True, out=None):
    """Pull the new reports (unless `do_pull` is False), deal with each, and write the reports page."""
    with writing("viewer-reports"):
        if do_pull:
            pull()
        pending = kept_reports.pending_reports()
        print(f"{len(pending)} reports to deal with", file=sys.stderr)
        entries = act(pending) if pending else []
        out = out or REPORTS_DIR / "function_reports" / "reports.html"
        out.parent.mkdir(parents=True, exist_ok=True)

        def title_of(identifier):
            return (archive.item(identifier) or {}).get("title") or identifier

        out.write_text(page(report_rows(kept_reports.all_reports(), title_of)), encoding="utf-8")
    counts = {k: sum(1 for e in entries if e["section"] == k) for k in ("done", "check", "later")}
    print(f"{counts['done']} done, {counts['check']} for you to check, {counts['later']} left for next time -> {out}",
          file=sys.stderr)
    if counts["done"]:
        print("Run `python -I tools/catalogue.py schedule` (then deploy) for the changes to go out.", file=sys.stderr)
    return entries
