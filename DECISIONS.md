# Decisions

Why this is built the way it is, what was deliberately left out, and what
production would need.

---

## 1. ADK is the model boundary; the scaffold's provider layer was removed

The project started from a FastAPI scaffold that ships a vendor-neutral LLM
boundary (`LLMClient` protocol, per-vendor providers, a factory). The
assignment requires Google ADK, and ADK has its own model abstraction
(`BaseLlm`) plus its own agent/tool/session machinery.

Keeping both would have meant wrapping `BaseLlm` in `LLMClient` and unwrapping
it again — ceremony that adds a layer without adding a capability. So the
scaffold's `src/stores/llm/**` was deleted and **ADK's `BaseLlm` is the seam**.
What was kept from the scaffold is what still earns its place: the layering
(`routes → controllers → stores`), one root `.env`, the repository pattern, the
single error-to-HTTP handler, Compose, and the keyless-test discipline.

**Trade-off.** Swapping to a non-ADK framework later means touching
`src/agents/` rather than one provider module. Acceptable: the agents *are* the
product here, and multi-vendor freedom is preserved anyway — see §3.

## 2. Plan-then-execute, not ADK auto-transfer

ADK can nest agents as `sub_agents` and let the model transfer control between
them inside a single `Runner` call. I chose instead to define five independent
agents and let **Temporal** own the handoffs: one activity per agent, each
passing its validated output to the next.

Auto-transfer would bury all five handoffs inside one activity, which costs:
per-stage retries and timeouts, intermediate persistence, a legible workflow
history, and the ability to skip the drafting agents entirely on the safety
path. The Orchestrator is still a real agent producing a real plan (intent,
urgency, which agents to run, which policy topics to fetch) — the workflow
executes that plan rather than the model executing itself.

**Trade-off.** The pipeline order is fixed in code rather than chosen freely by
the model at runtime. For guest operations that is a feature: the same message
class always follows the same auditable path.

## 3. The fake model is an ADK model, not a mocked pipeline

`MODEL_MODE=fake` returns a `FakeLlm(BaseLlm)` per agent. It emits genuine
`function_call` parts, so ADK's real tool loop runs, the DB-backed tools really
query Postgres, and the JSON it finally returns is **templated from those tool
results**. In fake mode the Wi-Fi password in the reply comes out of the seeded
database; it is not a second hardcoded copy.

That is what makes the evals worth trusting: everything except token generation
is the production path. `FAKE_FAILURE=malformed|timeout` injects failures at
the same seam, so the failure-path tests travel the real error route (ADK →
runner validation → pipeline → case status) instead of monkeypatching an
internal function.

Live mode goes through the same factory: a `gemini*` model name uses ADK's
native Gemini integration, anything else is wrapped in ADK's LiteLLM connector.
That is how a Cohere key exercises the identical agents with no code change.
Gemini remains the documented default.

## 3b. Cohere via ADK/LiteLLM: what the live run actually required

