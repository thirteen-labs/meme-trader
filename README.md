# Cryptomus AI Bot

Local Solana AI memecoin trading bot. Paper only until live mode is explicitly approved.

See [the stack spec](docs/specs/0001-local-trading-bot-stack/index.md) for decisions and [the scope](docs/scope/index.md) for what is built next.

## Run locally

```bash
uv sync
uv run python -m cryptomus_ai
```

The service binds to `127.0.0.1:8765` by default. Check it with:

```bash
curl http://127.0.0.1:8765/health
```

Or use `uv run fastapi dev` for reload during development.

## Checks

```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy src tests
uv run pytest -q
```

Enable the local hooks once, then they run lint, format check, and typecheck before each commit:

```bash
uv run pre-commit install
uv run pre-commit run --all-files
```

CI runs the same checks plus tests on push and pull requests.

## Configuration

Settings come from `BOT_` environment variables or a local `.env` file. Nothing live-capable is configured in this scaffold: there are no wallet keys, provider credentials, order adapters, or control endpoints yet. Those arrive with the contracts and live approval features in the scope.

- `BOT_HOST` (default `127.0.0.1`)
- `BOT_PORT` (default `8765`)
- `BOT_TRADING_MODE` (`paper` only; `live` is rejected until approval support lands)
- `BOT_DATA_DIR` (default `<project>/data`)
- `BOT_LOG_DIR` (default `<project>/logs`)
- `BOT_HTTP_TIMEOUT_SECONDS` (default `3.0`)
- `BOT_LOG_LEVEL` (default `INFO`)

Never put wallet keys or API keys in `.env`. Secrets use Windows Credential Manager through `keyring` when the adapters land.
