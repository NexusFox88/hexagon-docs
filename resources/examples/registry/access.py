"""Read one retained report as two app users. Run after first.py verifies the file and sandbox cleanup."""
import hashlib
import json
import os
import secrets
import sys
import uuid
from urllib.parse import quote
from pathlib import Path
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

from hexagon import Hexagon


class AccessDenied(Exception):
    pass


def require(condition):
    if not condition:
        raise ValueError("Report check failed")


def report_reader(client, logins, task):
    # Both mappings live on the backend. Never take an owner or Run ID from a form.
    bound_run = task.get("run")

    def read(login, part):
        nonlocal bound_run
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
        # A later lookup must still identify the Run we first displayed.
        if bound_run is None:
            bound_run = run
        require(run == bound_run)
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


def main():
    # The test issuer stands in for your sign-in provider. Tickets work once.
    saved = json.loads(Path(".first-python/journal.json").read_text(encoding="utf-8"))
    tickets = {secrets.token_hex(24): user for user in ("alice", "bob", "alice")}
    logins, offered = {}, {}
    task = {**saved, "owner": "alice"}
    read = report_reader(original_workspace(saved), logins, task)
    seen = None  # App state for this report, separate from the SDK journal.

    class App(BaseHTTPRequestHandler):
        timeout = 5

        def log_message(self, *args):
            pass

        def reply(self, status, body=b"", cookie=None):
            self.send_response(status)
            self.send_header("Cache-Control", "no-store")
            if status != 204:
                self.send_header("Content-Length", str(len(body)))
            if cookie:
                self.send_header("Set-Cookie", cookie + "; HttpOnly; SameSite=Strict; Path=/")
            self.end_headers()
            self.wfile.write(body)

        def handle_request(self):
            nonlocal seen
            route = self.command, self.path
            if self.headers.get("Host") != host or self.headers.get("X-Trial") != "report":
                return self.reply(400)
            if route == ("POST", "/login"):
                user = tickets.pop(self.headers.get("X-Ticket"), None)
                if not user:
                    return self.reply(401)
                cookie = "login=" + secrets.token_hex(24)
                logins[cookie] = user
                return self.reply(204, cookie=cookie)

            cookie = self.headers.get("Cookie")
            if cookie not in logins:
                return self.reply(401)
            if route == ("POST", "/logout"):
                del logins[cookie]
                offered.pop(cookie, None)
                return self.reply(204)
            if logins[cookie] != task["owner"]:
                return self.reply(404)
            if route == ("POST", "/report/seen"):
                # Accept only an event offered to this login for this report.
                event = self.headers.get("X-Event")
                if not event or event != offered.get(cookie):
                    return self.reply(409)
                seen = event
                return self.reply(204)
            try:
                if route == ("GET", "/report/events"):
                    ids = read(cookie, "progress")
                    offered[cookie] = ids[0]
                    return self.reply(200, json.dumps({"ids": ids, "seen": seen}).encode())
                if route == ("GET", "/report/file"):
                    return self.reply(200, read(cookie, "file"))
            except Exception:
                return self.reply(502)
            return self.reply(404)

        do_GET = do_POST = handle_request

    with HTTPServer(("127.0.0.1", 0), App) as server:
        host = f"127.0.0.1:{server.server_port}"

        def request(method, path, status, cookie="", **headers):
            conn = HTTPConnection(host, timeout=30)
            try:
                conn.request(method, path, headers={"X-Trial": "report", "Cookie": cookie, **headers})
                response = conn.getresponse()
                body = response.read()
                require(response.status == status and (status == 200 or not body))
                return body, response.getheader("Set-Cookie", "").split(";")[0]
            finally:
                conn.close()

        def login(ticket):
            return request("POST", "/login", 204, **{"X-Ticket": ticket})[1]

        thread = Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        try:
            first, second, again = tickets
            old = login(first)
            request("POST", "/login", 401, **{"X-Ticket": first})
            before = json.loads(request("GET", "/report/events", 200, old)[0])
            require(before["seen"] is None)
            mark = {"X-Event": before["ids"][0]}
            request("POST", "/report/seen", 409, old, **{"X-Event": "unknown"})
            request("POST", "/report/seen", 204, old, **mark)
            request("POST", "/logout", 204, old)
            for cookie, status in [("", 401), (old, 401), (login(second), 404)]:
                request("GET", "/report/events", status, cookie)
                request("POST", "/report/seen", status, cookie, **mark)
                request("GET", "/report/file", status, cookie)
            fresh = login(again)
            require(fresh != old)
            request("POST", "/report/seen", 409, fresh, **mark)
            after = json.loads(request("GET", "/report/events", 200, fresh)[0])
            require(after == {"ids": before["ids"], "seen": before["ids"][0]})
            require(request("GET", "/report/file", 200, fresh)[0] == b"Hello from Hexagon\n")
        finally:
            server.shutdown()
            thread.join()
    print("HTTP 401 after logout. Bob got 404 on events, mark as seen and download.")
    print("Same events after sign-in. Old login and second user denied. File verified.")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        sys.exit("Access check failed. Check loopback access, then run first.py --resume in the original directory.")
