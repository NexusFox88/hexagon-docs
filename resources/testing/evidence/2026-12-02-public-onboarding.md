# Public onboarding acceptance — 2026-12-02

## Version and configuration

- Product: public commit `30900821d88597e9f2da01511a083adc259b573b`, clean independent checkout. No product behavior modifications were needed for this acceptance.
- Dependencies: `npm ci`; Python SDK `0.1.0` installed from `sdk/python` using Python 3.12; TypeScript SDK `0.1.0` built and installed from `sdk/typescript`. The system's Python 3.9 was correctly rejected by the package requirement; the tutorial now explicitly asks readers to check Python >=3.10 before creating their venv.
- E2B `base`; built-in Pi `1.5.2`; MiniMax-M3 Chat Completions at `https://api.minimaxi.com/v1`; Exa direct Sandbox execution. Explicit guest model/Tool credential delivery. Existing verified account connections reused; this was not a new external-account signup exercise.
- Isolated local control-plane service and database. No credential listener, reverse tunnel or model gateway.

## Real cloud results

Two independent programs were downloaded through the actual Console API Playground, then executed using the SDK installation and launch commands in the tutorial. Each had a separate private journal and Session.

| Journey | Python | TypeScript |
| --- | --- | --- |
| Create Session, run documented MCP research task | Completed | Completed |
| Actual Exa Tool event/result | Recorded | Recorded |
| Download exported Markdown with source and three points | Verified | Verified |
| Sleep and same-Session follow-up using `--new-turn` | Completed | Completed |
| Existing workspace file retained; revised artifact contains Next step | Verified | Verified |
| Generated `--close` command | Completed | Completed |
| Provider lookup after cleanup | Resource absent | Resource absent |

One Python wake encountered a `runtime_prepare` TimeoutError. The existing recovery mechanism retained the original Run and later completed it. No replacement Session, duplicate submission or product patch was used. This is evidence of a recovered transient failure, not a latency guarantee.

## Real business-task continuation

The public `examples/documentation/backend-intents.py` was run against the TypeScript-created cloud Session using a persisted SQLite request. This exercises cross-language reuse rather than creating another cloud workspace. A bounded `sleep 90` was added before the documented file-edit task to make the disconnection test observable.

After confirmed Runtime execution, the exact isolated control-plane process group was terminated. No observer requests were sent during a 180-second window. On reattachment, remote completion timestamps established that the Harness exited before the first observer request. The control plane restarted from the same public checkout, recovered the original Run, and imported its result.

The download program was extracted verbatim from the new application tutorial and executed against the real result. It rejected the `bob` test principal, delivered the artifact to `alice`, checked association/size/hash through the existing implementation, persisted cleanup intent, observed closed, and downloaded the retained artifact again after cleanup.

Provider-side cleanup: **2 Sessions closed, 2 unique cloud resources confirmed absent, 0 unknown operations in this acceptance scope**. Private resource IDs and journals remain in the maintainer's ignored evidence for reconciliation; no credentials are published here.

## Limits

- This is maintainer acceptance, not an independent customer case study.
- Test principals exercise application ownership checks; this does not implement or certify an application's actual login service.
- The fresh disconnected business task covered model/shell/file execution. Real Exa calls were verified in both initial tutorial Runs; the earlier November 30 report separately covers disconnected external Tool execution. Do not merge these scopes into a new all-tools assertion.
- Chat Completions only in this tutorial. Other model protocols, provider/Harness combinations, regions, private previews and write approvals require their own evidence.
- Guest code can read the explicitly delivered model and Tool credentials. E2B native isolation is not promised.
- Cleanup counts apply only to this acceptance, not historical unresolved operations from other test campaigns.

## Deterministic checks

The existing `check-backend-intents.py` passed 14 checks; `check-event-delivery.mjs` passed its local replay checks. They remain simulations separate from the real cloud results above. Documentation validation, website checks and production verification are recorded in the publication report; a successful build is not used as cloud execution evidence.
