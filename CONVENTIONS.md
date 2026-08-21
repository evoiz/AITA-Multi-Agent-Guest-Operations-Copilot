# AITA Guest Ops Copilot — engineering conventions

Rules this codebase holds itself to, for anyone extending it. See README.md for
how to run it and
DECISIONS.md for why it is shaped this way.

## Layering

`routes → controllers → stores`. Dependencies point one way.

- **routes/** — HTTP only. Parse, delegate to a controller, return a model.
  Raise `ApplicationError` subclasses; do not build error payloads (the handler
  in `src/main.py` owns the status-code table).
- **controllers/** — use-case logic. Must not import `fastapi`.
- **stores/** — boundaries with the outside world (the database). Must not
  import controllers or routes.
- **services/** — pure domain logic (`rules.py`) and the case pipeline. No
  HTTP, no Temporal imports.
- **models/** — Pydantic contracts. `models/cases.py` is the wire shape;
  `models/agent_outputs.py` is what every agent must produce.

## Deterministic rules and model judgment do not mix

`src/services/rules.py` is code, not prompts. Anything a guest's safety or the
company's money depends on belongs here:

- The pre-screen runs **before** any model. A critical hit ends the case with a
  reviewed template; the drafting agents never run.
- `decision_gate` runs **after** the agents and *decides*. Agents recommend.
- The gate can only return `awaiting_approval`, `escalated` or
  `escalated_urgent`. **Nothing may ever auto-send** —
  `test_no_path_auto_sends` guards this.

If you find yourself asking a model to enforce a rule, put the rule here and
let the model draft prose around it.

## Agents

- Each agent is a separately defined `LlmAgent` with its own instruction, tools
  and output contract. Do not merge two agents into one prompt.
- Every agent output goes through `OUTPUT_MODELS[...]` validation in
  `runner.run_agent`. **Raw model text never reaches business logic.**
- Tools take no identifier from the model. Bind the case id in a closure and
  derive reservation/property from the case row. A model-supplied id is either
  ignored or checked against the case — never trusted.
- Every tool call writes `tool_call` and `tool_result` events, so the trace
  shows the evidence a reply was grounded in.
- Model selection lives only in `src/agents/model.py`. Do not branch on the
  provider anywhere else: `MODEL_MODE` and `AGENT_MODEL` are the whole story
  (fake / native Gemini / any LiteLLM model string).

## Temporal

- `workflows.py` must stay importable in the sandbox: no SQLAlchemy, no ADK.
  Anything else goes through `workflow.unsafe.imports_passed_through()`.
- Activities are thin wrappers over `services/pipeline.py`. Logic belongs in
  the pipeline so the evals can run the same stages without Temporal.
- Transient failures propagate (Temporal retries them).
  `AgentOutputInvalidError` is non-retryable — do not catch it into a return
  value.
- Every stage persists its own result before the next one starts.

## Idempotency is enforced by constraints, not by checks

Three UNIQUE constraints, one per layer: `guest_messages.dedup_key`, the
workflow id with `USE_EXISTING`, and
`simulated_outbound_messages.guest_message_id`. An `IntegrityError` is a
supported outcome to re-read from, not a bug to prevent with a lookup.

## Database

- Portable column types (`String`, `Text`, `DateTime`, `JSON`) so the whole
  suite runs on in-memory SQLite. Reaching for `JSONB`/`ARRAY` means that test
  needs a real Postgres.
- Repositories return plain dicts, not ORM rows, and `flush()` rather than
  `commit()` — the caller owns the transaction (`session_scope` in activities,
  the request dependency in routes).
- Every trace table carries `guest_message_id` so a case's full history is one
  indexed query.

## One `.env`, at the repository root

Read via `Settings` (`Path(__file__).parents[2]`), so the working directory
never matters. Compose interpolates from the same file; Vite reads it with
`envDir: '..'` and exposes only `VITE_`-prefixed values. **Never add a second
`.env`** — not in `frontend/`, not next to `alembic.ini`.

## Logging

Call `bind_case_id(case_id)` at the top of anything that works on a case. Every
log line then carries `case=<id>`, which is how a case is followed across API,
worker, agents and tools.

## Tests

- `make check` must stay keyless, networkless and serverless. If a change needs
  a key to test, it needs a `FakeLlm` branch instead.
- Agent evals assert **behaviour and structure**, never wording: status
  reached, grounding present, forbidden claims absent, which agents ran.
- New safety or business rule → a case in `tests/services/test_rules.py` first.
