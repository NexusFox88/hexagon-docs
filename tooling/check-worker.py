"""Run the public worker examples against a disposable Hexagon workspace."""

import argparse
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from hexagon import Hexagon

SOURCE = Path(__file__).resolve().parents[1] / "resources/examples/registry"

LANGUAGES = {"py": "Python", "mts": "TypeScript"}
PAIRS = {
    "python": ("py", "py"),
    "typescript": ("mts", "mts"),
    "python-to-typescript": ("py", "mts"),
    "typescript-to-python": ("mts", "py"),
}


def workspace(action):
    subprocess.run(
        ["npm", "--prefix", "plane", "run", "--silent", "workspace", "--", action],
        check=True,
        timeout=210,
        stdout=subprocess.DEVNULL,
    )


@contextmanager
def isolated_workspace():
    # Only stop the service in a fresh home created by this trial.
    with TemporaryDirectory() as home:
        os.environ.update(
            HOME=home,
            HEXAGON_DATA_DIR=str(Path(home) / ".hexagon/sdk-workspace"),
            HEXAGON_TELEMETRY="0",
            HEXAGON_NO_OPEN="1",
        )
        try:
            workspace("start")
            yield
        finally:
            workspace("stop")
            assert not (
                Path(os.environ["HEXAGON_DATA_DIR"]) / "postgres/postmaster.pid"
            ).exists()


def exercise(work, writer, reader, restart):
    client = Hexagon.local()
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
    initial = rows()
    assert [json.loads(r[1])["row"] for r in initial] == list(range(1, 9))
    if restart:
        workspace("stop")
        data = Path(os.environ["HEXAGON_DATA_DIR"])
        assert not (data / "postgres/postmaster.pid").exists()
        assert "Check the local workspace" in invoke(reader, "--resume", success=False)
        assert journal.read_bytes() == original and rows() == initial
        workspace("start")
        client = Hexagon.local()
        assert client.external_run(run) == head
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
    assert rows() == initial
    journal.write_bytes(original)
    for ext in (reader, writer):
        assert "Same Run. 12 checks. Row 11" in invoke(ext, "--resume")
        assert rows()[:8] == initial
        assert [json.loads(row[1]) for row in rows()] == [
            {"row": n, "valid": n != 11} for n in range(1, 13)
        ]
        assert journal.read_bytes() == original
        assert client.external_run(run) == head
    print(
        f"{writer} -> {reader} | saved 8, recovered 4, reopened 12, one completed Run",
        flush=True,
    )


def check(pairs, restart):
    client = Hexagon.local()
    assert not client.list_connections()["connections"]
    before = client.list_external_runs()["runs"]
    for sender, receiver in pairs:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "node_modules").symlink_to(
                Path("node_modules").resolve(), target_is_directory=True
            )
            exercise(root, sender, receiver, restart)
    client = Hexagon.local()
    assert len(client.list_external_runs()["runs"]) == len(before) + len(pairs)
    assert not client.list_connections()["connections"]
    assert not client.resource_operations()["operations"]
    print(f"Completed imports: {len(pairs)}. No provider operations.")


def report(pairs):
    lines = [
        "## Row 11 failed the JSON check",
        "",
        (
            "The reader disconnected after row 8. The worker finished the import. "
            "We stopped the API and PostgreSQL, checked that the reader could "
            "not reopen offline, then restarted both."
        ),
        "",
        "| Worker | New reader | Saved | Recovered | Invalid JSON | New runs on reopen |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for writer, reader in pairs:
        lines.append(
            f"| {LANGUAGES[writer]} | {LANGUAGES[reader]} | 1-8 | 9-12 | Row 11 | 0 |"
        )
    lines.extend(
        [
            "",
            (
                "Each SDK pair ran one import. A second read returned the same "
                "12 checks. Changing the saved import key made the reader refuse the run."
            ),
            "",
            (
                "This exercise uses sample records and a temporary workspace. "
                "It makes no model or sandbox calls. It tests reader recovery after "
                "the worker finishes. It does not restart a worker that died mid-import."
            ),
            "",
            "[Run the example in your own terminal](https://docs.hexagon.autos/en/build/existing-worker)",
        ]
    )
    with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as out:
        print("\n".join(lines), file=out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--trial", choices=["all", *PAIRS])
    trial = parser.parse_args().trial
    if not __debug__:
        sys.exit("Run with assertions enabled.")
    if trial:
        pairs = list(PAIRS.values()) if trial == "all" else [PAIRS[trial]]
        with isolated_workspace():
            check(pairs, restart=True)
        if os.environ.get("GITHUB_STEP_SUMMARY"):
            report(pairs)
    elif os.environ.get("HEXAGON_WORKER_TEST") == "disposable":
        check(list(PAIRS.values()), restart=False)
    else:
        sys.exit("Use an isolated workspace for this test.")
