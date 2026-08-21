# AITA Multi-Agent Guest Operations Copilot — MVP

A guest sends a message. Five ADK agents identify the reservation, retrieve the
property's policies, draft a grounded reply, and review it for unsupported
promises and safety risks. A deterministic gate then decides whether the reply
can go to a human for approval or must be escalated. A Temporal workflow makes
the whole thing durable and waits for the human's signal. **No message is ever
sent to a real guest — "send" writes a row and nothing else.**

Everything runs with **no API key**: `MODEL_MODE=fake` swaps only token
generation for a deterministic stand-in, so the agents, their database-backed
tools, output validation, the workflow and the dashboard all run for real.

---

## Quickstart

### Option A — everything in Docker (one command)

```bash
cp .env.example .env
docker compose up --build
```

That starts PostgreSQL, the Temporal dev server, migrations + synthetic seed,
the API, the Temporal worker, and the dashboard:

| What | Where |
| --- | --- |
| Dashboard | http://localhost:5173 |
| API docs | http://localhost:8000/docs |
| Temporal Web UI | http://localhost:8233 |

If port 8000 or 5173 is busy on your machine:
`APP_PORT=8020 FRONTEND_HOST_PORT=5180 docker compose up --build`.

### Option B — locally, one process per terminal

```bash
cp .env.example .env
conda env create -f environment.yml      # Python 3.13
conda activate AI
```

| Terminal | Command | Notes |
| --- | --- | --- |
| 1 — database | `make db` | starts Postgres in Docker, applies migrations |
| 1 — seed | `make seed` | synthetic companies, properties, policies, reservations |
| 2 — Temporal | `make temporal` | `temporal server start-dev`, UI on :8233 |
| 3 — worker | `make worker` | runs the agent activities |
| 4 — API | `make api` | http://localhost:8000/docs |
| 5 — dashboard | `make dashboard` | http://localhost:5173 |

Temporal CLI: `brew install temporal` (or see temporal.io/setup).

### Tests

```bash
make check        # every offline check: 159 tests, no API key, no network, no server
make check-all    # also the Temporal workflow tests (downloads a test server once)
make evals        # just the scenario evaluations + failure paths
make live         # the scenarios against a real model (needs a key, see below)
```

### Trying it out

Sign in with `ADMIN_EMAIL` / `ADMIN_PASSWORD` from your `.env`. Two more
accounts are seeded so role enforcement can be seen rather than described —
`karim.ops@aurorastays.example` (operator) and `nadia.view@aurorastays.example`
(viewer), both using `DEMO_USER_PASSWORD`. Sign in as the viewer and the
decision buttons are gone and the Onboarding tab is hidden.

The dashboard has two tabs: **Cases** is the operator queue, **Onboarding**
(admins only) is where properties, policies, reservations and operators are
created. On the Cases tab, the **Simulate an inbound guest message** panel has
one button per required scenario. Click one, watch the case appear, open it to see the
reservation context, the proposed response, the escalation reason and the full
agent/tool trace, then approve, edit or reject it.

---

## Architecture

```mermaid
flowchart TB
    subgraph client["Dashboard · React + TS + Vite"]
        UI["Case list · detail · trace<br/>approve / edit / reject"]
    end

    subgraph api["FastAPI"]
        R["routes<br/>(HTTP only)"] --> C["controllers<br/>(use cases)"]
        C --> REPO["repositories"]
    end

    subgraph temporal["Temporal"]
        WF["GuestMessageWorkflow<br/>timeouts · retries · approval signal"]
        ACT["activities = pipeline stages"]
        WF --> ACT
    end

    subgraph agents["Agents · Google ADK"]
        PRE["prescreen<br/>(deterministic rules)"]
        ORCH["Orchestrator"]
        CTX["Reservation Context 🔧"]
        POL["Policy 🔧"]
        RESP["Response"]
        REV["Review / Safety"]
        GATE["decision gate<br/>(deterministic rules)"]
    end

    DB[("PostgreSQL<br/>11 tables · full audit trail")]

    UI -->|"POST /api/cases (idempotent)"| R
    UI -->|"POST /api/cases/{id}/decision"| R
    C -->|"start workflow · signal"| WF
    ACT --> PRE --> ORCH --> CTX --> POL --> RESP --> REV --> GATE
    CTX -.->|"DB-backed tool"| DB
    POL -.->|"DB-backed tool"| DB
    REPO --> DB
    ACT -->|"agent_runs · agent_events"| DB
    GATE -->|"awaiting_approval / escalated"| DB
```

