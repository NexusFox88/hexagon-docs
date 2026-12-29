I sent the same job twice. The second request came back with the right run ID. I could read the history and the API was answering again. For almost another minute, the worker that would finish the job had yet to claim it.

If I’d stopped the stopwatch when the API returned 200, I’d have told the team we could recover in two seconds.

[Step through both runs](https://hexagon.autos/try/worker-recovery/). The controls replay recorded observations. They won’t create a sandbox or interrupt a running service.

## What I broke

I put a small file with a random value in an E2B sandbox. The agent had to read it, wait eight seconds, then tell me what it had read. That delay gave me a chance to catch the job in flight.

I saved the first event ID, disconnected the reader, and waited for the run to enter `running`. I killed the API process and immediately stopped its dedicated PostgreSQL cluster. This was an isolated production build. The sandbox was real, and the control plane was the part I took down.

I restarted PostgreSQL and the API, then sent the original request with the original idempotency key. One trial used Python, the other TypeScript. Each got its original run ID back.

| Client | Process kill to original run ID | First running event to next worker claim |
| --- | ---: | ---: |
| Python | 1.334 s | 60.794 s |
| TypeScript | 1.998 s | 60.469 s |

The clocks start at different times. The running event was persisted shortly before I killed the process. Subtracting the two columns won’t give you an exact outage duration. With one trial per client, there’s no useful speed comparison between languages either.

## The minute was in the code

The [worker in the tested revision](https://github.com/NexusFox88/Hexagon/blob/cd55670c9b6e4aa2bf4ba8f0f9514100a8ff27e7/modules/execution/worker.ts#L53-L65) takes a 60-second lease and renews it every ten seconds. Killing the process stopped those renewals. PostgreSQL recovered the original claim along with the history.

A restarted API could identify the job immediately. A replacement worker still had to wait out that lease. In both trials the next claim landed just over a minute after the first running event.

My first instinct was to cut the lease. Before doing that I’d want one more test. Pause the original worker long enough for a second one to take over, then let the first wake up. Can the old owner still issue a write? Can either worker tell whether an earlier tool call landed? A shorter lease makes that question more urgent.

## What I’d put on the status screen

When the original job comes back, show its last confirmed event. If the old claim is still outstanding, say that recovery is in progress. I’d keep a second Submit button out of that state. A fresh submission key could start a second job.

For the test I wanted three more pieces of evidence.

1. Both readers had to recover exactly the same ordered event IDs and types after the saved cursor.
2. The result had to contain the random value. A follow-up turn had to recall it, too.
3. The provider had to confirm deletion of the sandbox.

Both runs passed. We also found a separate failure in the database pool. Losing an idle connection could terminate the whole process. The [fix](https://github.com/NexusFox88/Hexagon/blob/cd55670c9b6e4aa2bf4ba8f0f9514100a8ff27e7/modules/storage/database.ts) handles that idle error and leaves active query failures visible to the caller.

## Run the smaller drill

The [local check](https://github.com/NexusFox88/Hexagon/blob/4a20b123573fa9cd2d1e8dff3db97c680c0b586d/testing/evidence/2026-12-29-sdk-release.md) uses the public SDKs and starts a private database. It deliberately loses a response, kills a local API, restarts PostgreSQL and checks the resulting history from both clients. It uses no cloud credentials. The two timings above came from the separate live trials.

If the failure you’re investigating involves an external write, start with [what an empty lookup can and cannot tell you](./missing-lookup-result-retry.md). The event history can recover perfectly while the outcome of a write is still unknown.
