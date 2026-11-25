# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

import ast
import http.client
import importlib.util
import sysconfig
import threading
from pathlib import Path

import pytest

from acezero.ui.watch_server import handle_request, make_server, newest_events_file


def test_watch_server_ast_import_boundary_and_public_surface():
    test_dir = Path(__file__).resolve().parent
    source_path = next(
        parent / "acezero" / "ui" / "watch_server.py"
        for parent in (test_dir, *test_dir.parents)
        if (parent / "acezero" / "ui" / "watch_server.py").exists()
    )
    tree = ast.parse(source_path.read_text())

    stdlib_root = Path(sysconfig.get_paths()["stdlib"]).resolve()

    def is_standard_library(module_name):
        spec = importlib.util.find_spec(module_name)
        if spec is None:
            return False
        if spec.origin in {"built-in", "frozen"}:
            return True
        locations = (
            spec.submodule_search_locations
            if spec.submodule_search_locations is not None
            else (spec.origin,)
        )
        return any(
            location is not None
            and Path(location).resolve().is_relative_to(stdlib_root)
            for location in locations
        )

    allowed_project_import = False
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            assert all(is_standard_library(alias.name) for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if (
                node.level == 0
                and node.module == "acezero.ui.build_events"
                and len(node.names) == 1
                and node.names[0].name == "read_events"
                and node.names[0].asname is None
            ):
                allowed_project_import = True
            else:
                assert node.level == 0
                assert node.module is not None
                assert is_standard_library(node.module)

    assert allowed_project_import

    def assigned_names(target):
        if isinstance(target, ast.Name):
            return {target.id}
        if isinstance(target, (ast.Tuple, ast.List)):
            return set().union(*(assigned_names(item) for item in target.elts))
        return set()

    public_names = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            public_names.add(node.name)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                public_names.update(assigned_names(target))
        elif isinstance(node, (ast.AnnAssign, ast.AugAssign)):
            public_names.update(assigned_names(node.target))

    assert {name for name in public_names if not name.startswith("_")} == {
        "handle_request",
        "newest_events_file",
        "make_server",
    }


def test_watch_server_root_page_accepts_loopback_host_alias(tmp_path):
    runs = tmp_path / ".ace" / "runs"
    response = handle_request(
        "GET",
        "/?token=t0k",
        {"Host": "127.0.0.1:8765"},
        runs_dir=runs,
        token="t0k",
        port=8765,
        page=b"<html>P</html>",
    )

    assert response == (
        200,
        {
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
            "Content-Type": "text/html; charset=utf-8",
        },
        b"<html>P</html>",
    )

    alias_response = handle_request(
        "GET",
        "/?token=t0k",
        {"Host": "localhost:8765"},
        runs_dir=runs,
        token="t0k",
        port=8765,
        page=b"<html>P</html>",
    )
    assert alias_response[0] == 200


def test_watch_server_refuses_non_get_untrusted_hosts_and_bad_tokens(tmp_path):
    runs = tmp_path / ".ace" / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    (runs / "build.events.jsonl").write_text("{}\n")

    base_headers = {
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
        "Content-Security-Policy": "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
    }
    response = handle_request(
        "POST",
        "/?token=t0k",
        {"Host": "127.0.0.1:8765"},
        runs_dir=runs,
        token="t0k",
        port=8765,
        page=b"<html>P</html>",
    )
    assert response == (405, {**base_headers, "Allow": "GET"}, b"")

    for headers in (
        {"Host": "127.0.0.1:9999"},
        {"Host": "evil.example:8765"},
        {},
    ):
        status, _, body = handle_request(
            "GET",
            "/?token=t0k",
            headers,
            runs_dir=runs,
            token="t0k",
            port=8765,
            page=b"<html>P</html>",
        )
        assert status == 403
        assert body == b""

    for target in ("/?token=wrong", "/", "/?tok=t0k", "/files?token=wrong"):
        status, _, body = handle_request(
            "GET",
            target,
            {"Host": "127.0.0.1:8765"},
            runs_dir=runs,
            token="t0k",
            port=8765,
            page=b"<html>P</html>",
        )
        assert status == 403
        assert body == b""


def test_watch_server_orders_direct_event_files_and_handles_missing_runs_dir(
    tmp_path, monkeypatch
):
    import json

    runs = tmp_path / ".ace" / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    mtimes = {
        "a.events.jsonl": 100,
        "b.events.jsonl": 300,
        "c.events.jsonl": 200,
    }
    for name in mtimes:
        (runs / name).write_text("{}\n")
    (runs / "notes.txt").write_text("notes")
    (runs / "d.events.jsonl").mkdir()

    original_stat = Path.stat

    class StatWithMtime:
        def __init__(self, result, mtime):
            self.result = result
            self.st_mtime = mtime

        def __getattr__(self, name):
            return getattr(self.result, name)

    def stat_with_mtime(path, *args, **kwargs):
        result = original_stat(path, *args, **kwargs)
        if path.parent == runs and path.name in mtimes:
            return StatWithMtime(result, mtimes[path.name])
        return result

    monkeypatch.setattr(Path, "stat", stat_with_mtime)

    status, headers, body = handle_request(
        "GET",
        "/files?token=t0k",
        {"Host": "127.0.0.1:8765"},
        runs_dir=runs,
        token="t0k",
        port=8765,
        page=b"<html>P</html>",
    )
    assert status == 200
    assert headers["Content-Type"] == "application/json"
    assert json.loads(body) == {
        "files": ["b.events.jsonl", "c.events.jsonl", "a.events.jsonl"]
    }
    assert newest_events_file(runs) == runs / "b.events.jsonl"

    missing_runs = tmp_path / "missing-runs"
    missing_status, _, missing_body = handle_request(
        "GET",
        "/files?token=t0k",
        {"Host": "127.0.0.1:8765"},
        runs_dir=missing_runs,
        token="t0k",
        port=8765,
        page=b"<html>P</html>",
    )
    assert missing_status == 200
    assert json.loads(missing_body) == {"files": []}
    assert newest_events_file(missing_runs) is None


def test_watch_server_events_route_filters_sequences_and_handles_empty_cases(tmp_path):
    import json

    runs = tmp_path / ".ace" / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    name = "build.events.jsonl"
    events = [{"seq": seq, "event": f"e{seq}"} for seq in range(4)]
    (runs / name).write_text(
        "".join(json.dumps(event) + "\n" for event in events)
    )

    def request(target, runs_dir=runs):
        return handle_request(
            "GET",
            target,
            {"Host": "127.0.0.1:8765"},
            runs_dir=runs_dir,
            token="t0k",
            port=8765,
            page=b"<html>P</html>",
        )

    status, headers, body = request("/events?token=t0k")
    assert status == 200
    assert headers["Content-Type"] == "application/json"
    assert json.loads(body) == {"file": name, "events": events}

    status, _, body = request("/events?token=t0k&after=1")
    assert status == 200
    assert json.loads(body) == {"file": name, "events": events[2:]}

    status, _, body = request(f"/events?token=t0k&file={name}&after=3")
    assert status == 200
    assert json.loads(body) == {"file": name, "events": []}

    empty_runs = tmp_path / "empty-runs"
    status, _, body = request("/events?token=t0k", runs_dir=empty_runs)
    assert status == 200
    assert json.loads(body) == {"file": None, "events": []}

    status, _, body = request("/nowhere?token=t0k")
    assert status == 404
    assert body == b""


def test_watch_server_rejects_invalid_event_inputs_and_malformed_file(tmp_path):
    runs = tmp_path / ".ace" / "runs"
    runs.mkdir(parents=True, exist_ok=True)

    def request(target):
        return handle_request(
            "GET",
            target,
            {"Host": "127.0.0.1:8765"},
            runs_dir=runs,
            token="t0k",
            port=8765,
            page=b"<html>P</html>",
        )

    for name in (
        "../secret.events.jsonl",
        "sub/x.events.jsonl",
        "..",
        ".hidden.events.jsonl",
        "notes.txt",
        "missing.events.jsonl",
    ):
        status, _, body = request(f"/events?token=t0k&file={name}")
        assert status == 404
        assert body == b""

    status, _, body = request("/events?token=t0k&after=abc")
    assert status == 400
    assert body == b""

    malformed_name = "malformed.events.jsonl"
    (runs / malformed_name).write_text("[1]\n")
    status, _, body = request(f"/events?token=t0k&file={malformed_name}")
    assert status == 500
    assert body == b""


def test_watch_server_serves_page_and_rejects_post_over_loopback(tmp_path):
    server = make_server(
        tmp_path / ".ace" / "runs",
        token="t0k",
        page=b"<html>P</html>",
        port=0,
    )
    host, port = server.server_address
    assert host == "127.0.0.1"
    assert port > 0
    assert server.url == f"http://127.0.0.1:{port}/?token=t0k"

    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        connection = http.client.HTTPConnection(host, port)
        connection.request("GET", "/?token=t0k")
        response = connection.getresponse()
        assert response.status == 200
        assert response.read() == b"<html>P</html>"
        connection.close()

        connection = http.client.HTTPConnection(host, port)
        connection.request("POST", "/?token=t0k")
        response = connection.getresponse()
        assert response.status == 405
        connection.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def test_watch_server_nested_functions_stay_within_complexity_and_line_limits():
    test_dir = Path(__file__).resolve().parent
    source_path = next(
        parent / "acezero" / "ui" / "watch_server.py"
        for parent in (test_dir, *test_dir.parents)
        if (parent / "acezero" / "ui" / "watch_server.py").exists()
    )

    branch_types = (
        ast.If,
        ast.For,
        ast.While,
        ast.IfExp,
        ast.BoolOp,
        ast.ExceptHandler,
        ast.comprehension,
    )

    def check_functions(tree):
        findings = []
        functions = [
            node
            for node in ast.walk(tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        ]
        for function in functions:
            class FunctionNodes(ast.NodeVisitor):
                def __init__(self, target=function):
                    self.nodes = []
                    self.target = target

                def visit_FunctionDef(self, node):
                    if node is self.target:
                        self.generic_visit(node)

                def visit_AsyncFunctionDef(self, node):
                    if node is self.target:
                        self.generic_visit(node)

                def generic_visit(self, node):
                    self.nodes.append(node)
                    super().generic_visit(node)

            visitor = FunctionNodes()
            visitor.visit(function)
            if sum(isinstance(node, branch_types) for node in visitor.nodes) > 6:
                findings.append("too_many_ifs")
            if function.end_lineno - function.lineno + 1 > 40:
                findings.append("too_many_lines")
        return findings

    assert check_functions(ast.parse(source_path.read_text())) == []

    sample = ast.parse(
        "def sample():\n"
        "    if True: pass\n"
        "    if True: pass\n"
        "    if True: pass\n"
        "    if True: pass\n"
        "    if True: pass\n"
        "    if True: pass\n"
        "    if True: pass\n"
    )
    assert check_functions(sample) == ["too_many_ifs"]


def test_watch_server_required_keyword_only_factory_parameters_and_no_fixture_defaults(
    tmp_path,
):
    test_dir = Path(__file__).resolve().parent
    source_path = next(
        parent / "acezero" / "ui" / "watch_server.py"
        for parent in (test_dir, *test_dir.parents)
        if (parent / "acezero" / "ui" / "watch_server.py").exists()
    )
    tree = ast.parse(source_path.read_text())
    functions = {
        node.name: node
        for node in tree.body
        if isinstance(node, ast.FunctionDef)
    }

    def parameters(function):
        args = function.args
        positional_defaults = [None] * (len(args.args) - len(args.defaults)) + [
            ast.unparse(default) for default in args.defaults
        ]
        result = [
            (arg.arg, "positional", ast.unparse(arg.annotation), default)
            for arg, default in zip(args.args, positional_defaults, strict=True)
        ]
        result.extend(
            (
                arg.arg,
                "keyword",
                ast.unparse(arg.annotation),
                ast.unparse(default) if default is not None else None,
            )
            for arg, default in zip(args.kwonlyargs, args.kw_defaults, strict=True)
        )
        return result

    assert parameters(functions["handle_request"]) == [
        ("method", "positional", "str", None),
        ("target", "positional", "str", None),
        ("headers", "positional", "Mapping[str, str]", None),
        ("runs_dir", "keyword", "Path", None),
        ("token", "keyword", "str", None),
        ("port", "keyword", "int", None),
        ("page", "keyword", "bytes", None),
    ]
    assert parameters(functions["make_server"]) == [
        ("runs_dir", "positional", "Path", None),
        ("token", "keyword", "str", None),
        ("page", "keyword", "bytes", None),
        ("port", "keyword", "int", "0"),
    ]
    assert ast.unparse(functions["handle_request"].returns) == (
        "tuple[int, dict[str, str], bytes]"
    )
    assert ast.unparse(functions["make_server"].returns) == "ThreadingHTTPServer"
    assert not any(
        isinstance(node, ast.Constant) and node.value in ("t0k", b"<html>P</html>")
        for node in ast.walk(tree)
    )

    with pytest.raises(TypeError):
        make_server(tmp_path)
    with pytest.raises(TypeError):
        make_server(tmp_path, "t", b"x")


def test_watch_server_factory_uses_its_default_port_when_omitted(tmp_path):
    server = make_server(tmp_path, token="private-test-token", page=b"page")
    try:
        host, port = server.server_address
        assert host == "127.0.0.1"
        assert port > 0
        assert server.url == f"http://127.0.0.1:{port}/?token=private-test-token"
    finally:
        server.server_close()