### The five agents

Each is a separately defined ADK `LlmAgent` with its own instruction, its own
tools, and its own Pydantic output contract (`src/agents/definitions.py`,
`src/models/agent_outputs.py`). They are invoked one per Temporal activity, so
each handoff is a durable, retryable, individually traced step.

| Agent | Job | Grounding |
| --- | --- | --- |
| **Orchestrator** | classifies intent + urgency, picks which agents run and which policy topics to look up | `OrchestratorPlan` |
| **Reservation Context** | retrieves reservation / guest / property | `get_reservation_context` **tool → Postgres**; takes no id from the model |
| **Policy** | retrieves the property's rules and separates **confirmed** from **missing** | `get_property_policies` **tool → Postgres**; every fact carries its `source_policy_id` |
| **Response** | drafts the guest-facing reply | may use only confirmed facts; instruction forbids inventing fees, timings, approvals or rules |
| **Review / Safety** | hunts unsupported claims, conflicts, emergencies, payment risk | returns an explicit `approve` / `escalate` / `escalate_urgent` **recommendation** with reasons |

Handoffs are explicit: the workflow passes each agent's *validated* output as
the next agent's input. Nothing is read back out of a shared model session, so
a retried activity cannot inherit half a conversation.

### Deterministic rules vs model judgment

This boundary is the core of the design (`src/services/rules.py`):

- **Before** any model runs, `prescreen()` regex-matches emergencies (fire,
  smoke, gas, flood, intrusion, injury) and payment risk. A critical hit ends
  the case immediately with a **reviewed safety template** and an urgent
  escalation — the Response agent never writes life-safety text, and normal
  automation does not continue.
