Your browser last saw event 8. By the time the tab reopens, the server has stored 12. How do you get the missing four without starting a second code review?

In Hexagon, a broken server-sent events (SSE) connection leaves the Run alone. Look up the original Run and open its stream after the last event your consumer committed. The browser can then fill in events 9 through 12.

[Try the disconnect in your browser](https://hexagon.autos/try/event-replay/). Watch the two counters diverge, reconnect, then deliver the same events twice. The example uses synthetic events. To break a real HTTP connection without paying for a model, run the [local SSE example](./test-agent-progress-ui-without-model.md).

## Why did the same events arrive twice?

We put a tiny proxy between Chromium and a completed import in Hexagon. It forwarded the first four events, then closed the connection. We let the browser's native `EventSource` reconnect on its own.

| Stream query | Last-Event-ID → next ID |
| --- | --- |
| None | 4 → 5 |
| `?after=0` | 4 → 1 |
| `?after=2` | 6 → 3 |

In the last test the browser had already seen 3, 4, 5 and 6. It got all four again.

The browser sent the right header every time. It also reused the original URL. Hexagon's [stream handler](https://github.com/NexusFox88/Hexagon/blob/593a0ecba3aae1777778ac29d83072c04c884ce0/apps/control-plane/run-stream.ts#L23) checks `after` first. Even an explicit zero wins over the header. This applies to managed Runs and external workers.

If you rely on native reconnection for a live feed, leave `after` off and forward `Last-Event-ID` through your backend. Close the listener on `stream.end`. For a durable view, have the backend reopen the stream with the last ID it actually committed. Keep the Hexagon token on that server.

Those two positions can differ. If the browser received 4 but your database transaction failed after 3, you still need event 4. Taking the larger ID would silently lose it.

## How to check the next event in Python or TypeScript

Use the original external Run ID and a saved cursor. These small probes use SDK 0.5.0 to read one event without moving your checkpoint. In the import above, setting `cursor` to the string `"4"` prints `5 import.checked`.

```python
from contextlib import closing

with closing(client.stream_external_run(run_id, cursor)) as events:
    event = next(events)
    print(event.get("id", "-"), event["type"])
```

```typescript
for await (const event of client.streamExternalRun(runId, cursor)) {
  console.log(event.id ?? "-", event.type)
  break
}
```

For a managed agent task, use `client.stream(run_id, cursor)` in Python or `client.stream(runId, cursor)` in TypeScript. Both streams resume **after** the saved ID. At the end of a completed Run you can get just `- stream.end`. That marker has no new ID to save.

Keep IDs as strings. A JavaScript `Number` can round two large IDs to the same value. A row number can also mislead you. Our first two events recorded the Run starting and the worker claiming it, so import row 1 had event ID 3.

[Run the twelve-row import on GitHub](https://docs.hexagon.autos/en/build/existing-worker#run-on-github) to try a longer interruption. A reader closes after eight checks. The worker finishes all twelve. Reopen the same Run and look for the bad JSON on row 11. The GitHub Actions job runs in your fork without a sandbox or model key. It restarts the API and PostgreSQL after the worker finishes, before the second reader connects.

## Reconnect without submitting again

1. Authenticate the returning user and check ownership of the saved business task. A Run ID supplied by a browser is not proof of access.
2. Load that task's original Session ID, Run ID and committed consumer cursor from your backend. Do not rely on the returning browser retaining them.
3. Read the original Run. If it is still active, reconnect observation; if it is terminal, display the recorded result or failure. A failed Run needs diagnosis, not an automatic replacement.
4. Replay events after the committed cursor, using event IDs to avoid applying a delivered event twice. Persist the cursor only after the consumer has safely applied the event.
5. Verify exported artifacts through the same ownership boundary. Close the Session when the application no longer needs its workspace, and retain the cleanup record until removal is confirmed.

An SSE connection may close because of a browser, proxy or network timeout. Inspect the HTTP response and application logs to identify that cause. This article does not diagnose a particular provider's `stream disconnected` error from its wording alone.

The [recovery guide](https://docs.hexagon.autos/en/build/recovery) separates observation loss, submission response loss, process interruption, and unknown external operation outcomes. Each needs a different recovery record.

## Classify the failure before retrying

| Symptom | Retain | Next step |
| --- | --- | --- |
| Event stream disconnected | Original Run ID and committed cursor | Reconnect to that Run and replay after the checkpoint. |
| Submission response lost | Session, exact input and origin, original key | Retry the identical submission to recover its original record. |
| Runtime unreachable | Original invocation and sandbox relationship | Inspect recovery state instead of independently restarting the harness. |
| External write timed out | Tool call identity and available evidence | Determine whether the side effect occurred before repeating it. |
| Cleanup response lost | Original resource identifiers | Reconcile those resources; do not assume they are gone. |

Do not generate a new submission key just because the original request timed out. That can turn an observation problem into duplicate work. Changing the request while reusing a key also conflicts with the intended idempotency contract.

## Where to save the checkpoint

Suppose your backend forwards event 8 to a phone. It saves 8, then the phone loses its connection before displaying the result. What can the phone read when it returns?

One option is to store the updated review and the cursor in the same transaction. The phone can fetch that review again. If each device needs its own unread count, give each reader a separate position. The [event streaming guide](https://docs.hexagon.autos/en/build/stream-events) covers replay and storage.

Keep payment and other write decisions out of a progress listener. A service can accept a write and drop the response. [A missing lookup result](./missing-lookup-result-retry.md) can still leave the outcome unknown.

## Try it with a real task

[Write hello.txt with Python or TypeScript](https://docs.hexagon.autos/en/start/first-session#e2b). The program disconnects for three seconds, rejoins the original Run and downloads the file after closing the Session. It uses E2B and a Messages-compatible model. Both providers may charge for usage. Keep the working directory and run the same program with `--resume` to check the saved Run again.

For a multi-user app, [test access through your backend](./embed-agents-in-existing-backend.md). Sign in as a second user and try to read the first user's stream. A successful replay for the owner only covers half the test.
