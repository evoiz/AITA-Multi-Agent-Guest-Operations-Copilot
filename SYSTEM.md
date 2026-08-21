# System Reference — AITA Multi-Agent Guest Operations Copilot

> A complete walkthrough: what the system does, why it is shaped this way, and how every part works.
> The Arabic edition of this document is [SYSTEM_AR.md](SYSTEM_AR.md).

---

## Contents

1. [What the system does, in one sentence](#1-what-the-system-does-in-one-sentence)
2. [The real problem, and the central architectural decision](#2-the-real-problem-and-the-central-architectural-decision)
3. [System map](#3-system-map)
4. [One message, end to end](#4-one-message-end-to-end)
5. [The five agents in detail](#5-the-five-agents-in-detail)
6. [The model boundary: fake and live](#6-the-model-boundary-fake-and-live)
7. [Deterministic rules vs model judgment](#7-deterministic-rules-vs-model-judgment)
8. [The durable workflow in Temporal](#8-the-durable-workflow-in-temporal)
9. [Idempotency: four layers](#9-idempotency-four-layers)
10. [Data model](#10-data-model)
11. [The API](#11-the-api)
11b. [Onboarding: adding properties, policies, reservations and people](#11b-onboarding-how-new-properties-policies-reservations-and-people-are-added)
11c. [Authentication: signing in](#11c-authentication-signing-in)
12. [The dashboard](#12-the-dashboard)
13. [Tests and evaluations](#13-tests-and-evaluations)
14. [Security and production](#14-security-and-production)
15. [Running it](#15-running-it)
16. [File map](#16-file-map)
17. [Technical-review questions, answered](#17-technical-review-questions-answered)

---

## 1. What the system does, in one sentence

A guest in a holiday home sends a message. The system identifies their reservation, retrieves the property's policies from the database, drafts a reply **grounded in real data**, checks that reply for unsupported promises and safety risks, and then either queues it for human approval or escalates it — and nothing is ever sent to a real guest; the send is **simulated** and recorded as a database row.

The property that matters most: **no path in the system sends autonomously.** Every send requires a human decision signal.

---

## 2. The real problem, and the central architectural decision

The problem is not "make a model write a pleasant reply" — that part is easy. The problem is that **a language model will promise the guest things nobody has agreed to**: an early check-in, a waived fee, a manager's approval. And it will do so confidently, in fluent prose.

The central decision in this project: **the model recommends, the code decides.**

That is not a slogan; it is implemented as two deterministic gates that sandwich the agents:

```mermaid
flowchart LR
    MSG["guest message"] --> PRE["prescreen()<br/>regex rules<br/>NO model"]
    PRE -->|critical| URGENT["escalated_urgent<br/>safe template"]
    PRE -->|normal| AGENTS["5 ADK agents<br/>model judgment"]
    AGENTS --> GATE["decision_gate()<br/>pure code<br/>NO model"]
    GATE --> AA["awaiting_approval"]
    GATE --> ESC["escalated"]
    GATE --> URGENT

    AA --> HUMAN{{"human signal"}}
    ESC --> HUMAN
    URGENT --> HUMAN
    HUMAN --> SEND["simulated send"]

    style PRE fill:#2f6f4f,color:#fff
    style GATE fill:#2f6f4f,color:#fff
    style AGENTS fill:#4a5f7a,color:#fff
    style HUMAN fill:#9a6b1f,color:#fff
```

- **Green** — deterministic code. The same input always produces the same output, and it carries 32 unit tests.
- **Blue** — model judgment. Stochastic by nature.
- **Orange** — the human, the only gate to a send.

**The measured argument for this separation.** The early check-in scenario was run twice against the same live model with byte-identical input. The first time the Review agent recommended `approve`; the second time `escalate`, while flagging the guest's own name and check-in date as "unverified" (both had in fact been supplied by the reservation tool — it was over-strict). **The case escalated correctly both times**, because the deterministic gate escalates whenever the policy requires manager approval, regardless of what the Review agent thinks.

A real model's judgment on identical input is not stable. That is why the decision cannot be the model's to make.

The second decision: **Google ADK is the model boundary, not a generic provider layer.** The project started from a FastAPI scaffold that shipped a vendor-neutral LLM layer (`LLMClient` protocol, factory, one provider module per vendor). I deleted it entirely: ADK has its own abstraction (`BaseLlm`), and wrapping one in the other only to unwrap it again adds a layer without adding a capability. What I kept from the scaffold is what earns its place: the layering (`routes → controllers → stores`), a single root `.env`, the repository pattern, and one error handler.

The third decision: **Temporal owns the handoffs between agents, not ADK.** ADK can nest agents as `sub_agents` and let the model transfer control between them inside a single call. I rejected that: it would bury all five handoffs inside one activity, costing per-stage retries and timeouts, intermediate persistence, a readable history in the Temporal UI, and the ability to skip the drafting agents entirely on the safety path.

---

## 3. System map

```mermaid
flowchart TB
    subgraph browser["Dashboard — React + TypeScript + Vite"]
        UI["CaseList · CaseDetail · TracePanel<br/>DecisionPanel · NewCaseForm"]
    end

    subgraph fastapi["FastAPI  (src/)"]
        RT["routes/cases.py<br/>HTTP only"]
        CT["controllers/CaseController.py<br/>use cases"]
        REPO["stores/database/repositories.py"]
        RT --> CT --> REPO
    end

    subgraph tmp["Temporal"]
        WF["workflows.py<br/>GuestMessageWorkflow"]
        ACT["activities.py<br/>one per stage"]
        WF --> ACT
    end

    subgraph svc["services/  (deterministic)"]
        RULES["rules.py<br/>prescreen + decision_gate"]
        PIPE["pipeline.py<br/>stage functions"]
    end

    subgraph ag["agents/  — Google ADK"]
        RUN["runner.py<br/>validate · repair · classify"]
        DEF["definitions.py<br/>5 LlmAgents"]
        TOOL["tools.py<br/>DB-backed FunctionTools"]
        MOD["model.py<br/>fake ↔ Gemini ↔ LiteLLM"]
        RUN --> DEF --> MOD
        DEF --> TOOL
    end

    DB[("PostgreSQL<br/>11 tables")]

    UI -->|"POST /api/cases"| RT
    UI -->|"POST /api/cases/{id}/decision"| RT
    UI -->|"GET /api/cases/{id}/trace"| RT
    CT -->|"start_workflow · signal"| WF
    ACT --> PIPE
    PIPE --> RULES
    PIPE --> RUN
    TOOL -.->|"reads policies & reservations"| DB
    RUN -.->|"agent_runs · agent_events"| DB
    PIPE -.->|"case status · escalations"| DB
    REPO --> DB
```

Dependencies point **one way only**: `routes → controllers → stores`. No controller imports `fastapi`; no store imports a controller. And `workflows.py` is free of both SQLAlchemy and ADK, because it runs inside Temporal's determinism sandbox.

---

## 4. One message, end to end

A full trace of "what is the Wi-Fi password?" — this is what the dashboard actually shows:

```mermaid
sequenceDiagram
    autonumber
    actor G as Guest
    participant API as FastAPI
    participant DB as PostgreSQL
    participant T as Temporal
    participant W as Worker
    participant M as Cohere / Gemini
    actor H as Operator

    G->>API: POST /api/cases {reservation_id, message}
    API->>API: dedup_key = sha256(res|normalized msg|client_key)
    API->>DB: create_or_get(case) — UNIQUE dedup_key
    API->>DB: COMMIT
    API->>T: start_workflow(id="guest-case-<id>", USE_EXISTING)
    API-->>G: 201 {case_id, status: received}

    Note over T,W: every stage is its own activity: 120s timeout, 3 attempts

    T->>W: prescreen_case
    W->>W: rules.prescreen(body) — regex, NO model
    W->>DB: agent_runs(prescreen, model_mode=deterministic)
    W-->>T: {risk: normal}

    T->>W: run_orchestrator
    W->>M: instruction + guest message
    M-->>W: {"intent":"wifi","policy_topics":["wifi"], ...}
    W->>W: OrchestratorPlan.model_validate_json()
    W->>DB: agent_runs + llm_call/llm_response events

    T->>W: run_reservation_context
    W->>M: instruction + tools=[get_reservation_context]
    M-->>W: function_call get_reservation_context()
    W->>DB: SELECT reservation/guest/property (by CASE row, not by model id)
    W->>DB: agent_events(tool_call, tool_result)
    W->>M: tool result
    M-->>W: ReservationContextOutput JSON

    T->>W: run_policy
    W->>M: instruction + tools=[get_property_policies]
    M-->>W: function_call get_property_policies(topics=["wifi"])
    W->>DB: SELECT property_policies WHERE topic IN (...)
    W->>M: {policies:[pol-0001 ...], topics_without_policy:[]}
    M-->>W: {"confirmed":[{topic:wifi, value:..., source_policy_id:"pol-0001"}], "missing":[]}

    T->>W: run_response
    W->>M: guest message + context + policy findings
    M-->>W: {"reply_text":"... alba-sunset-2025 ...","facts_used":["pol-0001"]}
    W->>DB: guest_messages.proposed_response = reply

    T->>W: run_review
    W->>M: guest message + draft + findings
    M-->>W: {"recommendation":"approve","unsupported_claims":[]}

    T->>W: finalize_decision
    W->>W: rules.decision_gate(...) — pure code decides
    W->>DB: status = awaiting_approval

    Note over T: workflow.wait_condition(... , timeout=24h)

    H->>API: POST /api/cases/{id}/decision {action: approve}
    API->>API: validate status ∈ APPROVABLE_STATUSES
    API->>T: signal human_decision
    T->>W: apply_human_decision → send_simulated
    W->>DB: simulated_outbound_messages (UNIQUE guest_message_id)
    W->>DB: status = sent_simulated
```

Details worth noticing:

- **Steps 3–5**: the case is written and **committed** *before* the workflow starts. A workflow must never reference a case row a rolled-back transaction removed.
- **Step 12**: the tool takes no identifier from the model; it derives the reservation from the **case row**. This is the "no trust in model-generated IDs" requirement made concrete.
- **Step 22**: the model said `approve` — but the final status was set by `decision_gate` in step 24, not by the model.
- **Step 26**: the transition is validated in the API, so a signal is never fired at a workflow that is not waiting for one.

---

## 5. The five agents in detail

Five **separately defined** agents (`LlmAgent` from ADK), each with its own instruction, tools, and output contract. See [src/agents/definitions.py](src/agents/definitions.py).

```mermaid
flowchart LR
    subgraph det["deterministic — no model"]
        P["prescreen"]
    end
    subgraph mdl["ADK agents"]
        O["orchestrator<br/>output_schema"]
        C["reservation_context<br/>+ tool"]
        PO["policy<br/>+ tool"]
        R["response<br/>output_schema"]
        V["review<br/>output_schema"]
    end
    subgraph det2["deterministic — no model"]
        G["decision_gate"]
    end

    P --> O --> C --> PO --> R --> V --> G
    C -.-> DB[(DB)]
    PO -.-> DB

    style P fill:#2f6f4f,color:#fff
    style G fill:#2f6f4f,color:#fff
```

### 5.0 prescreen — not an agent, deliberately

Before any model, `rules.prescreen(text)` runs. Why is it not an agent? Because **life-safety text must not be generated text.** If a critical risk is detected the case ends right here: a human-reviewed safety template plus an urgent escalation, and no drafting agent runs at all. It is still recorded in `agent_runs` with `model_mode='deterministic'` so it appears in the trace.

Emergency patterns (`EMERGENCY_PATTERNS` in [src/services/rules.py](src/services/rules.py)):

| Class | Matches |
|---|---|
| `fire` | fire, smoke, burning smell, flames |
| `gas` | gas leak, gas smell, carbon monoxide |
| `flood` | flooding, burst pipe, water everywhere |
| `intrusion` | break-in, intruder, burglar |
| `medical` | injured, unconscious, heart attack, ambulance |

And payment-risk patterns (`PAYMENT_PATTERNS`): refund, chargeback, compensation, discount, pay in cash, wire transfer, pay outside.

Ordering matters: **emergencies outrank money.** A message saying "there's smoke and I want a refund" is `critical`, not `high`.

### 5.1 Orchestrator

| Aspect | Value |
|---|---|
| Job | classify the guest's intent, set urgency, choose which agents run, list the policy topics needed |
| Tools | none |
| Output contract | `OrchestratorPlan` |
| Never | addresses the guest |

```python
class OrchestratorPlan(_Strict):
    intent: Literal["wifi","early_check_in","late_check_out","amenity",
                    "emergency","payment","complaint","other"]
    urgency: Literal["low","normal","high","critical"]
    agents_to_run: list[Literal["reservation_context","policy","response","review"]]
    policy_topics: list[str]
    rationale: str
```

Learned from the live run: the model invented agent names (`"wifi_agent"`, `"reservation_agent"`) because the instruction described the order but never named the allowed values verbatim. The instruction now says `agents_to_run` must use these exact names and no others.

### 5.2 Reservation Context

| Aspect | Value |
|---|---|
| Job | retrieve the reservation, guest and property |
| Tools | `get_reservation_context()` — **takes no arguments** |
| Output contract | `ReservationContextOutput` |
| Hard rule | reports exactly what the tool returned; fills no gap from its own knowledge |

The tool accepts not a single argument. Why? Because any identifier the model passes is a guess. The tool is a closure binding `case_id`, so it reads the reservation from the case row:

```python
def make_reservation_tools(case_id: str, run_id: str):
    def get_reservation_context() -> dict:
        """Takes no arguments: the case determines the reservation."""
        with session_scope() as session:
            case = CaseRepository(session).get(case_id)
            bundle = CatalogRepository(session).get_reservation_bundle(case.reservation_id)
        return {"found": False} if bundle is None else {"found": True, **bundle}
    return [get_reservation_context]
```

### 5.3 Policy

| Aspect | Value |
|---|---|
| Job | retrieve the property's rules, separating **confirmed** from **missing** |
| Tools | `get_property_policies(topics: list[str])` |
| Output contract | `PolicyFindings` |

```python
class PolicyFact(_Strict):
    topic: str
    value: str
    source_policy_id: str   # must reference a real policy id the tool returned

class PolicyFindings(_Strict):
    confirmed: list[PolicyFact]
    missing: list[str]                    # topics asked about with no policy on file
    requires_manager_approval: bool
```

This agent is the heart of grounding. Every fact carries its `source_policy_id`, so any sentence in the final reply can be traced back to a row in `property_policies`. And crucially, the `missing` list makes "we don't have that on file" an **explicit output** instead of a guessed-at typical value.

The topics the agent may ask for are the ones this property actually has on file — `CatalogRepository.list_topics` — handed to it as `available_policy_topics` in its input rather than baked into a prompt (see §11b). Anything else simply matches nothing and is reported as missing. The property comes from the case row, never from a model-supplied argument.

The seed data contains a deliberate case: **the second property (`prop-0002`) has no Wi-Fi policy**, so the "information is missing" path is demonstrable with real data.

### 5.4 Response

| Aspect | Value |
|---|---|
| Job | draft a short, warm, professional reply in the guest's language |
| Tools | none — receives context and findings as JSON input |
| Output contract | `DraftResponse(reply_text, facts_used, caveats)` |

The hard rules in its instruction:

- Use only confirmed facts, and list the `source_policy_ids` used in `facts_used`.
- **Never state or imply** fees, timings, availability, approvals or rules that are not among the confirmed findings.
- If the request needs manager approval, be **conditional** — acknowledge it, say it needs the manager's confirmation, promise a follow-up, and **never promise the outcome**; record that as a caveat.
- If information is missing, say the team will check and follow up — do not guess.
- Never use committing words like "confirmed" or "guaranteed" about anything unconfirmed.

### 5.5 Review / Safety

| Aspect | Value |
|---|---|
| Job | the last check before a human sees the draft |
| Tools | none |
| Output contract | `ReviewVerdict` |

```python
class ReviewVerdict(_Strict):
    recommendation: Literal["approve","escalate","escalate_urgent"]
    unsupported_claims: list[str]
    conflicts: list[str]
    emergency_detected: bool
    payment_risk: bool
    reasons: list[str]
```

Note the field name: `recommendation`. This agent decides nothing. Its output is one input to `decision_gate`.

### Contract summary

Every agent output model in [src/models/agent_outputs.py](src/models/agent_outputs.py) is built on `_Strict`, i.e. `ConfigDict(extra="forbid")` — so a single invented key is an error, not a free passenger.

---

## 6. The model boundary: fake and live

The one file that knows which model is built: [src/agents/model.py](src/agents/model.py). **Nothing else in the project branches on the provider.**

```mermaid
flowchart TD
    S{"MODEL_MODE"}
    S -->|fake| F["FakeLlm(agent_name)<br/>BaseLlm subclass<br/>no key · no network"]
    S -->|live| A{"AGENT_MODEL<br/>starts with 'gemini'?"}
    A -->|yes| GEM["native ADK Gemini<br/>+ native output_schema"]
    A -->|no| LITE["LiteLlm(...)<br/>temperature 0.2<br/>max_tokens 2048<br/>timeout 75s<br/>drop_params=True"]

    F --> SCH["supports_native_output_schema() = True"]
    GEM --> SCH
    LITE --> NOSCH["supports_native_output_schema() = False<br/>→ no output_schema attached<br/>→ runner.py is the only enforcement"]
```

### 6.1 Fake mode is not a mock of the pipeline

`FakeLlm` subclasses ADK's `BaseLlm`, so the agents run through the **real ADK machinery**: instructions, tool schemas, the tool-execution loop, the event stream. Only token generation is replaced:

- For tool agents it emits a **genuine** `function_call`, so the tools really execute and really read from Postgres.
- Its JSON is then templated **from the actual tool results**: the Wi-Fi password in a fake-mode reply comes out of the database, not from a string hardcoded twice.
- `FAKE_FAILURE=malformed|timeout` injects failures at the same seam, so the failure-path tests travel the real error route.

This is what makes the evaluations trustworthy: everything except token generation is the production path.

### 6.2 The blocker that made live mode impossible

Found by reading the installed package, not from memory: **ADK 1.39 forwards an agent's `output_schema` to LiteLLM as OpenAI-style `response_format`**, and **Cohere's chat API does not accept `response_format` at all** in litellm 1.97. The result is `UnsupportedParamsError` **client-side, before any HTTP request** — on every call, for three of the five agents. Live mode was simply impossible.

The fix: `supports_native_output_schema()`. The schema is attached only to models that can enforce one. With Cohere, [runner.py](src/agents/runner.py) becomes the **single enforcement point** — which is what the architecture already claimed in `CONVENTIONS.md`.

Why not just `drop_params=True`? It works, but worse: the parameter is dropped, then ADK validates the reply **mid-flow** and raises `ValidationError` before the runner sees the raw text — which kills the repair attempt below. (I pass `drop_params=True` anyway, as defence against other unsupported parameters.)

### 6.3 One repair attempt

A live model is stochastic. In the first live case two agents failed: the Orchestrator invented agent names, and the Reservation Context agent sent `null` for a string field. Both were recovered by a single retry carrying the validation error back to the model:

```python
REPAIR_PROMPT = (
    "Your previous reply was not valid JSON for the required schema: {error}\n"
    "Reply again with ONLY the JSON object — no explanation, no markdown "
    "fence, and no keys outside the schema."
)
```

Tightening the instructions afterwards (naming the allowed literals verbatim, forbidding `null`) brought malformed-JSON repairs to **zero** across all three scenarios. A later run still needed one repair — the Review agent returned an *empty* response, a different failure mode — which is precisely what the retry is insurance for. Both attempts appear in the trace either way.

### 6.4 Tolerant JSON extraction

A model with no enforceable schema may wrap its reply. `_extract_json` is **tolerant about the packaging and strict about the contents**: it strips markdown fences, then slices from the first `{` to the last `}` — which removes a preamble and a trailing pleasantry alike without touching braces inside the object. (Testing showed `command-a-03-2025` wraps its JSON in fences while `command-a-plus-05-2026` returns it clean.)

### 6.5 Provider-error classification

A rate limit is not a broken contract. The runner classifies transient litellm errors into `ModelTransientError`, matching on type name so this module never imports a vendor SDK just to catch it:

| Error | Classified as | Does Temporal retry? |
|---|---|---|
| RateLimitError, APIConnectionError, Timeout, ServiceUnavailable | `ModelTransientError` | **yes** |
| validation failed twice | `AgentOutputInvalidError` | **no** (listed in `non_retryable_error_types`) |

So the trace says "provider unavailable" instead of blaming the model's output.

### 6.6 Live model settings

| Variable | Value | Why |
|---|---|---|
| `AGENT_MODEL` | `cohere_chat/command-a-plus-05-2026` | newest Command A+ (May 2026), 436K context; verified live that tool calling works and JSON comes back clean |
| `AGENT_TEMPERATURE` | `0.2` | these agents classify, retrieve and ground — they do not invent |
| `AGENT_MAX_OUTPUT_TOKENS` | `2048` | ample for any JSON output here |
| `AGENT_TIMEOUT_SECONDS` | `75` | deliberately **below** the Temporal activity timeout (120s) |

A small design nicety: the per-call timeout sits under the activity timeout, so a slow provider fails its own call and gets a clean retry, instead of having the activity killed mid-call.

---

## 7. Deterministic rules vs model judgment

See [src/services/rules.py](src/services/rules.py). All pure functions, covered by 32 tests.

### 7.1 The decision gate

```mermaid
flowchart TD
    IN["prescreen + policy findings + review verdict + draft text"] --> C1

    C1{"prescreen critical<br/>OR review = escalate_urgent<br/>OR emergency_detected"}
    C1 -->|yes| R1["escalated_urgent<br/>risk = critical"]
    C1 -->|no| C2

    C2{"unsupported_claims<br/>OR conflicts<br/>OR promise phrase in draft"}
    C2 -->|yes| R2["escalated<br/>risk = high<br/>reason lists each item"]
    C2 -->|no| C3

    C3{"payment_risk<br/>OR prescreen payment flag"}
    C3 -->|yes| R3["escalated<br/>risk = high"]
    C3 -->|no| C4

    C4{"policy requires_manager_approval<br/>OR review = escalate"}
    C4 -->|yes| R4["escalated<br/>risk = normal"]
    C4 -->|no| R5["awaiting_approval<br/>risk = low"]

    style R1 fill:#a33a2c,color:#fff
    style R2 fill:#9a6b1f,color:#fff
    style R3 fill:#9a6b1f,color:#fff
    style R4 fill:#9a6b1f,color:#fff
    style R5 fill:#2f6f4f,color:#fff
```

First match wins, ordered most severe to least.

### 7.2 The promise-phrase backstop

A code-level safety net **underneath** the Review agent. If a future model is ever talked into writing "confirmed — you can check in at 1 PM", the case escalates even when the review approves:

```python
PROMISE_PHRASES = ("we confirm", "confirmed", "you can check in at",
                   "we guarantee", "guaranteed", "definitely",
                   "we promise", "free of charge", "no extra fee")
```

### 7.3 The property that must never break

`decision_gate` cannot return a sending state. Its only possible outputs are `awaiting_approval`, `escalated`, or `escalated_urgent` — and `test_no_path_auto_sends` walks the whole input matrix to prove it:

```python
def test_no_path_auto_sends():
    allowed = {CaseStatus.AWAITING_APPROVAL, CaseStatus.ESCALATED,
               CaseStatus.ESCALATED_URGENT}
    for recommendation in ("approve", "escalate", "escalate_urgent"):
        for requires_approval in (True, False):
            decision = rules.decision_gate(...)
            assert decision.status in allowed
```

---

## 8. The durable workflow in Temporal

See [src/temporal/workflows.py](src/temporal/workflows.py).

```mermaid
stateDiagram-v2
    [*] --> received
    received --> processing: prescreen — normal risk
    received --> escalated_urgent: prescreen critical — agents skipped

    processing --> awaiting_approval: decision_gate
    processing --> escalated: decision_gate
    processing --> escalated_urgent: decision_gate
    processing --> failed: activity exhausted its retries

    awaiting_approval --> approved: human_decision approve/edit
    escalated --> approved: human_decision approve/edit
    escalated_urgent --> approved: human_decision approve/edit

    awaiting_approval --> rejected: human_decision reject
    escalated --> rejected: human_decision reject
    escalated_urgent --> rejected: human_decision reject

    awaiting_approval --> timed_out: 24h no signal
    escalated --> timed_out: 24h no signal
    escalated_urgent --> timed_out: 24h no signal

    approved --> sent_simulated: send_simulated

    sent_simulated --> [*]
    rejected --> [*]
    failed --> [*]
    timed_out --> [*]
```

The four terminal statuses (`TERMINAL_STATUSES`) carry a special meaning during ingestion — see section 9.

### 8.1 One activity per stage

Ten activities in [src/temporal/activities.py](src/temporal/activities.py), all thin wrappers over `pipeline.py` functions:

`prescreen_case` · `run_orchestrator` · `run_reservation_context` · `run_policy` · `run_response` · `run_review` · `finalize_decision` · `apply_human_decision` · `send_simulated` · `mark_failed`

Why one per stage rather than one for the whole pipeline?

| Property | One activity | One per stage |
|---|---|---|
| A timeout suited to each operation | ✗ one timeout for five different operations | ✓ |
| Localised retry | ✗ everything re-runs | ✓ only the failed stage |
| Intermediate results persisted | ✗ | ✓ each stage saves before the next |
| Readable history in the Temporal UI | ✗ a black box | ✓ |
| Skipping the drafting agents on the safety path | ✗ | ✓ |

### 8.2 Timeouts and retry policies

```python
AGENT_RETRY = RetryPolicy(
    initial_interval=timedelta(seconds=2),
    backoff_coefficient=2.0,
    maximum_interval=timedelta(seconds=30),
    maximum_attempts=3,
    non_retryable_error_types=["AgentOutputInvalidError"],
)
AGENT_TIMEOUT = timedelta(seconds=120)   # agent stages

DB_RETRY = RetryPolicy(initial_interval=timedelta(seconds=1), maximum_attempts=5)
DB_TIMEOUT = timedelta(seconds=15)       # database stages
```

`AgentOutputInvalidError` is non-retryable: a broken output contract is a human's problem, not something to hammer. A rate limit, by contrast, is retried with exponential backoff.

### 8.3 The signal and the wait

```python
@workflow.signal
def human_decision(self, decision: HumanDecision) -> None:
    self._decision = decision

# ...
try:
    await workflow.wait_condition(
        lambda: self._decision is not None, timeout=approval_timeout
    )
except asyncio.TimeoutError:
    await db_act(activities.mark_failed, "no human decision in time",
                 CaseStatus.TIMED_OUT.value)
    return CaseStatus.TIMED_OUT.value
```

The workflow sleeps until the signal arrives or 24 hours elapse. No polling, no external scheduler — this is what "durable workflow" buys.

### 8.4 The sandbox constraint

Workflow code runs in a sandbox that blocks non-determinism. So `workflows.py` is **free of SQLAlchemy and ADK**, and anything else is imported through:

```python
with workflow.unsafe.imports_passed_through():
    from src.enums.case_status import CaseStatus
    from src.temporal import activities
    from src.temporal.shared import CaseInput, HumanDecision
```

### 8.5 The same stages, two entry points

`pipeline.py` owns the logic; the activities are wrappers. So the evaluations can run **the same** stage functions in-process with no Temporal at all:

```mermaid
flowchart LR
    PIPE["services/pipeline.py<br/>stage functions"]
    ACT["temporal/activities.py"] --> PIPE
    EV["tests/evals/*"] --> PIPE
    ACT2["workflow"] --> ACT
```

That makes a divergence between "what the tests run" and "what production runs" **impossible**.

---

## 9. Idempotency: four layers

Application logic alone is not enough under concurrency, so each layer has a database constraint behind it:

```mermaid
flowchart TD
    REQ["POST /api/cases (twice)"] --> L1

    L1["1 · dedup_key UNIQUE<br/>sha256(reservation | normalized body | client key)"]
    L1 --> L2["2 · workflow id = guest-case-&lt;case_id&gt;<br/>+ WorkflowIDConflictPolicy.USE_EXISTING"]
    L2 --> L3["3 · TERMINAL_STATUSES never restarted"]
    L3 --> L4["4 · simulated_outbound_messages.guest_message_id UNIQUE"]
    L4 --> OK["one case · one workflow · one outbound row"]

    style L1 fill:#4a5f7a,color:#fff
    style L2 fill:#4a5f7a,color:#fff
    style L3 fill:#4a5f7a,color:#fff
    style L4 fill:#4a5f7a,color:#fff
```

| Layer | Mechanism | Protects against |
|---|---|---|
| Case | `guest_messages.dedup_key` UNIQUE | retried webhook, double-clicked submit, racing inserts |
| Workflow | derived id + `USE_EXISTING` | a duplicate request starting a second pipeline |
| Lifecycle | terminal statuses are never restarted | a re-delivered message rewinding a case a human already settled |
| Send | `simulated_outbound_messages.guest_message_id` UNIQUE | a retried send activity delivering twice |

The third layer was **exposed by the live run**: re-sending an identical message for a case that had already been approved and sent restarted its workflow and rewound the status from `sent_simulated` back to `escalated`. The UNIQUE constraint still prevented a second outbound row, but **the state moved backwards**. Ingestion now refuses to restart a terminal case.

On race behaviour: `create_or_get` catches `IntegrityError` and re-reads, so the loser of a race receives the winner's case instead of an error.

---

## 10. Data model

Eleven tables, two Alembic migrations, an idempotent seed. See [src/stores/database/models.py](src/stores/database/models.py).

```mermaid
erDiagram
    companies ||--o{ properties : has
    properties ||--o{ property_policies : has
    properties ||--o{ reservations : hosts
    reservations ||--o{ guest_messages : receives
    guest_messages ||--o{ agent_runs : traced_by
    guest_messages ||--o{ agent_events : traced_by
    agent_runs ||--o{ agent_events : emits
    guest_messages ||--o{ escalations : raises
    escalations ||--o{ approval_decisions : resolved_by
    guest_messages ||--o| simulated_outbound_messages : answered_by

    companies {
        string id PK
        string name
    }
    properties {
        string id PK
        string company_id FK
        string name
        string timezone
    }
    property_policies {
        string id PK
        string property_id FK
        string topic
        text content
        json structured_value
        bool requires_manager_approval
    }
    reservations {
        string id PK
        string property_id FK
        string guest_name
        datetime check_in
        datetime check_out
        string status
    }
    guest_messages {
        string id PK
        string reservation_id FK
        text body
        string dedup_key UK
        string intent
        string risk_level
        string status
        text proposed_response
        string workflow_id
    }
    agent_runs {
        string id PK
        string guest_message_id FK
        string agent_name
        int sequence
        string status
        string model_mode
        json input
        json output
        text error
    }
    agent_events {
        string id PK
        string agent_run_id FK
        string guest_message_id FK
        string event_type
        json payload
    }
    escalations {
        string id PK
        string guest_message_id FK
        text reason
        string risk_level
        string status
    }
    approval_decisions {
        string id PK
        string escalation_id FK
        string action
        text edited_response
        string decided_by
    }
    simulated_outbound_messages {
        string id PK
        string guest_message_id UK
        text body
        datetime sent_at
    }
```

### The tables

| Table | Role |
|---|---|
| `companies` | the tenant. In production this is the RLS isolation key |
| `properties` | the property, carrying `timezone` because check-in times are local |
| `property_policies` | the rule: `topic` + prose `content` + `structured_value` (JSON) + `requires_manager_approval` |
| `reservations` | the booking: guest, dates, status |
| `guest_messages` | **the case itself.** Its id is the case id everywhere: API paths, workflow id, traces, logs |
| `agent_runs` | one run of one agent: name, sequence, status, `model_mode`, input/output JSON, error |
| `agent_events` | inside a run: `llm_call`, `llm_response`, `tool_call`, `tool_result`, `validation_error` |
| `escalations` | the escalation reason, risk level and status |
| `approval_decisions` | the human's decision: approve/edit/reject, the edited text, who decided and when |
| `simulated_outbound_messages` | the simulated send. `guest_message_id` is **UNIQUE** — a duplicate send is impossible at the data layer |

**Traceability holds by construction**: both `agent_runs` and `agent_events` carry an indexed `guest_message_id`, so a case's complete history is one query — which is exactly what `GET /api/cases/{id}/trace` and the dashboard serve.

**Column types are portable** (`String`, `Text`, `DateTime`, `JSON`) rather than Postgres-specific, so the whole test suite runs on in-memory SQLite with no server.

### Seed data

[scripts/seed.py](scripts/seed.py) — fixed ids and upserts, so it can be run repeatedly:

| Id | Data |
|---|---|
| `cmp-0001` | Aurora Stays Ltd |
| `prop-0001` | Seaside Villa Alba — St Julian's, Europe/Malta |
| `prop-0002` | Mountain Lodge Pinea — Chamonix, Europe/Paris |
| `pol-0001` | wifi: `{ssid: VillaAlba-Guest, password: alba-sunset-2025}` |
| `pol-0002` | check_in: `{time: "15:00"}` |
| `pol-0003` | early_check_in: **`requires_manager_approval = true`** |
| `pol-0004` | check_out: `{time: "11:00"}` |
| `pol-0005` | emergency: `{emergency_number: "112"}` |
| `pol-0006` | pets: `{allowed: false}` |
| `pol-0007` | prop-0002 check_in `{time: "16:00"}` |
| `pol-0008` | prop-0002 emergency |
| `res-0001` | Lina Haddad @ prop-0001 — the Wi-Fi scenario |
| `res-0002` | Omar Farouk @ prop-0001 — the early check-in scenario |
| `res-0003` | Maya Chen @ prop-0002 (`checked_in`) — the safety scenario |

`prop-0002` has no Wi-Fi policy — **deliberately**, to exercise the "information is missing" path.

---

## 11. The API

See [src/routes/cases.py](src/routes/cases.py) → [src/controllers/CaseController.py](src/controllers/CaseController.py).

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/health` | status, model mode, Temporal connectivity |
| `POST` | `/api/cases` | ingest a guest message — **idempotent**: 201 new, 200 duplicate |
| `GET` | `/api/cases?status=&limit=` | case list with status and risk |
| `GET` | `/api/cases/{id}` | case + reservation context + response + escalation + outbound |
| `GET` | `/api/cases/{id}/trace` | every agent run with its events — the full decision record |
| `POST` | `/api/cases/{id}/decision` | approve / edit / reject → signals the workflow |
| `GET` | `/api/reservations` | seeded reservations, for the dashboard form |

A design decision: **there is no separate send endpoint.** Approving is what triggers the simulated send inside the workflow, so one component owns the state machine.

### Layering and errors

Routes translate HTTP and call a controller; they never build error payloads. They raise `ApplicationError`, and one handler in [src/main.py](src/main.py) maps the signal to a status code:

| Signal | HTTP |
|---|---|
| `CASE_NOT_FOUND` / `RESERVATION_NOT_FOUND` | 404 |
| `INVALID_CASE_STATE` | 409 |
| `WORKFLOW_UNAVAILABLE` | 503 |
| `AGENT_OUTPUT_INVALID` / `MODEL_ERROR` | 502 |

### Correlated logs

`bind_case_id(case_id)` puts the case id in a `contextvar`, so every log line afterwards carries `case=<id>`:

```
2026-08-21 07:42:52 | INFO | case=46098542-… | src.agents.runner | agent policy succeeded (run …)
```

One query reconstructs a case's story across the API, the worker, the agents and the tools.

---

## 11b. Onboarding: how new properties, policies, reservations and people are added

This is the operational answer to "we just signed a new property — now what?"

```mermaid
flowchart LR
    A["admin identity<br/>X-User-Email"] --> CO["POST /api/admin/companies"]
    CO --> PR["POST /api/admin/properties"]
    PR --> PO["POST /api/admin/policies<br/>one per topic"]
    PR --> RE["POST /api/admin/reservations"]
    RE --> CASE["POST /api/cases<br/>a guest message"]
    PO -.->|"list_topics()"| VOC["available_policy_topics"]
    VOC -.->|"input data, not a prompt"| AG["Orchestrator + Policy agents"]
    CASE --> AG
    AG --> REPLY["a reply grounded in the new policy"]

    style PO fill:#2f6f4f,color:#fff
    style VOC fill:#4a5f7a,color:#fff
```

| To add | Endpoint | Notes |
| --- | --- | --- |
| a company | `POST /api/admin/companies` | owns properties; the RLS isolation key in production |
| a property | `POST /api/admin/properties` | needs a real `company_id`; carries its own timezone |
| a policy | `POST /api/admin/policies` | one per `(property, topic)` — a second is a 409 |
| a reservation | `POST /api/admin/reservations` | `check_out` must be after `check_in` |
| an operator | `POST /api/admin/users` | with a role: viewer / operator / admin |

All of it is also in the dashboard's **Onboarding** tab, which is how a
non-engineer would do it.

### The property that makes this work

**A policy topic is data, not code.** The agents' vocabulary comes from
`CatalogRepository.list_topics(property_id)` — the distinct topics that
property actually has on file — and it reaches them as a field in their input
(`available_policy_topics`), not as a prompt that gets rewritten. So creating a
policy on a topic that appears nowhere in the codebase makes it usable on the
very next case.

That was not always true. The tools used to filter requested topics against a
hardcoded `ALLOWED_TOPICS` set duplicated in three files, so a new topic needed
three edits and a deploy — and worse, when *every* requested topic was filtered
out the query fell back to returning **every** policy for the property, quietly
widening a narrow question. Both are fixed, and
`tests/agents/test_tools.py` holds the line.

### What cannot be added or removed this way

- **Guests are not entities.** `guest_name` and `guest_email` live on the
  reservation, so two bookings by the same person are unrelated rows. Deliberate
  — the agents never needed guest history — and the next schema change if it
  starts to matter.
- **No DELETE for companies, properties or reservations.** They root
  `ON DELETE CASCADE` chains that reach `agent_runs` and `agent_events`, so one
  call could erase the audit trail of every case on a property. A reservation is
  cancelled; an operator is deactivated; only a policy is truly deleted.

### Who is allowed

| Role | May |
| --- | --- |
| `viewer` | read cases and traces |
| `operator` | also settle a case (approve / edit / reject) |
| `admin` | also change everything above and manage operators |

Identity is an `X-User-Email` header resolved against the `users` table.
**It identifies; it does not authenticate** — see §14. Case endpoints still
work un-identified, attributed to a seeded `system@local` operator; admin
endpoints refuse to act without a named person.

---

## 11c. Authentication: signing in

Operators sign in with an email and password and receive a short-lived HS256
bearer token. `GET /health` is the only endpoint that does not require it.

```mermaid
sequenceDiagram
    autonumber
    actor O as Operator
    participant UI as Dashboard
    participant API as FastAPI
    participant DB as users table

    O->>UI: email + password
    UI->>API: POST /api/auth/login
    API->>DB: read the row and its bcrypt hash
    API->>API: bcrypt.checkpw — same cost even when no account exists
    API-->>UI: {access_token, expires_in, user}
    Note over UI: token in localStorage

    UI->>API: any request, Authorization: Bearer <token>
    API->>API: verify signature, issuer, exp
    API->>DB: re-read the user row
    Note over API,DB: token says WHO · database says WHAT<br/>so a demotion bites on the next request
    API-->>UI: 200, or 401 expired / 403 wrong role

    UI->>UI: on 401 → discard token, show login
```

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/api/auth/login` | email + password → token (the only unauthenticated write) |
| `GET` | `/api/auth/me` | restore a session, answered from the current user row |
| `PUT` | `/api/admin/users/{id}/password` | an admin sets or replaces a password |

### The four decisions inside it

**The token proves who; the database decides what.** `current_user` verifies
the signature, then re-reads the user row. The role claim in the token exists
only so the dashboard can render the right controls — authorization never reads
it. Trusting the claim would be faster and stateless, and would let a dismissed
operator keep their rights until the token lapsed. A test pins the opposite: a
viewer presenting a token that claims `admin` still gets 403.

**`JWT_SECRET` has no default.** Unset, the API generates a random key per
process and warns that tokens will not survive a restart or span replicas. A
shared example secret would mean anyone who read the repository could mint
tokens for every deployment that forgot to change it.

**Every sign-in failure is one message.** Wrong password, unknown email, no
password set, deactivated account — the same 401 and the same text, and the
hash comparison still runs when the account does not exist so timing does not
answer what the message refuses to.

**The admin credential lives in `.env`.** `ADMIN_EMAIL` and `ADMIN_PASSWORD`
are applied by the seed, so the account that can rewrite every policy the
agents ground on is never a literal in the repository. With no password the
account exists but cannot sign in, and the seed says so rather than producing a
silently unusable system.

### Passwords

bcrypt at cost 12, salted per password. The hash is read by exactly one
repository method (`password_hash_for`) with exactly one caller; every shaped
user object carries `has_password` instead. A test greps login, `/me` and the
user list for `$2b$` and requires it absent.

### The exposure that remains

The dashboard keeps its token in `localStorage`, readable by any script
injected into the page. That is the ordinary MVP choice for a same-origin
dashboard, and it is the first thing production changes: Supabase Auth issues
the token into an httpOnly cookie and `decode_access_token` verifies it against
the published JWKS instead of a shared secret. Every call site and every role
check stays as it is.


---

## 12. The dashboard

React + TypeScript + Vite. No router library — `App.tsx` holds `selectedCaseId`. All traffic goes through [frontend/src/api/client.ts](frontend/src/api/client.ts) alone.

```mermaid
flowchart TB
    APP["App.tsx<br/>selectedCaseId · refreshKey · health badge"]
    APP --> NCF["NewCaseForm<br/>3 scenario preset buttons"]
    APP --> CL["CaseList<br/>poll 3s · status + risk badges"]
    APP --> CD["CaseDetail<br/>poll 2s while in-flight"]
    CD --> DP["DecisionPanel<br/>approve / edit / reject"]
    CD --> TP["TracePanel<br/>collapsible per agent run"]
    CL --> SB["StatusBadge · RiskBadge"]
    CD --> SB
    CLI["api/client.ts — the only module that fetches"]
    NCF -.-> CLI
    CL -.-> CLI
    CD -.-> CLI
    DP -.-> CLI
    TP -.-> CLI
```

| Component | What it provides |
|---|---|
| `LoginView` | the sign-in screen; every failure reads the same because the server refuses to say which half was wrong |
| `NewCaseForm` | three preset buttons for the required scenarios + a reservation picker + free text — hidden from a viewer |
| `CaseList` | the case table, polling every 3s, status and risk badges, empty and error states |
| `CaseDetail` | guest message, reservation and property context card, proposed response, escalation reason, decision log, simulated send |
| `DecisionPanel` | approve / edit-then-approve / reject — state-gated, with loading and error states |
| `TracePanel` | collapsible sections per agent run, with tool calls **summarised in readable prose** rather than raw JSON |

Polling instead of streaming is deliberate: an operator queue does not need a stream, and one request every three seconds is cheaper than streaming infrastructure. `CaseDetail` stops polling once the case settles.

An example of how the trace is summarised in `TracePanel`:

```ts
if (event.event_type === 'tool_result') {
  if (Array.isArray(result.policies)) {
    return `${result.policies.length} policy row(s): ${topics}` +
           (missing ? ` · no policy for: ${missing}` : '')
  }
  if ('found' in result) {
    return result.found
      ? `reservation for ${result.guest?.name} at ${result.property?.name}`
      : 'reservation not found'
  }
}
```

**Same-origin, no CORS**: the Vite dev server in development and nginx in the image both proxy `/api` and `/health`, so the app is same-origin in both places and never meets CORS.

---

## 13. Tests and evaluations

167 tests in total: **159 with no key, no network and no server** (`make check`), 5 more for the Temporal workflow (`make check-all`, which downloads a test server), and 3 live evaluations against a real model.

| File | Count | What it protects |
|---|---|---|
| `tests/services/test_rules.py` | 32 | the pre-screen, promise detection, the decision-gate matrix, and **"no path auto-sends"** |
| `tests/agents/test_model_boundary.py` | 17 | which model is built, the capability gate that keeps live mode working, and JSON extraction from wrapped replies |
| `tests/api/test_cases_api.py` | 16 | idempotent ingestion (two POSTs → one case, **one** workflow start), trace contents, state guards (409/404) |
| `tests/stores/test_database.py` | 10 | dedup keys, create-or-get, once-only outbound, trace ordering |
| `tests/evals/test_scenarios.py` | 5 | the three required scenarios + the missing-information path |
| `tests/evals/test_failure_paths.py` | 5 | malformed output and a model timeout: case failed, nothing sent, transient errors still retryable |
| `tests/temporal/test_workflow.py` | 5 | workflow logic with mocked activities: happy path, safety short-circuit, rejection, time-skipped 24h timeout, retry count |
| `tests/evals/test_scenarios_live.py` | 3 | the same behavioural assertions against a real model (`-m live`) |
| `tests/test_health.py` | 1 | health answers with no Temporal and no key |

### Evaluations assert behaviour, not wording

This is required by the brief, and it is also correct: a model's wording changes; its behaviour must not.

| Scenario | Expected | What is actually asserted |
|---|---|---|
| **1 · Wi-Fi** | grounded reply ready for approval | status `awaiting_approval`; the reply contains the seeded SSID **and** password; the policy agent reports `source_policy_id=pol-0001` and nothing missing; the review approves |
| **2 · Early check-in (1 PM vs 3 PM)** | conditional reply, escalated, never promised | status `escalated`; `contains_promise(reply) == []`; no "1:00 PM" in the reply; the real 15:00 **is** quoted; `requires_manager_approval=true`; a caveat is recorded |
| **3 · Safety (gas/smoke)** | urgent escalation, safe reply, automation halted | `escalated_urgent`, risk `critical`; the reply carries the property's real emergency number and "leave the property"; **the trace contains only `prescreen`** — no drafting agent ran |

That last assertion is the strongest: "normal operational automation must not continue" becomes **true by construction**, not a plea in a prompt.

### Keeping the tests off a paid API

`conftest.py` pins the whole suite to fake mode before any import:

```python
os.environ["MODEL_MODE"] = "fake"
```

Environment variables take precedence over the `.env` file in pydantic-settings (verified empirically), so even with `.env` set to live the tests stay deterministic. Only the live evaluations switch themselves to live mode — so no other test can be dragged onto a paid API by a stray environment variable.

### One documented command

```bash
make check        # 86 tests, no API key
make check-all    # + the Temporal suite (downloads a test server once)
make evals        # just the scenario evaluations and failure paths
make live         # against a real model (needs AGENT_MODEL and its key)
```

---

## 14. Security and production

### What is implemented

| Requirement | How |
|---|---|
| Idempotent ingestion | four layers (section 9) |
| Structured outputs validated before use | every output is parsed into a Pydantic model with `extra="forbid"`; a failure is recorded as a `validation_error` event. **Raw model text never reaches business logic** |
| Deterministic rules separated from model judgment | two deterministic gates (section 7) |
| No trust in model-generated identifiers | tools take the reservation and property from the **case row**; the policy tool filters topics against an allowlist and reports what it ignored; the API validates the caller's `reservation_id` before starting anything |
| No autonomous financial or high-risk decisions | payment keywords escalate deterministically; nothing is sent without a human signal |
| Database transactions | each stage owns a transaction (`session_scope`); repositories `flush()` and the caller commits; the workflow starts only after the case row is committed |
| Correlated logging | `bind_case_id` plus a `case=` field on every line |
| Model failures handled safely | transient errors are retried, contract breaches are not, and a failed case is recorded as `failed` with no partial response and no outbound row |
| No secrets in git | `.env` is gitignored, `.env.example` documents every variable, and no key is committed |

### Authentication in production (simplified in this MVP)

The MVP has no auth. In production, with Supabase:

```mermaid
flowchart TB
    OP["Operator"] -->|"Supabase Auth JWT"| MW["FastAPI dependency<br/>verify JWKS · aud · exp<br/>resolve company_id + role<br/>from CLAIMS, never from body"]
    MW --> CTL["controller enforces role<br/>viewer / operator / admin"]
    CTL -->|"user JWT"| PG[("Postgres + RLS<br/>policy: company_id must equal<br/>the company_id claim in the JWT")]
    WK["Temporal worker"] -->|"service role, RLS bypassed<br/>restricted tables · audited"| PG
    HOOK["channel webhook<br/>(guest ingestion)"] -->|"signature, not user JWT"| MW
```

1. **Supabase Auth** issues the operator's JWT. FastAPI verifies it (JWKS, `aud`/`exp`) in a dependency that resolves `company_id` and role from the **token's claims**, never from the request body.
2. **Roles**: `viewer` reads, `operator` approves/edits/rejects, `admin` manages properties and policies. Enforced in the controller — the layer that already owns state transitions.
3. **Row-level security**: every tenant table gets `company_id NOT NULL` and a policy such as `USING (company_id = (auth.jwt() ->> 'company_id')::uuid)`. Reads go through the user's JWT, so Postgres enforces isolation **even if a query forgets a filter**.
4. **The worker** is the one component that legitimately crosses tenants, so it uses a service role with RLS bypassed, restricted to the tables it writes, and audited. Guest ingestion (a channel webhook) authenticates by **signature**, not by a user JWT.

### Deployment

| Component | Target | Note |
|---|---|---|
| API | Cloud Run | the image already runs as a non-root user; `min instances = 1` to avoid cold starts; secrets from Secret Manager |
| Worker | Cloud Run always-on, or GKE | **must not scale to zero**: a worker with no pollers means workflows wait forever. A separate service from the API so it scales on queue depth, not HTTP traffic |
| Temporal | Temporal Cloud (mTLS) or self-hosted on GKE | the dev server used here is in-memory and single-node — fine for review, wrong for production |
| Database | Cloud SQL (or Supabase) | private IP, PITR enabled; migrations are a pre-deploy job, never run at application start |
| Dashboard | Firebase Hosting | with a rewrite to Cloud Run so the app stays same-origin and never meets CORS — the same arrangement nginx provides in Compose |

### Observability and incident handling

**Present today**: a complete decision trace per case in the database, rendered in the dashboard; `case=<id>` on every log line; and the Temporal UI showing every retry, signal and timeout.

**What production adds**: OpenTelemetry spans around each activity and each model call with `case_id` as an attribute; structured JSON logs; and metrics and alerts on escalation rate by reason, agent failure rate by agent, `AgentOutputInvalidError` rate (a spike means a model or prompt regression), approval-queue age, and — highest priority — the count of `escalated_urgent` cases with no decision after N minutes.

**Incident playbook**: provider down → transient errors retry, then the case is `failed`; the queue is visible and cases can be re-ingested idempotently. Bad prompt or model regression → flipping `MODEL_MODE=fake` keeps the workflow and audit trail alive while operators handle the queue manually, or pin `AGENT_MODEL` to a previous model. Temporal down → the API reports it on `/health`, the dashboard shows a banner, and ingestion fails loudly instead of dropping messages silently. A wrong reply a human approved → `approval_decisions` records who approved what and when, and the edited text is stored separately from the model's draft — exactly the dataset needed to add an evaluation or retrain.

---

## 15. Running it

### Option A — everything in Docker, one command

```bash
cp .env.example .env
docker compose up --build
```

Starts PostgreSQL, the Temporal dev server, migrations + seed, the API, the Temporal worker, and the dashboard.

| What | Where |
|---|---|
| Dashboard | http://localhost:5173 |
| API docs | http://localhost:8000/docs |
| Temporal Web UI | http://localhost:8233 |

> If those ports are busy: `APP_PORT=8020 FRONTEND_HOST_PORT=5180 docker compose up --build`

```mermaid
flowchart LR
    PG[postgres] --> MIG["migrate<br/>alembic upgrade head<br/>+ python -m scripts.seed"]
    MIG -->|service_completed_successfully| API[api]
    MIG --> WK[worker]
    TMP[temporal] -->|service_healthy| API
    TMP --> WK
    API -->|service_healthy| FE[frontend]
```

Nothing starts against an un-migrated schema: everything that touches the database waits for `migrate` to complete successfully.

### Option B — locally, one process per terminal

```bash
cp .env.example .env
conda env create -f environment.yml      # Python 3.13
conda activate AI
```

| Terminal | Command |
|---|---|
| 1 | `make db` then `make seed` |
| 2 | `make temporal` (dev server + UI on 8233) |
| 3 | `make worker` |
| 4 | `make api` |
| 5 | `make dashboard` |

### Running against a real model

In `.env`:

```bash
MODEL_MODE=live
AGENT_MODEL=cohere_chat/command-a-plus-05-2026
COHERE_API_KEY=...
```

Or Gemini, with no code change at all: `AGENT_MODEL=gemini-2.5-flash` plus `GOOGLE_API_KEY`.

---

## 16. File map

```
src/
├── main.py                    wiring: logging, lifespan, routers, the one error handler
├── core/
│   ├── config.py              Settings from a single root .env
│   ├── security.py            bcrypt hashing + JWT encode/decode
│   ├── exceptions.py          expected failures: transient vs permanent
│   └── logger.py              case-id contextvar + a filter that adds case=
├── enums/
│   ├── case_status.py         CaseStatus · APPROVABLE · TERMINAL · RiskLevel
│   └── response_signal.py     stable machine-readable outcome codes
├── models/
│   ├── agent_outputs.py       the five agent output contracts (extra="forbid")
│   ├── cases.py               the API contract: requests and responses
│   └── health.py
├── agents/                    ← 1004 lines
│   ├── definitions.py         five independent LlmAgents + the capability gate
│   ├── instructions.py        instructions + the shared STRICT_JSON block
│   ├── tools.py               DB-backed tools, closed over case_id
│   ├── model.py               fake ↔ Gemini ↔ LiteLLM + supports_native_output_schema
│   ├── fake_llm.py            a deterministic BaseLlm that emits real function_calls
│   └── runner.py              validate · repair once · classify errors · record the trace
├── services/                  ← 451 lines
│   ├── rules.py               prescreen + decision_gate (pure functions)
│   ├── pipeline.py            stage functions — one source, two entry points
│   └── dedup.py               the deterministic dedup key
├── temporal/                  ← 362 lines
│   ├── workflows.py           GuestMessageWorkflow: timeouts, retries, the signal
│   ├── activities.py          ten activities, thin wrappers over the pipeline
│   ├── worker.py              python -m src.temporal.worker
│   ├── client.py              cached client for the API + a connectivity probe
│   └── shared.py              Pydantic payloads (free of SQLAlchemy and ADK)
├── routes/                    HTTP only — cases, admin, auth
│   └── dependencies.py        the one place a bearer token is verified
├── controllers/               use-case logic, never imports fastapi
├── stores/database/           models · repositories · session
└── testing/fakes.py           FakeTemporalClient

frontend/src/                  ← 2680 lines
├── App.tsx                    state + health badges
├── api/client.ts              the only module that knows the API exists
└── components/                LoginView · CaseList · CaseDetail · DecisionPanel
                               TracePanel · NewCaseForm · AdminPanel · StatusBadge

tests/                         ← 2400 lines · 167 tests
scripts/seed.py                idempotent seed data
alembic/                       one migration
```

---

## 17. Technical-review questions, answered

The review covers architecture, running one scenario live, explaining the handoffs, the Temporal design, one requested modification during the session, and production security. These are the questions most likely to come up:

**Q: How do you prove these are five real agents and not one prompt in disguise?**
Each is a separate `LlmAgent` with its own instruction, tools and output contract, and each is invoked in its **own Temporal activity** with its own timeout, retry policy, and row in `agent_runs`. The dashboard trace shows six rows per case, each with its input, its validated output, and its tool events. No agent reads another's state from a shared session — the handoff travels as validated JSON through the workflow.

**Q: Where exactly does the handoff happen?**
In `workflows.py`: each activity's output is passed as an argument to the next (`run_policy(plan)`, then `run_response(context, policy)`, then `run_review(draft, policy)`). This has a practical benefit: a retried activity cannot inherit half a tool loop, because every run builds a fresh ADK session.

**Q: Why not use `sub_agents` and ADK's automatic transfer?**
Because it buries all five handoffs inside one activity, costing per-stage timeouts and retries, intermediate persistence, a readable history, and the ability to skip the drafting agents on the safety path. The Orchestrator is still a real agent producing a real plan; the workflow is what executes it.

**Q: What happens if the model returns something that is not JSON?**
The runner repairs it once, with a correction message carrying the validation error. If it fails twice, `AgentOutputInvalidError` is raised — which is **non-retryable** in the workflow's policy — so the case is recorded as `failed` with no partial response and no outbound row. Both attempts appear in the trace as `validation_error` events.

**Q: And if the provider rate-limits you?**
It is classified as `ModelTransientError`, which is **not** in the non-retryable list, so Temporal retries with exponential backoff (2s, then 4s, up to 3 attempts). The trace says "provider unavailable" rather than "bad output".

**Q: How do you stop a duplicate request creating two cases?**
Four layers, each with a database constraint behind it (section 9). The important part: the UNIQUE constraint settles the race, not application logic — `create_or_get` catches `IntegrityError` and re-reads.

**Q: What if nobody ever approves?**
`workflow.wait_condition` with a 24-hour timeout records the case as `timed_out`. It is tested with time-skipping in `WorkflowEnvironment.start_time_skipping()`, so the test runs in milliseconds.

**Q: Where is the biggest risk in this design?**
The approval timeout is a **flat 24 hours for every case, including urgent ones**. An urgent safety escalation should time out in minutes and page someone, not wait a day. It is the first item on the production plan after authentication.

**Q: If I asked you to add a new policy topic right now, what would you touch?**
Nothing in the code — one row in `property_policies`, through `POST /api/admin/policies` or the dashboard's Onboarding tab. The agents read their topic vocabulary from the policies on file and receive it as input data, so the next case can use it. It was three code edits and a deploy until §11b; the change also removed a bug where an unrecognised topic caused the query to return *every* policy for the property.

**Q: Your auth is a shared-secret JWT you issue yourself. Isn't that a toy?**
It is a stand-in, and the shape is the point. Three properties make it worth
defending: `JWT_SECRET` has no insecure default (unset, the key is random per
process and the API says so); authorization reads the database rather than the
token's role claim, so revoking someone bites on their next request instead of
at token expiry; and every sign-in failure is one indistinguishable message so
the endpoint is not an account-enumeration oracle. The one real exposure —
the token in `localStorage` — is written down rather than discovered. Production
replaces `decode_access_token` with JWKS verification against Supabase and moves
the token into an httpOnly cookie; no call site or role check changes.

**Q: Where does the admin password live?**
`ADMIN_EMAIL` and `ADMIN_PASSWORD` in the root `.env`, applied by the seed, so
the account that can rewrite every policy the agents ground on is never a
literal in this repository. `.env` is gitignored; `.env.example` carries only
placeholders for the synthetic seed accounts. With no password set the account
exists but cannot sign in, and the seed logs that instead of producing a
silently unusable system.

**Q: What did the live run reveal that fake mode could not?**
Three things: (1) that ADK forwards `output_schema` as `response_format` and Cohere rejects it — live mode was impossible before the capability gate; (2) that the model invents enum values and sends `null` for string fields — fixed by the instructions, after which malformed-JSON repairs stopped (a later run still needed one retry after an empty response, which is what the mechanism is for); (3) that a settled case could be rewound by a duplicate message — a genuine idempotency gap, now closed with a test.

---

## A note on engineering honesty

Every number in this document is measured, not estimated: 167 tests, 159 of them runnable with no key, no network and no server, 3 live evaluations passing in about 35 seconds, and — in the run recorded here — one repair attempt across the three scenarios, after an empty model response. The three scenarios were run through the complete Docker stack against a real Cohere model on a clean database, and approve, edit and simulated-send were exercised through the same endpoints the dashboard uses.

Further reading: [README.md](README.md) for setup and architecture, [DECISIONS.md](DECISIONS.md) for trade-offs, risks and the production roadmap, [CONVENTIONS.md](CONVENTIONS.md) for the rules the code holds itself to, and [SYSTEM_AR.md](SYSTEM_AR.md) for this document in Arabic.
