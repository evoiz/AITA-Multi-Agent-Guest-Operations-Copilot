# AITA Guest Ops Copilot

Multi-agent guest operations copilot: grounded replies with human approval.

## Quick start

```bash
cp .env.example .env          # then set the API key and LLM_MODEL_ID
conda env create -f environment.yml
conda activate AI
pytest
uvicorn src.main:app --reload
```

There is no packaging step and no `pip install -e .`. Conda owns the
interpreter; `requirements.txt` owns the packages, and the container image
installs from that same file so the two cannot drift. `src` is imported from
the repository root — `pytest.ini` sets `pythonpath = .`, and the image runs
from `/app`.

To switch model vendors, change `LLM_PROVIDER` in `.env` **and** uncomment
that SDK in `requirements.txt`. Only the vendor you run needs to be
installed: the factories import provider modules lazily.

The database schema is managed by Alembic. Create the first migration once the
models are settled:

```bash
alembic revision --autogenerate -m "initial schema"
alembic upgrade head
```

The UI is a separate Vite app that talks to this API:

```bash
cd frontend && npm install && npm run dev
```

It has no `.env` of its own — Vite reads the repository-root one
(`envDir: '..'`) and exposes only `VITE_`-prefixed values to browser code. The
dev server proxies `/chat`, `/health`, and `/tasks` to the API, so the app is
same-origin and never meets CORS.

