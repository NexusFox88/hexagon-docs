"""First cloud task with hexagon-agent-sdk 0.5.0. Requires a local control plane."""
import hashlib
import json
import os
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


client = Hexagon.local()
sandbox, model = select(client)
folder = Path(".first-python")
if folder.exists():
    sys.exit("Inspect .first-python/journal.json and confirm cleanup before another trial.")
folder.mkdir(mode=0o700)
record = {"key": str(uuid.uuid4()), "phase": "creating", "sandbox": sandbox, "model": model,
          "input": """Use bash to export a file. Run exactly this command and report the byte count:
mkdir -p "$HEXAGON_ARTIFACT_DIR" && printf 'Hello from Hexagon\\n' > "$HEXAGON_ARTIFACT_DIR/hello.txt" && wc -c "$HEXAGON_ARTIFACT_DIR/hello.txt" """}


def save(phase, **values):
    record.update(phase=phase, **values)
    tmp = folder / "journal.tmp"
    tmp.write_text(json.dumps(record), encoding="utf-8")
    tmp.replace(folder / "journal.json")
    print(phase, flush=True)


def next_id(run, after="0"):
    stream = client.stream(run, after)
    try:
        event = next(stream)
        if int(event["id"]) <= int(after):
            raise RuntimeError("Cursor failed to advance")
        return event["id"]
    finally:
        stream.close()


save("creating")
try:
    session = client.create_session(
        harness={"id": "pi", "version": "1.5.2"}, sandbox_connection_id=sandbox,
        model_connection_id=model, credential_mode="sandbox", resources={"timeout_seconds": 600},
    )["id"]
    save("submitting", session=session)
    run = client.submit(session, record["input"], record["key"])["id"]
    save("observing", run=run)
    cursor = next_id(run)
    save("disconnected", cursor=cursor)
    time.sleep(3)
    save("reconnected", resumed=next_id(run, cursor))
    deadline = time.monotonic() + 600
    while True:
        state = client.run(run)["state"]
        if state == "completed":
            break
        if state in ("cancelled", "failed") or time.monotonic() >= deadline:
            raise RuntimeError("Check the original Run in Console")
        time.sleep(2)
    files = [a for a in client.artifacts(run)["artifacts"] if a["name"] == "hello.txt"]
    if len(files) != 1:
        raise RuntimeError("Expected one hello.txt")
    item = files[0]
    data = client.download_artifact(item["id"])
    if (data != b"Hello from Hexagon\n" or len(data) != item["size"]
            or hashlib.sha256(data).hexdigest() != item["sha256"]):
        raise RuntimeError("Unexpected artifact")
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
    print("Keep .first-python/journal.json. Check the Run and close the same Session in Console.")
    raise
