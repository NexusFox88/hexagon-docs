A developer closes a laptop while a coding agent is running tests. Another developer clicks Stop because the agent is about to edit the wrong file. To a server watching the response stream, both can look like a reader going away.

I wanted a test where the difference was visible even after both screens went quiet.

[Run the two timers](https://hexagon.autos/try/stop-or-disconnect/). The first job loses its viewer. The second gets an explicit stop request. Pick **Before the write** and inspect the two receipts. Then try **After the write**.

## One small side effect

Each job gets one chance to increment a counter. The first counter goes up even though its viewer has gone. The second stays at zero if the worker handles Stop in time.

Move the stop request past the write and both counters end at one. The worker can acknowledge a late request truthfully. The earlier write still happened.

This is a browser exercise. The timers run in a Web Worker and the counters live in memory. Closing the actual tab would destroy the worker. In a real system I’d run this against a disposable workspace and read the destination from a second process.

## A test for the Stop button

Have a test tool wait at a barrier just before it creates a small file. Once it signals readiness, run the following cases in separate jobs.

| What the client does | What to check on the worker |
| --- | --- |
| Drops the stream | Release the barrier. The tool can finish and the client can recover the original result. |
| Requests a stop | Wait for the executor to confirm it stopped. Release the barrier. The file should be absent and no later step should start. |
| Requests a stop after the file exists | Keep the receipt. The UI should still account for the file. |
| Loses the stop response | Look up the original attempt. Keep the outcome unresolved until you have evidence. |

Using a barrier here makes the test repeatable. A fixed sleep can make a broken cancellation path look fine on a slow runner.

I’d add a fifth case if the product supports multiple turns in the same conversation. Delay the stop request for turn A, finish A, then start B. Deliver the old request. B should still be running. A session ID alone can’t express which attempt the user meant to stop.

## What survives a stop?

I'd expect my conversation, earlier files and the work I've already approved to be there when I come back. The worker can stop taking new steps while the product keeps that history available. Check the next turn in the same workspace, too.

For each attempt I’d record the run ID, when Stop was requested, what the executor acknowledged and the last confirmed side effect. If closing a browser already sets the task to cancelled, [try disconnecting the reader](./test-agent-progress-ui-without-model.md) and checking the job from another client. If the task disappears under a restart, [look at who still owns the work](./agent-worker-recovery-time.md).
