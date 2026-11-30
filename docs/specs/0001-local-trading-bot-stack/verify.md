# Verify: stack and architecture · spec 0001 · updated 2026-11-30

_Steps derived from spec 0001 decisions and the feature 1 done-when. `/check verify` runs these; `/test` locks the durable ones._

## UI / manual

- No operator UI in this scaffold; the dashboard foundation is feature 7.

## Commands

- [ ] `uv sync --locked` → resolves without changing the lockfile.
- [ ] `uv run pytest -q` → 6 passed, including startup migration and foreign stdlib log rendering.
- [ ] `uv run ruff check .` → clean; vendored `.agents/skills` scripts are excluded.
- [ ] `uv run mypy src tests` → clean under strict mode.
- [ ] `uv run python -m cryptomus_ai` → binds `127.0.0.1:8765`; `GET /health` returns `{"status":"ok","mode":"paper","version":"0.1.0"}`.
- [ ] `BOT_TRADING_MODE=live uv run python -m cryptomus_ai` → startup fails with "live mode requires approval" (fail closed).
- [ ] After boot, query `data/bot.db` → `alembic_version` table exists; no revisions yet.

## Acceptance-criteria coverage

- Spec 0001 defines no numbered ACs. Steps cover the feature 1 done-when (stack recorded, scaffold boots locally, build passes) and the ratified decisions: Python 3.12 via uv, modular monolith boundaries, SQLite WAL with Alembic on startup, JSON logs with redaction, localhost binding, and paper-only fail-closed mode.
- Not covered here: the 700 MB / 1 GB memory target is unverified; a smoke test is required before claiming it.
