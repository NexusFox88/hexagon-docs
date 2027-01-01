A customer starts a code review on a laptop, closes the tab and opens your app on a phone. The phone has a login and a link to the review. That should be enough to recover the work.

Give the review a permanent ID in your backend. When someone opens that link, check their access to the project, look up the saved execution and return its current status. The browser never needs your agent service token.

![A returning user opens the same review. The app checks access, Hexagon finds the Run and the sandbox runs the harness.](../media/review-boundary.png)

## Can a second user open the same link?

Start with a small file. [Have the agent write hello.txt](https://docs.hexagon.autos/en/start/first-session#e2b) with Python or TypeScript. That step uses E2B and a Messages-compatible model, which may incur charges. Keep the directory after the Session closes. You can now [run the access check](https://docs.hexagon.autos/en/start/embed#check-access-to-hello-txt) against that same file without another model call.

The example runs a small HTTP server on your machine. We used test logins stored in memory and a real exported file. Here is what happened when we changed the cookie and kept the report URL fixed.

We tried to read events, mark one as seen and download the file. The sample app exposes those operations at `GET /report/events`, `POST /report/seen` and `GET /report/file`.

| Login | Result |
| --- | --- |
| Alice after logout | 401 on all three |
| Bob signed in | 404 on all three |
| Alice signed back in | 200 on both reads, 409 on the old marker |

Alice got the same history and the same 19 bytes. The sample sends the old marker before Alice fetches any events with her new login. It gets 409 because that login has yet to receive the event. Bob gets the same response as someone asking for a missing report. These are routes in the sample app. Your backend decides who may use them.

Already have a worker and just need to restore progress? [Try a twelve-row import on GitHub](https://docs.hexagon.autos/en/build/existing-worker#run-on-github). It needs a fork with Actions enabled and skips the cloud task. It tests replay only. Keep the access checks in your app.

## Which part do you want to operate?

| Starting point | What you get | What to test in your app |
| --- | --- | --- |
| [Vercel Sandbox](https://vercel.com/docs/sandbox) | An isolated Linux workspace for running code | Can your worker restart and find the right workspace, job and output? |
| [OpenHands SDK](https://docs.openhands.dev/sdk) | A Python SDK and a REST Agent Server for remote execution | Can your review record locate the right conversation and authorize a reader? |
| [OpenCode API](https://opencode.ai/docs/build/api) | Session and message operations for OpenCode | How will you route a returning user to their session and manage its workspace? |
| [Hexagon](https://github.com/NexusFox88/Hexagon) | A self-managed control plane for Sessions, Runs, replayable events and exported files | Does your selected [sandbox and harness combination](https://docs.hexagon.autos/en/integrations/verified-combinations) support the credential policy your project needs? |

If your job system already handles workspace cleanup, progress replay and file retention, try the sandbox API first. A useful reason to add Hexagon is to keep the same task API while different projects use different execution stacks.

## Store intent before execution

A browser request can time out after your backend has submitted work. If you store only the returned Run ID, a lost response can leave you unable to distinguish an accepted request from an unsubmitted one.

Persist the business request, authorized Session, exact input and origin, and idempotency key before submission. After acceptance, retain the Run ID. Keep observation checkpoints separately: a cursor helps recover event delivery, while a submission key helps recover a lost submission response.

| Record | Why your application needs it |
| --- | --- |
| Business user or workspace to task mapping | Prevent one user from reading another user's work. |
| Task to Session mapping | Continue the intended workspace and authorize access. |
| Durable submission intent | Recover the original submission instead of creating duplicate work. |
| Run ID and state | Query the same execution after a backend restart. |
| Committed event cursor | Resume observation and deduplicate replayed events. |
| Cleanup intent and resource references | Investigate unconfirmed cleanup rather than forgetting resources. |

A valid Session identifier is not proof of business ownership. Hexagon's tenant checks complement your application's user-level checks; a shared backend token does not automatically encode your product's individual users.

## Render progress without coupling execution to the browser

Build the UI around persisted execution state and observations. If the browser disconnects, reconnect to the existing Run rather than submitting the task again. Decide whether your backend or frontend owns the delivery checkpoint and acknowledge events only after the intended consumer has handled them.

Use the [event streaming guide](https://docs.hexagon.autos/en/build/stream-events) and its examples to understand the delivery boundary. A terminal observation and an exported artifact are different facts: fetch the authorized artifact through the documented artifact flow instead of assuming every file in the sandbox is already downloadable.

## Decide what “done” means in your product

A successful submit response means there is a Run to track. It does not mean the requested patch, report or investigation is ready. Query that same Run and distinguish completion from failure or cancellation; a closed stream alone proves none of those states. On completion, retrieve the result and authorized artifacts before marking the business task ready for its user.

For example, a release-review record can move from `requested` to `running` once its Run identity is saved, then to `ready` after your backend has retrieved the completed result. If artifact retrieval fails, retain the Run and artifact identities and show a delivery problem. Submitting another review would create new execution without recovering the missing download. These are application states, not Hexagon API status names.

## Test the handoff on two devices

1. Have Alice start one review. Close the tab after the first event. [Try this with a simulated viewer](https://hexagon.autos/try/event-replay/) if you want to see the gap first.
2. On the phone, sign in as Alice. Open the same review and [resume the stream from its checkpoint](./recover-agent-stream-disconnects.md). Confirm the Run ID stayed the same.
3. Give Bob the same link without granting him project access. Check that he cannot read events, download the file or close the workspace.
4. Close the Session as Alice. Download the exported file through the app again and compare its checksum with the original.

For a review that needs a second edit, [generate the research program in Playground](https://docs.hexagon.autos/en/start/first-session#generate-a-program-for-a-research-task) and leave that Session open. The [business task exercise](https://docs.hexagon.autos/en/start/embed#run-a-real-cloud-task-with-business-ownership) edits the report in that workspace, stores the request in SQLite and walks through cleanup. Supply the authenticated user from your own login.

If one step fails, [tell us which one](https://github.com/NexusFox88/Hexagon/issues/1). Include the SDK, sandbox and last successful step. Keep tokens, journals and customer files private.
