## Start with responsibilities

An agent product needs somewhere to run code, a loop that chooses the next action, and a way to manage work after the browser disconnects. These are different responsibilities. In Hexagon, a sandbox provides the execution environment, a harness runs the agent logic, and the control plane manages durable Sessions, Runs, events, credentials, and cloud operations. Your application remains responsible for its users and interface.

These terms are not standardized across every vendor. The definitions here describe [Hexagon's execution architecture](https://docs.hexagon.autos/en/concepts/execution-architecture); compare responsibilities when evaluating other systems, rather than assuming identical labels imply identical behavior.

## Follow a project task

Consider a user asking your application to change an uploaded project and return the modified files. Your backend first checks that the user owns the project. It associates that request with a Hexagon Session and submits a Run. The control plane persists execution records and coordinates a cloud sandbox. Runtime inside that sandbox supervises the harness. The harness interacts with the model and tools to perform the task.

The application renders observations and authorized results. Exported artifacts have a lifecycle distinct from the sandbox workspace: retaining an exported artifact does not mean every file in the workspace has been backed up.

| Layer | Question it answers | Integration consequence |
| --- | --- | --- |
| Application backend | Which business user may submit or read this work? | Persist ownership mappings and check them on reads as well as writes. |
| Control plane | Which Session and Run exist, and what happened? | Preserve identifiers and recover using durable records. |
| Sandbox connector | How do we allocate, inspect, and clean up cloud resources? | Evaluate provider-specific lifecycle behavior. |
| Runtime | Which harness process is executing in this sandbox? | Process supervision belongs with the execution environment. |
| Harness | What should the agent do next? | Model protocol and conversation behavior depend on the harness. |

## Local does not mean local execution

A local Hexagon control plane runs on your machine, but the documented real execution journey uses cloud sandboxes. A hosted control plane changes where management services run; it does not move harness execution into the API server. In the direct-delivery development architecture, the control plane initiates Runtime requests; the Sandbox calls model and ordinary Tool endpoints directly. No reverse credential tunnel is required. Sandbox management credentials stay in the control plane. Model keys stay outside the guest only with an implemented provider-native policy; `sandbox` mode explicitly exposes them to task code. This direct-delivery path is publicly available at product commit `30900821d88597e9f2da01511a083adc259b573b`; older proxy-era clones have different requirements. Match these statements to your installed revision and the [security contract](https://docs.hexagon.autos/en/concepts/security-boundaries).

## You already have a sandbox. What is still missing?

Suppose your backend can start an isolated machine and launch a coding CLI. Before adding another service, check whether it already stores a task identity, pins the CLI version, exports results, resumes observation and confirms cleanup after a lost response. A working shell command alone answers none of those lifecycle questions.

| Existing system | Evaluate next | Work that stays with your application |
| --- | --- | --- |
| Sandbox API plus a small job worker | Keep it if its lifecycle and recovery meet your needs | Business ownership, task records and cleanup |
| An agent SDK with a remote server | Inspect its persistence and deployment contracts | User authorization, product integration and resource policy |
| Several coding CLIs with different workspace lifecycles | Evaluate Hexagon against one exact combination | Business workflow, UI and integration-specific acceptance |

These categories overlap. [OpenHands provides Python and REST APIs and an Agent Server](https://docs.openhands.dev/sdk); [LangGraph provides checkpoints and stores](https://docs.langchain.com/oss/python/langgraph/persistence). Compare the responsibilities already covered by your chosen deployment rather than assuming every alternative is just a CLI.

If one sandbox and your current worker already do the job, an extra control plane can add more maintenance than value. For a concrete evaluation, run the [first Session program](https://docs.hexagon.autos/en/start/first-session), retain its Session/Run IDs, and verify the exported artifact and cleanup. The [replay demo](https://hexagon.autos/try/event-replay/) tests observation behavior only; it does not execute that cloud journey.

## Choose by the problem you actually have

If your task is implementing agent reasoning, investigate harness behavior. If your task is isolated compute, evaluate sandbox capabilities. If you already have an application and need persistent execution management across these components, evaluate a control plane. You may need all three, but they are not interchangeable purchases or integrations.

Hexagon is an Apache-2.0, self-managed developer preview. Its integration catalog is not evidence that every provider, harness, and model combination has passed the same journey. Start with the [verified combinations](https://docs.hexagon.autos/en/integrations/verified-combinations), then follow the [first Session guide](https://docs.hexagon.autos/en/start/first-session). Review the [source repository](https://github.com/NexusFox88/Hexagon) to assess whether its current maturity fits your project.

## Evaluate the missing lifecycle behavior

Use Hexagon when durable task identity, recovery or authorized result delivery is missing from your existing backend. If your worker already persists those relationships and reconciles Sandbox cleanup, keep that setup until a concrete gap justifies another service.

Start with the [pinned public version](https://docs.hexagon.autos/en/start/version) and [one recommended configuration](https://docs.hexagon.autos/en/integrations/verified-combinations). The November 30 maintainer record covers real control-plane absence, same-Run recovery, files/conversation and cleanup; it does not certify your application's login or every combination. Follow the [application journey](https://docs.hexagon.autos/en/start/embed) to run the existing persistence and browser-replay examples, then integrate your own ownership-checked task and download endpoints. A synthetic replay demonstrates observation only; use the [SDK evaluation](https://docs.hexagon.autos/en/start/first-session) for cloud execution.

Record your previous approach, the actual missing behavior, integration effort, outcome and remaining limitations. Share a sanitized [issue](https://github.com/NexusFox88/Hexagon/issues); maintainer tests and directory listings are not independent customer evidence.
