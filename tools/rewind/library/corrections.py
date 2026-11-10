"""The reader the legacy hand files' import steps share (title-values migration 18, upload-excludes migration 22): a
file in catalogue/corrections/ read and checked, failing the run on a bad value, naming the file and the entry.

The owner's data lives in the database now (`title_values`, `name_pins`, `upload_excludes`); only those two import steps
read the old files, until the owner has deleted them. A key starting with an underscore (`_help`, a `_why` note on an
entry) is a note for whoever edits the file.
"""
import json


class BadCorrections(ValueError):
    """A corrections file that can't be used: names the file, the entry and what is wrong with it."""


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
