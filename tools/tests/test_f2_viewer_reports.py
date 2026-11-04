"""The viewer-reports owner (plan A6)."""
import json

from rewind.store.f2 import connect, viewer_reports


def report(n, identifier="up1", file="a.mp4", **more):
    return {"n": n, "id": identifier, "file": file, "what": "broken", **more}


def media_file_of(n):
    return connect.connection().execute("SELECT media_file_id FROM viewer_reports WHERE n = ?", (n,)).fetchone()[0]


def test_reports_are_kept_as_pulled_and_the_last_number_is_remembered(f2):
    assert viewer_reports.last_report() == 0
    viewer_reports.save_reports([report(3), report(7, "up2", "b.mp4")])
    assert viewer_reports.last_report() == 7
    assert [r["n"] for r in viewer_reports.pending_reports()] == [3, 7]
    assert viewer_reports.pending_reports()[0] == report(3)


def test_a_report_resolves_to_the_file_it_is_about_where_the_store_has_it(f2):
    f2.file("up1", "a.mp4")
    viewer_reports.save_reports([report(1), report(2, "up9", "z.mp4"), {"n": 3, "what": "no file named"}])
    fid = connect.connection().execute("SELECT id FROM media_files").fetchone()[0]
    assert (media_file_of(1), media_file_of(2), media_file_of(3)) == (fid, None, None)


def test_a_report_already_kept_is_left_as_it_is_with_what_was_done(f2):
    viewer_reports.save_reports([report(1)])
    viewer_reports.handle_report(1, "marked broken")
    viewer_reports.save_reports([report(1, what="again")])
    assert viewer_reports.pending_reports() == []
    [only] = viewer_reports.all_reports()
    assert only["what"] == "broken" and only["outcome"] == "marked broken"


def test_handling_a_report_takes_it_off_the_pending_list_and_stamps_when(f2):
    viewer_reports.save_reports([report(1), report(2)])
    viewer_reports.handle_report(2, "ignored")
    assert [r["n"] for r in viewer_reports.pending_reports()] == [1]
    stamp = connect.connection().execute("SELECT handled FROM viewer_reports WHERE n = 2").fetchone()[0]
    assert stamp.endswith("+00:00")
    assert [(r["n"], r["outcome"]) for r in viewer_reports.all_reports()] == [(1, None), (2, "ignored")]


def test_the_data_is_the_report_as_pulled(f2):
    viewer_reports.save_reports([report(5, extra={"nested": [1, 2]})])
    data = connect.connection().execute("SELECT data FROM viewer_reports").fetchone()[0]
    assert json.loads(data)["extra"] == {"nested": [1, 2]}
