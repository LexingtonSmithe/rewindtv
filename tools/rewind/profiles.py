"""Profiles: schedules other than Classic, made from hand-written lists of programmes.

Classic is the original five channels (BBC One, BBC Two, ITV, Channel 4, CBBC), made from the popular-programme
list. Every other profile is a file in catalogue/profiles/ (catalogue/profiles/alex.json, say): five themed
channels, each a list of the programmes it shows, one per line in the same form as the lists it is imported from:

    Captain Planet | Captain Planet and the Planeteers     other names an upload might use, after a "|"
    Teenage Mutant Ninja Turtles (1987-1996)              only uploads whose title years are in this range

Anything from anywhere goes on a profile's channels (American cartoons, DVD rips), but an upload with a year after
2005 in its title is taken for a reboot and left out. A profile's channels have adverts of the era between every
programme, no news and no watershed; see schedule.schedule.
"""
import json
import re
import sys
import unicodedata
import urllib.parse
from collections import Counter

from .config import ROOT
from .text import norm

PROFILES_DIR = ROOT / "catalogue" / "profiles"
CLASSIC = "classic"
YEARS = (1900, 2005)   # a listed programme's default years: anything up to 2005, after that it's a reboot
LINE_YEARS = re.compile(r"\s*\((\d{4})\s*[-–]\s*(\d{4})?\)\s*$")


def fold(s):
    """'Pokémon' -> 'Pokemon': uploaders mostly leave the accents off."""
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()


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


def profile_ids():
    return sorted(p.stem for p in PROFILES_DIR.glob("*.json"))


def all_profile_ids():
    return [CLASSIC] + profile_ids()


def load_profile(pid):
    path = PROFILES_DIR / f"{pid}.json"
    if not path.exists():
        sys.exit(f"No profile {pid!r}: expected {path.relative_to(ROOT)}")
    profile = json.loads(path.read_text(encoding="utf-8"))
    profile["id"] = pid
    # archive.org identifiers this profile leaves out (a film that only shares a programme's name), with why
    profile["exclude"] = {k: v for k, v in profile.get("exclude", {}).items() if not k.startswith("_")}
    for ch in profile["channels"]:
        ch["shows"] = parse_list(ch.get("programmes", []))
        ch["progs"] = channel_programmes(pid, ch)
    return profile


def channel_programmes(pid, ch):
    """A channel's shows as programmes for matching uploads to (as load_programmes gives them), one per name.
    `profile` relaxes the matching rules for them (see programmes.title_problem); `show` is the name they're
    listed under, whichever name an upload uses."""
    progs = []
    for show in ch["shows"]:
        lo, hi = show["years"]
        for alias in show["aliases"]:
            progs.append({"name": alias, "show": show["name"], "norm": f" {norm(alias)} ", "profile": pid,
                          "number": ch["number"], "channel": f"{pid}:{ch['number']}", "start": lo, "end": hi,
                          "years": (lo, hi), "kids": False})
    return sorted(progs, key=lambda p: -len(p["norm"]))


def load_profile_programmes():
    """Every profile's programmes, for the crawl: longest names first, as match_programme wants."""
    progs = [p for pid in profile_ids() for ch in load_profile(pid)["channels"] for p in ch["progs"]]
    return sorted(progs, key=lambda p: -len(p["norm"]))


def search_key(prog):
    """What the crawl remembers it has searched for: a profile's names apart from Classic's."""
    return f"{prog['profile']}:{prog['name']}"


def is_profile_item(t):
    """Catalogued for a profile only (an American cartoon, say): not for the Classic channels."""
    return ":" in (t.get("channel") or "")


