"""Hand corrections, in catalogue/corrections/: `uploads.json` (an archive.org upload's excludes, includes, field and
chapter fixes), read through one loader that checks it and fails the run on a bad value, naming the file and the
entry. Tools only read it: it is a hand-owned input (steering: architecture-principles). A title's own values are the
owner's, in the database (`store.title_values`, title-values spec).

A key starting with an underscore (`_help`, a `_why` note on an entry) is a note for whoever edits the file.
"""
import json

from ..config import ROOT

DIRECTORY = ROOT / "catalogue" / "corrections"
UPLOADS = DIRECTORY / "uploads.json"


class BadCorrections(ValueError):
    """A corrections file that can't be used: names the file, the entry and what is wrong with it."""


def _is_str(v):
    return isinstance(v, str) and bool(v.strip())


def _is_bool(v):
    return isinstance(v, bool)


def _str_list(v):
    return isinstance(v, list) and all(_is_str(x) for x in v)


def _broken(v):
    return isinstance(v, dict) and all(isinstance(k, str) and _is_str(w) for k, w in v.items())


def _chapters(v):
    return isinstance(v, list) or (isinstance(v, dict) and all(str(k).isdigit() and isinstance(f, dict) for k, f in v.items()))


# Each key an upload's entry may carry, with what its value may be (apply_override and classify read these).
UPLOAD_KEYS = {
    "exclude": (_is_str, "a reason, as text"),
    "include": (_is_bool, "true or false"),
    "title": (_is_str, "text"), "channel": (_is_str, "text"), "description": (_is_str, "text"),
    "date": (_is_str, "text"), "region": (_is_str, "text"), "timing": (_is_str, "text"),
    "channels": (_str_list, "a list of channel names"),
    "nudity": (lambda v: v in ("light", "heavy"), '"light" or "heavy"'),
    "nsfw": (_is_bool, "true or false"),
    "broken": (_broken, "an object of file name: reason"),
    "chapters": (_chapters, "a list of chapters, or an object of chapter number: fields"),
}
def read_entries(path):
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as e:
        raise BadCorrections(f"{path}: not valid JSON ({e})") from None
    if not isinstance(data, dict):
        raise BadCorrections(f"{path}: should be an object of entries, not {type(data).__name__}")
    return data


def check_entries(path, data, allowed):
    """The entries without the notes, each checked against `allowed` ({key: (test, what it should be)})."""
    out = {}
    for name, entry in data.items():
        if name.startswith("_"):
            continue
        if not isinstance(entry, dict):
            raise BadCorrections(f"{path.name}, {name!r}: should be an object, not {type(entry).__name__}")
        unknown = sorted(k for k in entry if k not in allowed and not k.startswith("_"))
        if unknown:
            raise BadCorrections(f"{path.name}, {name!r}: unknown key {', '.join(map(repr, unknown))} "
                                 f"(known: {', '.join(allowed)})")
        for key, value in entry.items():
            if key in allowed and not allowed[key][0](value):
                raise BadCorrections(f"{path.name}, {name!r}: {key} should be {allowed[key][1]}, not {value!r}")
        out[name] = entry
    return out


def uploads(path=None):
    """catalogue/corrections/uploads.json, keyed by archive.org identifier. Raises BadCorrections."""
    path = path or UPLOADS
    return check_entries(path, read_entries(path), UPLOAD_KEYS)
