"""data-profiler browser view: pick a bundled sample dataset, or paste your own, get its profile.

Binds to 127.0.0.1. Runs the same deterministic profile the skill runs, then renders it with the
built-in (model-free) narrator — so the demo is reproducible and nothing leaves the machine. In
Claude Code the skill lets the real model write the narrative; here the structure is identical.
Standard library only (`csv`/`json`), so it runs unchanged in the browser via Pyodide.
"""
from __future__ import annotations

import argparse
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent.parent
UI = ROOT / "ui"
SAMPLES = ROOT / "samples"
sys.path.insert(0, str(ROOT))

from dataprofiler import narrate, profile  # noqa: E402

MAX_BODY = 256_000

BLURBS = {
    "customers.csv": "~30 customer rows — names, emails, phones, SSNs, plus deliberate quality issues.",
    "events.json": "20 product events — timestamps, device ids, IP addresses, nested context.",
    "clean.csv": "A tidy product table — no PII, to show the \"nothing sensitive found\" path.",
}


def list_datasets() -> list[dict]:
    out = []
    for p in sorted(SAMPLES.iterdir()) if SAMPLES.is_dir() else []:
        if p.is_file() and p.suffix.lower() in (".csv", ".json") and not p.name.startswith("."):
            out.append({"id": p.name, "name": p.name,
                        "format": "json" if p.suffix.lower() == ".json" else "csv",
                        "blurb": BLURBS.get(p.name, "")})
    return out


def profile_sample(dataset_id: str) -> dict:
    name = Path(dataset_id).name
    target = (SAMPLES / name).resolve()
    if not name or name in ("..", ".") or target.parent != SAMPLES.resolve() or not target.is_file():
        raise ValueError(f"unknown dataset: {dataset_id}")
    fmt = "json" if target.suffix.lower() == ".json" else "csv"
    p = profile(target.read_text(encoding="utf-8"), fmt, source=name)
    return {"profile": p, "narrative": narrate(p)}


def profile_text(body: dict) -> dict:
    text = body.get("text")
    if not isinstance(text, str) or not text.strip():
        raise ValueError("text required")
    if len(text.encode("utf-8")) > MAX_BODY:
        raise ValueError(f"input too large (max {MAX_BODY} bytes)")
    fmt = body.get("format", "csv")
    if fmt not in ("csv", "json"):
        raise ValueError("format must be 'csv' or 'json'")
    p = profile(text, fmt, source="(pasted)")
    return {"profile": p, "narrative": narrate(p)}


class Handler(BaseHTTPRequestHandler):
    server_version = "data-profiler-ui"

    def log_message(self, *a):  # quiet
        pass

    def _send(self, status, body, ctype):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status, obj):
        self._send(status, json.dumps(obj, default=str).encode(), "application/json; charset=utf-8")

    def do_GET(self):
        url = urlparse(self.path)
        q = parse_qs(url.query)
        if url.path in ("/", "/index.html"):
            return self._send(200, (UI / "index.html").read_bytes(), "text/html; charset=utf-8")
        if url.path == "/app.js":
            return self._send(200, (UI / "app.js").read_bytes(), "text/javascript; charset=utf-8")
        if url.path == "/api/datasets":
            return self._json(200, list_datasets())
        if url.path == "/api/profile":
            try:
                return self._json(200, profile_sample(q.get("id", [""])[0]))
            except ValueError as e:
                return self._json(404, {"error": str(e)})
            except Exception as e:  # noqa: BLE001
                return self._json(500, {"error": f"{type(e).__name__}: {e}"})
        self._json(404, {"error": "not found"})

    def do_POST(self):
        url = urlparse(self.path)
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            return self._json(413, {"error": "request too large"})
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(body, dict):
                raise ValueError
        except ValueError:
            return self._json(400, {"error": "invalid JSON"})
        if url.path == "/api/profile":
            try:
                return self._json(200, profile_text(body))
            except ValueError as e:
                return self._json(400, {"error": str(e)})
            except Exception as e:  # noqa: BLE001
                return self._json(400, {"error": f"{type(e).__name__}: {e}"})
        self._json(404, {"error": "not found"})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8773)
    args = ap.parse_args()
    httpd = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"data-profiler view: http://127.0.0.1:{args.port}  (loopback only, Ctrl-C to stop)", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