def import_lists(pid, folder):
    """Each channel's programmes from its list file in `folder` (its `file`, e.g. childrens.md), into the profile.
    A missing or empty file leaves that channel as it was."""
    path = PROFILES_DIR / f"{pid}.json"
    profile = json.loads(path.read_text(encoding="utf-8"))
    for ch in profile["channels"]:
        src = folder / ch["file"] if ch.get("file") else None
        if not src or not src.exists():
            print(f"  Channel {ch['number']} ({ch['theme']}): no {ch.get('file')}, unchanged", file=sys.stderr)
            continue
        lines = [ln.strip() for ln in src.read_text(encoding="utf-8").splitlines()]
        shows = parse_list(lines)
        if not shows:
            print(f"  Channel {ch['number']} ({ch['theme']}): {ch['file']} is empty, unchanged", file=sys.stderr)
            continue
        # Kept as written, one line per show, so the profile can be edited by hand afterwards
        ch["programmes"], seen = [], set()
        for ln in lines:
            show = parse_line(ln)
            if show and norm(show["name"]) not in seen:
                seen.add(norm(show["name"]))
                ch["programmes"].append(ln.lstrip("-*").strip())
        print(f"  Channel {ch['number']} ({ch['theme']}): {len(ch['programmes'])} programmes from {ch['file']}",
              file=sys.stderr)
    path.write_text(json.dumps(profile, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


# ---------- how the hunt went ----------

def known_episodes(name, year=None):
    """How many episodes TVmaze lists for a programme, and when it began: of the shows TVmaze finds by that name, the
    one that began by 2005, closest to `year` (the earliest year in the uploads) if given. Cached, and asked one at a
    time with a pause (see summaries.cached). None if TVmaze doesn't know it."""
    from .archive import fetch_json
    from .summaries import cached

    found = cached(f"tvmaze_search_{name}", lambda: [
        {"id": r["show"]["id"], "name": r["show"].get("name") or "", "premiered": r["show"].get("premiered"),
         "url": r["show"].get("url")}
        for r in fetch_json("https://api.tvmaze.com/search/shows?q=" + urllib.parse.quote(name))])
    wanted = norm(fold(name))
    shows = [s for s in found or [] if wanted in norm(fold(s["name"])) or norm(fold(s["name"])) in wanted]
    began = lambda s: int((s.get("premiered") or "9999")[:4])   # noqa: E731
    era = [s for s in shows if began(s) <= YEARS[1]] or shows
    if not era:
        return None
    show = min(era, key=lambda s: (abs(began(s) - year) if year else 0, began(s)))
    episodes = cached(f"tvmaze_episodes_{show['id']}", lambda: len(
        fetch_json(f"https://api.tvmaze.com/shows/{show['id']}/episodes")))
    return {**show, "episodes": episodes} if episodes else None


SEGMENT_LENGTH = 15 * 60   # cartoons this short are usually two or three to a TVmaze episode (Cow and Chicken)


def sense_check(eps, known):
    """Why a programme's count looks wrong, or "": more than TVmaze lists (allowing for cartoons in segments)."""
    if not eps:
        return ""
    lengths = sorted(t["duration"] for t in eps)
    allowed = known["episodes"] * (3 if lengths[len(lengths) // 2] < SEGMENT_LENGTH else 1) * 1.15
    if len(eps) > allowed:
        return f"{len(eps) / known['episodes']:.1f}× the episodes TVmaze knows of"
    return ""

def report(pid, number, out=None):
    """A Markdown report of what was found for each of a channel's programmes, from the catalogue and the
    schedule: episodes and hours that go out, uploads turned away and why, and any films."""
    from . import db
    from .programmes import match_programme
    from .schedule import FILM_LENGTH, episode_name, themed_films, themed_programmes

    profile = load_profile(pid)
    ch = next((c for c in profile["channels"] if c["number"] == number), None)
    if not ch:
        sys.exit(f"Profile {pid} has no channel {number}")
    items = db.load_items()
    good = [t for t in items if t["status"] == "ok" and t.get("playable") is not False]
    by_prog = themed_programmes(good, ch["progs"], profile["exclude"])
    films = themed_films(items, by_prog, ch["progs"], profile["exclude"])
    turned_away = {}
    for t in items:
        if t["status"] == "rejected":
            p = match_programme(t.get("title") or "", ch["progs"])
            if p:
                turned_away.setdefault(p["show"], Counter())[t.get("reason") or "?"] += 1
    broken = Counter(p["show"] for t in items if t["status"] == "ok" and t.get("playable") is False
                     and t["kind"] == "episode" for p in [match_programme(t["programme"], ch["progs"])] if p)

    found = [s for s in ch["shows"] if by_prog.get(s["name"])]
    lines = [f"# Channel {number} ({ch['theme']}): what was found", "",
             f"Profile **{profile['name']}**. {len(found)} of {len(ch['shows'])} programmes have episodes on "
             f"archive.org that can go out; {len(films)} films. Episodes are counted once however many uploads "
             f"there are of them; films are uploads of {FILM_LENGTH // 60} minutes or more. *Known* is how many "
             "episodes TVmaze lists for the programme: the version of that name that began closest to the uploads' "
             "earliest year (the year it began is in brackets; worth a check). Cartoons of under 15 minutes are "
             "allowed three to a TVmaze episode, as they often went out in segments.", "",
             "| Programme | Episodes | Known | Hours | Years | Check | Uploads turned away (main reasons) |",
             "|---|---:|---:|---:|---|---|---|"]
    checks = []
    for show in ch["shows"]:
        eps = by_prog.get(show["name"], [])
        years = sorted({y for t in eps for y in [t.get("year")] if isinstance(y, int)})
        away = turned_away.get(show["name"], Counter())
        reasons = ", ".join(f"{r} ({n})" for r, n in away.most_common(3))
        if broken.get(show["name"]):
            reasons = (reasons + ", " if reasons else "") + f"link broken ({broken[show['name']]})"
        span = f"{years[0]}–{years[-1]}" if len(years) > 1 else str(years[0]) if years else ""
        hours = sum(t["duration"] for t in eps) / 3600
        mark = "" if eps else " ✗"
        known = known_episodes(show["name"], years[0] if years else None)
        known_text, check = "", ""
        if known:
            known_text = f"[{known['episodes']}]({known['url']}) ({(known.get('premiered') or '?')[:4]})"
            check = sense_check(eps, known)
            if check:
                checks.append((show["name"], check, eps))
        lines.append(f"| {show['name']}{mark} | {len(eps)} | {known_text} | {hours:.1f} | {span} | {check} | {reasons} |")
    if checks:
        lines += ["", "## To look into", "",
                  "More episodes than TVmaze knows of usually means copies of the same episode that weren't spotted "
                  "(numbered differently, or not at all), or a later version of the programme. Copies are matched by "
                  "series and episode number, then by episode title, so what's left is mostly uploads numbered "
                  "differently from each other with no titles to go on.", ""]
        for name, check, eps in checks:
            names = [p["norm"] for p in ch["progs"] if p["show"] == name]
            uploads = Counter(t["id"] for t in eps)
            # Episodes with no title of their own ("Gargoyles - 101", "01.mp4") can't be matched to copies that have
            # one, nor ones numbered another way (S01E10 against 10): the likeliest repeats
            untitled = Counter(t["id"] for t in eps if not episode_name(t, names))
            line = (f"- **{name}**: {check}. {len(eps)} episodes from {len(uploads)} uploads; biggest: "
                    + ", ".join(f"[{i}](https://archive.org/details/{i}) ({n})" for i, n in uploads.most_common(3)))
            if untitled:
                line += (f". {sum(untitled.values())} have no episode title to match copies by, most in "
                         + ", ".join(f"[{i}](https://archive.org/details/{i}) ({n})" for i, n in untitled.most_common(2))
                         + ": if that's a copy of another upload, it can go in the profile's `exclude`")
            lines.append(line)
    if profile["exclude"]:
        lines += ["", "## Left out by hand", ""]
        lines += [f"- [{i}](https://archive.org/details/{i}): {why}" for i, why in profile["exclude"].items()]
    lines += ["", "## Films", ""]
    if films:
        lines += ["| Film | Year | Length | archive.org |", "|---|---|---|---|"]
        for f in sorted(films, key=lambda f: f["title"].lower()):
            lines.append(f"| {f['title']} | {f.get('year') or ''} | {f['duration'] / 60:.0f} min "
                         f"| [{f['id']}](https://archive.org/details/{f['id']}) |")
    else:
        lines.append("None found.")
    missing = [s["name"] for s in ch["shows"] if not by_prog.get(s["name"])]
    if missing:
        lines += ["", "## Nothing found yet", "",
                  "Nothing usable on archive.org under these names. Another name an uploader might use can go after "
                  "a `|` on the programme's line (`Captain Planet | Captain Planet and the Planeteers`).", ""]
        lines += [f"- {n}" + (f" ({sum(turned_away[n].values())} uploads turned away)" if n in turned_away else "")
                  for n in missing]
    text = "\n".join(lines) + "\n"
    if out:
        out.write_text(text, encoding="utf-8")
        print(f"Report -> {out}", file=sys.stderr)
    return text
