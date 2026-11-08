"""The back office's server (back-office design 2, task 3), on port 0 in a thread: a wrong Host or Origin refused, a
non-JSON POST refused, the page served with no-store, an unknown path 404, an endpoint's error a JSON 500."""
import http.client
import json

import pytest

from rewind.backoffice import server as bo


def boom(query):
    raise RuntimeError("archive.org fell over")


ROUTES = {("GET", "/api/ping"): lambda q: (200, {"ok": True, "query": q}),
          ("POST", "/api/echo"): lambda body: (201, {"got": body}),
          ("GET", "/api/boom"): boom}


@pytest.fixture
def running(tmp_path):
    (tmp_path / "index.html").write_text("<!doctype html><title>Back office</title>", encoding="utf-8")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "main.js").write_text("console.log(1)", encoding="utf-8")
    (tmp_path.parent / "secret.txt").write_text("no", encoding="utf-8")
    server = bo.make_server(ROUTES, tmp_path)
    bo.serve_in_thread(server)
    yield server
    server.shutdown()
    server.server_close()


def ask(server, method, path, body=None, host=None, origin="same", content_type="application/json"):
    port = server.server_address[1]
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    headers = {"Host": host or f"127.0.0.1:{port}"}
    if origin == "same":
        headers["Origin"] = f"http://127.0.0.1:{port}"
    elif origin:
        headers["Origin"] = origin
    data = None
    if body is not None:
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        headers["Content-Type"] = content_type
    conn.putrequest(method, path, skip_host=True)
    for k, v in headers.items():
        conn.putheader(k, v)
    if data is not None:
        conn.putheader("Content-Length", str(len(data)))
    conn.endheaders(data)
    r = conn.getresponse()
    out = r.status, dict(r.getheaders()), r.read()
    conn.close()
    return out


def test_it_listens_on_the_loopback_address_only(running):
    assert running.server_address[0] == "127.0.0.1" and running.server_address[1] > 0
    assert running.address == f"http://127.0.0.1:{running.server_address[1]}/"


def test_an_endpoint_answers_json(running):
    status, headers, body = ask(running, "GET", "/api/ping?q=red+dwarf")
    assert status == 200 and json.loads(body) == {"ok": True, "query": {"q": "red dwarf"}}
    assert headers["Content-Type"].startswith("application/json") and headers["Cache-Control"] == "no-store"


def test_localhost_by_name_is_allowed_too(running):
    port = running.server_address[1]
    assert ask(running, "GET", "/api/ping", host=f"localhost:{port}")[0] == 200


@pytest.mark.parametrize("host", ["evil.example:80", "127.0.0.1", "127.0.0.1:1", "rebind.example.com"])
def test_a_wrong_host_is_refused(running, host):
    status, _, body = ask(running, "GET", "/api/ping", host=host)
    assert status == 403 and "error" in json.loads(body)


def test_a_post_answers_with_the_endpoints_status(running):
    status, _, body = ask(running, "POST", "/api/echo", {"link": "x"})
    assert status == 201 and json.loads(body) == {"got": {"link": "x"}}


@pytest.mark.parametrize("origin", ["https://evil.example", "http://127.0.0.1:1", "null", None])
def test_a_post_from_another_origin_is_refused(running, origin):
    assert ask(running, "POST", "/api/echo", {"link": "x"}, origin=origin)[0] == 403


def test_a_non_json_post_is_refused(running):
    assert ask(running, "POST", "/api/echo", b"link=x", content_type="application/x-www-form-urlencoded")[0] == 403
    assert ask(running, "POST", "/api/echo", b"link=x", content_type="text/plain")[0] == 403


def test_a_post_whose_body_isnt_json_or_an_object_is_a_400(running):
    assert ask(running, "POST", "/api/echo", b"{not json")[0] == 400
    assert ask(running, "POST", "/api/echo", b"[1, 2]")[0] == 400


def test_the_page_is_served_with_no_store(running):
    status, headers, body = ask(running, "GET", "/")
    assert status == 200 and b"Back office" in body
    assert headers["Content-Type"].startswith("text/html") and headers["Cache-Control"] == "no-store"
    status, headers, _ = ask(running, "GET", "/assets/main.js")
    assert status == 200 and "javascript" in headers["Content-Type"]


@pytest.mark.parametrize("path", ["/nothing.html", "/api/nothing", "/../secret.txt", "/%2e%2e/secret.txt"])
def test_an_unknown_path_is_a_404(running, path):
    status, _, body = ask(running, "GET", path)
    assert status == 404 and "error" in json.loads(body)


def test_an_endpoints_error_is_a_json_500_with_its_message(running, capsys):
    status, _, body = ask(running, "GET", "/api/boom")
    assert status == 500 and json.loads(body) == {"error": "archive.org fell over"}


def test_a_stale_or_missing_build_is_noticed(tmp_path, monkeypatch):
    monkeypatch.setattr(bo, "DIST", tmp_path / "dist")
    monkeypatch.setattr(bo, "SOURCES", tmp_path / "src")
    assert bo._stale()   # nothing built
    (tmp_path / "dist").mkdir()
    (tmp_path / "dist" / "index.html").write_text("x", encoding="utf-8")
    assert not bo._stale()
    (tmp_path / "src").mkdir()
    newer = tmp_path / "src" / "main.ts"
    newer.write_text("y", encoding="utf-8")
    import os
    os.utime(newer, (newer.stat().st_mtime + 10, newer.stat().st_mtime + 10))
    assert bo._stale()


def test_no_node_says_so(tmp_path, monkeypatch):
    monkeypatch.setattr(bo, "DIST", tmp_path / "dist")
    monkeypatch.setattr(bo.shutil, "which", lambda name: None)
    with pytest.raises(SystemExit, match="needs Node"):
        bo.ensure_build()
