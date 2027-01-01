"""Run with Python 3.10+ and Node 22.19+ from a directory containing both guide installs.

Install hexagon-agent-sdk in .venv and @hexagon_ai/sdk in node_modules.
Only a loopback fixture is used. No provider or running workspace is needed.
"""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading

SOURCE = Path(__file__).resolve().parents[1] / "resources/examples/registry"
TOKEN = "private-test-owner"
START = "--allow-guest-model-key"
MODEL = dict(kind="model", provider="anthropic-compatible", id="model1", enabled=True, status="ready")
BOX = dict(kind="sandbox", provider="e2b", id="box1", enabled=True, status="ready")


class Fixture(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.server.requests.append(self.path)
        body = json.dumps({"connections": self.server.connections}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        self.server.requests.append("POST")
        self.send_error(403)


def check(server, lang, command, tmp):
    (tmp / ".venv").symlink_to(Path.cwd() / ".venv")
    (tmp / "node_modules").symlink_to(Path.cwd() / "node_modules")
    shutil.copy(SOURCE / command[-1], tmp)
    folder = tmp / (".first-" + lang)

    def invoke(args, *, success=False, reads=1):
        server.requests = []
        env = dict(PATH=os.environ["PATH"], HOME=str(tmp), HEXAGON_DATA_DIR=str(tmp),
                   NO_PROXY="127.0.0.1", HEXAGON_TELEMETRY="0")
        result = subprocess.run(command + args, cwd=tmp, env=env, capture_output=True,
                                text=True, timeout=10)
        output = result.stdout + result.stderr
        assert server.requests == ["/v1/connections"] * reads
        assert (result.returncode == 0) == success, (lang, args)
        assert TOKEN not in output and "Traceback" not in output and "    at " not in output
        return output

    assert "workspace" in invoke(["--check"], reads=0)
    for name, config in [
        ("connection.json", dict(base_url=f"http://127.0.0.1:{server.server_port}",
                                 data_directory=str(tmp), version=1)),
        ("owner.json", dict(tenant="local-workspace", token=TOKEN)),
    ]:
        path = tmp / name
        path.write_text(json.dumps(config))
        path.chmod(0o600)

    server.connections = [MODEL, BOX, dict(MODEL, enabled=False), dict(BOX, status="pending")]
    output = invoke(["--check"], success=True)
    assert "charges" in output and "model key" in output
    assert output.splitlines()[-1].split() == command + [START, "box1", "model1"]
    assert "order" in invoke([START, "model1", "box1"])
    for extra in [dict(BOX, id="box2"), dict(MODEL, id="model2")]:
        server.connections = [MODEL, BOX, extra]
        output = invoke(["--check"], success=True)
        assert "Choose" in output and START not in output
    for rows in [[], [BOX, dict(MODEL, enabled=False)], [MODEL, dict(BOX, status="pending")],
                 [MODEL, dict(BOX, provider="other")], [BOX, dict(MODEL, id="bad;echo unsafe")]]:
        server.connections = rows
        output = invoke(["--check"])
        assert START not in output and "unsafe" not in output
        invoke([START, "box1", "model1"])
    assert not folder.exists()
    server.connections = [MODEL, BOX]
    folder.mkdir()
    for args in [["--check"], [START, "box1", "model1"]]:
        assert "--resume" in invoke(args, reads=0)
    assert not list(folder.iterdir())
    folder.rmdir()
    folder.symlink_to(tmp / "missing")
    assert "--resume" in invoke(["--check"], reads=0)
    print(lang, "passed. Preflight made no writes or unexpected requests.")


with ThreadingHTTPServer(("127.0.0.1", 0), Fixture) as server:
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        for lang, command in [("python", [".venv/bin/python", "first.py"]),
                              ("typescript", ["node", "--experimental-strip-types", "first.mts"])]:
            with tempfile.TemporaryDirectory() as tmp:
                check(server, lang, command, Path(tmp))
    finally:
        server.shutdown()
