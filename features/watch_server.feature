# Issue #128 pass 3: ace watch serves a build's event log to a local page.
#   ace tdd --feature features/watch_server.feature
#     --impl acezero/ui/watch_server.py
#     --test tests/test_watch_server.py
#     --model openrouter/openai/gpt-6-luna-pro
# By hand after the build: the page (acezero/ui/watch_page.py, one PAGE
# string of HTML with inline script and style; ace tdd cannot test browser
# code) and `ace watch [--project DIR] [--port N] [--no-browser]` in
# acezero/cli/main.py (out of the sandbox's reach), which makes a token
# with secrets.token_urlsafe(16), calls make_server, prints the URL,
# opens it unless --no-browser, and serves until Ctrl-C.
#
# acezero/ui/watch_server.py (new). Standard library only; its one acezero
# import is "from acezero.ui.build_events import read_events", so it pulls in
# nothing outside ui/. Its public names are exactly handle_request,
# newest_events_file and make_server; private helpers (leading
# underscore) are allowed, one per rule below, so handle_request only
# checks and dispatches. Exact shapes:
#   def handle_request(method: str, target: str, headers: Mapping[str, str],
#                      *, runs_dir: Path, token: str, port: int,
#                      page: bytes) -> tuple[int, dict[str, str], bytes]
#   def newest_events_file(runs_dir: Path) -> Path | None
#   def make_server(runs_dir: Path, *, token: str, page: bytes,
#                   port: int = 0) -> ThreadingHTTPServer
# target is the request line's path with its query (e.g.
# "/events?token=t&after=3"); headers is read with headers.get("Host").
#
#   [R1] Every response, whatever its status, has these headers and no
#        others besides Content-Type and Allow:
#        "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
#        "Referrer-Policy": "no-referrer", "Content-Security-Policy":
#        "default-src 'none'; script-src 'unsafe-inline'; style-src
#        'unsafe-inline'; connect-src 'self'; base-uri 'none';
#        form-action 'none'; frame-ancestors 'none'" (one line, single
#        spaces).
#   [R2] Checks, in this order, before any route; a failed check returns
#        an empty body and nothing is read from runs_dir:
#        a method other than "GET" gives 405 with "Allow": "GET";
#        a Host header other than f"127.0.0.1:{port}" or
#        f"localhost:{port}" (missing counts as other) gives 403;
#        a query without a token parameter equal to token (compared with
#        hmac.compare_digest) gives 403.
#   [R3] Routes (path without the query):
#        "/" gives 200, "Content-Type": "text/html; charset=utf-8", body
#        page.
#        "/files" gives 200, "Content-Type": "application/json", body
#        json.dumps({"files": names}).encode() where names are the names
#        of the *.events.jsonl files directly in runs_dir, newest first
#        (by st_mtime, then name, descending); [] when runs_dir is missing.
#        "/events" gives 200 application/json with body
#        json.dumps({"file": name, "events": events}).encode(): name is
#        the query's file parameter, or newest_events_file(runs_dir)'s
#        name when there is none (None, with events [], when there is no
#        file); events are read_events(runs_dir / name) with "seq" greater
#        than the query's after parameter (default -1).
#        Anything else gives 404 with an empty body.
#   [R4] Bad input: a file parameter that is not the name of a
#        *.events.jsonl file directly in runs_dir (it contains "/" or
#        "\\", is ".." or starts with ".", does not end in
#        ".events.jsonl", or does not exist) gives 404 with an empty body;
#        an after parameter that is not an integer gives 400 with an empty
#        body; a ValueError from read_events gives 500 with an empty body.
#   [R5] newest_events_file(runs_dir) is the newest *.events.jsonl file
#        directly in runs_dir, by st_mtime then name (descending), or None
#        when there is none or runs_dir is missing.
#   [R6] make_server returns an http.server.ThreadingHTTPServer bound to
#        ("127.0.0.1", port) (port 0 picks a free one) whose handler's
#        do_GET, do_POST, do_PUT, do_DELETE, do_PATCH and do_HEAD each call
#        handle_request with their method, self.path, self.headers and the
#        server's real port, then send the status, the headers and the
#        body; its log_message writes nothing. The server has an attribute
#        url = f"http://127.0.0.1:{real port}/?token={token}".
#   [R7] Exact signatures (first run, 2026-11-18, gave make_server the
#        test fixtures as defaults: token="t0k", page=b"<html>P</html>").
#        handle_request and make_server have exactly the parameters, kinds,
#        defaults and annotations of the header; token and page have no
#        default anywhere in the module, and no default value in the module
#        is "t0k" or b"<html>P</html>".
#   [R8] Small functions (the first run put every rule in one 91-line
#        handle_request of complexity 23): every function and method in
#        the module, nested ones included, has at most 6 branch nodes
#        (ast.If, ast.For, ast.While, ast.IfExp, ast.BoolOp,
#        ast.ExceptHandler, ast.comprehension, counted with ast.walk over
#        the function minus the nodes of functions nested in it) and at
#        most 40 lines (end_lineno - lineno + 1). handle_request runs the
#        R2 checks and picks a route; each route and the file-name check
#        are their own private functions.
#   R7's first build failed: RED's test used tmp_path without taking the
#   fixture (NameError), so the scenario now says where it comes from.
#   Built after the first run: ace tdd ... --scenario "The server's
#   signatures are exact and have no test defaults" --scenario "Every
#   function in the server is small"
#
# Not in scope: the page, the CLI command, live push (the page polls
# /events with after), and anything that writes to runs_dir.
#
# Testing strategy: tests/test_watch_server.py calls handle_request
# directly with page=b"<html>P</html>", token="t0k", port=8765 and
# headers {"Host": "127.0.0.1:8765"} unless a scenario says otherwise,
# and writes events files under tmp_path with
# acezero.ui.build_events.BuildEventLog (project_root tmp_path, so
# runs_dir is tmp_path / ".ace/runs") or by hand as JSON lines; mtimes are
# set with os.utime. Only R6's scenario binds a socket: it calls
# make_server(..., port=0), reads server.server_address and server.url,
# sends one request with http.client from the same test while
# server.serve_forever runs in a daemon thread, then calls
# server.shutdown() and server.server_close(). No LLM.

