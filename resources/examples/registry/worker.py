"""Check twelve sample records with your own worker. No model or sandbox."""

import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from uuid import uuid4

from hexagon import Hexagon, HexagonError

folder = Path(".import-check")
record = folder / "job.json"
timeline = folder / "events.db"


def require(ok):
    if not ok:
        raise ValueError("Unexpected import history")


def watch(job, limit=None):
    # A new view includes saved rows. Keep the SDK's event IDs as strings.
    rows = []
    with closing(job.watch(timeline)) as events:
        for event in events:
            if event["type"] == "import.checked":
                rows.append(event["data"])
                if len(rows) == limit:
                    break
    return rows


def start(client):
    # Never create another job when the previous outcome is unclear.
    folder.mkdir(mode=0o700)
    key = str(uuid4())
    record.write_text(json.dumps({"key": key}))
    job = client.track("import-check", key)
    tmp = folder / "job.tmp"
    tmp.write_text(json.dumps({"key": key, "run": job.id}))
    tmp.replace(record)

    disconnected = False

    def check():
        nonlocal disconnected
        for row in range(1, 13):
            sample = '{"units":' if row == 11 else '{"units":1}'
            try:
                json.loads(sample)
                valid = True
            except json.JSONDecodeError:
                valid = False
            yield {"row": row, "valid": valid}
            # The worker keeps going after the observer closes its SSE stream.
            if row == 8:
                try:
                    disconnected = len(watch(job, 8)) == 8
                except Exception:  # noqa: BLE001 - Observer failure must not abort the import.
                    disconnected = False
                if disconnected:
                    print("Reader disconnected after 8 checks.")

    job.capture(check, mapper=lambda data: {"type": "import.checked", "data": data})
    job.finish()
    if not disconnected:
        sys.exit(
            "Checks finished but the first reader failed. Use --resume to read the Run."
        )
    print("Worker finished all 12 checks. Reopen with --resume.")


def resume(client):
    saved = json.loads(record.read_text())
    require(isinstance(saved.get("run"), str) and bool(saved["run"]))
    job = client.tracked(saved["run"])
    run = client.external_run(job.id)
    require(run["executor"] == "import-check" and run["external_id"] == saved["key"])
    require(run["id"] == saved["run"] and run["state"] == "completed")
    rows = watch(job)
    require(rows == [{"row": i, "valid": i != 11} for i in range(1, 13)])
    print("Same Run. 12 checks. Row 11 has invalid JSON.")


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["--resume"]):
        sys.exit("Use no arguments to start or --resume to read the saved Run.")
    try:
        client = Hexagon.local()
        if sys.argv[1:]:
            resume(client)
        elif folder.exists():
            sys.exit("Already started. Use --resume in this directory.")
        else:
            start(client)
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        sqlite3.Error,
        HexagonError,
    ):
        sys.exit(
            "Check the local workspace and .import-check. Keep both. Do not restart the worker."
        )
