# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""ace watch's server: a build's event logs, on this machine only (#128).

Spec: features/watch_server.feature. Serves the page and the project's
.ace/runs/*.events.jsonl files (see acezero/ui/build_events.py) on
127.0.0.1. Every request must be a GET to 127.0.0.1/localhost on the
server's port carrying the random token from `ace watch`'s URL; every
response has a strict Content-Security-Policy. handle_request holds all
of that and is a pure function, so it is tested without sockets.
"""

import hmac
import json
from collections.abc import Mapping
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, cast
from urllib.parse import parse_qs, urlsplit

from acezero.ui.build_events import read_events


def newest_events_file(events_dir: Path) -> Path | None:
    """Return the newest JSON event file, or None when the directory has none."""
    event_files = [
        event_file
        for event_file in Path(events_dir).glob("*.events.jsonl")
        if event_file.is_file()
    ]
    return max(
        event_files,
        key=lambda event_file: (event_file.stat().st_mtime, event_file.name),
        default=None,
    )


def _write_response(
    handler: BaseHTTPRequestHandler, status: int, body: bytes,
    content_type: str | None = "application/json", allow: str | None = None,
) -> None:
    handler.close_connection = True
    handler.send_response(status)
    if content_type is not None:
        handler.send_header("Content-Type", content_type)
    if allow is not None:
        handler.send_header("Allow", allow)
    handler.end_headers()
    if body and handler.command != "HEAD":
        handler.wfile.write(body)


def _make_response(
    response_headers: dict[str, str], status: int, body: bytes = b"",
    content_type: str | None = None, allow: str | None = None,
) -> tuple[int, dict[str, str], bytes]:
    result_headers = dict(response_headers)
    if content_type is not None:
        result_headers["Content-Type"] = content_type
    if allow is not None:
        result_headers["Allow"] = allow
    return status, result_headers, body


def _request_denial(
    method: str, headers: Mapping[str, str], query: dict[str, list[str]], token: str, port: int,
) -> tuple[int, bytes, str | None, str | None] | None:
    if method != "GET":
        return 405, b"", None, "GET"
    host = headers.get("Host", "")
    if host not in {f"127.0.0.1:{port}", f"localhost:{port}"}:
        return 403, b"", None, None
    # Bytes, so a non-ASCII token compares (str compare_digest raises on it).
    supplied_token = query.get("token", [""])[0].encode("utf-8")
    if not hmac.compare_digest(supplied_token, token.encode("utf-8")):
        return 403, b"", None, None
    return None


def _files_response(runs_dir: Path, response_headers: dict[str, str]) -> tuple[int, dict[str, str], bytes]:
    files = [
        event_file
        for event_file in Path(runs_dir).glob("*.events.jsonl")
        if event_file.is_file()
    ]
    files.sort(
        key=lambda event_file: (event_file.stat().st_mtime, event_file.name),
        reverse=True,
    )
    body = json.dumps({"files": [event_file.name for event_file in files]}).encode("utf-8")
    return _make_response(response_headers, 200, body, "application/json")


def _event_file_name(query: dict[str, list[str]], runs_dir: Path) -> str | None:
    if "file" in query:
        return query.get("file", [None])[0]
    events_file = newest_events_file(runs_dir)
    return events_file.name if events_file is not None else None


def _valid_event_name(name: str) -> bool:
    return (
        "/" not in name
        and "\\" not in name
        and name != ".."
        and not name.startswith(".")
        and name.endswith(".events.jsonl")
    )


def _read_filtered_events(events_path: Path, after: int) -> tuple[bool, list[dict] | None]:
    try:
        events = read_events(events_path)
        return True, [event for event in events if event["seq"] > after]
    except (OSError, ValueError, TypeError, KeyError):
        return False, None


def _load_events(name: str | None, runs_dir: Path, after: int) -> tuple[int, list[dict] | None]:
    if name is None:
        return 200, []
    if not _valid_event_name(name):
        return 404, None
    events_path = Path(runs_dir) / name
    if not events_path.is_file():
        return 404, None
    valid_events, events = _read_filtered_events(events_path, after)
    if not valid_events:
        return 500, None
    return 200, events


def _events_response(
    query: dict[str, list[str]], runs_dir: Path, response_headers: dict[str, str],
) -> tuple[int, dict[str, str], bytes]:
    try:
        after = int(query.get("after", ["-1"])[0])
    except (TypeError, ValueError):
        return _make_response(response_headers, 400)
    name = _event_file_name(query, runs_dir)
    status, events = _load_events(name, runs_dir, after)
    if status != 200:
        return _make_response(response_headers, status)
    body = json.dumps({"file": name, "events": events}).encode("utf-8")
    return _make_response(response_headers, 200, body, "application/json")


def handle_request(
    method: str,
    target: str,
    headers: Mapping[str, str],
    *,
    runs_dir: Path,
    token: str,
    port: int,
    page: bytes,
) -> tuple[int, dict[str, str], bytes]:
    """Return a status, headers, and body for a watch-server request."""
    security_headers = {
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
        "Content-Security-Policy": (
            "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
            "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
        ),
    }
    request = urlsplit(target)
    query = parse_qs(request.query, keep_blank_values=True)
    response_headers = dict(security_headers)
    denial = _request_denial(method, headers, query, token, port)
    if denial is not None:
        return _make_response(response_headers, *denial)
    if request.path == "/":
        return _make_response(
            response_headers, 200, page, "text/html; charset=utf-8"
        )
    if request.path == "/files":
        return _files_response(runs_dir, response_headers)
    if request.path == "/events":
        return _events_response(query, runs_dir, response_headers)
    return _make_response(response_headers, 404)


class _WatchServer(ThreadingHTTPServer):
    """ThreadingHTTPServer with what _WatchHandler reads, set by make_server."""

    runs_dir: Path
    token: str
    page: bytes
    url: str


class _WatchHandler(BaseHTTPRequestHandler):
    def _send_result(self, result: tuple[int, dict[str, str], bytes]) -> None:
        status, headers, body = result
        self.send_response(status)
        for name, value in headers.items():
            self.send_header(name, value)
        self.end_headers()
        if body and self.command != "HEAD":
            self.wfile.write(body)

    def send_error(self, code: int, message: str | None = None, explain: str | None = None) -> None:
        _write_response(
            self,
            code,
            (message or "HTTP error").encode("utf-8"),
            "text/plain; charset=utf-8",
        )

    def log_message(self, format: str, *args: Any) -> None:
        pass

    def _handle_method(self, method: str) -> None:
        server = cast(_WatchServer, self.server)
        result = handle_request(
            method,
            self.path,
            cast(Mapping[str, str], self.headers),
            runs_dir=server.runs_dir,
            token=server.token,
            port=server.server_port,
            page=server.page,
        )
        self._send_result(result)

    def do_GET(self) -> None:
        self._handle_method("GET")

    def do_POST(self) -> None:
        self._handle_method("POST")

    def do_PUT(self) -> None:
        self._handle_method("PUT")

    def do_DELETE(self) -> None:
        self._handle_method("DELETE")

    def do_PATCH(self) -> None:
        self._handle_method("PATCH")

    def do_HEAD(self) -> None:
        self._handle_method("HEAD")


def make_server(
    runs_dir: Path, *, token: str, page: bytes, port: int = 0
) -> ThreadingHTTPServer:
    """Return a loopback HTTP server configured to serve event files and a page."""
    server = _WatchServer(("127.0.0.1", port), _WatchHandler)
    server.runs_dir = Path(runs_dir)
    server.token = token
    server.page = page
    server.url = f"http://127.0.0.1:{server.server_port}/?token={token}"
    return server
