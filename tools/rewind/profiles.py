"""Profiles: the catalogue's schedule profiles, and the crawl/match seed of hand-picked programme lists.

Every scheduled profile is a version 2 file in catalogue/profiles/, read by `profile_v2` and built from the tagged
catalogue through `select.py` (task 29–34). Classic (BBC One, BBC Two, ITV, Channel 4, CBBC) is the preset in
catalogue/profiles/classic.json, built the same way as any other; `schedule.read_profile` reads it.

What stays here is the crawl's and match's **seed**: a profile may carry hand-written lists of programmes to look
for (one per line, other names after a "|", years in brackets), so the crawl searches for them and match gives each
a title whether or not an upload turns up. That reader is version 1 shaped; it is independent of how a profile
schedules, and the crawl and match still use it. With no version 1 list profiles present it simply yields nothing.
A profile-only upload's `channel` is "<id>:<N>" (`is_profile_item`), so Classic never sees it.
"""
import re
import unicodedata

from .config import ROOT
from .text import norm

PROFILES_DIR = ROOT / "catalogue" / "profiles"
PROFILE_SUFFIX = "_profile"   # a profile's file is <id>_profile.json; its id (folder, schedule names) is <id>
YEARS = (1900, 2005)   # a listed programme's default years: anything up to 2005, after that it's a reboot
# A trailing year on a line: a single year "(1988)", an open range "(1988-)", or a full range "(1988-1999)".
# The separator and second year are optional, so a lone year parses (group 2 is None -> the default upper year).
LINE_YEARS = re.compile(r"\s*\((\d{4})(?:\s*[-–]\s*(\d{4})?)?\)\s*$")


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


def profile_path(pid):
    """The file for a profile id: catalogue/profiles/<id>_profile.json."""
    return PROFILES_DIR / f"{pid}{PROFILE_SUFFIX}.json"


def all_profile_ids():
    """Every scheduled profile, sorted (preset_0 first). schedule_all builds each from its <id>_profile.json.
    An id is the file stem without the _profile suffix, so preset_0_profile.json is the profile preset_0."""
    return sorted(p.stem[:-len(PROFILE_SUFFIX)] for p in PROFILES_DIR.glob(f"*{PROFILE_SUFFIX}.json"))


def channel_programmes(pid, ch):
    """A channel's hand-picked programmes as a crawl/match seed (as load_programmes gives them), one per name.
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
    """Every profile's hand-picked programmes, for the crawl and match seed: longest names first, as
    match_programme wants. A profile carries them as per-channel `programmes` lists (version 1 shaped); a profile
    with none (a pure version 2 preset like Classic) contributes nothing."""
    import json

    progs = []
    for pid in all_profile_ids():
        data = json.loads(profile_path(pid).read_text(encoding="utf-8"))
        for ch in data.get("channels", []):
            shows = parse_list(ch.get("programmes", []))
            progs += channel_programmes(pid, {**ch, "shows": shows})
    return sorted(progs, key=lambda p: -len(p["norm"]))


def search_key(prog):
    """What the crawl remembers it has searched for: a profile's names apart from Classic's."""
    return f"{prog['profile']}:{prog['name']}"


def is_profile_item(t):
    """Catalogued for a profile only (an American cartoon, say): not for the Classic channels."""
    return ":" in (t.get("channel") or "")
