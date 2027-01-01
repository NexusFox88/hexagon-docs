"""First cloud task with hexagon-agent-sdk 0.5.0. Requires a local control plane."""
import hashlib
import json
import os
import re
from pathlib import Path
import sys
import time
import uuid
from urllib.parse import quote

from hexagon import Hexagon


folder = Path(".first-python")
command = ".venv/bin/python first.py"
offline = "Cannot read this workspace. Start Hexagon locally, check HEXAGON_DATA_DIR and run --check again."
saved_trial = f"Keep {folder} private. Check the original Session in Console. To read the saved Run, use {command} --resume"
consent = "Only run this if you allow sandbox code to read your model key. Provider charges may apply."


def select(client):
    rows = client.list_connections()["connections"]
    choices = []
    for kind, provider in (("sandbox", "e2b"), ("model", "anthropic-compatible")):
        ids = [c["id"] for c in rows if c["kind"] == kind and c["provider"] == provider
               and c["enabled"] is True and c["status"] == "ready"]
        if any(not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,95}", value) for value in ids):
            sys.exit("Unexpected connection ID. Check the workspace in Console.")
        choices.append(ids)
        if sys.argv[1:] == ["--check"]:
            print(provider, *ids or ["Validate and enable a connection in Console."])
    if sys.argv[1:] == ["--check"]:
        if not all(choices):
            sys.exit(1)
        if all(len(ids) == 1 for ids in choices):
            print(consent)
            print(command, "--allow-guest-model-key", choices[0][0], choices[1][0])
        else:
            print("Choose one E2B ID and one model ID from the lists above. Check both in Console.")
        sys.exit(0)
    if (len(sys.argv) != 4 or sys.argv[1] != "--allow-guest-model-key"
            or sys.argv[2] not in choices[0] or sys.argv[3] not in choices[1]):
        sys.exit("Run --check and use the ready connection IDs in order. Never paste API keys.")
    return sys.argv[2:]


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


receipt_line = "Python | E2B | original Run complete | sandbox deleted | hello.txt verified after close"
cleanup = "File saved, but E2B cleanup is unconfirmed. Check the original Session in Console, then use --resume."


def deleted(client, session):
    # This example uses one sandbox. Match the provider resource across pages.
    created, removed = set(), set()
    for offset in range(0, 1000, 100):
        page = client.resource_operations(limit=100, offset=offset)
        for op in page["operations"]:
            if op["session_id"] != session or op["provider"] != "e2b" or op["kind"] not in ("create", "delete"):
                continue
            resource = op.get("provider_resource_id")
            if op["state"] != "completed" or not isinstance(resource, str) or not resource.strip():
                return False
            (created if op["kind"] == "create" else removed).add(resource)
        if page["next_offset"] is None:
            break
    return len(created) == 1 and created == removed


def original_workspace(saved):
    # A journal can select only the two standard local directories, never a path or URL.
    if "workspace" not in saved:
        return Hexagon.local()
    name = saved["workspace"]
    if name not in ("sdk-workspace", "boxlite"):
        sys.exit("Unknown workspace in the journal. Check the original directory.")
    directory = Path.home() / ".hexagon" / name
    configured = os.environ.get("HEXAGON_DATA_DIR")
    if ((configured and Path(configured).expanduser().resolve() != directory.resolve())
            or (not configured and os.environ.get("HEXAGON_LOCAL_DISCOVERY_FILE"))):
        sys.exit(f'Workspace mismatch. Check the original Console, then export HEXAGON_DATA_DIR="$HOME/.hexagon/{name}"')
    return Hexagon.local(data_directory=directory)


