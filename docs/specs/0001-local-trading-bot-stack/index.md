# 0001. Local trading bot stack

**Date**: 2026-11-30
**Status**: Accepted

## Summary

This decision sets the foundation for a local Solana memecoin bot. It uses one Python process with clear boundaries, SQLite for a durable record, hosted AI for scoring, and adapters for market data and trading. The goal is a small system you can run and debug on a machine with about 4 GB of RAM. It keeps paper trading and live trading on the same path, with live mode blocked until you approve it.

This spec covers the stack only. Risk rules, the data model, signal rules, scoring behavior, and dashboard design stay in their own specs in the scope.

## Decision

**Chosen option**: Option 1: Python monolith with ports and adapters and host managed AI scoring.

Build one local Python process. Split the code into domain, application, adapters, and infrastructure. Put every provider behind a port so the trading loop does not depend on a vendor. Keep paper and live execution on the same code path with different adapters and contract tests for both. Keep all hard caps in deterministic code, outside the AI. Every adapter uses timeouts, bounded retries, a circuit breaker, and an idempotency key bound to the quote and amount. (basis: monolith first for a small team, ports and adapters for replaceable providers, fail closed for money operations, idempotency keys for money operations)

**Implementation skills**: `uv` (`astral-sh/agent-plugins`, `.agents/skills/uv/`) · `fastapi` (`fastapi/fastapi`, `.agents/skills/fastapi/`) · `pydantic` (`pydantic/pydantic`, `.agents/skills/pydantic/`) · `httpx` (`codeatcode/oss-ai-skills`, `.agents/skills/httpx/`) · `structlog` (`claude-dev-suite/claude-dev-suite`, `.agents/skills/structlog/`) · `integrating-jupiter` (`jup-ag/agent-skills`, `.agents/skills/integrating-jupiter/`) · `helius-api` (`agiprolabs/claude-trading-skills`, `.agents/skills/helius-api/`) · `dexscreener-api` (`agiprolabs/claude-trading-skills`, `.agents/skills/dexscreener-api/`) · `telegram-bot-api-messages-and-formatting` (`nzhulikov/telegram-bot-skills`, `.agents/skills/telegram-bot-api-messages-and-formatting/`)

## Proposed stack

| Layer | Choice | Reason |
|---|---|---|
| Pattern | Modular monolith with ports and adapters | One process is easy to run and debug, and the boundaries keep providers replaceable. |
| Language and runtime | Python 3.12 on Windows, managed by `uv` | Strong async support, Solana libraries, fast local setup, and one lockfile. |
| API and dashboard | FastAPI, Jinja2, HTMX | One small service serves JSON and operator pages without a Node build step. |
| Primary store | SQLite with write ahead log | Small, durable, easy to back up, and enough for one local bot and replay. |
| SQLite operations | One data directory, a single writer queue, a WAL checkpoint after big runs, Alembic on startup, and scheduled backups | Keeps writes short and gives a tested restore path. |
| Data access | SQLAlchemy 2 and Alembic | Mature object mapping and reliable schema migrations on SQLite. |
| Validation | Pydantic v2 | Strict schemas for config, AI output, and adapter boundaries. |
| Async HTTP | HTTPX with a 3 second default timeout and bounded retry | Prevents one slow provider from stalling the trading loop. |
| Solana primitives | `solders` and `solana-py` async client | Verified current libraries for keys, signing, and async RPC. |
| Live routing | Jupiter Swap API V2 order plus execute flow through an execution adapter | Pins quoting and submission. Quote id, minimum out, slippage, priority fee, quote expiry, and confirmation commitment are defined in the execution and safety spec. |
| Market data | Helius RPC and DEX Screener with freshness limits and backoff | Chain events plus pair liquidity and volume. GeckoTerminal was not verified, so it is not part of this stack. |
| AI scoring | Hosted OpenAI compatible API with structured output and strict Pydantic schemas | Good decisions without running a model on a 4 GB machine. Model id is required config and is recorded on every decision. Timeout, one retry, daily spend cap, and monthly spend cap are required. Errors fall back to skip with an alert. |
| Phone alerts | Telegram Bot API | Verified current push API, simple to test with a fake HTTP client. |
| Secrets | Windows Credential Manager through `keyring` | Keeps wallet keys and provider credentials out of files and logs. |
| Background work | In process `asyncio` scheduler with run state in SQLite | Enough for a few feeds and one executor. Run state records task name, cursor, last success, lock owner, attempt count, and in flight idempotency keys. Startup reconciles unresolved orders against chain state. |
| Access control | Local single operator, dashboard bound to localhost, Origin checks on control endpoints, CLI approval for live mode | No remote login system, but control actions still reject cross site requests. |
| Observability | `structlog` JSON files plus SQLite error and alert tables | Local, queryable, low memory, with redaction and an audit trail. |
| Hosting | `uv` environment supervised by Windows Scheduled Task | Autostart, fixed working directory, restart on failure, and a health probe. Lowest overhead on the target machine. |
| Quality | pytest, pytest asyncio, RESPX, Ruff, mypy | Covers async flows, HTTP fakes, style, and types for a money handling codebase. |
| Memory budget | About 700 MB typical and 1 GB peak | Leaves headroom on a 4 GB machine. No local model or heavy data frames. |

