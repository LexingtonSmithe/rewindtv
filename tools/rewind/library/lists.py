"""The content hand lists still files, in catalogue/lists/: the programmes wanted that Wikipedia's lists lack, and the
owner's favourites. (Soaps, news and the after-watershed list are the owner's values on each title now, and the
distinct names decided nothing: retire-hand-lists.) Each is read through this one loader, which checks the file and
fails the run naming the file and the entry. Tools only read them: they are hand-owned inputs (steering:
architecture-principles). The mapping tables that turn outside names into ours (NETWORK_NAMES, TVMAZE_GENRES…) are
rules, and stay in code.

    hand_programmes.json   {"BBC Two": [{"name": "Red Dwarf", "start": 1988, "end": 2020}, …], …}
    favourites.json        ["Red Dwarf", …]
"""
import json

from ..config import ROOT
from .channels import ON_AIR

DIRECTORY = ROOT / "catalogue" / "lists"
_loaded = {}


class BadList(ValueError):
    """A list file that can't be used: names the file, the entry and what is wrong with it."""


def clear():
    """Forget what has been read (for a test that points DIRECTORY somewhere else)."""
    _loaded.clear()


def _read(name):
    path = DIRECTORY / name
    key = str(path)   # read once a run: hand-owned, they don't change under it
    if key not in _loaded:
        if not path.exists():
            raise BadList(f"{path}: missing (the hand lists are in catalogue/lists/)")
        try:
            _loaded[key] = json.loads(path.read_text(encoding="utf-8"))
        except ValueError as e:
            raise BadList(f"{name}: not valid JSON ({e})") from None
    return _loaded[key]


def _names(name):
    data = _read(name)
    if not isinstance(data, list) or not all(isinstance(n, str) and n.strip() for n in data):
        raise BadList(f"{name}: should be a list of names (text)")
    if len(set(data)) != len(data):
        raise BadList(f"{name}: {sorted({n for n in data if data.count(n) > 1})[0]!r} is listed twice")
    return data


def _by_channel(name):
    data = _read(name)
    if not isinstance(data, dict):
        raise BadList(f"{name}: should be an object of channel: [entries]")
    for channel, entries in data.items():
        if channel not in ON_AIR:
            raise BadList(f"{name}, {channel!r}: not a channel ({', '.join(ON_AIR)})")
        if not isinstance(entries, list):
            raise BadList(f"{name}, {channel!r}: should be a list")
    return data


def _with_years(name):
    out = []
    for channel, entries in _by_channel(name).items():
        programmes = []
        for i, entry in enumerate(entries, 1):
            where = f"{name}, {channel!r}, entry {i}"
            if not isinstance(entry, dict) or set(entry) != {"name", "start", "end"}:
                raise BadList(f"{where}: should be {{\"name\", \"start\", \"end\"}}")
            if not (isinstance(entry["name"], str) and entry["name"].strip()):
                raise BadList(f"{where}: name should be text")
            if not all(isinstance(entry[k], int) and not isinstance(entry[k], bool) for k in ("start", "end")):
                raise BadList(f"{where} ({entry['name']}): start and end should be years")
            if entry["start"] > entry["end"]:
                raise BadList(f"{where} ({entry['name']}): starts after it ends")
            programmes.append((entry["name"], entry["start"], entry["end"]))
        out.append((channel, programmes))
    return out




def hand_programmes():
    """[(channel, [(name, first year, last year)])]: programmes wanted though Wikipedia's lists lack them."""
    return _with_years("hand_programmes.json")




def favourites():
    """The owner's favourites: everything about them is welcome, and what isn't an episode is kept as a special."""
    return set(_names("favourites.json"))
