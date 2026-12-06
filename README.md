# Cryptomus AI Bot

Local Solana memecoin trading bot. It finds candidates, scores them, and records every decision. Paper mode comes first. Live trading stays off until it is explicitly approved.

## Current status

This repo is being built in small verified slices.

- Done: stack and architecture, coding standards and tooling.
- Verified in code on this branch: data model for records and replay (feature 3).
- Next: signal source contract, scoring contract, execution and safety contract, then the first paper loop.

See [docs/scope/index.md](docs/scope/index.md) for the full plan and [docs/specs/](docs/specs/) for decisions.

## Stack

- Python 3.12 with uv
- FastAPI, Jinja2, HTMX
- SQLite with WAL, SQLAlchemy 2, Alembic
- Pydantic v2, HTTPX, structlog
- pytest, Ruff, mypy (strict)

## Run locally

```bash
uv sync
uv run python -m cryptomus_ai
```

The service binds to `127.0.0.1:8765` by default. Check it with:

```bash
curl http://127.0.0.1:8765/health
```

For reload during development:

```bash
uv run fastapi dev
```

## Checks

```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy src tests
uv run pytest -q
```

Enable local hooks once:

```bash
uv run pre-commit install
uv run pre-commit run --all-files
```

## Configuration

Settings come from `BOT_` environment variables or a local `.env` file.

- `BOT_HOST` (default `127.0.0.1`)
- `BOT_PORT` (default `8765`)
- `BOT_TRADING_MODE` (`paper` only for now; `live` is rejected until approval support lands)
- `BOT_DATA_DIR` (default `<project>/data`)
- `BOT_LOG_DIR` (default `<project>/logs`)
- `BOT_HTTP_TIMEOUT_SECONDS` (default `3.0`)
- `BOT_LOG_LEVEL` (default `INFO`)

Do not put wallet keys or API keys in `.env`. Secrets are planned to use Windows Credential Manager through `keyring` when provider adapters land.

## Safety

- Paper trading is the default.
- Live trading is not enabled in this scaffold.
- Hard trading caps and fail closed behavior are part of the design and are added in the safety slices.
