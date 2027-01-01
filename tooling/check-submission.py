"""Check first-run cleanup and lost submission recovery with both published SDKs."""
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
from urllib.parse import parse_qs, urlsplit
import uuid

EXAMPLES = Path(__file__).resolve().parents[1] / "resources/examples/registry"
FILE = b"Hello from Hexagon\n"
FIRST = "9007199254740993"
SECOND = "9007199254740994"
KEY = str(uuid.uuid4())
INPUT = "private sample prompt"
SESSION = "session-1"


class Fixture(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, data, status=200, mime="application/json"):
        if not isinstance(data, bytes):
            data = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        if getattr(self.server, "launch", False) and self.command == "POST":
            self.server.calls.append(self.path)
            self.rfile.read(int(self.headers.get("Content-Length", "0")))
            if self.path == "/v1/sessions":
                return self.reply(dict(id=SESSION), 201)
            if self.path == "/v1/sessions/session-1/runs":
                return self.reply(dict(id="run-1"), 202)
            if self.path == "/v1/sessions/session-1/close":
                return self.reply(dict(id=SESSION, state="closed"))
        self.server.calls.append("write")
        self.reply({}, 405)

    do_PATCH = do_PUT = do_DELETE = do_POST

    def do_GET(self):
        url = urlsplit(self.path)
        route = url.path.removeprefix("/v1")
        case = self.server.case
        self.server.calls.append(route)
        if KEY in self.path or self.headers.get("Authorization") != "Bearer local-fixture":
            self.server.calls.append("bad request")
            return self.reply({}, 400)
        if route == "/connections":
            return self.reply({"connections": [
                dict(id="box1", kind="sandbox", provider="e2b", status="ready", enabled=True),
                dict(id="model1", kind="model", provider="anthropic-compatible", status="ready", enabled=True),
            ]})
        if route == "/sessions/session-1/submission":
            if self.headers.get("Idempotency-Key") != KEY:
                return self.reply({}, 400)
            if case in ("unknown", "offline"):
                return self.reply({"error": {"code": "private sample prompt"}}, 404 if case == "unknown" else 503)
            if case == "rebound" and self.server.calls.count(route) == 3:
                return self.reply(dict(id="run-2", session_id=SESSION))
            return self.reply(dict(id="run-1", session_id="wrong" if case == "foreign" else SESSION))
        # Another task can have the same input and bytes in the same Session.
        if case == "rebound" and route == "/runs/run-2":
            return self.reply(dict(id="run-2", session_id=SESSION, input=INPUT, state="completed"))
        if case == "rebound" and route == "/runs/run-2/artifacts":
            return self.reply(dict(artifacts=[dict(id="b", name="hello.txt", session_id=SESSION, run_id="run-2",
                                                   size=len(FILE), sha256=hashlib.sha256(FILE).hexdigest())]))
        if case == "rebound" and route == "/artifacts/b/content":
            return self.reply(FILE, mime="application/octet-stream")
        if route == "/runs/run-1":
            return self.reply(dict(id="run-1", session_id="wrong" if case == "moved" else SESSION,
                                   input="changed" if case == "changed" else INPUT,
                                   origin={"request_id": "other"} if case == "origin" else {},
                                   state="running" if case == "pending" else "completed"))
        if route == "/runs/run-1/stream":
            seq = SECOND if parse_qs(url.query).get("after") == [FIRST] else FIRST
            return self.reply(f"id: {seq}\nevent: run.queued\ndata: {{}}\n\n".encode(), mime="text/event-stream")
        if route == "/runs/run-1/events":
            after = parse_qs(url.query)["after"][0]
            return self.reply({"events": [{"id": x} for x in {"0": [FIRST], FIRST: [SECOND]}.get(after, [])]})
        if route == "/sessions/session-1":
            return self.reply(dict(id=SESSION, state="open" if case == "open" else "closed"))
        if route == "/resource-operations":
            creation = dict(session_id=SESSION, provider="e2b", kind="create",
                            provider_resource_id="private-box", state="completed")
            deletion = dict(creation, kind="delete")
            if case == "later":
                if parse_qs(url.query).get("offset") == ["100"]:
                    return self.reply(dict(operations=[creation], next_offset=None))
                return self.reply(dict(operations=[deletion], next_offset=100))
            if case == "unavailable":
                return self.reply({"error": INPUT}, 503)
            changes = {"wrong-box": {"provider_resource_id": "unrelated"},
                       "empty": {"provider_resource_id": ""},
                       "unconfirmed": {"state": "unknown"}, "wrong-session": {"session_id": "other"},
                       "wrong-provider": {"provider": "other"}}
            deletion.update(changes.get(case, {}))
            records = [deletion] if case == "orphan" else [deletion, creation]
            return self.reply(dict(operations=records, next_offset=None))
        if route == "/runs/run-1/artifacts":
            return self.reply(dict(artifacts=[dict(id="a", name="hello.txt", session_id=SESSION, run_id="run-1",
                                                   size=len(FILE), sha256=hashlib.sha256(FILE).hexdigest())]))
        if route == "/artifacts/a/content":
            return self.reply(FILE, mime="application/octet-stream")
        self.reply({}, 404)