## Consequences

**Positive**:

- One process and one database make the first end to end thread fast to prove and easy to inspect.
- Provider adapters let you change AI, market data, or routing without rewriting the loop.
- Deterministic risk code keeps hard caps outside the model prompt.
- SQLite gives replay, audit, and reports a single source of truth.
- No local model means the memory budget stays realistic.

**Negative / tradeoffs**:

- A hosted AI provider adds an API key, cost cap, and network failure mode. The bot skips trades when scoring is unavailable.
- SQLite has one writer. The bot must keep writes short and avoid parallel writers.
- A local process stops when the machine is off or asleep. Good local health checks matter.
- More adapters mean more boilerplate than a direct integration.
- DEX Screener free access has rate limits. Caching and backoff are required.
- Live mode still needs a separate safety spec before any real funds are used.
- Windows Scheduled Task needs an OS account, environment, and restart limits. Health checks must catch a hung loop, not just a running process.
- Localhost controls still need Origin checks. Local binding alone is not a security boundary.

**Neutral**:

- The event store needs a retention rule before long runs. Audit events stay append only, while raw feed data can be pruned.
- Config versions become part of the live approval flow. The hash is stored on approvals, decisions, and events.
- The dashboard stays local and simple. Remote access is a later decision.
- The memory budget is a target, not a verified result. A smoke test must check it before the claim is final.

## Follow-up

- [ ] Design the data model before building record storage. Include the candidate envelope, order and execution result, run state, event schema, config version, and retention classes.
- [ ] Design the signal source contract before wiring feeds. Include freshness, dedupe, source cursor, cache time, and quota handling.
- [ ] Design the scoring contract before wiring AI. Include the decision enum, score, confidence, reasons, model id, prompt version, request id, latency, token count, cost, and validation status.
- [ ] Design the execution and safety contract before live mode. Include caps, live budget, approval record, wallet key identifiers, signing boundary, Jupiter parameters, confirmation policy, and chain reconciliation after a submitted transaction.
- [ ] Design the dashboard foundation before building pages. Include operator read models, polling interval, control actions, and alert status.
- [ ] Define alert types, severity, templates, throttle, retries, quiet hours, and delivery audit in the alerts work.
- [ ] Define replay inputs and report formulas as named projections over events.
- [ ] Run `/audit` after the scaffold to capture conventions and record installed skills in `AGENTS.md`.
- [ ] Record the declined MCP servers in `AGENTS.md` so they are not offered again.
- [ ] Capture project wide skill conventions at root level: `uv`, `fastapi`, `pydantic`, `httpx`, and `structlog`.
- [ ] Capture area skill conventions near their code: trading skills near market data and execution adapters, Telegram skill near notification adapters.
- [ ] Set the actual live budget before live mode is approved.
- [ ] Verify the memory budget with a smoke test before the first long paper run.

Reasoning and options: see [rationale.md](rationale.md).
