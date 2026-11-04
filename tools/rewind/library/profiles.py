"""Profiles: the catalogue's schedule profiles.

Every scheduled profile is a version 2 file in catalogue/profiles/, read by `profile_v2` and built from the tagged
catalogue through `select.py` (task 29–34). Classic (BBC One, BBC Two, ITV, Channel 4, CBBC) is the preset in
catalogue/profiles/classic.json, built the same way as any other; `schedule.read_profile` reads it.

A profile no longer seeds what is looked for on archive.org: titles come into the catalogue by `request`, and a
profile chooses among them by their tags.
"""
import json

from ..config import ROOT

PROFILES_DIR = ROOT / "catalogue" / "profiles"
PROFILE_SUFFIX = "_profile"   # a profile's file is <id>_profile.json; its id (folder, schedule names) is <id>


def profile_path(pid):
    """The file for a profile id: catalogue/profiles/<id>_profile.json."""
    return PROFILES_DIR / f"{pid}{PROFILE_SUFFIX}.json"


def all_profile_ids():
    """Every scheduled profile, sorted (preset_0 first). schedule_all builds each from its <id>_profile.json.
    An id is the file stem without the _profile suffix, so preset_0_profile.json is the profile preset_0."""
    return sorted(p.stem[:-len(PROFILE_SUFFIX)] for p in PROFILES_DIR.glob(f"*{PROFILE_SUFFIX}.json"))


def read_profile(pid):
    """A profile's channels, read as version 2 (profile_v2). Classic is the preset in classic.json; every other
    profile is a version 2 file in catalogue/profiles/<id>_profile.json."""
    from . import profile_v2
    data = json.loads(profile_path(pid).read_text(encoding="utf-8"))
    return profile_v2.read(pid, data)


def included_lines():
    """Every `include` line of every profile's channels: the titles a profile asks for by name, which R5 never
    retires (title-matching R5.4). A list of plain lines."""
    out = []
    for pid in all_profile_ids():
        for channel in read_profile(pid)["channels"]:
            out.extend(channel.get("include") or [])
    return out