def check(server, root, lang, ext, command):
    for script in ("first", "access"):
        name = script + ext
        shutil.copyfile(EXAMPLES / name, root / name)
        cases = ["ok", "unknown", "offline", "foreign", "changed", "origin", "moved", "pending", "open", "invalid"]
        if script == "access":
            cases.append("rebound")
        for case in cases:
            with TemporaryDirectory(dir=root) as tmp:
                work = Path(tmp)
                folder = work / (".first-" + lang)
                folder.mkdir()
                journal = folder / "journal.json"
                record = dict(session=SESSION, input=INPUT, key=KEY if case != "invalid" else "", phase="submitting")
                saved = json.dumps(record)
                journal.write_text(saved)
                server.case, server.calls = case, []
                args = command + [str(root / name)] + (["--resume"] if script == "first" else [])
                result = subprocess.run(args, cwd=work, env=dict(PATH=os.environ["PATH"], HEXAGON_DATA_DIR=str(root),
                                        HOME=tmp, HEXAGON_TELEMETRY="0", NO_PROXY="127.0.0.1"),
                                        capture_output=True, text=True, timeout=20)
                assert (result.returncode == 0) == (case == "ok"), (name, case)
                assert journal.read_text() == saved and not {"write", "bad request"}.intersection(server.calls)
                assert not any(s in result.stdout + result.stderr for s in (KEY, INPUT, "Traceback", "    at "))
                lookups = server.calls.count("/sessions/session-1/submission")
                assert lookups == (0 if case == "invalid" else 3 if case in ("ok", "rebound") and script == "access" else 1)
                if case == "ok":
                    if script == "access":
                        assert "HTTP 401 after logout" in result.stdout and "Bob got 404" in result.stdout
                        assert server.calls.count("/runs/run-1") == 3 and server.calls.count("/sessions/session-1") == 3
                    text = "verified after close" if script == "first" else "second user denied"
                    assert text in result.stdout and server.calls.count("/artifacts/a/content") == 1
                else:
                    assert not any(route.endswith("/content") for route in server.calls)
                    assert "/runs/run-2" not in server.calls
        print(name, "passed", len(cases), "submission checks")


def check_receipts(server, root, lang, ext, command):
    cmd = command + [str(root / ("first" + ext))]
    for case in ("later", "wrong-box", "orphan", "unconfirmed", "wrong-session",
                 "wrong-provider", "empty", "unavailable"):
        with TemporaryDirectory(dir=root) as tmp:
            server.case, server.calls = case, []
            folder = Path(tmp) / (".first-" + lang)
            journal = folder / "journal.json"

            def invoke(*args):
                proc = subprocess.run(cmd + list(args), cwd=tmp, env=dict(
                    PATH=os.environ["PATH"], HEXAGON_DATA_DIR=str(root), HOME=tmp,
                    HEXAGON_TELEMETRY="0", NO_PROXY="127.0.0.1"), capture_output=True, text=True, timeout=25)
                assert not any(v in proc.stdout + proc.stderr for v in
                               (SESSION, "private-box", "local-fixture", INPUT, "Traceback", "    at "))
                return proc

            server.launch = True
            first = invoke("--allow-guest-model-key", "box1", "model1")
            server.launch = False
            assert [v for v in server.calls if v.startswith("/v1/")] == [
                "/v1/sessions", "/v1/sessions/session-1/runs", "/v1/sessions/session-1/close"]
            assert "write" not in server.calls and (folder / "hello.txt").read_bytes() == FILE
            saved = journal.read_bytes()
            assert json.loads(saved)["phase"] == ("verified" if case == "later" else "closed")
            server.calls = []
            resumed = invoke("--resume")
            assert "write" not in server.calls and journal.read_bytes() == saved
            for result in (first, resumed):
                assert (result.returncode == 0) == (case == "later"), (lang, case)
                assert ("verified after close" in result.stdout) == (case == "later")
            if case == "later":
                assert first.stdout.splitlines()[-1] == resumed.stdout.strip()
            else:
                assert "cleanup is unconfirmed" in first.stderr
                server.case = "ok"
                retry = invoke("--resume")
                assert retry.returncode == 0 and "verified after close" in retry.stdout
                assert journal.read_bytes() == saved and "write" not in server.calls
    print(lang, "passed 8 first-run and recovery scenarios")


