Your browser last saw event 8. By the time the tab reopens, the server has stored 12. How do you get the missing four without starting a second code review?

In Hexagon, a broken server-sent events (SSE) connection leaves the Run alone. Look up the original Run and open its stream after the last event your consumer committed. The browser can then fill in events 9 through 12.

[Try the disconnect in your browser](https://hexagon.autos/try/event-replay/). Watch the two counters diverge, reconnect, then deliver the same events twice. The example uses synthetic events. To break a real HTTP connection without paying for a model, run the [local SSE example](./test-agent-progress-ui-without-model.md).

## Where the cursor goes

These are the subscription calls from the standalone SDK examples. Both programs save the first event ID, close the subscription and wait three seconds. On return they pass that ID as the second argument.

Python, from [first-session.py](https://github.com/NexusFox88/Hexagon/blob/30900821d88597e9f2da01511a083adc259b573b/examples/documentation/first-session.py):

```python
stream = client.stream(run['id'], record['cursor_before_disconnect'])
try:
    resumed = next(stream)
finally:
    stream.close()
```

TypeScript, from [first-session.ts](https://github.com/NexusFox88/Hexagon/blob/30900821d88597e9f2da01511a083adc259b573b/examples/documentation/first-session.ts):

```typescript
for await (const event of client.stream(run.id, record.cursor_before_disconnect)) {
  if (BigInt(event.id) <= BigInt(record.cursor_before_disconnect))
    throw new Error('Replay did not advance beyond the committed cursor');
  record.cursor_after_reconnect = event.id;
  record.phase = 'reconnected_same_run'; await save();
  break;
}
```

These excerpts read a single event to check recovery. A progress view usually keeps listening. Store IDs as strings. Two consecutive IDs above JavaScript’s safe integer range can become the same number if you convert them to `Number`.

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

## Checkpoint at the consumer boundary

Persisting events before streaming makes replay possible, but it does not prove that your UI displayed an event. Choose where an event counts as consumed. If a backend commits a cursor before forwarding an event to the browser, the browser may miss it after a disconnect unless your application also provides a delivery mechanism.

The documentation includes a [checkpoint example](https://github.com/NexusFox88/hexagon-docs/blob/main/resources/examples/documentation/event-checkpoint.py) and an [event streaming guide](https://docs.hexagon.autos/en/build/stream-events). Use the examples to inspect ordering and persistence, then adapt the acknowledgment boundary to your product. Replayed events should not create duplicate application effects.

## Retry scope matters

Retrying an identical Run submission does not make arbitrary tool calls idempotent. An external service can accept a write while its response is lost. Repeating that write may create another issue, message, or payment. Unknown outcomes require evidence and reconciliation, not a blanket retry loop.

Likewise, a stopped local control plane is not proof that cloud resources have terminated. Retain resource identities until cleanup is confirmed. Closing a Session concerns cloud lifecycle; exported artifacts and historical Run records have their own retention semantics.

## Try it with a real task

The [standalone Vercel example](https://docs.hexagon.autos/en/start/first-session#optional-standalone-vercel-example) uses a cloud sandbox and a model. Check that the journal has one Run ID, an advancing cursor and a successful download after the Session closes. If you use the separate Playground program, use `--resume --stream` with its original journal and remember to run `--close`.

For a multi-user app, [test access through your backend](./embed-agents-in-existing-backend.md). Sign in as a second user and try to read the first user's stream. A successful replay for the owner only covers half the test.