{{#WORKER}}Background work needs Redis and a worker:

```bash
celery -A src.core.celery_app:celery_app worker --loglevel=INFO
```

{{/WORKER}}Or the whole stack — every container the project needs:

```bash
docker compose up --build
```

`docker-compose.yml` includes a one-shot `migrate` service that runs
`alembic upgrade head` and exits; the API and the worker wait for it to
finish successfully, so nothing starts against an un-migrated schema.

## Layout

```
.env                  the only .env in the project (Compose reads it too)
environment.yml       the conda environment; pip deps come from requirements
requirements.txt      runtime deps — the image installs from this same file
requirements-dev.txt  the above plus test tooling
docker-compose.yml    root-level so Compose finds that .env automatically
src/
  main.py             app wiring: logging, startup checks, routers, error handler
  core/               config, logging, exceptions{{#WORKER}}, celery app{{/WORKER}}
  enums/              response signals and other stable string codes
  models/             pydantic request/response schemas (the wire contract)
  routes/             HTTP surface only — translate, delegate, return
  controllers/        use-case logic; no fastapi imports
  helpers/            pure utilities
  stores/             boundaries with the outside world (see below)
{{#WORKER}}  tasks/              celery tasks: adapter wiring, progress, retry
{{/WORKER}}  testing/            fakes importable by downstream suites
{{#POSTGRES}}alembic/              migrations; alembic.ini has no URL of its own
{{/POSTGRES}}{{#FRONTEND}}frontend/             Vite + React UI; no .env of its own
{{/FRONTEND}}{{#UPLOADS}}storage/              uploads, results, temp
{{/UPLOADS}}tests/
```

The dependency rule: `routes → controllers → stores`. Nothing flows back up.
A controller that imports `fastapi`, or a store that imports a controller, is
a layering bug.

## The boundaries

```
src/stores/
  vendor.py           VendorClient: auth, SDK import, error triage — shared
  registry.py         ProviderRegistry: lazy imports + an open registry
  llm/                generation
    protocols.py        LLMRequest / LLMResponse / LLMClient — no SDK imports
    base.py             BaseLLMProvider, StreamingProvider
    tools.py            ToolRegistry — functions the model can call
    factory.py          LLMProviderFactory, register_provider, get_llm_client
    providers/          anthropic · openai · gemini
{{#EMBEDDINGS}}  embeddings/         same shape, different capability
    protocols.py        EmbeddingResult / EmbeddingsClient
    base.py             BaseEmbeddingsProvider (batching, model resolution)
    factory.py          get_embeddings_client
    providers/          openai · gemini   (anthropic has no embeddings API)
  vector/             VectorStore protocol
    memory.py           exact, dependency-free — tests and small collections
    qdrant.py           the same protocol against a Qdrant server
    factory.py          get_vector_store, chosen by VECTOR_STORE
{{/EMBEDDINGS}}{{#POSTGRES}}  database/           the relational boundary
    models.py           SQLAlchemy 2.0 models (portable column types)
    repositories.py     queries; hands back domain objects, not ORM rows
    session.py          engine, request-scoped session, session_scope()
{{/POSTGRES}}```

Generation and embeddings are separate boundaries because they are chosen,
scaled, and billed independently — embedding with one vendor while generating
with another is normal. They share only `VendorClient`.

### Generation

Call sites depend on the factory and the protocols, never on a provider:

```python
from src.stores.llm.factory import get_llm_client
from src.stores.llm.protocols import LLMRequest, Message

client = get_llm_client()

# One-shot, schema-constrained
response = client.complete(
    LLMRequest.single("Extract the total.", json_schema=INVOICE_SCHEMA)
)
if response.ok:
    use(response.data)

# Multi-turn
response = client.complete(LLMRequest(messages=history, system="Be terse."))
history.append(response.as_message())
```

`LLMRequest` covers a conversation, images, tools, structured output, and
token limits; `LLMRequest.single(...)` is the shortcut for the many call sites
that are not chats. Which vendor runs is decided by `LLM_PROVIDER` in `.env`.
Provider modules are imported lazily, so an uninstalled SDK for one vendor
cannot break a process running another.

### Streaming

```python
for chunk in client.stream(request):
    if chunk.done:
        final = chunk.response      # usage, tool calls, any error
    else:
        emit(chunk.text)
```

Every stream ends with exactly one `done=True` chunk carrying the assembled
response, so a consumer that only wants the result can ignore the deltas.
`POST /chat/stream` exposes this as server-sent events.

Streaming lives on `StreamingProvider`, not on the base class, so
`isinstance(client, StreamingLLMClient)` is a truthful check rather than one
that passes for every provider and fails at the call.

### Tools (agents)

```python
from src.stores.llm.tools import ToolRegistry

tools = ToolRegistry()

@tools.tool(description="Look up an order by id.")
def get_order(order_id: str) -> str:
    return repository.find(order_id).as_text()

response, transcript = ChatController().run_with_tools(
    LLMRequest.single("Where is order A-17?"), tools
)
```

`ToolRegistry` owns the schema and the function together so they cannot drift.
A tool that raises returns its error to the model as the tool result — a model
told its tool failed can retry or route around it, whereas an exception thrown
through the loop just ends the turn. The loop is bounded by `max_iterations`.

### Persistence

```python
from src.stores.database.repositories import ConversationRepository
from src.stores.database.session import session_scope

with session_scope() as session:
    repository = ConversationRepository(session)
    conversation = repository.create(title="Support")
    repository.append(conversation, Role.USER, "hello")

    history = repository.history(conversation.id)   # list[Message]
```

Controllers take a repository, never a `Session` and never a model class, so
queries stay in one place and SQLAlchemy stays out of the use-case layer.
`history()` returns domain `Message` objects that go straight into an
`LLMRequest` — nothing above the repository knows the conversation came from
Postgres.

`alembic.ini` deliberately has no `sqlalchemy.url`: `alembic/env.py` takes it
from `Settings`, so migrations read the same root `.env` and no credentials
sit in a tracked file.

### Error contract

| Outcome | How it surfaces | Why |
| --- | --- | --- |
| Rate limit, connection failure, 5xx | raises `ProviderTransientError` | the same request may succeed later, so it must reach the retry policy |
| Rejected request, empty or malformed reply, refusal | returns `error` on the result | a permanent outcome for one call, not a reason to fail the job |
| Missing key, unknown provider, missing SDK | raises `ProviderConfigurationError` at construction | a deployment problem; fix the environment |
| Streaming / tools / images the provider lacks | raises `ProviderCapabilityError` | never silently drop what the caller asked for |

### Adding a provider

Subclass `BaseLLMProvider` (or `StreamingProvider`), implement `_build_client`
and `_complete`, and register it:

```python
from src.stores.llm.base import BaseLLMProvider
from src.stores.llm.factory import register_provider

@register_provider
class BedrockProvider(BaseLLMProvider):
    name = "bedrock"
    package_name = "boto3"
    api_key_setting = "bedrock_api_key"
    default_model_id = "..."

    def _build_client(self): ...
    def _complete(self, request): ...
```

Add `bedrock_api_key` to `Settings`, the SDK to `requirements.txt`, and set
`LLM_PROVIDER=bedrock`. Nothing else changes — no call site edits, no
`if provider == ...` anywhere.

## Testing without a vendor

`src/testing/fakes.py` ships `FakeLLMProvider` (records requests, replays
queued responses or raises queued exceptions, streams){{#EMBEDDINGS}} and
`FakeEmbeddingsProvider` (deterministic vectors, so similarity is stable){{/EMBEDDINGS}}.

```python
provider = FakeLLMProvider(responses=[LLMResponse(data={"total": 42})])
result = ChatController(client=provider).reply(request)
assert provider.requests[0].json_schema is not None
```

No test in this project needs an API key or a network call.

## The UI

```
frontend/
├── vite.config.ts        envDir: '..' + a dev proxy for the API paths
├── nginx.conf            the same proxy, for the built image
└── src/
    ├── api/client.ts     the only module that knows the API exists
    └── components/ChatPanel.tsx
```

`client.ts` holds every request and the SSE parser. Streaming is read off
`fetch` rather than `EventSource`, because `EventSource` cannot issue a POST
or send a body — and the read buffer matters, since a chunk boundary can split
a frame in half.

`ChatPanel` keeps the in-flight reply in a separate `draft` rather than
pushing a placeholder into the conversation, so an aborted or failed stream
leaves no half-written turn to be replayed on the next request.

## Configuration

Every setting is read from the root `.env` through `src/core/config.py`. The
path is resolved from the source file, not the working directory, so uvicorn,
Celery, pytest,{{#POSTGRES}} Alembic,{{/POSTGRES}}{{#FRONTEND}} Vite,{{/FRONTEND}} and Docker all load the same file. Never read
`os.environ` directly — add a field to `Settings` instead, so the value is
typed, validated, and documented in `.env.example`.
