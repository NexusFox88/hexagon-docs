"""Read the same lost submission with both public SDKs, without cloud credentials."""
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
        if route == "/sessions/session-1/submission":
            if self.headers.get("Idempotency-Key") != KEY:
                return self.reply({}, 400)
            if case in ("unknown", "offline"):
                return self.reply({"error": {"code": "private sample prompt"}}, 404 if case == "unknown" else 503)
            return self.reply(dict(id="run-1", session_id="wrong" if case == "foreign" else SESSION))
        if route == "/runs/run-1":
            return self.reply(dict(id="run-1", session_id="wrong" if case == "moved" else SESSION,
                                   input="changed" if case == "changed" else INPUT,
                                   origin={"request_id": "other"} if case == "origin" else {},
                                   state="running" if case == "pending" else "completed"))
        if route == "/runs/run-1/stream":
            return self.reply(f"id: {FIRST}\nevent: run.queued\ndata: {{}}\n\n".encode(), mime="text/event-stream")
        if route == "/runs/run-1/events":
            after = parse_qs(url.query)["after"][0]
            return self.reply({"events": [{"id": x} for x in {"0": [FIRST], FIRST: [SECOND]}.get(after, [])]})
        if route == "/sessions/session-1":
            return self.reply(dict(id=SESSION, state="open" if case == "open" else "closed"))
        if route == "/resource-operations":
            deletion = dict(session_id=SESSION, provider="e2b", kind="delete", state="completed")
            return self.reply(dict(operations=[deletion], next_offset=None))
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
        for case in ("ok", "unknown", "offline", "foreign", "changed", "origin", "moved", "pending", "open", "invalid"):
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
                assert lookups == (0 if case == "invalid" else 3 if case == "ok" and script == "access" else 1)
                if case == "ok":
                    text = "verified after close" if script == "first" else "second user denied"
                    assert text in result.stdout and server.calls.count("/artifacts/a/content") == 1
                else:
                    assert "/artifacts/a/content" not in server.calls
        print(name, "passed 10 submission checks")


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
        finally:
            server.shutdown()
