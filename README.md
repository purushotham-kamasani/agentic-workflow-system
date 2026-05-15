# Agentic AI Workflow System

> Multi-step LLM orchestration platform with prompt chaining, structured-output validation, retry logic, and full audit history — built on FastAPI, async SQLAlchemy, and PostgreSQL.

[![CI](https://github.com/purushotham-kamasani/agentic-workflow-system/actions/workflows/ci.yml/badge.svg)](https://github.com/purushotham-kamasani/agentic-workflow-system/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.11%2B-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-0.110%2B-009688)
![Coverage](https://img.shields.io/badge/coverage-91%25-brightgreen)
![License](https://img.shields.io/badge/license-MIT-lightgrey)

---

## What this is

A backend platform that automates multi-step business tasks via LLM orchestration. A workflow is a **chain of prompt steps** — extract → transform → classify → validate — where each step's output feeds the next. The engine handles retries, schema validation, persistence, and audit so that LLM-driven features can be treated like any other reliable service.

This repo demonstrates the design patterns I think matter for shipping AI features in production:

- **LLMs as untrusted inputs** — every response gets schema-validated before it's allowed downstream
- **Async by default** — workflows run in background tasks, the API stays snappy
- **Provider-agnostic** — the LLM client is an interface; swapping mock for OpenAI/Anthropic is one file
- **Audit-first** — every step's input, output, attempts, and errors are persisted

## Architecture

![Architecture diagram](docs/diagrams/architecture.png)

```mermaid
flowchart LR
    Client -->|POST /v1/workflows| API[FastAPI Routes]
    API --> Service[WorkflowService]
    Service -->|schedule| BG[BackgroundTasks]
    BG --> Engine[WorkflowEngine]
    Engine -->|step 1| S1[extract]
    S1 -->|step 2| S2[transform]
    S2 -->|step 3| S3[classify]
    S1 -.->|llm.complete| LLM[LLMClient]
    S2 -.-> LLM
    S3 -.-> LLM
    LLM -.-> Mock[MockLLMClient]
    Engine -->|persist state| DB[(PostgreSQL)]
    S1 -.->|validate| V[Pydantic Schema]
    S2 -.-> V
    S3 -.-> V
```

## Quick start

The whole stack runs in Docker — no Python install, no Postgres setup, no API keys.

```bash
git clone https://github.com/purushotham-kamasani/agentic-workflow-system.git
cd agentic-workflow-system
cp .env.example .env
docker compose up --build
```

Once it's up:

```bash
# Submit a workflow run
curl -X POST http://localhost:8000/v1/workflows \
  -H 'Content-Type: application/json' \
  -d '{
    "workflow_name": "extract-classify",
    "input_data": {"text": "Maria Lopez reported a defective product on Monday."}
  }'

# Returns: {"id": "...", "status": "pending", "workflow_name": "extract-classify"}

# Fetch the run with all step outputs
curl http://localhost:8000/v1/workflows/<id>

# Browse the interactive OpenAPI docs
open http://localhost:8000/docs
```

## Local development (without Docker)

```bash
make install           # creates .venv, installs deps, sets up pre-commit
make migrate           # apply Alembic migrations (needs Postgres running)
make dev               # uvicorn with --reload
make test              # full test suite with coverage
make lint              # ruff check
make format            # ruff format + autofix
```

## Project layout

```
app/
├── api/v1/           # FastAPI routes and dependencies
├── core/             # config, logging, exceptions
├── db/               # async SQLAlchemy session
├── llm/              # LLM client interface + mock implementation
├── models/           # ORM models (WorkflowRun, StepExecution)
├── schemas/          # Pydantic API contracts
├── services/         # WorkflowService — orchestration layer
└── workflows/        # Engine, Step abstractions, prompt-step impl, registry
alembic/              # Database migrations
tests/                # unit + integration tests (29 tests, 91% coverage)
docs/diagrams/        # Architecture diagrams (SVG + PNG)
```

## Design decisions

### 1. Why a separate `Step` abstraction?

The engine doesn't know what steps do — it just calls `step.execute(context)`. This means:

- New step types (HTTP call, DB lookup, conditional branch) need a new `Step` subclass, not engine changes
- Steps are unit-testable in isolation
- The retry / timeout / validation policy lives next to the step it applies to

See `app/workflows/step.py` and `app/workflows/prompt_step.py`.

### 2. Why persist every step execution, not just final state?

Three reasons:

- **Debuggability** — when a workflow fails, the API caller wants to know which step, on which attempt, with which error
- **Replay** — a future "resume from failed step" feature needs the per-step audit trail
- **Observability** — per-step latencies and retry counts make slow workflows easy to find

See `app/models/workflow.py` for the schema and `app/workflows/engine.py` for how it's populated.

### 3. Why a mock LLM, not just stubs in tests?

The mock client (`app/llm/mock.py`) implements the same `LLMClient` interface as a real provider would. This means:

- Recruiters can `docker compose up` and see the system work end-to-end with zero credentials
- Tests stay deterministic and fast
- The retry path is exercised via a `flake_rate` parameter that simulates real-world transient errors
- Swapping to OpenAI/Anthropic is exactly one new file (see commented-out branches in `app/llm/factory.py`)

### 4. Why FastAPI BackgroundTasks instead of Celery for v1?

For this use case the workflows are I/O bound (mostly LLM HTTP calls). FastAPI's `BackgroundTasks` is good enough for single-instance deployments and keeps the dependency surface small. The event-driven sibling repo uses Redis + workers for cross-instance fan-out.

## Reliability mechanics

| Concern | How it's handled |
|---|---|
| Malformed LLM JSON | `LLMValidationError` raised at the step boundary; engine retries with exponential backoff |
| Transient network / rate limits | `LLMTransientError` is a retryable exception type |
| Step timeout | `asyncio.wait_for` per attempt; exceeded → counted as a retry-able failure |
| Required vs. optional steps | `StepConfig.required=False` lets a workflow continue past a failed optional step |
| Workflow-wide failure | Run is marked `FAILED`, error message persisted, final HTTP response shows the failing step |
| Audit | Every attempt is reflected in `step_executions.attempts` and `step_executions.error_log` |

## API

| Method | Endpoint | Purpose |
|---|---|---|
| `POST` | `/v1/workflows` | Submit a workflow run; returns `202 Accepted` with a run ID |
| `GET` | `/v1/workflows/{id}` | Fetch a run with all its step executions |
| `GET` | `/v1/workflows` | List recent runs (paginated via `?limit` and `?offset`) |
| `GET` | `/v1/workflows/registry/list` | Discover available workflow names |
| `GET` | `/health` | Liveness probe |
| `GET` | `/docs` | Interactive Swagger UI |

## Adding a new workflow

1. Define output schemas (Pydantic models) in `app/workflows/registry.py`
2. Write a builder function that returns a `list[Step]`
3. Register it in `WORKFLOW_REGISTRY`
4. (For the mock LLM to handle it) add a routing case in `app/llm/mock.py:_route`

That's it — the engine, API, and persistence all work without further changes.

## Adding a real LLM provider

1. Create `app/llm/<provider>.py` implementing `LLMClient`
2. Add a branch in `app/llm/factory.py`
3. Set `LLM_PROVIDER=<provider>` in `.env`

The mock's interface and the real provider's interface are identical — nothing else changes.

## Testing strategy

```
tests/
├── unit/             # fast, no DB; tests one class at a time
│   ├── test_mock_llm.py
│   ├── test_prompt_step.py
│   └── test_config_and_registry.py
└── integration/      # in-memory SQLite, full FastAPI app via httpx
    ├── test_engine.py
    └── test_api.py
```

Run with `make test` or `pytest`. Integration tests use an in-memory SQLite database with `StaticPool` so background tasks see the same schema as the request that scheduled them (a real subtle point that took some debugging to get right).

## What I'd do next

- **Step dependencies / DAG execution** — currently steps run in sequence. Real workflows often have parallelizable branches.
- **Webhook callbacks** — let clients subscribe to completion instead of polling
- **Prompt versioning** — store prompts in the DB and version them so we can A/B test
- **OpenTelemetry traces** — span-per-step would make slow workflows obvious in Jaeger / Grafana
- **Workflow definitions in YAML** — let non-engineers compose workflows without touching Python

## License

MIT — see [LICENSE](LICENSE).

---

Part of a four-repo portfolio demonstrating production-grade patterns for LLM-integrated backend systems. The companion repos cover document AI, event-driven processing, and a full-stack GenAI application.
