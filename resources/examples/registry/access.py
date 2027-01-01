"""Read one retained report as two app users. Run after first.py verifies the file and sandbox cleanup."""
import hashlib
import json
import secrets
import sys
import uuid
from urllib.parse import quote
from pathlib import Path

from hexagon import Hexagon


class AccessDenied(Exception):
    pass


def require(condition):
    if not condition:
        raise ValueError("Report check failed")


def report_reader(client, logins, task):
    # Both mappings live on the backend. Never take an owner or Run ID from a form.
    def read(login, part):
        if not task.get("owner") or logins.get(login) != task["owner"]:
            raise AccessDenied("Report unavailable")
        session = task["session"]
        run = task.get("run")
        if "run" not in task and task.get("phase") == "submitting":
            require(str(uuid.UUID(task["key"])) == task["key"] and bool(task["input"]))
            receipt = client.request("GET", f"/sessions/{quote(session, safe='')}/submission",
                                     headers={"Idempotency-Key": task["key"]})
            require(receipt["session_id"] == session)
            run = receipt["id"]
        require(isinstance(run, str) and bool(run))
        current = client.run(run)
        require(current["id"] == run and current["session_id"] == session and current["state"] == "completed")
        if "run" not in task:
            require(current["input"] == task["input"] and not current.get("origin"))
        workspace = client.session(session)
        require(workspace["id"] == session and workspace["state"] == "closed")
        if part == "progress":
            first = client.events(run)["events"][0]["id"]
            # A crash before the first checkpoint leaves no saved cursor.
            after = first if "cursor" not in task and task.get("phase") in ("submitting", "observing") else task["cursor"]
            require(isinstance(after, str) and after.isascii() and after.isdecimal() and int(after) > 0)
            require(first == after)
            ids = []
            for _ in range(20):
                events = client.events(run, after)["events"]
                if not events:
                    require(ids and task.get("resumed", ids[0]) == ids[0])
                    return ids
                for event in events:
                    event_id = event["id"]
                    require(isinstance(event_id, str) and event_id.isascii() and event_id.isdecimal())
                    require(int(event_id) > int(after))
                    ids.append(event_id)
                    after = event_id
            raise ValueError("Unexpected history length")

        require(part == "file")
        item, = [a for a in client.artifacts(run)["artifacts"] if a["name"] == "hello.txt"]
        require(item["run_id"] == run and item["session_id"] == session and item["size"] == 19)
        require(task.get("artifact", item["id"]) == item["id"])
        require(task.get("sha256", item["sha256"]) == item["sha256"])
        data = client.download_artifact(item["id"])
        require(len(data) == item["size"] and hashlib.sha256(data).hexdigest() == item["sha256"])
        return data

    return read


def main():
    # Stand-ins for your app's task row and authenticated sessions. No login endpoint.
    saved = json.loads(Path(".first-python/journal.json").read_text(encoding="utf-8"))
    old, bob, fresh = (secrets.token_hex(24) for _ in range(3))
    logins = {old: "alice", bob: "bob"}
    read = report_reader(Hexagon.local(), logins, {**saved, "owner": "alice"})
    before = read(old, "progress")
    del logins[old]
    for login in (old, bob):
        for part in ("progress", "file"):
            try:
                read(login, part)
            except AccessDenied:
                continue
            raise RuntimeError("Unexpected access")
    logins[fresh] = "alice"
    require(read(fresh, "progress") == before)
    require(read(fresh, "file") == b"Hello from Hexagon\n")
    print("Same events after sign-in. Old login and second user denied. File verified.")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        sys.exit("Access check failed. Check the original directory, then run first.py --resume.")
