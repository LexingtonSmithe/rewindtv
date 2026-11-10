"""Moving the after-watershed, soaps and news hand lists into `title_values` (retire-hand-lists R2, R4.2): the evidence
half of migration 24, supplied to the store as a hook by services/migrate_schema. This is the one place left that
reads catalogue/lists/after_watershed.json, soaps.json and news.json (distinct_names.json decided nothing, and is
only named here so the owner's deletion of all four is one step).

- **After the watershed:** each listed name's titles get `after_watershed` = true.
- **Soaps and news:** each listed title is tagged in memory twice, with the list's entry (as tag read it until now:
  the Wikipedia entry flagged news or soap, or with no Wikipedia entry the list's own, with its channel) and without
  it. Where a label differs, the owner's value that keeps today's answer is written: `genres+`/`genres-`,
  `first_shown_on`, `countries`, `audience`, `format`, `animated`. Then the title is tagged again with those values
  and must come out as today's; if any doesn't, nothing is written and the differences are named.
- A listed name with no title isn't moved (listed in the plan).

TMDB's and TVmaze's answers are cached for good and every listed title has been tagged, so working them out asks no
service: migrate-schema runs alone, and a service that can't be asked leaves its part empty (and the check then
names the title rather than writing a wrong value).
"""
import json

from ...config import ROOT
from ...store import connect, titles, wikipedia
from ...store import title_values as store
from ..text import name_key
from . import tag

LISTS = ROOT / "catalogue" / "lists"
FILES = ("after_watershed.json", "soaps.json", "news.json", "distinct_names.json")
NOTE = "from {}"
LABEL_FIELDS = ("first_shown_on", "countries", "audience", "format", "animated")


def _read(name):
    path = LISTS / name
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def _hand_programme_entries():
    """The hand programmes' entries, which stay a file (listed.hand_entries after the move)."""
    out = {}
    for channel, found in (_read("hand_programmes.json") or {}).items():
        for p in found:
            out[name_key(p["name"])] = {"name": p["name"], "channel": channel, "start": p["start"], "end": p["end"],
                                        "kids": False, "views": 0}
    return out


def list_entries():
    """{name key: (entry, file)}: the soap and news lists' entries, shaped as `programme_match` shaped them."""
    out = {}
    for channel, names in (_read("news.json") or {}).items():
        for n in names:
            out[name_key(n)] = ({"name": n, "channel": channel, "start": 1960, "end": 9999, "kids": channel == "CBBC",
                                 "views": 0, "news": True}, "news.json")
    for channel, soaps in (_read("soaps.json") or {}).items():
        for p in soaps:
            out[name_key(p["name"])] = ({"name": p["name"], "channel": channel, "start": p["start"], "end": p["end"],
                                         "kids": False, "views": 0, "soap": True}, "soaps.json")
    return out


def _programme(title, listed, hand_programmes):
    """What the programme lists say of a title (listed.entry_of's answer): with the soap/news list's entry
    (`listed`, or None for without)."""
    stored = wikipedia.entry(title["key"])
    hp = hand_programmes.get(name_key(title["name"]))
    if stored:
        return {**stored, **({f: True for f in ("news", "soap") if listed.get(f)} if listed else {})}
    # (the merge read news, then soaps, then hand programmes: a later list's entry of the same name won)
    found = hp or listed
    return dict(found) if found else {}


def comparable(labels):
    """A title's labels as they're compared: what the site and schedule read, not where each came from."""
    return {"genres": sorted((g["name"], g["role"]) for g in labels["genres"]), "rating": labels["rating"],
            "rating_source": labels["rating_source"], "rerated_from": labels.get("rerated_from"),
            "audience": labels.get("audience"), "animated": labels.get("animated"),
            "first_shown_on": labels.get("first_shown_on"), "countries": sorted(c["name"] for c in labels["countries"]),
            "dayparts": sorted(labels.get("dayparts") or []), "format": labels.get("format")}


def _tag(key, gathered, programme, hand):
    return tag._tagged(key, {**gathered, "programme": programme}, hand or None, tag.link_fields_of(key))


def _keeping(today, without, hand):
    """The owner's values that turn `without` back into `today` (on top of what the owner has set already)."""
    t, w = comparable(today["labels"]), comparable(without["labels"])
    values = {}
    tg = {n for n, role in t["genres"] if role == "genre"}
    wg = {n for n, role in w["genres"] if role == "genre"}
    if tg - wg:
        values["genres+"] = sorted(set(hand.get("genres+", [])) | (tg - wg))
    if wg - tg:
        values["genres-"] = sorted(set(hand.get("genres-", [])) | (wg - tg))
    for field in LABEL_FIELDS:
        if t[field] != w[field] and field not in hand:
            values[field] = t[field]
    return values