def resume():
    # Do not enumerate connections, dispatch a task or repeat an uncertain close.
    message = "Check the private journal and the original workspace in Console."
    try:
        saved = json.loads((folder / "journal.json").read_text(encoding="utf-8"))
        session = saved.get("session")
        if not session:
            return "No saved Session ID. Check Sessions in Console before starting any new work."
        cursor = saved.get("cursor", "0")
        if not isinstance(cursor, str) or not cursor.isascii() or not cursor.isdecimal():
            return message
        client = original_workspace(saved)
        run = saved.get("run")
        if "run" not in saved and saved["phase"] == "submitting":
            message = "Cannot confirm submission. Inspect the original Session in Console. Do not resubmit."
            if not isinstance(saved["input"], str) or not saved["input"] or str(uuid.UUID(saved["key"])) != saved["key"]:
                return message
            receipt = client.request("GET", f"/sessions/{quote(session, safe='')}/submission",
                                     headers={"Idempotency-Key": saved["key"]})
            if receipt["session_id"] != session:
                return message
            run = receipt["id"]
        if not isinstance(run, str) or not run:
            return message
        task = client.run(run)
        if task["id"] != run or task["session_id"] != session:
            return message
        if "run" not in saved:
            if task["input"] != saved["input"] or task.get("origin"):
                return message
            print("Found the original submission. No new Run was created.")
            message = "Check the original Run in Console."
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
        if not deleted(client, session):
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
    print(receipt_line)
    return 0


if sys.argv[1:] == ["--resume"]:
    sys.exit(resume())

if folder.exists() or folder.is_symlink():
    sys.exit(saved_trial)
try:
    client = Hexagon.local()
    sandbox, model = select(client)
except Exception:
    sys.exit(offline)
try:
    folder.mkdir(mode=0o700)
except FileExistsError:
    sys.exit(saved_trial)
except OSError:
    sys.exit("Use an empty, writable private directory.")
record = {"key": str(uuid.uuid4()), "phase": "creating", "sandbox": sandbox, "model": model,
          "input": """Use bash to export a file. Run exactly this command and report the byte count:
mkdir -p "$HEXAGON_ARTIFACT_DIR" && printf 'Hello from Hexagon\\n' > "$HEXAGON_ARTIFACT_DIR/hello.txt" && wc -c "$HEXAGON_ARTIFACT_DIR/hello.txt" """}


try:
    configured = os.environ.get("HEXAGON_DATA_DIR")
    for name in ("sdk-workspace", "boxlite"):
        if configured and Path(configured).expanduser().resolve() == (Path.home() / ".hexagon" / name).resolve():
            record["workspace"] = name
            break
    save("creating")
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
    started = time.monotonic()
    last, report_at = None, started
    while True:
        state = client.run(run)["state"]
        if state == "completed":
            break
        now = time.monotonic()
        if state in ("cancelled", "failed") or now - started >= 600:
            raise RuntimeError("Check the original Run in Console")
        if state != last or now >= report_at:
            stage = {
                "queued": "Queued", "provisioning": "Preparing E2B", "running": "Running",
                "waiting_approval": "Review the approval in Console",
                "waiting_authorization": "Review authorization in Console",
                "cancelling": "Cancelling",
            }.get(state, "Check the Run in Console")
            print(f"{stage} | {int(now - started)}s since reconnect", flush=True)
            last, report_at = state, now + 30
        time.sleep(2)
    item, data = download(client, run, session)
    save("closing", artifact=item["id"], sha256=item["sha256"])
    if client.close(session)["state"] != "closed":
        raise RuntimeError("Check cleanup in Console")
    save("closed")
    retained = client.download_artifact(item["id"])
    if retained != data:
        raise RuntimeError("Retained bytes changed")
    with (folder / "hello.txt").open("xb") as result:
        result.write(retained)
    print("hello.txt | 19 bytes | SHA-256 matched after close")
    try:
        confirmed = deleted(client, session)
    except Exception:
        confirmed = False
    if not confirmed:
        sys.exit(cleanup)
    save("verified")
    print(receipt_line)
except (Exception, KeyboardInterrupt):
    if "session" not in record:
        sys.exit("No saved Session ID. Keep the private journal and check Sessions in Console before starting any new work.")
    sys.exit(saved_trial)
