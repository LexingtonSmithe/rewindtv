"""The one best-copy pick (title-matching R4): the schedule and the catalogue page choose the same copy, by the
playable tier, then copy confidence, then a stable coin flip. And the language columns and their detection."""
import os
import subprocess
import sys
from pathlib import Path

from rewind.library import copies as library_copies
from rewind.library import language, plan, site_catalogue
from rewind.library.copies import pick, ranked
from rewind.store import archive
from rewind.store.archive import catalogue_files
from rewind.store.copies import placements


def chk(check, result, detail=None):
    return {"check": check, "result": result, "detail": detail}


MORE = [chk(c, "agrees") for c in ("placing", "number", "runtime", "link")]
FEWER = [chk("placing", "agrees"), chk("link", "agrees")]


def cp(item, playable=True, agrees=None, disagrees=0, basis=None, total=None):
    """A library copy, scored when `agrees` is given."""
    basis = agrees + disagrees if basis is None and agrees is not None else basis
    score = None if agrees is None else {"agrees": agrees, "disagrees": disagrees, "basis": basis,
                                         "total": basis if total is None else total}
    return {**({"score": score} if score else {}), "item": item, "link": f"https://archive.org/details/{item}",
            "playable": playable, "source": "archive.org", "file": item, "checked": None, "fails": 0, "nsfw": False}


def test_a_checked_playable_copy_beats_one_never_checked():
    never, good = cp("a/never", playable=None, agrees=4), cp("z/good", playable=True, agrees=1)
    assert pick([never, good]) is good


def test_higher_confidence_wins():
    low, high = cp("a/low", agrees=2, basis=4), cp("z/high", agrees=4)
    assert pick([low, high]) is high and pick([high, low]) is high


def test_a_disagreeing_copy_ranks_below_a_clean_one():
    bad, plain = cp("a/bad", agrees=5, disagrees=1), cp("z/plain", agrees=1)
    assert pick([bad, plain]) is plain


def test_an_unplayable_copy_is_never_picked():
    assert pick([cp("a/dead", playable=False, agrees=9)]) is None and pick([]) is None
    live = cp("b/live", playable=None)
    assert ranked([cp("a/dead", playable=False, agrees=9), live]) == [live]


def test_equal_confidence_goes_by_a_coin_flip_that_is_stable_whatever_the_order():
    group = [cp(f"up{n}/ep.mp4", agrees=3) for n in range(8)]
    first = pick(group)
    assert pick(list(reversed(group))) is first
    assert [c["item"] for c in ranked(group)] == [c["item"] for c in ranked(list(reversed(group)))]


def test_the_coin_flip_is_the_same_in_another_process():
    code = ("from rewind.library.copies import pick;"
            "print(pick([{'item': f'up{n}/ep.mp4', 'playable': True} for n in range(8)])['item'])")
    runs = set()
    for seed in (1, 2, 3):
        env = {**os.environ, "PYTHONHASHSEED": str(seed)}
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True,
                             cwd=str(Path(__file__).parent.parent), env=env).stdout
        runs.add(out.strip())
    assert len(runs) == 1 and runs != {""}


def test_nothing_else_breaks_a_tie_two_different_files_with_one_score_go_by_the_hash():
    a = {**cp("up1/a.mp4", agrees=3), "file": "small.mp4"}
    b = {**cp("up2/b.mp4", agrees=3), "file": "BIG-1080p.mp4"}
    assert pick([a, b]) is pick([b, a])


def test_the_schedule_and_the_catalogue_page_pick_the_same_copy(f2):
    f2.show(episodes=[(1, 1)])
    assert f2.place("tvmaze:1", f2.file("a", "x.mp4"), 1, 1)
    assert f2.place("tvmaze:1", f2.file("b", "x.mp4"), 1, 1, checks=FEWER)
    assert f2.place("tvmaze:1", f2.file("c", "x.mp4"), 1, 1, checks=MORE)
    items = {e.get("key", e["id"]): e for e in catalogue_files()}
    found = library_copies.copies(placements(), items)["tvmaze:1"][(1, 1)]
    assert len(found) == 3
    played = plan._media_for(found, items)
    link = site_catalogue.best_copy(found)
    assert played is items["c/x.mp4"]                       # more checks agreeing: the best
    assert link == pick(found)["link"] == f"https://archive.org/details/{played['id']}"


def test_the_pick_does_not_change_between_runs_over_the_same_data(f2):
    f2.show(episodes=[(1, 1)])
    for ident in ("a", "b", "c", "d"):
        f2.place("tvmaze:1", f2.file(ident, "x.mp4"), 1, 1, checks=MORE)
    items = {e.get("key", e["id"]): e for e in catalogue_files()}
    picks = {plan._media_for(library_copies.copies(placements(), items)["tvmaze:1"][(1, 1)], items)["key"]
             for _ in range(3)}
    assert len(picks) == 1


def test_a_floor_still_applies_before_the_pick():
    weak, strong = cp("a/weak", agrees=1, basis=3, total=5), cp("b/strong", agrees=3)
    items = {"a/weak": {"id": "a", "key": "a/weak"}, "b/strong": {"id": "b", "key": "b/strong"}}
    assert plan._media_for([weak, strong], items, (3, 3)) is items["b/strong"]
    assert plan._media_for([weak], items, (3, 3)) is None


# ---------- language (R4.4) ----------

def test_the_field_names_the_language():
    assert language.detect("eng", "Red Dwarf", "") == ("English", None)
    assert language.detect(["ger"], "Red Dwarf", "") == ("German", None)
    assert language.detect(None, "Red Dwarf", "") == (None, None)


def test_a_cue_alone_gives_the_language():
    assert language.detect(None, "Doctor Who auf Deutsch", "") == ("German", None)
    assert language.detect(None, "Sketch show VOSTFR", "") == ("French", None)
    assert language.detect(None, "Anime with English subtitles", "") == ("Other", None)


def test_a_cue_that_differs_from_the_field_is_noted_and_the_field_stands():
    assert language.detect("English", "Doctor Who", "German dub of the series") == (
        "English", "field=English; text=German")
    assert language.detect("English", "Doctor Who", "English subs included")[1] == "field=English; text=Other"


def test_language_is_stored_with_the_file_and_kept_when_a_later_save_has_none(f2):
    key = f2.file("up1", "a.mp4", language="English", language_mismatch="field=English; text=Other")
    got = archive.file(*key)
    assert (got["language"], got["language_mismatch"]) == ("English", "field=English; text=Other")
    f2.file("up1", "a.mp4", title="Renamed")                  # a save that says nothing of language
    got = archive.file(*key)
    assert got["title"] == "Renamed" and got["language"] == "English" and got["language_mismatch"]
    f2.file("up1", "a.mp4", language="German", language_mismatch=None)
    assert archive.file(*key)["language"] == "German"