def decide(gather=None):
    """What the move would do: {"watershed": [(key, name)], "values": [(key, name, field, value, file)],
    "missing": [(file, name)], "unkept": [(key, name, {label: (today, after)})]}. `gather` is tag.gather unless a test
    gives its own."""
    gather = gather or tag.gather
    by_name = {}
    for key, name in titles.names().items():
        by_name.setdefault(name_key(name), []).append(key)
    d = {"watershed": [], "values": [], "missing": [], "unkept": []}
    for name in _read("after_watershed.json") or []:
        keys = by_name.get(name_key(name))
        if not keys:
            d["missing"].append(("after_watershed.json", name))
        for key in keys or []:
            if store.of_title(key).get("after_watershed") is not True:
                d["watershed"].append((key, name))
    hand_programmes = _hand_programme_entries()
    for nk, (entry, file) in list_entries().items():
        keys = by_name.get(nk)
        if not keys:
            d["missing"].append((file, entry["name"]))
            continue
        for key in keys:
            title = titles.title(key)
            if title["kind"] not in ("show", "event"):
                continue   # (a film of the same name: the lists only ever named programmes)
            hand = store.labels_of(key)
            gathered = gather(title)
            today = _tag(key, gathered, _programme(title, entry, hand_programmes), hand)
            without = _tag(key, gathered, _programme(title, None, hand_programmes), hand)
            values = _keeping(today, without, hand)
            after = _tag(key, gathered, _programme(title, None, hand_programmes), {**hand, **values})
            t, a = comparable(today["labels"]), comparable(after["labels"])
            differs = {k: (t[k], a[k]) for k in t if t[k] != a[k]}
            if differs:
                d["unkept"].append((key, title["name"], differs))
            d["values"] += [(key, title["name"], f, v, file) for f, v in values.items()]
    return d


def _report(d):
    lines = [f"After the watershed: {len(d['watershed'])} titles get after_watershed = true."]
    lines += [f"  {name} ({key})" for key, name in d["watershed"]]
    lines.append(f"Soaps and news: {len(d['values'])} values keep today's labels without the lists.")
    lines += [f"  {name} ({key}): {field} = {json.dumps(value, ensure_ascii=False)}  ({NOTE.format(file)})"
              for key, name, field, value, file in d["values"]]
    if d["missing"]:
        lines.append(f"Named on a list but not held, not moved ({len(d['missing'])}):")
        lines += [f"  {file}: {name}" for file, name in d["missing"]]
    if d["unkept"]:
        lines.append(f"These would tag differently without the lists, and stop the move ({len(d['unkept'])}):")
        lines += [f"  {name} ({key}): {differs}" for key, name, differs in d["unkept"]]
    else:
        lines.append("Every listed title tags as it does today once the values are in.")
    lines.append("Afterwards, delete catalogue/lists/after_watershed.json, soaps.json, news.json and distinct_names.json.")
    return "\n".join(lines)


def plan_move(conn):
    """Migration 24's plan, without writing."""
    if not any((LISTS / f).exists() for f in FILES[:3]):
        return "No after-watershed, soaps or news list: nothing to move (the migration records itself and stops)."
    with connect.migrating():
        return _report(decide())


def apply_move(conn, gather=None):
    """Migration 24: write every value. Raises ValueError, writing nothing, if any listed title would tag differently.
    Returns how many values were written."""
    if not any((LISTS / f).exists() for f in FILES[:3]):
        return 0
    with connect.migrating():
        d = decide(gather)
    if d["unkept"]:
        raise ValueError("some listed titles would tag differently without the lists; nothing was moved:\n"
                         + "\n".join(f"  {name} ({key}): {differs}" for key, name, differs in d["unkept"]))
    ids = {key: tid for tid, key in conn.execute("SELECT id, key FROM titles")}
    for key, _ in d["watershed"]:
        store.put(conn, ids[key], "after_watershed", True, "hand", None, NOTE.format("after_watershed.json"))
    for key, _, field, value, file in d["values"]:
        store.put(conn, ids[key], field, value, "hand", None, NOTE.format(file))
    return len(d["watershed"]) + len(d["values"])
