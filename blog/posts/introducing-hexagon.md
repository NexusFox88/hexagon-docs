Hexagon runs coding-agent tasks behind an existing application backend. It is an Apache-2.0, self-managed control plane for starting, observing and continuing work in cloud sandboxes. Your backend uses Python, TypeScript or REST to manage Sessions and Runs; a Runtime inside each sandbox supervises the selected agent harness. Your application keeps its own interface, user accounts and business workflow.

This is [NexusFox88/Hexagon](https://github.com/NexusFox88/Hexagon), the project at [hexagon.autos](https://hexagon.autos/). It is self-managed open-source software; use the [documented version](https://docs.hexagon.autos/en/start/version) and its explicit support boundaries. The integration catalog describes available paths; the [verification ledger](https://docs.hexagon.autos/en/integrations/verified-combinations) identifies which combinations have actual execution evidence.

## When an execution control plane helps

A single model call may be enough to classify a ticket or summarize a document. A sandbox API may be enough when your backend already manages the agent process, task records and recovery. Hexagon is worth evaluating when those execution responsibilities are becoming a recurring part of your application.

| Starting point | What you connect | What your application still needs to manage |
| --- | --- | --- |
| Model API | A model endpoint | Task ownership, any tools or workspace, execution records and recovery |
| Sandbox API | An isolated workspace and processes | Harness installation, task identity, observation and resource lifecycle orchestration |
| Hexagon | A control plane with compatible sandbox, harness and model connections | Business authorization, workflow decisions, result presentation and operation-specific reconciliation |

Skip the extra control plane when your existing stack already provides these responsibilities and there is no integration problem to solve. Also check whether operating a self-managed preview fits your team's maintenance and reliability requirements.

## Headless: your product is the interface

Headless means the execution capability is available through an API. Your application decides how people use it.

For the implementation details, see [embedding agents in an existing backend](https://hexagon.autos/blog/embed-agents-in-existing-backend/): where to keep credentials, how to retain submission identity, and which authorization checks stay in your application.

In a developer tool, the entry point might be “Review this change.” In a research workspace, it could be “Prepare a brief.” In an operations product, it might be “Investigate this incident.” Background jobs and server-side events can start work too.

None of these experiences needs to look the same. One might use chat; another might show a progress timeline, an artifact download, or an approval request inside an existing screen.

**You keep the interface, user relationships, and business logic. Hexagon handles the execution lifecycle behind them.** Its Console helps developers configure connections and inspect work. Your customers interact with your product.

## Fleet: many agents, one way to manage them

Running one agent is a starting point. A fleet emerges when you manage many independent working contexts, each with its own task, environment, and execution configuration.

Three objects make that concrete:

| Object | What it represents | How it fits your product |
| --- | --- | --- |
| Session | A persistent working context with a fixed Harness and connection configuration | A project, investigation, or conversation you can continue |
| Run | One task submitted within a Session | A button click, message, or background request |
| Agent template | A reusable, versioned execution configuration | A consistent starting point for multiple independent Sessions |

Continue an existing project by submitting another Run to its Session. Start a separate Session when work needs independent context. Templates are optional: you can choose an execution configuration directly for your first task.

Each Session retains its identity and execution history, with one active Run at a time. Your backend can divide parallel business work across separate Sessions and collect the results.

This is the fleet model: **many independent execution contexts, managed through a consistent API for starting, observing, continuing, and cleaning up work.**

## Many Sandboxes: choose where work happens

A Sandbox gives an agent a cloud workspace: project files, running processes, and the dependencies its task needs.

Hexagon connects to your Sandbox accounts through provider connectors, including E2B, Modal, Vercel Sandbox, and Fly Machines. Different environments offer different lifecycle and infrastructure capabilities. Your application continues to work with Sessions and Runs while you choose a suitable execution environment.

One workload may need quick initialization. Another may need a specific image or a longer working lifetime. Network policy, suspend and resume behavior, and resource cleanup all matter to that choice.

A Session selects its Sandbox connection when it is created. Many Sandboxes means managing work across different environments; it does not imply that a running task automatically migrates between clouds.

## Many Harnesses: choose how the agent works

The Sandbox is the workspace. The Harness is the agent execution loop running inside it.

A Harness determines how the agent organizes model calls, uses tools, handles conversation, and advances a task. Hexagon provides built-in Pi and OpenCode paths, alongside OCI adapters, build recipes, and custom Harness integration paths. The Sandbox Runtime supervises Harness processes; the control plane manages the execution lifecycle.

That separation lets you select a Harness for a particular workload and pin its version. Model endpoints are connected separately and must match the chosen Harness's protocol requirements.

Treat the Sandbox, Harness, and model as an execution combination to validate. An integration appearing in the catalog does not mean every possible combination has been tested.

## Many Tools: connect agents to real work

An agent becomes useful when it can reach the context and capabilities your product depends on.

A release review may need repository and issue data. Research may require search and a knowledge base. Operations work may need an internal API. Hexagon's integration paths include remote MCP, application connections, and protected HTTP APIs; availability depends on the Harness and connection configuration.

Access also needs boundaries. Permission to inspect a ticket should not silently become permission to modify every ticket. Tool connections, scopes, and authorization flows are part of execution management. When an operation needs a person to decide, your product can present the authorization or approval step.

Sandbox management credentials belong to the control-plane connector. Model and Tool access depends on the credential mode supported by your installed revision; review the [security boundary](https://docs.hexagon.autos/en/concepts/security-boundaries) before granting task code access. Do not assume that an encrypted credential is inaccessible to an executing task. Your backend remains responsible for deciding which business user can access each task and its results.

## Follow one request through the fleet

Imagine a release workspace. A user clicks “Check this release,” and your backend wants code, research, and operational checks to run independently.

Your application can arrange the workflow like this:

```text
                 YOUR PRODUCT
                      |
                 YOUR BACKEND
             fan-out / collect results
                      |
              HEXAGON CONTROL PLANE
             Session / Run / Events
                      |
        +-------------+-------------+
        |             |             |
    Session A     Session B     Session C
    Sandbox A     Sandbox B     Sandbox C
    Harness A     Harness B     Harness C
        |             |             |
    Code tools   Research tools  Internal API
        |             |             |
        +-------------+-------------+
                      |
              YOUR BACKEND -> YOUR UI
```

This is an application design example. Your backend splits the work, selects each Session's configuration, and collects authorized results. Hexagon manages execution for those Sessions and Runs. Each Harness runs in its own configured Sandbox and uses the connected model and tools.

Progress returns to the release page. Artifacts become download links. An operation awaiting approval becomes an action in the user's workflow. The customer experiences one coherent feature inside your product.

## Embed your first agent feature

Start with one useful action, such as “Review this project.” Choose and validate a Sandbox, Harness, and model connection, then let your backend create a Session and submit a Run.

Here is the core TypeScript interaction. The client is initialized on the server; connection IDs refer to configurations you have already validated and enabled. Your application saves the business request and idempotency key before submission.

```typescript
const session = await hexagon.createSession({
  harness: { id: 'pi', version: '1.5.2' },
  sandbox_connection_id: sandboxConnectionId,
  model_connection_id: modelConnectionId,
});

// Associate the Session with the authorized business task.
await saveTaskSession(taskId, session.id);

const run = await hexagon.submit(
  session.id,
  savedInput,
  savedIdempotencyKey,
  { request_id: savedBusinessRequestId },
);

// Keep the Run ID for progress and result retrieval.
await saveTaskRun(taskId, run.id);
```

`saveTaskSession` and `saveTaskRun` stand for your application's persistence logic. For client initialization, project upload, completion handling, and cleanup, follow the [backend integration guide](https://docs.hexagon.autos/en/build/backend-integration).

Submission gives you a trackable Run. Map its events to your own progress UI and present results and artifacts where users need them. A browser disconnect does not cancel the Run: your backend can resume observing the same task when the user returns.

If a Run submission response is lost, preserve the same Session, input, origin, and idempotency key when recovering the request. An unknown Session creation outcome needs investigation before another creation attempt. Explicitly close Sessions you no longer need and confirm resource cleanup.

**Embedding starts with the product you already have:** its pages, accounts, backend, and business actions. Add one agent-powered feature first, then expand into continued conversations, scoped tools, approvals, and richer result delivery.

## Try observation before connecting a cloud account

The [browser event replay example](https://hexagon.autos/try/event-replay/) lets you disconnect a viewer and recover its progress without a provider account. It is a simulation of event delivery, not a live Hexagon Run or a cloud compatibility test.

For actual execution, follow [installation](https://docs.hexagon.autos/en/start/install), then the [first Session guide](https://docs.hexagon.autos/en/start/first-session) for your installed revision. Cloud resources and model calls use the accounts you connect. Start with one Session and confirm its result and cleanup before adding parallel work.

If a documented step fails, [report the failure](https://github.com/NexusFox88/Hexagon/issues/new) with the product revision, guide URL, failing step or redacted command, expected result and actual result. Include the sandbox/harness/model protocol combination; remove tokens, connection strings and private task content from logs.
