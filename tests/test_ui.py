"""Tests for the browser-view server: routing, the dataset list, and the profile endpoint (GET + POST)."""
import importlib.util
import json
from io import BytesIO
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("ui_server", ROOT / "ui" / "server.py")
srv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(srv)


class FakeHandler(srv.Handler):
    def __init__(self, path, method="GET", body=None):
        self.path = path
        self.wfile = BytesIO()
        self._status = None
        self._headers = {}
        if body is not None:
            raw = json.dumps(body).encode()
            self.rfile = BytesIO(raw)
            self.headers = {"Content-Length": str(len(raw))}
        else:
            self.rfile = BytesIO(b"")
            self.headers = {}
        self._method = method

    def send_response(self, code):
        self._status = code

    def send_header(self, k, v):
        self._headers[k] = v

    def end_headers(self):
        pass


def get(path):
    h = FakeHandler(path)
    h.do_GET()
    return _result(h)


def post(path, body, raw=None, length=None):
    h = FakeHandler(path, "POST", body if raw is None else None)
    if raw is not None:
        h.rfile = BytesIO(raw)
        h.headers = {"Content-Length": str(len(raw) if length is None else length)}
    h.do_POST()
    return _result(h)


def _result(h):
    body = h.wfile.getvalue()
    ctype = h._headers.get("Content-Type", "")
    data = json.loads(body) if "json" in ctype else body
    return h._status, h._headers, data


def test_index_and_appjs():
    assert get("/")[0] == 200
    s, hdr, _ = get("/app.js")
    assert s == 200 and "javascript" in hdr["Content-Type"]


def test_csp_header_present():
    _, hdr, _ = get("/")
    assert "default-src 'self'" in hdr["Content-Security-Policy"]
    assert "script-src 'self'" in hdr["Content-Security-Policy"]
    assert hdr["X-Content-Type-Options"] == "nosniff"


def test_index_loads_appjs_once():
    _, _, body = get("/")
    assert body.count(b'<script src="/app.js">') == 1


def test_datasets_listed():
    s, _, data = get("/api/datasets")
    assert s == 200
    ids = {d["id"] for d in data}
    assert {"customers.csv", "events.json", "clean.csv"} <= ids
    assert all(d["blurb"] for d in data)


def test_profile_get_ok():
    s, _, data = get("/api/profile?id=customers.csv")
    assert s == 200
    assert data["profile"]["rows"] == 30
    assert data["narrative"].startswith("# Data profile")
    assert any(x["kind"] == "ssn" for x in data["profile"]["sensitive"])


def test_profile_get_unknown_404():
    s, _, data = get("/api/profile?id=does-not-exist.csv")
    assert s == 404 and "error" in data


def test_profile_get_path_traversal_rejected():
    for bad in ("../ui/app.js", "..%2f..", "/etc/passwd", "../pyproject.toml"):
        s, _, _ = get(f"/api/profile?id={bad}")
        assert s == 404


def test_profile_post_csv():
    body = {"text": "id,email\n1,dev@example.test\n2,qa@example.test\n", "format": "csv"}
    s, _, data = post("/api/profile", body)
    assert s == 200
    assert data["profile"]["rows"] == 2
    assert any(x["kind"] == "email" for x in data["profile"]["sensitive"])


def test_profile_post_json():
    rows = [{"user_id": 1, "ip_address": "192.0.2.1"}, {"user_id": 2, "ip_address": "198.51.100.9"}]
    body = {"text": json.dumps(rows), "format": "json"}
    s, _, data = post("/api/profile", body)
    assert s == 200
    assert any(x["kind"] == "ip_address" for x in data["profile"]["sensitive"])


def test_profile_post_bad_input_400():
    for body in ({"text": ""}, {"text": "a,b\n1,2", "format": "xml"}, {"text": 5}, {"foo": "bar"}):
        s, _, data = post("/api/profile", body)
        assert s == 400 and data["error"]


def test_profile_post_too_large_413():
    raw = b"x" * (srv.MAX_BODY + 1)
    s, _, _ = post("/api/profile", None, raw=raw)
    assert s == 413


def test_profile_post_does_not_leak_raw_values():
    body = {"text": "id,ssn,email\n1,078-05-1120,ada.testwood@example.test\n", "format": "csv"}
    s, _, data = post("/api/profile", body)
    assert s == 200
    blob = json.dumps(data, default=str)
    assert "078-05-1120" not in blob
    assert "ada.testwood@example.test" not in blob


def test_unknown_route_404():
    assert get("/api/nope")[0] == 404
