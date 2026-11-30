# 0001. Local trading bot stack, rationale

## Context

You want one local bot that finds early Solana memecoin candidates, asks AI to score them, trades paper first, and can later trade a small live wallet with full autonomy inside hard caps. The machine has about 4 GB of RAM. The bot must start, stop, recover, and be inspectable from one Windows machine. It also needs phone alerts, a local dashboard, replay, and trade reports.

The build approach is Tracer Bullet. That means the first working version must prove a thin thread through discovery, scoring, execution, logging, and dashboard. The stack must make that thread easy to stand up before breadth is added.

There is no formal compliance scope in the request. Fund safety is still a hard engineering constraint. The AI must never hold wallet keys or set trade sizes. Risk rules must live in code and be covered by tests.

This topic is a foundational stack decision. It does not settle the data model, signal rules, scoring behavior, risk limits, or dashboard design. Separate specs in the scope cover those.

## Options considered

### Option 1: Python monolith with ports and adapters and host managed AI scoring

One Python process owns the scheduler, loop, dashboard, and store. Domain code stays free of frameworks. Provider code sits behind ports. SQLite stores events and state. A hosted model scores candidates and returns strict JSON. (basis: monolith first for a small operator tool, ports and adapters for replaceable providers, fail closed for money operations)

**Pros**:

- Fastest path to a real end to end paper loop.
- Low memory use and simple local operation.
- Adapters keep Solana, AI, and market data choices reversible.
- Structured AI output is easy to validate and store.

**Cons**:

- One process means one failure domain.
- Hosted scoring depends on network and spend controls.
- SQLite needs disciplined short writes.

### Option 2: TypeScript monolith with Node and a local Postgres

A Node service with a relational database and a small web dashboard. Strong Solana SDK support and one language across API and pages. (basis: TypeScript Solana tooling, full stack web patterns)

**Pros**:

- Good Solana package ecosystem.
- One language for API and dashboard.
- Postgres gives stronger concurrency than SQLite.

**Cons**:

- Heavier memory footprint on a 4 GB machine.
- More setup for a single local operator.
- Risk rules in a dynamic language need stricter process discipline.

### Option 3: Rust service with a local model

A compiled service with local inference and tight resource control. Strong performance and no hosted AI dependency. (basis: performance first services, local inference)

**Pros**:

- Very low runtime overhead for the trading loop.
- No remote AI key or model cost.
- Strong type safety.

**Cons**:

- Much slower to build the dashboard, adapters, and reports.
- A capable local model does not fit comfortably in 4 GB.
- More development time before the first real paper trade.

### Option 4: Microservices with a queue

Separate services for discovery, scoring, execution, and dashboard, connected by a broker. Clear ownership boundaries and independent scaling. (basis: service split by domain boundary)

**Pros**:

- Strong isolation between components.
- Each service can be restarted alone.
- Fits a larger team with clear ownership.

**Cons**:

- Far too much operational cost for one operator and one machine.
- Distributed failures make replay and audit harder.
- The first end to end thread takes much longer to prove.

## Rationale

The chosen option matches the real constraints better than the alternatives. One operator on one Windows machine does not need distributed services. A monolith with clean boundaries is easier to build, debug, and operate. It also supports the Tracer Bullet approach directly because the first paper loop can travel through every layer in one process.

Python is a good fit because the verified libraries cover signing, async RPC, HTTP, validation, logging, and testing. `solders` and `solana-py` are current and usable on Python 3.12 with Windows wheels. Jupiter Swap API V2 gives a current swap path. Helius and DEX Screener give chain and pair data without inventing providers. These choices stay behind adapters, so a later change is contained.

The hosted AI choice is deliberate. A strong local model does not fit the 4 GB budget, and a weak local model would make decision quality the bottleneck. Structured output gives a clear record for every decision. On timeout, invalid output, or provider error, the bot skips. That is the safe default for money.

SQLite is enough for the volume of one local bot. It also makes replay and audit simple. SQLAlchemy and Alembic add mature migration support without much weight. FastAPI with HTMX avoids a separate front end build and still gives the operator real pages and control actions.

The main tradeoff is that everything lives in one process and the AI is remote. That is acceptable here because the system is small, the memory budget is tight, and the first goal is a working paper loop. Separate specs will cover the risky behavior before live funds are enabled.

## References

**Project sources** (verifiable, in this repo):

- `docs/scope/index.md`: product scope and workflow defaults.
- `docs/scope/core.md`: stack and architecture feature and its definition of done.
- `.opencode/plan/solana-ai-bot-dev-plan.md`: the earlier dev plan used as input.
- Installed skills listed in the spec's `Implementation skills` field.

**Practices & standards**:

- Monolith first for small teams and single operator tools.
- Ports and adapters for replaceable providers.
- Fail closed on provider and scoring errors.
- Idempotency keys for money operations.
- Event log as the audit spine for replay and reports.
- Secrets out of source files and logs.
- Tracer Bullet slices, one real thread through every layer first.

**Links** (web verified, used during the stack walk):

- Solders GitHub: https://github.com/kevinheavey/solders
- Solders on PyPI: https://pypi.org/project/solders/
- solana-py GitHub: https://github.com/michaelhly/solana-py
- solana-py PyPI metadata: https://pypi.org/pypi/solana/json
- Jupiter Swap API V2: https://developers.jup.ag/docs/swap-api/v2
- Jupiter Order and Execute: https://developers.jup.ag/docs/swap/order-and-execute.md
- Jupiter Price API V3: https://developers.jup.ag/docs/price/index.md
- Helius docs index: https://docs.helius.dev/llms.txt
- Helius Getting Data: https://www.helius.dev/docs/getting-data.md
- DEX Screener API reference: https://docs.dexscreener.com/api/reference
- HTTPX async support: https://www.python-httpx.org/async/
- structlog: https://www.structlog.org/en/stable/
- Pydantic: https://docs.pydantic.dev/latest/
- SQLAlchemy 2 ORM quick start: https://docs.sqlalchemy.org/en/20/orm/quickstart.html
- Alembic: https://alembic.sqlalchemy.org/en/latest/
- FastAPI: https://fastapi.tiangolo.com/
- htmx docs: https://htmx.org/docs/
- Telegram Bot API: https://core.telegram.org/bots/api
- Telegram Bot API changelog: https://core.telegram.org/bots/api-changelog
- pytest asyncio: https://pytest-asyncio.readthedocs.io/en/latest/
- RESPX: https://lundberg.github.io/respx/
