# AITA Guest Ops Copilot — working notes

## Layering

`routes → controllers → stores`. Dependencies point one way.

- **routes/** — HTTP only. Parse, delegate to a controller, return a model.
  Raise `ApplicationError` subclasses; do not build error payloads (the
  handler in `src/main.py` owns status codes).
- **controllers/** — use-case logic. Must not import `fastapi`.
- **stores/** — boundaries with the outside world. Must not import
  controllers or routes.
- **models/** — the wire contract. Keep it distinct from
  `stores.llm.protocols`: the API shape should survive a vendor change.

## The store boundaries are the extension points

Everything vendor-specific lives in a `providers/` package. Elsewhere, depend
on a factory and a protocol only.

- Never `import anthropic` (or `openai`, or `google.genai`) outside a provider
  module. Provider modules are imported lazily by the registries; a direct
  import makes an optional dependency mandatory for everyone.
- Never branch on the provider name in application code. If behaviour must
  differ per vendor, that is a base-class hook or a capability flag, not an
  `if`.
- Generation and embeddings are separate boundaries on purpose. They share
  `VendorClient` (auth, SDK import, error triage) and nothing else — do not
  give an embeddings provider a `complete()`, or an LLM provider an `embed()`.
- Adding a vendor = a new module in `providers/` + a registry entry (or
  `@register_provider`) + a `Settings` key field + a line in
  `requirements.txt`. No call site changes.

## Capabilities are declared, never assumed

`supports_tools`, `supports_images`, `supports_temperature`, and inheriting
`StreamingProvider` are how a provider says what it can do. Two rules follow:

- A request asking for something unsupported raises `ProviderCapabilityError`.
  Silently dropping it would leave the caller believing it got what it asked
  for — the reason `temperature` is `None` by default and dropped for vendors
  that reject sampling parameters.
- `stream()` exists only on `StreamingProvider`. A `stream()` on the base that
  raised "unsupported" would make `isinstance(client, StreamingLLMClient)`
  pass for every provider, because runtime-checkable Protocols check that an
  attribute exists, not what it does.

## Error contract — keep it

- Transient (rate limit, connection, 5xx) → **raise** `ProviderTransientError`.
- Permanent for this call (rejection, bad JSON, refusal) → **return** it in
  the result's `error` field.
- Misconfiguration → **raise** `ProviderConfigurationError` at construction.

Turning a transient error into a returned result silently disables retries;
turning a permanent one into an exception makes a job fail on data it could
have recorded and skipped.

## Environment and dependencies

- Development runs in the conda environment `AI`
  (`conda env create -f environment.yml`). Conda owns the interpreter only.
- Every Python dependency lives in `requirements.txt` (runtime) or
  `requirements-dev.txt` (tests). The container image installs from the same
  files, which is what stops the two from drifting — never add a package to
  one and not the other.
- There is no `pyproject.toml` and no packaging step. `src` is imported from
  the repository root via `pytest.ini`'s `pythonpath = .`, and from `/app` in
  the image. Do not add `pip install -e .` to any instructions.
- Vendor SDKs stay commented out in `requirements.txt` except the one
  `LLM_PROVIDER` names. That is deliberate: the factories import provider
  modules lazily, so an uninstalled SDK for a vendor you do not run is never
  imported.

## Configuration

One `.env`, at the repository root, read via `src/core/config.py`. Add a typed
field to `Settings` and a documented line to `.env.example` — never call
`os.environ` directly, and never add a second `.env` anywhere in the tree.
{{#POSTGRES}}Alembic gets its URL from `Settings` too; do not put
`sqlalchemy.url` in `alembic.ini`.{{/POSTGRES}}{{#FRONTEND}} Vite reads the same
file via `envDir: '..'` and inlines only `VITE_`-prefixed values, so never
prefix a secret with `VITE_`.{{/FRONTEND}}

## Persistence

- Controllers take a repository, never a `Session` and never a model class.
- A repository returns domain objects (`Message`, dataclasses) rather than ORM
  rows, so SQLAlchemy stays inside `stores/database/`.
- `create`/`append` **flush**, they do not commit — the caller owns the
  transaction boundary (`session_scope()` for tasks, the request dependency
  for endpoints).
- Keep column types portable unless a Postgres-only type is genuinely needed;
  that is what lets the test suite run on in-memory SQLite.
- Schema changes go through `alembic revision --autogenerate`. Read the
  generated migration before committing it — autogenerate misses renames and
  reads them as drop-plus-add.
- Under Compose, the one-shot `migrate` service applies migrations and the
  API and worker wait for it to exit successfully. Do not call
  `Base.metadata.create_all()` at startup — that bypasses the migration
  history and silently diverges from what Alembic thinks is applied.

## Frontend

- `src/api/client.ts` is the only module that calls `fetch`. Components import
  functions and types from it.
- Keep URLs relative. The dev server and nginx both proxy the API paths, so
  same-origin is the default and CORS stays unnecessary.
- Streaming uses `fetch` + a reader, not `EventSource` (which cannot POST).
  Buffer across chunks — a frame can arrive split.

## Structured output

Pass a JSON schema on `LLMRequest.json_schema` instead of asking for JSON in
the prompt. Keep schemas strict-mode compatible: `additionalProperties: false`
on every object and all properties listed in `required`, so the same schema
works across providers.

## Agent loops

Always bound them. `ChatController.run_with_tools` caps iterations and returns
the transcript; an unbounded loop over a model that keeps requesting tools
bills until something else breaks.

## Tests

Use `src/testing/fakes.py`; no test may need an API key or a network call.
Provider tests exercise the shared contract through a stub subclass rather
than mocking a vendor SDK — mocks encode a vendor's current API shape and rot
silently.
