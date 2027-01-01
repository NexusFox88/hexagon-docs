"""Run the public worker examples against a disposable Hexagon workspace."""

import json
import os
import shutil
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from hexagon import Hexagon

SOURCE = Path(__file__).resolve().parents[1] / "resources/examples/registry"


def exercise(work, writer, reader, client):
    folder = work / ".import-check"
    journal = folder / "job.json"
    timeline = folder / "events.db"
    for ext in ("py", "mts"):
        shutil.copy(SOURCE / ("worker." + ext), work)

    def invoke(ext, *args, success=True):
        command = (
            [sys.executable, "-I"]
            if ext == "py"
            else ["node", "--experimental-strip-types"]
        )
        proc = subprocess.run(
            [*command, "worker." + ext, *args],
            cwd=work,
            text=True,
            timeout=35,
            capture_output=True,
            check=False,
        )
        assert (proc.returncode == 0) == success, (ext, args, proc.returncode)
        assert "Traceback" not in proc.stderr
        if journal.exists():
            record = json.loads(journal.read_text())
            for field in ("run", "key"):
                assert record[field] not in proc.stdout + proc.stderr
        return proc.stdout + proc.stderr

    def rows():
        with closing(sqlite3.connect(timeline.as_uri() + "?mode=ro", uri=True)) as db:
            return db.execute(
                "SELECT seq, data FROM external_timeline WHERE run = ? AND type = ? ORDER BY seq",
                (run, "import.checked"),
            ).fetchall()

    invoke(reader, "--resume", success=False)
    assert not folder.exists()
    answer = invoke(writer)
    assert "disconnected after 8" in answer and "finished all 12" in answer
    original = journal.read_bytes()
    saved = json.loads(original)
    run = saved["run"]
    head = client.external_run(run)
    assert head["state"] == "completed" and head["external_id"] == saved["key"]
    assert len(rows()) == 8
    cursor = str(rows()[-1][0])
    suffix = list(client.tracked(run).replay(cursor))
    assert [r["data"]["row"] for r in suffix if r["type"] == "import.checked"] == [
        9,
        10,
        11,
        12,
    ]
    assert suffix[-1]["type"] == "run.completed"
    assert "Already started" in invoke(reader, success=False)
    assert journal.read_bytes() == original
    journal.write_text(json.dumps({**saved, "key": "some-other-import"}))
    invoke(reader, "--resume", success=False)
    assert len(rows()) == 8
    journal.write_bytes(original)
    for ext in (reader, writer):
        assert "Same Run. 12 checks. Row 11" in invoke(ext, "--resume")
        assert [json.loads(row[1]) for row in rows()] == [
            {"row": n, "valid": n != 11} for n in range(1, 13)
        ]
        assert journal.read_bytes() == original
        assert client.external_run(run) == head
    print(
        f"{writer} -> {reader} | saved 8, recovered 4, reopened 12, one completed Run",
        flush=True,
    )


if __name__ == "__main__":
    if not __debug__ or os.environ.get("HEXAGON_WORKER_TEST") != "disposable":
        sys.exit("Use an isolated workspace for this test.")
    client = Hexagon.local()
    assert not client.list_connections()["connections"]
    before = client.list_external_runs()
    for sender in ("py", "mts"):
        for receiver in ("py", "mts"):
            with TemporaryDirectory() as tmp:
                root = Path(tmp)
                (root / "node_modules").symlink_to(
                    Path("node_modules").resolve(), target_is_directory=True
                )
                exercise(root, sender, receiver, client)
    assert len(client.list_external_runs()["runs"]) == len(before["runs"]) + 4
    assert not client.resource_operations()["operations"]
    print("Four new Runs, no provider operations.")