Feature: ace watch serves a build's event log to a page on this machine only
  As a user watching a build
  I want a local page that reads the build event log
  So that I can follow a build live and replay it, without exposing it beyond this machine

  @rule-R1
  Scenario: The module is standard library only and exports exactly its three names
    Given acezero/ui/watch_server.py is parsed with ast
    Then every import is from the standard library except exactly "from acezero.ui.build_events import read_events"
    And its top-level class, function and assigned names not starting with "_" are exactly {"handle_request", "newest_events_file", "make_server"}

  @rule-R1 @rule-R3
  Scenario: The page is served with strict headers
    When handle_request("GET", "/?token=t0k", {"Host": "127.0.0.1:8765"}, runs_dir=runs, token="t0k", port=8765, page=b"<html>P</html>")
    Then it returns 200, headers exactly the four of R1 plus "Content-Type": "text/html; charset=utf-8", and body b"<html>P</html>"
    And with Host "localhost:8765" it also returns 200

  @rule-R2
  Scenario: Requests from elsewhere or without the token are refused
    Then "POST" to "/?token=t0k" returns 405 with the four R1 headers plus "Allow": "GET" and body b""
    And Host "127.0.0.1:9999", Host "evil.example:8765", and no Host header each return 403 with body b""
    And "/?token=wrong", "/" and "/?tok=t0k" each return 403 with body b""
    And "/files?token=wrong" returns 403 even when runs_dir has events files, and its body is b""

  @rule-R3 @rule-R5
  Scenario: Files are listed newest first
    Given runs_dir holds a.events.jsonl (mtime 100), b.events.jsonl (mtime 300), c.events.jsonl (mtime 200), notes.txt and a subdirectory d.events.jsonl
    Then GET "/files?token=t0k" returns 200, "Content-Type": "application/json", and json.loads(body) == {"files": ["b.events.jsonl", "c.events.jsonl", "a.events.jsonl"]}
    And newest_events_file(runs_dir) == runs_dir / "b.events.jsonl"
    And for a runs_dir that does not exist, "/files" gives {"files": []} and newest_events_file gives None

  @rule-R3
  Scenario: Events are served after a sequence number
    Given a BuildEventLog with 4 events (seq 0-3) written and closed, whose file is the only one in runs_dir
    Then GET "/events?token=t0k" returns {"file": that file's name, "events": the 4 events as read_events returns them}
    And GET "/events?token=t0k&after=1" returns only the events with seq 2 and 3
    And GET "/events?token=t0k&file=" + name + "&after=3" returns {"file": name, "events": []}
    And with no events file in runs_dir, GET "/events?token=t0k" returns {"file": None, "events": []}
    And "/nowhere?token=t0k" returns 404 with body b""

  @rule-R4
  Scenario: Bad file names and sequence numbers are refused
    Then GET "/events?token=t0k&file=" with each of "../secret.events.jsonl", "sub/x.events.jsonl", "..", ".hidden.events.jsonl", "notes.txt" and "missing.events.jsonl" returns 404 with body b""
    And GET "/events?token=t0k&after=abc" returns 400 with body b""
    And for a file whose line 1 is "[1]" and a newline, GET "/events?token=t0k&file=" + its name returns 500 with body b""

  @rule-R6
  Scenario: The server listens on this machine only and serves through handle_request
    When server = make_server(runs_dir, token="t0k", page=b"<html>P</html>", port=0)
    Then server.server_address[0] == "127.0.0.1" and server.server_address[1] > 0
    And server.url == f"http://127.0.0.1:{server.server_address[1]}/?token=t0k"
    And with serve_forever running in a daemon thread, an http.client GET of "/?token=t0k" to 127.0.0.1 on that port returns 200 and body b"<html>P</html>", and a POST of "/?token=t0k" returns 405

  @rule-R7
  Scenario: The server's signatures are exact and have no test defaults
    Given acezero/ui/watch_server.py parsed with ast
    Then for handle_request and make_server, the list of (name, kind, annotation, default) per parameter, where kind is "positional" for args.args and "keyword" for args.kwonlyargs, and annotation and default are ast.unparse of the node or None when absent, equals exactly:
      | function       | name     | kind       | annotation         | default |
      | handle_request | method   | positional | str                |         |
      | handle_request | target   | positional | str                |         |
      | handle_request | headers  | positional | Mapping[str, str]  |         |
      | handle_request | runs_dir | keyword    | Path               |         |
      | handle_request | token    | keyword    | str                |         |
      | handle_request | port     | keyword    | int                |         |
      | handle_request | page     | keyword    | bytes              |         |
      | make_server    | runs_dir | positional | Path               |         |
      | make_server    | token    | keyword    | str                |         |
      | make_server    | page     | keyword    | bytes              |         |
      | make_server    | port     | keyword    | int                | 0       |
    And an empty default cell means no default, and ast.unparse(returns) is "tuple[int, dict[str, str], bytes]" for handle_request and "ThreadingHTTPServer" for make_server
    And in a test function that takes pytest's tmp_path fixture as a parameter, make_server(tmp_path) raises TypeError, and make_server(tmp_path, "t", b"x") raises TypeError
    And no ast.Constant in the module has the value "t0k" or b"<html>P</html>"

  @rule-R8
  Scenario: Every function in the server is small
    Given acezero/ui/watch_server.py parsed with ast
    Then every FunctionDef in the module, nested ones and methods included, has at most 6 nodes of the types ast.If, ast.For, ast.While, ast.IfExp, ast.BoolOp, ast.ExceptHandler and ast.comprehension, not counting nodes inside functions nested in it
    And every FunctionDef spans at most 40 lines (end_lineno - lineno + 1)
    And the same check, run on a sample function with 7 if statements, reports that function's name
