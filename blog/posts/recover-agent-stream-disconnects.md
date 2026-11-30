## Agent stream disconnected: what to check first

A disconnected event stream tells you that progress delivery stopped. It does not tell you whether the agent stopped. In Hexagon, read the original Run before deciding what to do next: a client disconnect does not cancel it. Reconnect to that Run with the last event cursor your consumer committed; do not create a replacement task just to restore the progress view.

For a quick transport check, try the [replay demo](https://hexagon.autos/try/event-replay/) or run the [local SSE example](https://hexagon.autos/blog/test-agent-progress-ui-without-model/). Neither requires a model account or cloud sandbox. They test event delivery, not real agent execution.

## Reconnect without submitting again

1. Authenticate the returning user and check ownership of the saved business task. A Run ID supplied by a browser is not proof of access.
2. Load that task's original Session ID, Run ID and committed consumer cursor from your backend. Do not rely on the returning browser retaining them.
3. Read the original Run. If it is still active, reconnect observation; if it is terminal, display the recorded result or failure. A failed Run needs diagnosis, not an automatic replacement.
4. Replay events after the committed cursor, using event IDs to avoid applying a delivered event twice. Persist the cursor only after the consumer has safely applied the event.
5. Verify exported artifacts through the same ownership boundary. Close the Session when the application no longer needs its workspace, and retain the cleanup record until removal is confirmed.

An SSE connection may close because of a browser, proxy or network timeout. Inspect the HTTP response and application logs to identify that cause. This article does not diagnose a particular provider's `stream disconnected` error from its wording alone.

The [recovery guide](https://docs.hexagon.autos/en/build/recovery) separates observation loss, submission response loss, process interruption, and unknown external operation outcomes. Each needs a different recovery record.

## Start with the user returning to a task

A user starts a repository review, closes the tab, and opens it again from another device. Your backend must authorize that user, find the saved business-task to Session/Run mapping, and read the same Run. Starting another agent because the browser has no local state creates a second task. Keep the mapping in your backend, not only in browser storage.

If your existing worker and database already preserve task state and replayable progress, you may not need Hexagon. If the larger business workflow must survive worker failures, evaluate a workflow engine such as [Temporal](https://docs.temporal.io/) as well. Workflow recovery, event delivery and workspace process recovery are separate contracts; this article does not benchmark those systems or claim Hexagon replaces a workflow engine.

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

## Make failure recovery part of your integration review

For one verified sandbox/harness/model path, test the normal task first. Then deliberately disconnect observation, restart the application consumer, and inspect what is replayed. Check response-loss handling with durable submission intent. Exercise authorization for resumed reads, and verify cleanup using the original resource references.

These are integration checks to perform, not new benchmark results claimed by this article. Start from the existing [backend integration](https://docs.hexagon.autos/en/build/backend-integration) and [verified combinations](https://docs.hexagon.autos/en/integrations/verified-combinations) documentation. Hexagon remains a developer preview; inspect the current implementation and limitations before relying on a specific recovery guarantee.

## Reproduce the delivery failure

Open the [browser replay example](https://hexagon.autos/try/event-replay/), disconnect its viewer, and let the simulated producer continue. Reconnect and inspect the events after the consumer's last committed cursor. The useful assertion is that the same task's missing observations arrive without being applied twice. It is not an assertion that the producer ran again.

This example makes no model calls and creates no cloud resources. To test actual transport, use the [local event-delivery tutorial](https://hexagon.autos/blog/test-agent-progress-ui-without-model/). Neither demonstration verifies a particular sandbox provider or the safety of retrying an external write; those need their own integration evidence.

## Evaluate the missing lifecycle behavior

Use Hexagon when durable task identity, recovery or authorized result delivery is missing from your existing backend. If your worker already persists those relationships and reconciles Sandbox cleanup, keep that setup until a concrete gap justifies another service.

Start with the [pinned public version](https://docs.hexagon.autos/en/start/version) and [one recommended configuration](https://docs.hexagon.autos/en/integrations/verified-combinations). The November 30 maintainer record covers real control-plane absence, same-Run recovery, files/conversation and cleanup; it does not certify your application's login or every combination. Follow the [application journey](https://docs.hexagon.autos/en/start/embed) to run the existing persistence and browser-replay examples, then integrate your own ownership-checked task and download endpoints. A synthetic replay demonstrates observation only; use the [SDK evaluation](https://docs.hexagon.autos/en/start/first-session) for cloud execution.

Record your previous approach, the actual missing behavior, integration effort, outcome and remaining limitations. Share a sanitized [issue](https://github.com/NexusFox88/Hexagon/issues); maintainer tests and directory listings are not independent customer evidence.
