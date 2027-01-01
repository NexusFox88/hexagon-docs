"""Check JSON Lines with your own worker. No model or sandbox."""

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


def read_sample():
    if sys.stdin.isatty():
        sys.exit("Redirect a JSON Lines file with --stdin < sample.jsonl.")
    raw = sys.stdin.buffer.read(262145)
    if len(raw) > 262144:
        sys.exit("Sample exceeds 256 KiB.")
    try:
        lines = raw.decode("utf-8").removesuffix("\n").split("\n")
    except UnicodeDecodeError:
        sys.exit("Use UTF-8 input.")
    if not 2 <= len(lines) <= 100:
        sys.exit("Use 2 to 100 lines.")
    return lines


def reject_constant(_):
    # Match JSON.parse for non-JSON constants such as NaN.
    raise ValueError


def start(client, lines=None):
    count = len(lines) if lines is not None else 12
    pause = min(8, count // 2) if lines is not None else 8
    # Never create another job when the previous outcome is unclear.
    folder.mkdir(mode=0o700)
    key = str(uuid4())
    record.write_text(json.dumps({"key": key}))
    job = client.track("import-check", key)
    tmp = folder / "job.tmp"
    saved = {"key": key, "run": job.id}
    if lines is not None:
        saved["count"] = count
    tmp.write_text(json.dumps(saved))
    tmp.replace(record)

    disconnected = False

    def check():
        nonlocal disconnected
        for row in range(1, count + 1):
            sample = '{"units":' if row == 11 else '{"units":1}'
            try:
                json.loads(
                    lines[row - 1] if lines is not None else sample,
                    parse_int=str,
                    parse_constant=reject_constant,
                )
                valid = True
            except (ValueError, RecursionError):
                valid = False
            yield {"row": row, "valid": valid}
            # The worker keeps going after the observer closes its SSE stream.
            if row == pause:
                try:
                    disconnected = len(watch(job, pause)) == pause
                except Exception:  # noqa: BLE001 - Observer failure must not abort the import.
                    disconnected = False
                if disconnected:
                    unit = "check" if pause == 1 else "checks"
                    print(f"Reader disconnected after {pause} {unit}.")

    job.capture(check, mapper=lambda data: {"type": "import.checked", "data": data})
    job.finish()
    if not disconnected:
        sys.exit(
            "Checks finished but the first reader failed. Use --resume to read the Run."
        )
    print(f"Worker finished all {count} checks. Reopen with --resume.")


def resume(client):
    saved = json.loads(record.read_text())
    require(isinstance(saved.get("run"), str) and bool(saved["run"]))
    job = client.tracked(saved["run"])
    run = client.external_run(job.id)
    require(run["executor"] == "import-check" and run["external_id"] == saved["key"])
    require(run["id"] == saved["run"] and run["state"] == "completed")
    rows = watch(job)
    if "count" in saved:
        count = saved["count"]
        require(type(count) is int and 2 <= count <= 100 and len(rows) == count)
        for i, item in enumerate(rows, 1):
            require(isinstance(item, dict) and set(item) == {"row", "valid"})
            require(type(item["row"]) is int and item["row"] == i)
            require(type(item["valid"]) is bool)
        bad = ", ".join(str(item["row"]) for item in rows if not item["valid"])
        print(f"Same Run. {count} checks. Invalid JSON on lines: {bad or 'none'}.")
        return
    require(rows == [{"row": i, "valid": i != 11} for i in range(1, 13)])
    print("Same Run. 12 checks. Row 11 has invalid JSON.")


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["--resume"], ["--stdin"]):
        sys.exit(
            "Use no arguments for the demo, --stdin for JSON Lines or --resume to read."
        )
    try:
        client = Hexagon.local()
        if sys.argv[1:] == ["--resume"]:
            resume(client)
        elif folder.exists():
            sys.exit("Already started. Use --resume in this directory.")
        else:
            start(client, read_sample() if sys.argv[1:] else None)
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