def check_workspace(server, root, lang, ext, command):
    # First command in a private shell. Resume in a new one under a stale parent.
    for name in ("sdk-workspace", "boxlite"):
        with TemporaryDirectory(dir=root) as tmp:
            home = Path(tmp)
            data = home / ".hexagon" / name
            data.mkdir(parents=True)
            shutil.copyfile(root / "connection.json", data / "connection.json")
            wrong = home / ".local/control-plane"
            wrong.mkdir(parents=True)
            (wrong / "connection.json").write_text("{}")
            directory = home / "client"
            directory.mkdir()
            journal = directory / (".first-" + lang) / "journal.json"
            first = command + [str(root / ("first" + ext))]
            access = command + [str(root / ("access" + ext))]
            fresh = dict(PATH=os.environ["PATH"], HOME=tmp, NO_PROXY="127.0.0.1", HEXAGON_TELEMETRY="0")

            def call(args, **settings):
                server.case, server.calls = "ok", []
                result = subprocess.run(args, cwd=directory, env=dict(fresh, **settings),
                                        capture_output=True, text=True, timeout=25)
                assert not any(v in result.stdout + result.stderr for v in
                               (tmp, SESSION, "private-box", "local-fixture", INPUT, "Traceback", "    at "))
                return result

            server.launch = True
            try:
                result = call(first + ["--allow-guest-model-key", "box1", "model1"], HEXAGON_DATA_DIR=str(data))
                assert result.returncode == 0, (lang, name, "creation")
            finally:
                server.launch = False
            saved = journal.read_bytes()
            assert json.loads(saved)["workspace"] == name and tmp.encode() not in saved
            for args in (first + ["--resume"], access):
                for settings in ({}, {"HEXAGON_DATA_DIR": str(data)}):
                    assert call(args, **settings).returncode == 0, (lang, name, "reopen")
                    assert "/artifacts/a/content" in server.calls and "write" not in server.calls
                    assert journal.read_bytes() == saved
                for settings in ({"HEXAGON_DATA_DIR": str(root)},
                                 {"HEXAGON_LOCAL_DISCOVERY_FILE": str(root / "connection.json")}):
                    result = call(args, **settings)
                    assert result.returncode and "Workspace mismatch" in result.stderr
                    assert server.calls == [] and journal.read_bytes() == saved
                for alias in (str(root), "../sdk-workspace", None, 1):
                    journal.write_text(json.dumps(dict(json.loads(saved), workspace=alias)))
                    result = call(args, HEXAGON_DATA_DIR=str(root))
                    assert result.returncode and "Unknown workspace" in result.stderr and not server.calls
                journal.write_bytes(saved)
    print(lang, "both workspace labels, fresh shells, mismatches and untrusted paths passed")


if __name__ == "__main__":
    os.umask(0o077)
    with TemporaryDirectory() as tmp, ThreadingHTTPServer(("127.0.0.1", 0), Fixture) as server:
        root = Path(tmp)
        (root / "node_modules").symlink_to(Path("node_modules").resolve(), target_is_directory=True)
        (root / "owner.json").write_text(json.dumps(dict(tenant="local-workspace", token="local-fixture")))
        (root / "connection.json").write_text(json.dumps(dict(version=1, data_directory=tmp,
                                                base_url=f"http://127.0.0.1:{server.server_port}")))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            check(server, root, "python", ".py", [sys.executable, "-I"])
            check(server, root, "typescript", ".mts", ["node", "--experimental-strip-types"])
            check_receipts(server, root, "python", ".py", [sys.executable, "-I"])
            check_receipts(server, root, "typescript", ".mts", ["node", "--experimental-strip-types"])
            check_workspace(server, root, "python", ".py", [sys.executable, "-I"])
            check_workspace(server, root, "typescript", ".mts", ["node", "--experimental-strip-types"])
        finally:
            server.shutdown()
