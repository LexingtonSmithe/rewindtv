"""The back office's server (back-office design 2): Python's standard library only, on the loopback address and any
free port, serving the built page and the JSON API.

- **Guard** (R1.2): every request's `Host` must be `127.0.0.1:<port>` or `localhost:<port>` (against DNS rebinding);
  every POST's `Origin` must be the same address and its body JSON (`Content-Type: application/json`, which a plain
  cross-site form can't send). Anything else is refused with 403.
- **Threads**: a slow archive.org fetch doesn't hold up a lookup; the store keeps a connection per thread.
- **Errors** are JSON: `{"error": message}`; an exception in an endpoint is a 500, logged to the console, and the
  page keeps the form.
- **The page** comes from `web/backoffice-dist/` (built by `npm run build:backoffice`, never deployed), with
  `Cache-Control: no-store`.
"""
import json
import mimetypes
import shutil
import subprocess
import sys
import threading
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, urlsplit

from ..config import ROOT

WEB = ROOT / "web"
DIST = WEB / "backoffice-dist"
SOURCES = WEB / "backoffice"
HOST = "127.0.0.1"
MAX_BODY = 1_000_000   # a form is a few KB


class Handler(BaseHTTPRequestHandler):
    server_version = "RewindBackOffice"

    # ---------- answers ----------

    def _send(self, status, body, content_type="application/json; charset=utf-8"):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _error(self, status, message):
        self._send(status, {"error": message})

    def log_message(self, fmt, *args):   # (one short line per request, on stderr)
        sys.stderr.write(f"  {fmt % args}\n")

    # ---------- the guard ----------

    def _addresses(self):
        port = self.server.server_address[1]
        return {f"{HOST}:{port}", f"localhost:{port}"}

    def _host_ok(self):
        return (self.headers.get("Host") or "") in self._addresses()

    def _origin_ok(self):
        return (self.headers.get("Origin") or "") in {f"http://{a}" for a in self._addresses()}

    # ---------- methods ----------

    def do_GET(self):
        if not self._host_ok():
            return self._error(403, "not from this machine's back office address")
        parts = urlsplit(self.path)
        if parts.path.startswith("/api/"):
            return self._route("GET", parts.path, dict(parse_qsl(parts.query)))
        return self._static(parts.path)

    def do_POST(self):
        if not self._host_ok() or not self._origin_ok():
            return self._error(403, "not from this machine's back office page")
        if (self.headers.get("Content-Type") or "").split(";")[0].strip().lower() != "application/json":
            return self._error(403, "the body must be JSON")
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            return self._error(413, "too large")
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except ValueError:
            return self._error(400, "the body isn't valid JSON")
        if not isinstance(body, dict):
            return self._error(400, "the body must be a JSON object")
        return self._route("POST", urlsplit(self.path).path, body)

    def _route(self, method, path, given):
        endpoint = self.server.routes.get((method, path))
        if endpoint is None:
            return self._error(404, f"no {method} {path}")
        try:
            status, answer = endpoint(given)
        except Exception as e:   # (any library error: the page shows it and keeps the form)
            traceback.print_exc()
            return self._error(500, str(e) or e.__class__.__name__)
        return self._send(status, answer)

    def _static(self, path):
        root = self.server.static.resolve()
        wanted = (root / (path.lstrip("/") or "index.html")).resolve()
        if root not in wanted.parents or not wanted.is_file():   # (nothing outside the build: no "../")
            return self._error(404, f"no {path}")
        kind = mimetypes.guess_type(wanted.name)[0] or "application/octet-stream"
        if kind.startswith("text/") or kind in ("application/javascript", "application/json"):
            kind += "; charset=utf-8"
        return self._send(200, wanted.read_bytes(), kind)


class BackOffice(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, routes, static, port=0):
        super().__init__((HOST, port), Handler)
        self.routes, self.static = routes, static

    @property
    def address(self):
        return f"http://{HOST}:{self.server_address[1]}/"


def make_server(routes=None, static=DIST, port=0):
    """A server on 127.0.0.1 (port 0: any free one), not yet serving."""
    if routes is None:
        from .api import ROUTES as routes
    return BackOffice(routes, static, port)


def serve_in_thread(server):
    """Serve in a background thread (for tests); returns the thread."""
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    return thread


# ---------- the command ----------

def _stale():
    """Whether the page's build is missing or older than any of its sources."""
    index = DIST / "index.html"
    if not index.exists():
        return True
    built = min(p.stat().st_mtime for p in DIST.rglob("*") if p.is_file())
    sources = [p for p in SOURCES.rglob("*") if p.is_file()] if SOURCES.exists() else []
    return any(p.stat().st_mtime > built for p in sources)


def ensure_build():
    """Build the page if it's missing or stale (`npm run build:backoffice` in web/)."""
    if not _stale():
        return
    npm = shutil.which("npm")
    if npm is None:
        sys.exit("The back office's page needs building, and that needs Node (npm), which isn't on the PATH.")
    print("Building the back office's page…", file=sys.stderr)
    if subprocess.run([npm, "run", "build:backoffice"], cwd=WEB).returncode != 0 or not (DIST / "index.html").exists():
        sys.exit("Building the back office's page failed (npm run build:backoffice in web/).")


def run(open_browser=True):
    """`backoffice`: build the page if needed, serve on any free port, open it, and serve until Ctrl+C."""
    ensure_build()
    server = make_server()
    print(f"Back office: {server.address}  (Ctrl+C to stop)", file=sys.stderr)
    if open_browser:
        webbrowser.open(server.address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Back office stopped.", file=sys.stderr)
    finally:
        server.server_close()
