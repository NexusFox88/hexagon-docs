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


def exercise(work, writer, reader, restart, custom=False):
    client = Hexagon.local()
    folder = work / ".import-check"
    journal = folder / "job.json"
    timeline = folder / "events.db"
    for ext in ("py", "mts"):
        shutil.copy(SOURCE / ("worker." + ext), work)

    def invoke(ext, *args, success=True, payload=b""):
        command = (
            [sys.executable, "-I"]
            if ext == "py"
            else ["node", "--experimental-strip-types"]
        )
        proc = subprocess.run(
            [*command, "worker." + ext, *args],
            cwd=work,
            input=payload,
            timeout=35,
            capture_output=True,
            check=False,
        )
        proc.stdout = proc.stdout.decode()
        proc.stderr = proc.stderr.decode()
        assert "never-store-this" not in proc.stdout + proc.stderr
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
    if custom:
        for bad, message in [
            (b"", "2 to 100"),
            (b"{}\n", "2 to 100"),
            (b"{}\n" * 101, "2 to 100"),
            (b"{}\n\xff", "UTF-8"),
            (b"{}\n" + b"x" * 262142, "256 KiB"),
        ]:
            assert message in invoke(writer, "--stdin", success=False, payload=bad)
            assert not folder.exists()
        sample = b'{"id":"never-store-this"}\r\n\n[1]\nNaN\n{"n":\ntrue'
        answer = invoke(writer, "--stdin", payload=sample)
        total, pause, invalid = 6, 3, [2, 4, 5]
        result = "Same Run. 6 checks. Invalid JSON on lines: 2, 4, 5."
    else:
        answer = invoke(writer)
        total, pause, invalid = 12, 8, [11]
        result = "Same Run. 12 checks. Row 11"
    assert f"disconnected after {pause}" in answer and f"finished all {total}" in answer
    original = journal.read_bytes()
    saved = json.loads(original)
    run = saved["run"]
    head = client.external_run(run)
    assert head["state"] == "completed" and head["external_id"] == saved["key"]
    if custom:
        assert saved["count"] == total
        assert "never-store-this" not in json.dumps(
            list(client.tracked(run).replay("0"))
        )
        assert "never-store-this" not in json.dumps(head)
        assert "Already started" in invoke(
            reader, "--stdin", success=False, payload=b"1\\n2"
        )
    initial = rows()
    assert [json.loads(r[1])["row"] for r in initial] == list(range(1, pause + 1))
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
    assert [r["data"]["row"] for r in suffix if r["type"] == "import.checked"] == list(
        range(pause + 1, total + 1)
    )
    assert suffix[-1]["type"] == "run.completed"
    assert "Already started" in invoke(reader, success=False)
    assert journal.read_bytes() == original
    journal.write_text(json.dumps({**saved, "key": "some-other-import"}))
    invoke(reader, "--resume", success=False)
    assert rows() == initial
    journal.write_bytes(original)
    if custom:
        journal.write_text(json.dumps({**saved, "count": total - 1}))
        invoke(reader, "--resume", success=False)
        journal.write_bytes(original)
    for ext in (reader, writer):
        assert result in invoke(ext, "--resume")
        assert rows()[:pause] == initial
        assert [json.loads(row[1]) for row in rows()] == [
            {"row": n, "valid": n not in invalid} for n in range(1, total + 1)
        ]
        assert journal.read_bytes() == original
        assert client.external_run(run) == head
    print(
        f"{writer} -> {reader} | saved {pause}, recovered {total - pause}, reopened {total}, one completed Run",
        flush=True,
    )


def check(pairs, restart):
    client = Hexagon.local()
    assert not client.list_connections()["connections"]
    before = client.list_external_runs()["runs"]
    for sender, receiver in pairs:
        for custom in (False, True):
            with TemporaryDirectory() as tmp:
                root = Path(tmp)
                (root / "node_modules").symlink_to(
                    Path("node_modules").resolve(), target_is_directory=True
                )
                exercise(root, sender, receiver, restart, custom)
    client = Hexagon.local()
    assert len(client.list_external_runs()["runs"]) == len(before) + 2 * len(pairs)
    assert not client.list_connections()["connections"]
    assert not client.resource_operations()["operations"]
    print(f"Completed imports: {2 * len(pairs)}. No provider operations.")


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
                "Each SDK pair also checked six lines from standard input in a separate Run. "
                "The reader found errors on lines 2, 4 and 5. The original text stayed out of the event history. "
                "A second read of the demo returned the same "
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
