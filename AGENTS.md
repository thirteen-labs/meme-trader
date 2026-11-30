# Cryptomus AI Bot

## Stack

- Language and runtime: Python 3.12 on Windows, pinned by uv
- Pattern: modular monolith with ports and adapters, one local process
- API and pages: FastAPI, Jinja2, HTMX, bound to localhost
- Storage: SQLite with WAL, SQLAlchemy 2, Alembic on startup
- Boundaries and logs: Pydantic v2, HTTPX, structlog JSON with redaction
- Trading providers: solders, solana-py, Jupiter Swap API V2, Helius, DEX Screener, hosted OpenAI compatible scoring, Telegram alerts, keyring secrets

## Build approach

Tracer Bullet: prove one working thread through every layer, then thicken each part.

## Commands

```bash
uv sync
uv run python -m cryptomus_ai
uv run fastapi dev
uv run ruff check .
uv run ruff format --check .
uv run mypy src tests
uv run pytest -q
```

## Specs

Stored in `docs/specs/`. Decision specs use a directory with `index.md`, `rationale.md`, and `verify.md`.

## Rules

- Keep four boundaries: `domain`, `application`, `adapters` or `infrastructure`, and `api`. Outer layers depend inward, never the reverse.
- Domain code has no framework, ORM, or HTTP imports. Business rules and invariants live there as plain objects.
- Use cases in `application` orchestrate domain rules and ports. Adapters implement those ports and never leak vendor details inward.
- Hard trading caps stay outside the AI and live in deterministic tested code. Provider errors skip the trade and fail closed.
- Every adapter uses timeouts, bounded retries, a circuit breaker, and an idempotency key bound to quote and amount.
- Settings validate at startup. Secrets live in Windows Credential Manager through keyring, never in files or logs.
- Public functions and modules carry docstrings. Errors follow one project pattern and are logged as structured JSON with redaction.
- Type checking is strict. Ruff handles lint and format. pytest with asyncio and respx is the test gate. CI runs lint, typecheck, and tests on push.
- Precommit runs lint, format check, and typecheck. Recorded but installed by the tooling task.
- Git integration is on. Branch prefix is `feat/` and commits land per verified milestone. Push and pull requests still need your confirmation.

## Agent skills

- [uv](.agents/skills/uv/): `astral-sh/agent-plugins`, packages, environments, and lockfiles
- [fastapi](.agents/skills/fastapi/): `fastapi/fastapi`, routes, dependencies, and responses
- [pydantic](.agents/skills/pydantic/): `pydantic/pydantic`, validation and settings models
- [httpx](.agents/skills/httpx/): `codeatcode/oss-ai-skills`, timeouts, pooling, retries, and respx fakes
- [structlog](.agents/skills/structlog/): `claude-dev-suite/claude-dev-suite`, JSON logs and context binding
- [integrating-jupiter](.agents/skills/integrating-jupiter/): `jup-ag/agent-skills`, swap flows, becomes area specific under execution adapters
- [helius-api](.agents/skills/helius-api/): `agiprolabs/claude-trading-skills`, RPC and webhooks, becomes area specific under market data
- [dexscreener-api](.agents/skills/dexscreener-api/): `agiprolabs/claude-trading-skills`, pair data, becomes area specific under market data
- [telegram-bot-api-messages-and-formatting](.agents/skills/telegram-bot-api-messages-and-formatting/): `nzhulikov/telegram-bot-skills`, alerts, becomes area specific under notifications

Declined: MCP servers

## Context files

<!-- Nested AGENTS.md files are listed here as they are created -->

_Drafted by /audit from the repo, worth a quick human pass. Edit freely: once a line stops matching this draft, later runs treat it as curated and will flag rather than overwrite it._
