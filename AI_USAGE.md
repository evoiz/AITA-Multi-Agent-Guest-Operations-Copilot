# AI usage

AI-assisted development was used throughout, as the assignment permits. This
records what was used, where, and how the output was checked.

## Tools

| Tool | Used for |
| --- | --- |
| **Claude Code** (Anthropic CLI, Claude Fable 5) | the bulk of the implementation: project structure, the agent layer, the Temporal workflow, the API, the dashboard, tests, and these documents |
| A project scaffold skill | generated the initial FastAPI skeleton (layering, settings, session/repository plumbing, Compose, Vite app) before any domain code was written |

## How it was used

1. **Plan before code.** The assignment was turned into an explicit plan
   (agent design, data model, Temporal shape, test strategy, build order) and
   reviewed before implementation started. Two decisions were mine, not the
   tool's, and shaped everything after: deleting the scaffold's LLM boundary in
   favour of ADK's own, and making the fake model a real `BaseLlm` subclass
   rather than a mocked pipeline.
2. **Verified against the installed libraries, not from memory.** ADK's and
   temporalio's APIs move quickly. Before writing agent code I read the
   installed `google/adk/models/base_llm.py`, `agents/llm_agent.py`, and
   `runners.py` in site-packages, which is how the plan's assumption that
   `output_schema` and `tools` are mutually exclusive got corrected — ADK 1.39
   supports them together. Similarly, `WorkflowIDConflictPolicy` turned out to
   live in `temporalio.common`, not `temporalio.client`; the first attempt
   failed on the import and was fixed against the actual module.
3. **Executed, not assumed.** Every layer was run before moving on: the three
   scenarios in-process, then the same scenarios through a real Temporal dev
   server with a real approval signal, then through HTTP, then through the full
   Docker stack, and finally against a real model. The duplicate-ingest
   behaviour, the 409 on a settled case, the simulated send row, and "only
   `prescreen` ran for the safety case" were all observed in output, not
   inferred from the code.
4. **The live run is where the real findings came from.** Before switching to
   Cohere I read the installed `google/adk/models/lite_llm.py` and litellm's
   Cohere provider config, and found that ADK forwards `output_schema` as
   `response_format` — a parameter Cohere rejects outright. Live mode was
   impossible until that was gated, and no amount of code review of *my own*
   code would have surfaced it. Then the first live case exposed two more
   things a fake model cannot: the Orchestrator inventing enum values, and a
   `null` sent for a string field. Both are fixed (instructions plus a repair
   attempt) and malformed-JSON repairs went to zero — though a later run
   still needed one repair when the Review agent returned an empty response, a
   reminder that the retry is insurance and not decoration. And re-sending an
   identical
   message revealed that a settled case could be rewound — a genuine
   idempotency gap, now closed with a test.
5. **Tests as the check on generated code.** 141 keyless tests, including a
   32-case matrix over the deterministic rules and an assertion that *no* input
   combination lets the gate auto-send. Where a generated test was weak — the
   first version of the rejection workflow test reached into Temporal
   decorators to swap one activity — it was rewritten to parameterise the stub
   builder instead.

## Where I reviewed most carefully, and what I changed

- **The rules module** (`src/services/rules.py`) is the safety-critical code, so
  it was reviewed line by line and tested exhaustively. The promise-phrase
  backstop under the Review agent and the "emergency outranks payment"
  ordering are deliberate additions, each with a test.
- **The tool boundary** (`src/agents/tools.py`): tools take no identifier from
  the model. This was tightened after the first draft, which accepted a
  `property_id` argument — the tool now derives the property from the case's
  reservation row, which is what "no direct trust in model-generated IDs"
  actually requires.
- **Transaction boundaries**: repositories `flush()`, callers commit; the
  workflow starts only after the case row is committed, so a workflow can never
  reference a rolled-back case.
- **Port collisions on this machine** (another project holds 8000) were
  diagnosed with `lsof` rather than by retrying — the stack was verified on
  8020/5180 and the README documents the override.

## What I did not delegate

The architectural judgments: ADK replacing the scaffold's provider layer,
Temporal owning the handoffs instead of ADK auto-transfer, the two deterministic
gates around the model, the four-layer idempotency design, treating policy
topics as data rather than code, and the decision
that the Review agent only recommends while code decides. Those are the parts
this submission would be defended on, and they were chosen, not accepted.

I have read every file in this repository and can explain and modify any part of
it.
