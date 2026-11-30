## Choose the layer your product is missing

You already have a backend, user accounts and a UI. Now a user needs to submit a coding task, leave the page, and return to its result. The integration has to retain the task identity, authorize later reads, deliver progress and account for the workspace after execution ends.

Different tools cover different parts of that job:

| Your immediate need | Start by evaluating | Work that remains in your application |
| --- | --- | --- |
| Run a coding assistant for a developer at a terminal | A coding-agent CLI or a local task runner | Product-facing task APIs, user authorization and result delivery |
| Create an isolated machine and execute commands | A cloud Sandbox API | Agent process management, task records and progress recovery |
| Expose agent execution through your existing backend | An agent control plane such as Hexagon | Business authorization, your UI and the definition of a useful result |

These categories overlap. The [OpenHands SDK](https://docs.openhands.dev/sdk) exposes Python and REST APIs and a remote Agent Server. [LangGraph persistence](https://docs.langchain.com/oss/python/langgraph/persistence) provides graph checkpoints and stores; its Agent Server manages persistence infrastructure. Evaluate those capabilities against your task lifecycle instead of assuming that a framework cannot provide a server or durable state.

Hexagon is relevant to the third case. Its API organizes execution around Sessions, Runs and durable events, while a Runtime in the Sandbox manages the Harness process. Your application still decides who may submit a task or read its result. If a Sandbox API and your existing job system already cover those responsibilities, another control plane may add work without solving a missing requirement.

Before choosing, check a [verified Sandbox, Harness and model combination](https://docs.hexagon.autos/en/integrations/verified-combinations) and complete one task through your own backend. Hexagon is a developer preview; an adapter template or a provider name in the catalog is not evidence that every combination has passed that journey.

## Keep the integration in your backend

To embed Hexagon in an existing application, keep the SDK and control-plane token on your server. Authenticate the user, check which business task they may access, persist the execution relationship, and expose your own authorized endpoints to the frontend. Your existing interface can show agent progress without receiving a control-plane administration credential.

The [backend integration guide](https://docs.hexagon.autos/en/build/backend-integration) provides Python and TypeScript examples. This article explains the records and decisions around those calls; it is not a substitute for your application authentication or transactions.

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

## Begin with one verified journey

Start with one user, one Session, one Run, and one supported sandbox/harness/model combination. Complete the [first Session](https://docs.hexagon.autos/en/start/first-session), then the [project task](https://docs.hexagon.autos/en/start/project-task). Check the failure path as carefully as the successful result: response loss, event disconnect, unauthorized reads, and cleanup should all have an explicit application behavior.

Hexagon currently remains a self-managed developer preview. The code examples in its documentation illustrate real API shapes, but your authentication, persistence, deployment, and business authorization require integration work. [Inspect the project on GitHub](https://github.com/NexusFox88/Hexagon) and star it if you want to follow that work as it evolves.

## Test the boundary before adding more agents

Use the [Python or TypeScript first-Session program](https://docs.hexagon.autos/en/start/first-session) with the exact credential mode and combination in its dated evidence. Save the Session and Run IDs, disconnect observation, reconnect to the original Run, and verify the exported file after closing the Session. Check the credential contract of that exact revision before changing providers. Use the pinned public source and its matching SDK; older proxy-era records have different setup requirements.

The example is an operator-side SDK journey. In a multi-user product, add and test your own ownership check before every task lookup, event subscription and artifact read. A working owner credential is not a business-user authorization model.

## Evaluate the missing lifecycle behavior

Use Hexagon when durable task identity, recovery or authorized result delivery is missing from your existing backend. If your worker already persists those relationships and reconciles Sandbox cleanup, keep that setup until a concrete gap justifies another service.

Start with the [pinned public version](https://docs.hexagon.autos/en/start/version) and [one recommended configuration](https://docs.hexagon.autos/en/integrations/verified-combinations). The November 30 maintainer record covers real control-plane absence, same-Run recovery, files/conversation and cleanup; it does not certify your application's login or every combination. Follow the [application journey](https://docs.hexagon.autos/en/start/embed) to run the existing persistence and browser-replay examples, then integrate your own ownership-checked task and download endpoints. A synthetic replay demonstrates observation only; use the [SDK evaluation](https://docs.hexagon.autos/en/start/first-session) for cloud execution.

Record your previous approach, the actual missing behavior, integration effort, outcome and remaining limitations. Share a sanitized [issue](https://github.com/NexusFox88/Hexagon/issues); maintainer tests and directory listings are not independent customer evidence.
