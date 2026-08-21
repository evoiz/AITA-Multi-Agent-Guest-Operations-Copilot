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

## Authentication

- All of it goes through `src/routes/dependencies.py` and
  `src/core/security.py`. **Never parse an `Authorization` header anywhere
  else**, and never infer the actor from a request body: `decided_by` used to
  live there and was removed for exactly that reason. Keeping one reader is
  what makes swapping in Supabase JWKS verification a one-file change.
- **The token says who; the database says what.** Authorization reads the user
  row, never the token's role claim — that claim exists so the UI can render
  the right controls. A demotion must bite on the next request.
- **A credential never leaves the repository layer.** `password_hash_for` is
  the only way a hash is read and it has exactly one caller; the shaped user
  carries `has_password` instead. If you add a user-shaped response, check it
  the same way the test does — grep the body for `$2b$`.
- **Every sign-in failure returns the same thing.** Do not add a "no such
  account" branch, however helpful it looks: it turns the endpoint into an
  account-enumeration oracle.
- **Roles are enforced at the edge and re-checked where the decision is made.**
  The edge blocks the request; the controller re-checks because it is the layer
  that knows this call settles a case. Both, not either.
- **Audit records keep a foreign key *and* a snapshot.** `decided_by_user_id`
  is the identity; `decided_by` is the email captured at the time and never
  updated. A record of what someone did must not change meaning when they are
  renamed or deactivated.

## Reference data

- **No DELETE endpoint where `ON DELETE CASCADE` reaches `agent_runs` or
  `agent_events`.** Deleting a property would erase the audit trail of every
  case filed against it. Cancel a reservation, deactivate a user, and if you
  genuinely need a delete, break the cascade first.
- **Policy topics are data, not code.** There is no hardcoded allowlist: the
  vocabulary comes from `CatalogRepository.list_topics` and reaches the agents
  as a field in their **input**, never as a rewritten prompt. Adding a topic is
  a row, not a deploy.
- **Never pass `None` as a filter fallback.** `get_policies(property_id, None)`
  returns everything, so an empty filter list used to turn "tell me about this
  one topic" into "give me every rule you have". That was a real bug;
  `tests/agents/test_tools.py` keeps it fixed.
- Uniqueness that the agents depend on lives in the database:
  `UNIQUE(property_id, topic)` exists so the Policy agent can never be handed
  two conflicting rules for one topic.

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