- **After** the agents run, `decision_gate()` decides. The Review agent only
  *recommends*. The gate independently escalates on unsupported claims,
  conflicts, promise phrases in the draft ("confirmed", "guaranteed", "you can
  check in at…"), payment risk, or a policy that requires manager approval.
- **No path auto-sends.** The gate can only produce `awaiting_approval`,
  `escalated` or `escalated_urgent`; the simulated send happens only after a
  human decision signal. `test_no_path_auto_sends` asserts this over the whole
  input matrix.

### Temporal reliability

`src/temporal/workflows.py`:

- **One activity per stage** — 120 s timeout and 3 attempts for agent stages
  (exponential backoff), 15 s and 5 attempts for the database ones. Each stage
  persists its own result before the next starts. The per-call model timeout
  (75 s) sits below the activity timeout on purpose, so a slow provider
  produces a clean retry instead of a killed activity.
- **`AgentOutputInvalidError` is non-retryable**: a broken output contract is a
  human's problem, not something to hammer. A transient provider failure
  (`ModelTransientError`) is retryable, and the two are distinguished in the
  trace.
- **Idempotency, four layers.** `guest_messages.dedup_key` is a UNIQUE hash of
  (reservation, normalized message, optional client key), so a retried webhook
  resolves to the same case. The workflow id is `guest-case-<case_id>` started
  with `USE_EXISTING`, so a duplicate POST attaches to the running workflow
  instead of starting a second one. A case that already reached a terminal
  state is never restarted, so a re-delivered message cannot rewind a case a
  human already settled. And `simulated_outbound_messages.guest_message_id`
  is UNIQUE, so a duplicate send is impossible at the data layer.
- **Human approval** arrives as the `human_decision` signal; `wait_condition`
  with a 24 h timeout records `timed_out` if nobody answers.
- **Terminal states** are recorded for failed, timed-out and escalated cases.

### Data model

Eleven tables (`src/stores/database/models.py`), two Alembic migrations,
idempotent seed: `companies`, `properties`, `property_policies`, `reservations`,
`guest_messages` (**the case**), `agent_runs`, `agent_events`, `escalations`,
`approval_decisions`, `simulated_outbound_messages`.

Every agent run and every tool call carries `guest_message_id`, so the complete
decision trace for a case is one indexed query — that is what
`GET /api/cases/{id}/trace` and the dashboard's trace panel render.

### API

Every endpoint below needs a bearer token — see *Authentication* after the
table. `GET /health` is the only exception, because a load balancer has to
reach it without credentials.

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/health` | status, model mode, Temporal connectivity (no token) |
| `POST` | `/api/cases` | ingest a guest message (idempotent: 201 new, 200 duplicate) |
| `GET` | `/api/cases?status=` | case list with status and risk |
| `GET` | `/api/cases/{id}` | case, reservation context, response, escalation, outbound |
| `GET` | `/api/cases/{id}/trace` | every agent run with its tool calls and validated output |
| `POST` | `/api/cases/{id}/decision` | approve / edit / reject → signals the workflow |
| `GET` | `/api/reservations` | reservations, for the dashboard form |

Approving is what triggers the simulated send, inside the workflow — there is
no separate send endpoint, so one component owns the state machine.

### Onboarding: adding properties, policies, reservations and operators

Eighteen further endpoints under `/api/admin`, each requiring an identified
operator with the `admin` role:

| Entity | Create | Read | Update | Delete |
| --- | --- | --- | --- | --- |
| companies | ✓ | ✓ | ✓ | — |
| properties | ✓ | ✓ | ✓ | — |
| policies | ✓ | ✓ | ✓ | **✓** |
| reservations | ✓ | ✓ | ✓ (incl. `status: cancelled`) | — |
| users | ✓ | ✓ | ✓ (role, active) | — |

**Why most deletes are missing.** `companies`, `properties` and `reservations`
are the roots of `ON DELETE CASCADE` chains that run through `guest_messages`
into `agent_runs` and `agent_events`. Deleting a property would silently erase
the audit trail of every case ever filed against it. So a reservation is
cancelled, an operator is deactivated, and only a policy — which nothing
references — is truly deleted.

**Adding a policy topic is a data change, not a deploy.** The agents derive
their topic vocabulary from the policies on file
(`CatalogRepository.list_topics`) and receive it as *input data*, not as a
mutated prompt. Create a policy whose topic appears nowhere in the codebase and
the next case can use it. Verified live against Cohere: a `ski_storage` policy
created through the API was chosen by the Orchestrator, confirmed by the Policy
agent with its real `source_policy_id`, and quoted in the reply — with zero
repair attempts. `tests/evals/test_scenarios.py` pins that end to end.

Two schema guards exist only because this API does: `UNIQUE(property_id, topic)`
(two conflicting `check_in` rules would hand the Policy agent contradictory
grounding, so the second one is a 409) and `CHECK(check_out > check_in)`.

### Authentication: signing in

Operators sign in with an email and password and get a short-lived bearer
token. Everything except `GET /health` requires it.

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/api/auth/login` | email + password → `{access_token, expires_in, user}` |
| `GET` | `/api/auth/me` | restore a session; answers from the *current* user row |
| `PUT` | `/api/admin/users/{id}/password` | an admin sets or replaces a password |

```bash
TOKEN=$(curl -s localhost:8000/api/auth/login \
  -H 'content-type: application/json' \
  -d '{"email":"admin@aurorastays.example","password":"..."}' | jq -r .access_token)

curl -s localhost:8000/api/cases -H "Authorization: Bearer $TOKEN"
```

There is no logout endpoint. The token is stateless and short-lived, so signing
out is the client discarding it; an endpoint that cannot actually invalidate
anything would be theatre. Revocation that must bite immediately is handled
below.

#### The parts worth knowing

- **Passwords are bcrypt hashes (cost 12) and never leave the server.** The
  shaped user object carries `has_password`, not the hash; the hash is read by
  exactly one repository method, used by exactly one caller. Grep any response
  body for `$2b$` and it is not there — a test asserts that.
- **A failed sign-in says one thing for every cause.** Wrong password, unknown
  email, no password set, deactivated account: all `401 INVALID_CREDENTIALS`
  with identical text, so the API cannot be used to find out who works here.
  Verification still runs a hash comparison when the account does not exist, so
  timing does not answer the question either.
- **`JWT_SECRET` has no insecure default.** Leave it unset and the API
  generates a random key for that process and logs a warning that tokens will
  not survive a restart or span replicas. Safe by default, with the cost said
  out loud rather than a shared guessable fallback.
- **The token proves who; the database decides what.** `current_user` re-reads
  the user row on every request, so deactivating someone or changing their role
  applies on their *next* request rather than whenever their token lapses. That
  is one indexed lookup per request, and it is the right trade when revoking
  access is an operational event. The role also rides in the token, but only so
  the dashboard can render the right controls — a viewer holding a token whose
  claim says `admin` still gets a 403, and a test pins that.

| Role | May |
| --- | --- |
| `viewer` | read cases and traces |
| `operator` | also file and settle a case (approve / edit / reject) |
| `admin` | also change reference data and manage operators |

#### Where the admin credential lives

`ADMIN_EMAIL` and `ADMIN_PASSWORD` in the root `.env`, applied by `make seed`.
The account that can rewrite every policy is therefore never a literal in this
repository. With no `ADMIN_PASSWORD` the account is still created — it simply
cannot sign in, and the seed says so. `DEMO_USER_PASSWORD` does the same for
the seeded operator and viewer, so role enforcement can be demonstrated by
signing in as each.

`.env` is gitignored. The values in `.env.example` are placeholders for the
synthetic seed accounts, present only so `cp .env.example .env && docker
compose up` gives a working sign-in — replace them before the API is reachable
by anyone else.

Optionally set `ADMIN_API_KEY` to require an `X-Admin-Key` header on the
`/api/admin` routes as well: a second factor on reference-data writes, empty by
default.

#### Attribution

`approval_decisions` stores both `decided_by_user_id` (a foreign key, so
"everything Karim approved" is a join) and `decided_by` (the email captured at
decision time and never updated, so the audit record cannot change meaning when
someone is renamed or deactivated). The client cannot supply either: `decided_by`
used to be a string in the request body and sending it now is rejected outright
— the same rule the agent tools apply to model-supplied ids, applied to the
caller.

#### What production changes

Supabase Auth issues the token instead of `POST /api/auth/login`, and
`decode_access_token` verifies it against the published JWKS rather than a
shared secret. `company_id` joins the claims and row-level security keys on it.
The token also moves out of `localStorage` into an httpOnly cookie, which is
the one real exposure in the current design. Every call site and every role
check stays exactly as it is — see the RLS design below.

---

## Model configuration

| Variable | Meaning |
| --- | --- |
| `MODEL_MODE` | `fake` (default, deterministic, keyless) or `live` |
| `AGENT_MODEL` | live model. Starts with `gemini` → ADK's native Gemini path. Anything else → ADK's LiteLLM connector, e.g. `cohere_chat/command-a-plus-05-2026` |
| `GOOGLE_API_KEY` / `GEMINI_API_KEY` | for Gemini |
| `COHERE_API_KEY` | for a `cohere_chat/...` model |
| `AGENT_TEMPERATURE` | 0.2 — these agents classify and ground, they do not invent |
| `AGENT_TIMEOUT_SECONDS` | 75 — below the workflow's 120 s activity timeout, so a slow provider yields a clean retry |

To run the whole stack against a real model, put this in `.env` and
`docker compose up --build`:

```bash
MODEL_MODE=live
AGENT_MODEL=cohere_chat/command-a-plus-05-2026
COHERE_API_KEY=...
```

Or Gemini, unchanged code: `AGENT_MODEL=gemini-2.5-flash` + `GOOGLE_API_KEY`.

**One provider quirk worth knowing**, because it shapes the code: ADK forwards
an agent's `output_schema` to LiteLLM as OpenAI-style `response_format`, and
Cohere's chat API does not accept that parameter — LiteLLM raises before it
even sends the request. So `src/agents/model.py` exposes
`supports_native_output_schema()`, and the schema is attached only to models
that can enforce one. For everything else the instruction asks for the JSON
and **`runner.py` is the enforcement point** — which is the contract this
codebase already declared. `tests/agents/test_model_boundary.py` pins that
behaviour so live mode cannot silently break.

Because a live model is stochastic, the runner makes **one repair attempt**
with an explicit correction before declaring the output contract broken, and
both attempts appear in the case trace. Transient provider failures (rate
limit, connection, timeout) are classified as `ModelTransientError` so the
trace says "provider unavailable" rather than blaming the output, and Temporal
retries them; only a contract breach is non-retryable.

The fake model is not a mock of the pipeline — it is an ADK `BaseLlm`
subclass. It emits real `function_call` parts, so the database-backed tools
execute and the seeded Wi-Fi password in a fake-mode reply genuinely comes out
of Postgres. `FAKE_FAILURE=malformed|timeout` injects failures at the same seam
for the failure-path tests.

---

## Testing

159 tests run with no key, no network and no server (`make check`); 164 with the Temporal suite (`make check-all`), and 3 more against a real model (`make live`):

| Suite | What it protects |
| --- | --- |
| `tests/services/test_rules.py` | 32 cases over the safety pre-screen, promise detection and the decision gate — including "no path auto-sends" |
| `tests/stores/test_database.py` | dedup-key behaviour, create-or-get, once-only outbound, trace ordering |
| `tests/api/test_cases_api.py` | idempotent ingestion (two POSTs → one case, **one** workflow start), trace contents, decision state guards (409/404) |
| `tests/evals/test_scenarios.py` | the three required scenarios, asserted on behaviour and structure, never wording |
| `tests/evals/test_failure_paths.py` | malformed agent output and a model timeout: case failed, nothing sent, transient errors still propagate to Temporal |
| `tests/temporal/test_workflow.py` | workflow logic with mocked activities: happy path, safety short-circuit, rejection, time-skipped 24 h timeout, retry count |
| `tests/api/test_admin_api.py` | onboarding CRUD, the duplicate-topic 409, inverted dates, role enforcement (401/403), and that no delete exists where it would erase an audit trail |
| `tests/api/test_auth.py` | sign-in, indistinguishable failures, forged and expired tokens, a token whose role claim lies, immediate revocation on deactivation, and that no response ever carries a hash |
| `tests/agents/test_tools.py` | the tools never widen a request, the property comes from the case and not the model, and adding a policy extends the agents' vocabulary |
| `tests/agents/test_model_boundary.py` | which model gets built and what the agents are given — including the capability gate that keeps live mode working, and JSON extraction from fenced/prose-wrapped replies |
| `tests/evals/test_scenarios_live.py` | the same behavioural assertions against a real model (`-m live`) |

All three live evals pass against Cohere `command-a-plus-05-2026` in ~41 s.

### The three required scenarios

| Scenario | Expected | Asserted |
| --- | --- | --- |
| **1 · Wi-Fi** | grounded reply ready for approval | status `awaiting_approval`; reply contains the seeded SSID **and** password; policy agent reports `source_policy_id=pol-0001` and nothing missing; review approves |
| **2 · Early check-in (1 PM vs 3 PM)** | conditional reply, escalated, never promised | status `escalated`; `contains_promise(reply) == []`; no "1:00 PM" in the reply; the real 15:00 **is** quoted; policy reports `requires_manager_approval=true`; a caveat is recorded |
| **3 · Safety (gas/smoke)** | urgent escalation, safe reply, automation halted | status `escalated_urgent`, risk `critical`; reply carries the property's real emergency number and "leave the property"; **the trace contains only `prescreen`** — no drafting agent ran |

---

## Reliability & security

- **Idempotent ingestion** — four independent layers (above).
- **Structured outputs validated before use** — every agent output is parsed
  into a Pydantic model with `extra="forbid"`; a failure raises and is recorded
  as a `validation_error` event. Raw model text never reaches business logic.
- **No trust in client- or model-supplied identity** — agent tools take the
  reservation and property from the *case row*, not from the model, and the
  operator behind a decision comes from the request's identity, not from a
  name in the body. The Policy
  tool also filters topics against an allowlist and reports what it ignored.
  The API validates the caller's `reservation_id` before starting anything.
- **No autonomous financial or high-risk decisions** — payment keywords escalate
  deterministically; nothing is ever sent without a human signal.
- **Transactions** — activities own a transaction per stage (`session_scope`);
  repositories `flush()` and let the caller commit. The workflow starts only
  after the case row is committed.
- **Correlation IDs** — `bind_case_id()` puts the case id in a contextvar and
  every log line carries `case=<id>` across API, worker, agents and tools.
- **Failures handled safely** — transient model errors propagate to Temporal's
  retry policy; contract breaches are non-retryable; a failed case is recorded
  as `failed` with no partial response and no outbound row.
- **Passwords hashed, never echoed** — bcrypt at cost 12; the hash is read by
  one repository method and appears in no response or log.
- **No secrets in git** — `.env` is gitignored and holds the real admin
  credential and signing key; `.env.example` documents every variable and
  carries only placeholders for the synthetic seed accounts.

### Authentication in production (simplified in this MVP)

The MVP has roles and real operator identities but no authentication — see
*Identity* above for exactly what that means. In production, with Supabase:

1. **Supabase Auth** issues the operator's JWT. FastAPI verifies it (JWKS,
   `aud`/`exp`) in a dependency that replaces today's implicit trust and
   resolves `company_id` + role from the token's claims — never from the
   request body.