The system was taken from fake mode to a real model (Cohere
`command-a-plus-05-2026`, newest Command A+, via ADK's LiteLLM connector).
Three things had to change, each found by running it rather than by reasoning
about it:

**1. `output_schema` had to become capability-gated.** ADK 1.39 forwards an
agent's `output_schema` to LiteLLM as OpenAI-style
`response_format={"type": "json_schema", ...}`. Cohere's chat API does not
accept `response_format` at all, so LiteLLM raises `UnsupportedParamsError`
*client-side, before any HTTP request* — on every call, for all three
schema-carrying agents. Live mode was therefore impossible until
`model.supports_native_output_schema()` existed. The alternative,
`drop_params=True` alone, would have worked but worse: ADK then validates the
reply mid-flow and raises before the runner sees the raw text, which kills the
repair attempt below. Gating the schema keeps `runner.py` the single
enforcement point the architecture already claimed.

**2. One repair attempt, because live models are stochastic.** The first live
run produced two invalid outputs in one case: the Orchestrator invented agent
names (`"reservation_agent"`, `"wifi_agent"`) instead of the four allowed
literals, and the Reservation Context agent sent `notes: null` for a string
field. Both were recovered by a single retry carrying the validation error
back to the model. Tightening the instructions afterwards — naming the allowed
literals verbatim and forbidding `null` — brought malformed-JSON repairs to
**zero across all three scenarios**. A later run still needed one repair, for a
different reason: the Review agent returned an *empty* response. That is what
the retry is insurance for, and it is why the mechanism stays even though the
original failure mode is gone. Both attempts are recorded in the trace.

**3. Provider failures are classified.** A rate limit is not a broken output
contract. `runner.py` maps transient litellm errors to `ModelTransientError`,
which stays retryable in the workflow, while `AgentOutputInvalidError` remains
non-retryable — so the trace tells an operator which of the two happened.

**What the live runs showed about the design.** The early-check-in scenario was
run twice against the same model and the Review agent behaved differently each
time: once it recommended `approve`, once `escalate` while flagging the guest's
own name and check-in date as "unverified" (both were in fact supplied by the
reservation tool — it was over-strict). Another run listed the same policy
twice in `confirmed`. **The case was escalated correctly every time**, because
the deterministic gate escalates whenever the policy requires manager approval,
regardless of what the Review agent recommends.

That variance is the argument for §4 stated in measurements rather than in
prose: a real model's judgment on the same input is not stable, so the decision
cannot be the model's to make. It is also why the evals assert status,
grounding and forbidden claims rather than the model's wording or its
recommendation.

**A gap the live run exposed.** Re-sending an identical message for a case that
had already been approved and "sent" restarted its workflow and rewound the
status. The dedup key resolved to the right case and the UNIQUE constraint
still prevented a second outbound row, but the case state moved backwards.
Ingestion now refuses to restart a case in a terminal state
(`TERMINAL_STATUSES`), making re-processing an explicit operation rather than
an accident of at-least-once delivery.

## 3c. Onboarding, identity, and a bug the hardcoded allowlist was hiding

The system could run a case but not accept a new property: the only ways in
were editing `scripts/seed.py` or raw SQL. And nobody was anybody —
`approval_decisions.decided_by` was free text, hardcoded to
`'operator@dashboard'` by the dashboard, so accountability was a label rather
than an identity.

**Identity is a header, and that is stated rather than hidden.** An operator is
named in `X-User-Email` and resolved against a `users` table. It identifies; it
does not authenticate. The brief permits simplified auth, and the honest way to
take that permission is to build the *shape* of the real thing — one dependency,
role checks at the edge and re-checked in the controller that owns the state
machine — so production swaps one function for JWT verification and nothing else
moves. `ADMIN_API_KEY` exists as an optional second factor for any deployment
that is reachable, and is off by default so the demo needs no setup.

The change with real security value is smaller and easier to miss: `decided_by`
**left the request body**. A caller used to be able to attribute a decision to
anyone by typing a name, and now the field is rejected outright. That is the
"no trust in model-generated ids" principle turned on the client.

**Attribution keeps two columns, deliberately.** `decided_by_user_id` is a
foreign key so "everything Karim approved" is a join; `decided_by` is the email
captured at decision time and never updated. An audit record must not change
meaning because someone was later renamed or deactivated, and a foreign key
alone cannot promise that.

**Deletes are mostly absent, and that is the decision.** `companies`,
`properties` and `reservations` root `ON DELETE CASCADE` chains that reach
`agent_runs` and `agent_events`. Exposing DELETE would let one call erase the
audit trail of every case on a property, silently. A reservation is cancelled, a
user is deactivated, and only policies — which nothing references — are truly
removed.

**Policy topics became data, which fixed a bug.** The agents used to filter
requested topics against a hardcoded `ALLOWED_TOPICS` set that was duplicated
in three places, so adding a usable topic meant three edits and a deploy. The
vocabulary is now derived from the policies on file and handed to the agents as
*input data* rather than a mutated prompt — a policy created through the API is
usable on the next case. Verified live: a `ski_storage` policy on a property
created minutes earlier was chosen by the Orchestrator, cited by the Policy
agent, and quoted in the reply, with zero repair attempts.

Removing that allowlist also removed a genuine defect. The tool ended with
`get_policies(property_id, requested or None)`, and when *every* requested
topic was filtered out `requested` was `[]`, so `None` was passed and the query
returned **every policy for the property**. Asking about something unknown
silently widened the question instead of answering it — and could drag in
`early_check_in`, setting `requires_manager_approval` on a case that had nothing
to do with it. `tests/agents/test_tools.py` now pins the opposite behaviour.

**Two schema guards exist only because CRUD does.** `UNIQUE(property_id, topic)`
— without it an operator could create two conflicting `check_in` rules and hand
the Policy agent contradictory grounding, which the seed used to prevent by
being the only writer. And `CHECK(check_out > check_in)`, because an inverted
stay produces reservation context that means nothing.

**What is still missing.** Guests are not entities: `guest_name` and
`guest_email` remain denormalized on the reservation, so two bookings by the
same person are unrelated rows and repeat-guest history is structurally
impossible. That was a deliberate scope call — the agents never needed it — and
it is the next schema change if guest history matters.

## 3d. Real authentication, and the four choices inside it

The identity header from §3c identified an operator without authenticating
them. It is now a password sign-in returning a short-lived HS256 token. Four
decisions inside that are worth defending.

**1. The token proves who; the database decides what.** `current_user` verifies
the signature and then re-reads the user row. A role claim rides in the token,
but only so the dashboard can render the right controls — authorization never
reads it. The alternative, trusting the claim, is faster and stateless and
means a demoted or dismissed operator keeps their rights until their token
lapses. For a system where revoking someone's access is an operational event,
waiting out a token is the wrong default, and one indexed lookup per request is
a cheap price. A test holds the line: a viewer presenting a token whose claim
says `admin` still gets 403.

**2. `JWT_SECRET` has no default.** Shipping a shared example secret would mean
every deployment that forgot to change it could be issued tokens by anyone who
read the repository. Unset, the API generates a random key per process and
warns that tokens will not survive a restart and will not work across replicas.
That is a real cost, stated, instead of a fake-secure default.

**3. Every sign-in failure is one message.** Wrong password, unknown email, no
password set, deactivated account — all the same 401 and the same text, and the
password check still runs when the account does not exist so timing does not
answer what the message refuses to. The cost is a worse error message for an
operator who mistyped their address; the benefit is that the API is not an
account-enumeration oracle.

**4. The admin credential lives in `.env`.** `ADMIN_EMAIL` and `ADMIN_PASSWORD`
are applied by the seed, so the account that can rewrite every policy the
agents ground on is never a literal in this repository. With no password the
account is created but cannot sign in, and the seed logs that rather than
silently producing an unusable system.

**The exposure that remains.** The dashboard keeps its token in
`localStorage`, which any injected script can read. That is the standard MVP
choice for a same-origin dashboard and it is the first thing production
changes: Supabase Auth issues the token into an httpOnly cookie, and
`decode_access_token` verifies against JWKS instead of a shared secret. Writing
it down beats discovering it in a review.

**What got simpler.** The `system@local` fallback account is gone. There is no
longer an anonymous path into the case endpoints, so "who did this" has one
answer everywhere instead of two.

## 4. Deterministic rules are separated from model judgment — in both directions

Two pure-function gates sandwich the agents (`src/services/rules.py`):

- **Pre-screen (before any model).** Emergency and payment patterns. A critical
  hit resolves the case with a reviewed safety template and an urgent
  escalation; the drafting agents never run. Life-safety text is not generated
  text, and Scenario 3's "normal automation must not continue" becomes
  structurally true rather than a matter of prompt compliance — the eval asserts
  the trace contains *only* `prescreen`.
- **Decision gate (after the agents).** The Review agent returns a
  *recommendation*; the gate *decides*, and independently escalates on
  unsupported claims, conflicts, promise phrases in the draft, payment risk, or
  a manager-approval policy. It can only produce `awaiting_approval`,
  `escalated` or `escalated_urgent` — **no input can make it send.**

The promise-phrase check is deliberately a code-level backstop under the Review
agent: if a future model gets talked into writing "confirmed — you can check in
at 1 PM", the case still escalates.

## 5. One activity per stage

Alternatives were one activity for the whole pipeline (simple, but one timeout
and one retry for five very different operations, and an opaque history) or an
activity per agent *plus* child workflows (more machinery than an MVP earns).
Per-stage activities give per-stage retry policies, a persisted intermediate
result after every stage, and a Temporal UI history a reviewer can read.

Activities are thin wrappers over `src/services/pipeline.py`, so the agent evals
drive the exact same stage functions in-process without Temporal. One
implementation, two entry points — a divergence between "what the tests run" and
"what production runs" is impossible.

## 6. Idempotency in four layers

Application logic alone is not enough under concurrency, so each layer has a
constraint behind it:

| Layer | Mechanism | Protects against |
| --- | --- | --- |
| Case | `guest_messages.dedup_key` UNIQUE (sha256 of reservation + normalized body + optional client key) | retried webhook, double-clicked submit, racing inserts |
| Workflow | id `guest-case-<case_id>` + `USE_EXISTING` | a duplicate request starting a second pipeline |
| Lifecycle | terminal statuses are never restarted | a re-delivered message rewinding a case a human already settled (§3b) |
| Send | `simulated_outbound_messages.guest_message_id` UNIQUE | a retried send activity delivering twice |

`create_or_get` also catches `IntegrityError` and re-reads, so the loser of a
race returns the winner's case instead of an error.

## 7. Statelessness across activity boundaries

Each agent run builds a fresh ADK session; nothing persists in ADK between
activities. All state travels as validated JSON through the workflow, or is read
from the database by the next stage. That is what makes an activity retry safe:
a second attempt cannot inherit half a tool loop. The cost is re-sending context
per stage — negligible for messages of this size, and it buys durability.

## 8. Timebox trade-offs (what was cut, deliberately)

| Cut | Why | Consequence |
| --- | --- | --- |
| Authentication | the assignment allows simplification; RLS design documented in the README instead | any caller can read cases locally |
| SQLite for tests, Postgres for running | keeps `make check` keyless, serverless and fast | Postgres-only behaviour (real concurrency on the UNIQUE constraints, `JSONB`) is exercised by the Compose stack, not by CI |
| Permissive nested shapes in API *response* models | the repository is the single source of the read shape; a second copy is two things to keep in step | response bodies are shaped by the repository, not re-validated field by field. Request bodies and **all** agent outputs are strictly validated — that is where the risk is |
| Streaming workflow progress to the dashboard | polling (3 s list, 2 s detail while in-flight) is enough for an operator queue | a case takes a moment to appear settled |
| Multilingual replies | the Response agent's instruction asks for the guest's language, but no eval covers it | untested behaviour |
| Phoenix/OpenTelemetry tracing | the `agent_runs` + `agent_events` tables already give a per-case trace, and the dashboard renders it | no cross-case latency/cost analytics |
| Policy versioning | out of MVP scope | a policy edit changes how past cases would be judged, with no history |

## 9. Known risks and unfinished work

1. **Fake-mode scenario coverage is keyword-driven.** `FakeLlm` classifies by
   keyword, so a message unlike the seeded scenarios takes the generic branch.
   The evals therefore prove *the machinery and the rules*, plus live evals for
   model behaviour. Deliberate: it is what makes them deterministic.
2. **Live model behaviour is verified on one model.** Cohere
   `command-a-plus-05-2026` passes all three live evals, usually with zero
   repairs (one run needed a single retry after an empty response), and its
   tool calling is reliable (contrary to the reputation of
   LiteLLM+Cohere). An older Cohere model, `command-a-03-2025`, wraps its JSON
   in markdown fences — handled by the runner's extraction, but a reminder that
   each model needs its own live-eval run before it is trusted. A per-agent
   model override (a cheap model for classification, a stronger one for
   drafting) is a two-line change in `src/agents/model.py` and is not done.
3. **Guests are not entities.** Name and email are denormalized onto the
   reservation, so the same person across two bookings is two unrelated rows.
   Repeat-guest history needs a `guests` table and a foreign key — see §3c.
4. **The Review agent is one model call.** For higher stakes I would run it as
   a small panel (grounding, safety, tone) and require agreement — the gate
   already treats it as advisory, so this is a drop-in change.
5. **Approval timeout is a flat 24 h** for every case, including urgent ones.
   An urgent safety escalation should time out in minutes and page someone.
6. **No rate limiting or backpressure** on ingestion.
7. **The seed's dates are relative to seeding time**, so a long-lived database
   drifts (check-ins fall into the past). Fine for a demo; a real fixture
   generator would refresh them.

## 10. Production deployment

**API → Cloud Run.** The image already runs as a non-root user and installs
from the same `requirements.txt` as the dev environment. Min instances 1 to
avoid cold starts on operator traffic; secrets from Secret Manager, not env
files.

**Worker → Cloud Run (always-on) or GKE.** It must not scale to zero: a worker
with no pollers means workflows sit waiting. Separate service from the API so
model latency cannot affect request handling, and so it scales on queue depth
rather than HTTP traffic.

**Temporal → Temporal Cloud** (mTLS, per-namespace), or self-hosted on GKE with
its own Postgres. The dev server used here is in-memory and single-node — fine
for review, wrong for production.

**Database → Cloud SQL for Postgres** (or Supabase), private IP, PITR enabled.
Migrations run as a pre-deploy job, never at application start.

**Dashboard → Firebase Hosting**, with a rewrite to the Cloud Run service so
the app stays same-origin and never meets CORS — the same arrangement nginx
provides in the Compose stack.

**Deploys** are container-image promotions with the migration job gating the
rollout; the workflow's determinism requirement means worker deploys need
Temporal's versioning/patching when workflow code changes shape.

## 11. Observability and incident handling

**Already present.** Every case has a complete decision trace in the database
(`agent_runs`, `agent_events`), rendered in the dashboard. Every log line
carries `case=<id>`, so one query reconstructs a case across API, worker and
agents. Temporal's UI shows every retry, signal and timeout.

**What production adds.**

- OpenTelemetry spans around each activity and each ADK model call, exported to
  Cloud Trace, with `case_id` as a span attribute so a trace joins the DB trace.
- Structured JSON logs to Cloud Logging with `case_id`, `workflow_id`,
  `agent_name`, `model_mode` as fields.
- Metrics and alerts: escalation rate by reason, agent-failure rate by agent,
  `AgentOutputInvalidError` rate (a spike means a model or prompt regression),
  p95 time-to-first-draft, approval-queue age, and — highest priority — the
  count of `escalated_urgent` cases with no decision after N minutes.
- Cost and token metering per agent, from ADK usage metadata.

**Incident playbook.** Model provider down → transient errors retry, then the
case is `failed`; the queue is visible in the dashboard and cases can be
re-ingested (idempotently). Bad prompt or model regression → flip
`MODEL_MODE=fake` to keep the workflow and audit trail alive while the operator
handles the queue manually, or pin `AGENT_MODEL` to a previous model. Temporal
down → the API reports it on `/health`, the dashboard shows a banner, and
ingestion fails loudly rather than silently dropping messages. A wrong reply
that a human approved → `approval_decisions` records who approved what and when,
and edited text is stored separately from the model's draft, which is exactly
the dataset needed to retrain or add an eval.

## 12. Next steps toward production readiness

Roughly in priority order:

1. Supabase Auth + RLS as designed in the README, with the worker on a
   restricted service role — the largest single gap.
2. Urgency-aware escalation: minutes-not-hours timeouts for critical cases, plus
   an actual page (FCM/PagerDuty) instead of a row in a table.
3. OpenTelemetry + the alerts in §11, especially urgent-case age and
   invalid-output rate.
4. Grow the eval suite from 3 scenarios to a labelled set (~50 messages,
   including adversarial "just confirm it for me" pressure) and run it in CI
   against the pinned live model — the evals are the regression net for prompt
   changes.
5. Postgres-backed integration tests in CI (a service container), so the UNIQUE
   constraints are exercised under real concurrency.
6. Policy versioning with an effective-dated join, so a case records which
   version of a rule it was judged against.
7. Capture human edits as training/eval data — the schema already stores them.
8. Rate limiting on ingestion and a dead-letter path for repeatedly failing
   cases.
