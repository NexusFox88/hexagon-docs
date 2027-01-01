"""First cloud task with hexagon-agent-sdk 0.5.0. Requires a local control plane."""
import hashlib
import json
from pathlib import Path
import sys
import time
import uuid

from hexagon import Hexagon


def select(client):
    rows = client.list_connections()["connections"]
    choices = []
    for kind, provider in (("sandbox", "e2b"), ("model", "anthropic-compatible")):
        choices.append([c["id"] for c in rows if c["kind"] == kind and c["provider"] == provider
                        and c["enabled"] and c["status"] == "ready"])
        print(provider, *choices[-1] or ["Validate and enable a connection in Console."])
    if sys.argv[1:] == ["--check"]:
        sys.exit(0 if all(choices) else 1)
    if (len(sys.argv) != 4 or sys.argv[1] != "--allow-guest-model-key"
            or sys.argv[2] not in choices[0] or sys.argv[3] not in choices[1]):
        sys.exit("Pass --check or --allow-guest-model-key SANDBOX_ID MODEL_ID.")
    return sys.argv[2:]


folder = Path(".first-python")


def save(phase, **values):
    record.update(phase=phase, **values)
    tmp = folder / "journal.tmp"
    tmp.write_text(json.dumps(record), encoding="utf-8")
    tmp.replace(folder / "journal.json")
    print(phase, flush=True)


def next_id(client, run, after="0"):
    stream = client.stream(run, after)
    try:
        event = next(stream)
        if int(event["id"]) <= int(after):
            raise RuntimeError("Cursor failed to advance")
        return event["id"]
    finally:
        stream.close()


def download(client, run, session):
    files = [a for a in client.artifacts(run)["artifacts"] if a["name"] == "hello.txt"]
    if len(files) != 1:
        raise RuntimeError("Expected one hello.txt")
    item = files[0]
    if item["run_id"] != run or item["session_id"] != session or item["size"] != 19:
        raise RuntimeError("Wrong artifact")
    data = client.download_artifact(item["id"])
    if (data != b"Hello from Hexagon\n" or len(data) != item["size"]
            or hashlib.sha256(data).hexdigest() != item["sha256"]):
        raise RuntimeError("Unexpected artifact")
    return item, data


def resume():
    # Do not enumerate connections, dispatch a task or repeat an uncertain close.
    message = "Check the private journal and the original workspace in Console."
    try:
        saved = json.loads((folder / "journal.json").read_text(encoding="utf-8"))
        run, session = saved["run"], saved["session"]
        cursor = saved.get("cursor", "0")
        if not isinstance(cursor, str) or not cursor.isascii() or not cursor.isdecimal():
            return message
        client = Hexagon.local()
        task = client.run(run)
        if task["id"] != run or task["session_id"] != session:
            return message
        if task["state"] in ("failed", "cancelled"):
            return "The Run stopped. Inspect it and confirm cleanup in Console."
        if task["state"] != "completed":
            return "The original Run is still pending. Check Console and use --resume when it finishes."
        resumed = next_id(client, run, cursor)
        if "resumed" in saved and resumed != saved["resumed"]:
            return message
        if client.session(session)["state"] != "closed":
            return "Run complete. Confirm the original Session is closed in Console, then use --resume."
        message = "Check the original E2B deletion in Console. Do not start another Session."
        for offset in range(0, 1000, 100):
            page = client.resource_operations(limit=100, offset=offset)
            if any(op["session_id"] == session and op["provider"] == "e2b"
                   and op["kind"] == "delete" and op["state"] == "completed"
                   for op in page["operations"]):
                break
            if page["next_offset"] is None:
                return message
        else:
            return message
        message = "Check the original hello.txt and the retained artifact in Console."
        item, data = download(client, run, session)
        if saved.get("artifact", item["id"]) != item["id"] or saved.get("sha256", item["sha256"]) != item["sha256"]:
            return message
        path = folder / "hello.txt"
        if path.exists():
            if path.is_symlink() or path.read_bytes() != data:
                return message
        else:
            with path.open("xb") as result:
                result.write(data)
    except Exception:
        return message
    print("Python | E2B | original Run complete | sandbox deleted | hello.txt verified after close")
    return 0


if sys.argv[1:] == ["--resume"]:
    sys.exit(resume())

client = Hexagon.local()
sandbox, model = select(client)
if folder.exists():
    sys.exit("Use --resume to check the saved Run. Do not start a second trial.")
folder.mkdir(mode=0o700)
record = {"key": str(uuid.uuid4()), "phase": "creating", "sandbox": sandbox, "model": model,
          "input": """Use bash to export a file. Run exactly this command and report the byte count:
mkdir -p "$HEXAGON_ARTIFACT_DIR" && printf 'Hello from Hexagon\\n' > "$HEXAGON_ARTIFACT_DIR/hello.txt" && wc -c "$HEXAGON_ARTIFACT_DIR/hello.txt" """}


save("creating")
try:
    session = client.create_session(
        harness={"id": "pi", "version": "1.5.2"}, sandbox_connection_id=sandbox,
        model_connection_id=model, credential_mode="sandbox", resources={"timeout_seconds": 600},
    )["id"]
    save("submitting", session=session)
    run = client.submit(session, record["input"], record["key"])["id"]
    save("observing", run=run)
    cursor = next_id(client, run)
    save("disconnected", cursor=cursor)
    time.sleep(3)
    save("reconnected", resumed=next_id(client, run, cursor))
    deadline = time.monotonic() + 600
    while True:
        state = client.run(run)["state"]
        if state == "completed":
            break
        if state in ("cancelled", "failed") or time.monotonic() >= deadline:
            raise RuntimeError("Check the original Run in Console")
        time.sleep(2)
    item, data = download(client, run, session)
    save("closing", artifact=item["id"], sha256=item["sha256"])
    if client.close(session)["state"] != "closed":
        raise RuntimeError("Check cleanup in Console")
    save("closed")
    retained = client.download_artifact(item["id"])
    if retained != data:
        raise RuntimeError("Retained bytes changed")
    (folder / "hello.txt").write_bytes(retained)
    save("verified")
    print("hello.txt | 19 bytes | SHA-256 matched after close")
except BaseException:
    print("Keep .first-python/journal.json. Use --resume and check cleanup in Console.")
    raise