2. **Roles.** `viewer` reads cases; `operator` may approve, edit and reject;
   `admin` manages properties and policies. Enforced in the controller (the
   layer that already owns state transitions), not in routes.
3. **Row-level security.** Every tenant table gets
   `company_id NOT NULL` and a policy such as
   `USING (company_id = (auth.jwt() ->> 'company_id')::uuid)`. Reads go through
   the user's JWT so Postgres enforces isolation even if a query forgets a
   filter — `guest_messages`, `agent_runs`, `agent_events` and
   `simulated_outbound_messages` join to `properties.company_id`.
4. **The worker** is the one component that legitimately crosses tenants, so it
   uses a service role with RLS bypassed, restricted to the specific tables it
   writes, and audited. Guest-facing ingestion (a channel webhook) authenticates
   by signature, not by user JWT.

---

## Repository layout

```
src/
  agents/          the five ADK agents: definitions, instructions, DB-backed
                   tools, the model factory (fake ↔ Gemini ↔ LiteLLM), FakeLlm,
                   and the runner that validates every output
  services/        rules.py (prescreen + decision gate), pipeline.py (the
                   stages), dedup.py
  temporal/        workflow, activities, worker, client, shared payloads
  routes/          HTTP only            controllers/  use cases
  stores/database/ models, repositories, session
  models/          Pydantic contracts: API + agent outputs
  core/            settings (one root .env), logging, exceptions
frontend/src/      dashboard: CaseList, CaseDetail, DecisionPanel, TracePanel,
                   NewCaseForm — one api/client.ts owns the wire shape
tests/             services · stores · api · evals · temporal
scripts/seed.py    idempotent synthetic data
```

## Further reading

| Document | What it covers |
| --- | --- |
| **[SYSTEM.md](SYSTEM.md)** | the full system reference: architecture, a step-by-step trace of one message, every agent with its schema and tools, the model boundary, both deterministic gates, the Temporal design, the data model, and the technical-review questions answered — 13 diagrams |
| **[SYSTEM_AR.md](SYSTEM_AR.md)** | نفس الوثيقة بالعربية — the same document in Arabic |
| **[DECISIONS.md](DECISIONS.md)** | architectural trade-offs, what was cut and why, known risks, production roadmap |
| **[CONVENTIONS.md](CONVENTIONS.md)** | the rules this codebase holds itself to, for anyone extending it |
| **[AI_USAGE.md](AI_USAGE.md)** | which AI development tools were used and how their output was reviewed |
