# Verify 0002 data model

Use these steps after the build lands. Each step points back to the acceptance criteria in [index.md](index.md).

1. Run `uv sync --locked`, then start the app with `uv run python -m cryptomus_ai`. Confirm startup completes with no migration warning. Then create a second Alembic head and confirm startup stops before the loop starts. This checks **AC-9**.
2. Inspect the SQLite file with a local client and confirm ten tables exist: events, runs, config_versions, candidates, scores, decisions, orders, trades, positions, and alerts. Confirm the events table has `event_key`, `sequence`, `payload`, and `payload_hash`. This checks **AC-1** and **AC-12**.
3. Insert one candidate, score, decision, pending order, placed order, trade, position open, and position close through the ports in one run. Confirm the event sequence covers all steps with full redacted payloads and replay returns them in the same order. This checks **AC-2**, **AC-4**, and **AC-12**.
4. Trigger a provider error and confirm a skip decision stores reason from the fixed enum, provider name, and caps snapshot with no filled order or trade. This checks **AC-3** and **AC-12**.
5. Append the same order idempotency key and trade signature twice. Confirm each repeat returns the existing row and appends a duplicate audit event. This checks **AC-5**.
6. Request open positions, recent decisions, run summary, and alerts from the projection reader. Confirm each view returns typed rows, bounded pages, a stable cursor, and a gap error on missing sequences. This checks **AC-6** and **AC-10**.
7. Attempt to store a fake private key and bot token in a raw payload and nested JSON key. Confirm recursive redaction removes them and a database scan finds no secret. Confirm `config_hash` includes mode and excludes secret fields. This checks **AC-7**.
8. Simulate a crash after a decision and before the order, then restart. Confirm the pending order or intent is visible with claim, attempt, retry time, and last error fields, and no duplicate order is created. Confirm a rejected order creates no trade or position. This checks **AC-8**.
9. Store a price with many decimal places and read it back unchanged. Confirm NaN, Infinity, and values beyond 18 places are rejected. This checks **AC-11**.
10. Insert two candidates with the same mint, source, and pool within 60 seconds. Confirm the second is treated as a duplicate by `candidate_key`. This checks **AC-1** and **AC-12**.
11. Run `uv run pytest -q`, `uv run ruff check .`, `uv run ruff format --check .`, and `uv run mypy src tests`. Confirm all four pass.
