# 0002. Data model for records and replay

**Date**: 2026-11-30
**Status**: Proposed

## Summary

This decision sets one SQLite record shape for the whole bot. Every step of a run becomes an ordered event with a full redacted payload, and a typed row (a row with named columns) keeps the details the loop, dashboard, and reports need. The shape works for paper and live runs, supports replay and audit trails, and keeps secrets out of the database. It uses one Alembic migration and one event store port so later slices can add feeds, scoring, and execution without changing the record shape.

## Requirements

**User stories**:

- As the operator, I want one durable record of every candidate, decision, order, and position so that I can audit and replay a run.
- As the trading loop, I want current state views so that I can check open positions and recent decisions without scanning all history.
- As the dashboard, I want queryable summaries and alerts so that I can see safety state without guessing.

**Acceptance criteria** (the contract, each criterion is independently checkable):

- **AC-1**: The schema stores every candidate, score, decision, order, trade, position, alert, run, and config version as append only evidence plus the current state needed by the loop.
- **AC-2**: A replay from an event sequence can rebuild every candidate, score, decision, order, fill, and position change in the same order as the original run, using full redacted event payloads and explicit open and close evidence.
- **AC-3**: A provider error or rule reject produces a decision row with reason from a fixed enum, provider name, and caps snapshot copied from the run config version, and no trade or position is created.
- **AC-4**: Paper and live runs use the same schema, and every row can be tied to one run with its mode and config version.
- **AC-5**: Order writes are duplicate safe through a unique idempotency key derived from quote id, amount, and decision id, and trade writes are duplicate safe through a unique signature. A duplicate returns the existing row and appends a duplicate audit event.
- **AC-6**: The first read projections expose open positions, recent decisions, run summary, and alerts as typed query results over the event and typed rows.
- **AC-7**: No private key, API token, or bot token is written to the database, and approval records store references only.
- **AC-8**: The decision transaction also creates a pending order or intent with claim, attempt, next retry, and last error fields, so a crash leaves a recoverable intent. A rejected or cancelled order creates no trade or position.
- **AC-9**: A startup with a pending or unknown migration fails closed before the loop starts. Current state columns are repaired from events in bounded batches using a read connection and a migration lock.
- **AC-10**: Long lists are read by cursor over the global event sequence, with fixed direction, bounds, and gap handling, and remain stable while new events arrive.
- **AC-11**: Money amounts, prices, scores, costs, fees, and pnl round trip exactly as `Decimal` values with fixed precision rules and no float conversion.
- **AC-12**: Event types, entity types, decision reasons, score verdicts, and all state values come from the fixed vocabularies in this spec, so no builder invents a value.

## Decision

**Chosen option**: Option 1: Nine typed tables plus one event table.

Store the nine records from the scope as typed tables, and add one events table that gives every write a global sequence and a full redacted payload for replay. Validation happens at ports with Pydantic, and the SQLAlchemy layer stores exact values as text. Typed rows are the current state projections. The four read views are queries over those rows, not a third stored projection.

**Implementation skills**: `pydantic` (`pydantic/pydantic`, `.agents/skills/pydantic/`) · `structlog` (`claude-dev-suite/claude-dev-suite`, `.agents/skills/structlog/`) · `fastapi` (`fastapi/fastapi`, `.agents/skills/fastapi/`)

## Feature design

**Storage contracts**:

- All primary keys are UUID4 text. `events.event_key` is a second UUID4 text key for external idempotency.
- Timestamps are UTC ISO 8601 text from the application clock, except `discovered_at`, which comes from the feed and is bucketed for dedupe.
- Decimal values allow up to 18 decimal places, reject NaN and Infinity, and never round on storage. JSON payloads encode Decimal values as strings.
- Raw provider responses are JSON text columns on candidate, score, order, and trade rows. Event payloads are full redacted JSON, not hashes alone.
- `payload_hash` is SHA-256 over canonical redacted JSON with sorted keys.
- `candidate_key` is SHA-256 over canonical `source`, `pool_address`, `token_mint`, and the 60 second bucket of `discovered_at`.
- `config_hash` is SHA-256 over canonical validated settings including `mode`, with every secret excluded.
- `approval_ref` syntax is `keyring:<service>:<account>` and lives only on `config_versions`.
- SQLite connections enable WAL, foreign keys, `busy_timeout`, and `synchronous=FULL`. Writes retry bounded `SQLITE_BUSY` failures with jitter.

**Fixed vocabularies**:

- entity_type: run, config_version, candidate, score, decision, order, trade, position, alert.
- event_type: run_started, run_stopped, run_failed, config_version_created, candidate_found, score_created, decision_made, order_pending, order_placed, order_filled, order_rejected, order_cancelled, position_opened, position_closed, position_stopped_out, alert_queued, alert_sent, alert_failed, duplicate_ignored.
- run status: starting, running, stopped, failed.
- order status: pending, placed, filled, rejected, cancelled.
- position status: open, closed, stopped out.
- alert status: queued, sent, failed.
- decision action: trade, skip.
- decision reason: provider_error, score_below_threshold, caps_exceeded, kill_switch, stale_candidate, duplicate_detected, manual_stop.
- score verdict: trade, watch, skip.

**Data model sketch**:

| Entity | Required fields | Nullable fields | Links | Unique rules |
| --- | --- | --- | --- | --- |
| events | event_id, event_key, sequence, run_id, entity_type, entity_id, event_type, occurred_at, payload, payload_hash | idempotency_key | belongs to runs | sequence, event_key, idempotency_key where present |
| runs | run_id, mode, started_at, status, app_version, config_version_id | stopped_at | uses config_versions, has many events | none |
| config_versions | config_version_id, config_hash, mode, caps_json, created_at | approved_at, approval_ref | used by runs | config_hash |
| candidates | candidate_id, run_id, event_id, candidate_key, token_mint, symbol, chain, source, pool_address, discovered_at, price, liquidity, volume_24h, age_seconds, raw_payload | none | belongs to runs and events | candidate_key |
| scores | score_id, candidate_id, event_id, model, prompt_version, input_hash, score, confidence, verdict, explanation, cost_usd, latency_ms, raw_response | none | belongs to candidates and events | none |
| decisions | decision_id, run_id, candidate_id, event_id, action, reason, caps_snapshot | score_id, provider_name, provider_error | belongs to runs, candidates, scores, and events | none |
| orders | order_id, decision_id, event_id, quote_id, idempotency_key, mode, side, amount_in, expected_amount_out, status, placed_at, attempt_count, next_retry_at | provider_reference, claim_owner, last_error, duplicate_of_order_id | belongs to decisions and events | idempotency_key |
| trades | trade_id, order_id, event_id, signature, filled_amount_in, filled_amount_out, price, fee, fee_asset, filled_at | duplicate_of_trade_id | belongs to orders and events | signature |
| positions | position_id, run_id, trade_id, open_event_id, token_mint, amount, entry_price, status | close_event_id, exit_price, stop_loss, take_profit, pnl, closed_at | belongs to runs, trades, and events | trade_id |
| alerts | alert_id, run_id, event_id, event_type, channel, recipient_ref, status, created_at | sent_at, error | belongs to runs and events | none |

Cardinality: one run has many events, candidates, alerts, and positions. One candidate has many scores and decisions. One decision has many orders. One order has many trades. One trade has one position. One run uses one config version.

**Mutable current state columns**:

- runs: status, stopped_at.
- config_versions: approved_at, approval_ref.
- orders: status, provider_reference, claim_owner, attempt_count, next_retry_at, last_error, duplicate_of_order_id.
- positions: status, close_event_id, exit_price, closed_at, pnl.
- alerts: status, sent_at, error.

Every other column is immutable after insert. A transition method appends an event and changes only the declared current state columns in the same transaction.

**State transitions**:

- run: starting to running to stopped, or starting to running to failed.
- order: pending to placed to filled, or pending to placed to rejected, or pending to placed to cancelled.
- position: open to closed, or open to stopped out.
- alert: queued to sent, or queued to failed.
- decision action: trade or skip. Skip is terminal. Provider errors and rule rejects use skip.

**API surface**:

These are in process ports, not HTTP endpoints. The API and dashboard read through the query functions below.

| Port function | Method | Key inputs | Key outputs | Auth | Key errors |
| --- | --- | --- | --- | --- | --- |
| `EventStore.append` | append | event_type, entity_type, entity_id, run_id, event_key, occurred_at, payload, payload_hash, idempotency_key | event_id, sequence | in process only | duplicate event key, missing run, invalid vocabulary |
| `EventStore.list_by_run` | read | run_id, cursor, limit | page of events and next cursor | in process only | invalid cursor, unknown run, limit outside 1 to 500 |
| `EventStore.replay_from_sequence` | read | inclusive sequence, limit | ordered events and next cursor | in process only | invalid sequence, sequence gap |
| `TypedRepository.add` | append | one Pydantic record | saved row id | in process only | duplicate identity, invalid state |
| `RunRepository.transition` | transition | run_id, target status, event payload | updated run row and event | in process only | invalid transition |
| `OrderRepository.transition` | transition | order_id, target status, provider reference, event payload | updated order row and event | in process only | invalid transition, duplicate key |
| `PositionRepository.open` | append | trade_id, entry values, event payload | open position row and event | in process only | duplicate trade link |
| `PositionRepository.close` | transition | position_id, exit values, target status, event payload | updated position row and event | in process only | invalid transition |
| `AlertRepository.transition` | transition | alert_id, sent or failed, result payload | updated alert row and event | in process only | invalid transition |
| `ProjectionReader` | read | named view, run_id, cursor, limit | typed read model page | in process only | unknown run, invalid cursor |

**Read view contract**:

- open_positions filters `positions.status = open` and orders by `open_event_id` sequence.
- recent_decisions returns the newest 100 decisions by event sequence for a run.
- run_summary reports run mode, status, start and stop times, decision counts, trade counts, and realized pnl only.
- alerts returns newest alerts by event sequence with status and redacted error text.
- Every page uses the same cursor rule as events. Empty pages return an empty list and a null next cursor.

**Value sourcing**:

| Action | Value produced or displayed | Source |
| --- | --- | --- |
| start run | run_id | UUID4 generated at run start |
| start run | app_version | package metadata from the installed distribution |
| start run | initial status | fixed run status starting |
| start run | started_at and stopped_at | application UTC clock |
| start run | config version | hash of validated settings including mode and excluding secrets |
| approve live | approval time and reference | operator approval secret in Windows Credential Manager, reference only in `config_versions.approval_ref` |
| add candidate | candidate_key | SHA-256 over source, pool address, token mint, and 60 second bucket of feed discovered time |
| append event | event_id and event_key | UUID4 generated by the event store |
| append event | event_type and entity_type | fixed vocabularies in this spec |
| append event | payload | redacted Pydantic model dump of the typed record |
| append event | payload_hash | SHA-256 over canonical redacted JSON |
| append event | sequence | global SQLite integer sequence with a unique index |
| append event | occurred_at | application UTC clock at append time |
| add score | model | scoring adapter response, validated by Pydantic |
| add score | prompt_version | prompt version string returned by the scoring adapter |
| add score | input_hash | SHA-256 over canonical candidate plus prompt input |
| add score | score and confidence | scoring adapter response as Decimal values bounded from 0 to 1 |
| add score | verdict | fixed score verdict enum |
| add score | cost_usd | provider usage response as USD Decimal |
| add score | latency_ms | integer milliseconds from the adapter monotonic clock |
| add score | raw_response | redacted adapter response text |
| add decision | reason | fixed decision reason enum |
| add decision | provider_name | adapter id string from the provider registry |
| add decision | caps_snapshot | caps_json copied from the run config version |
| add order | idempotency key | SHA-256 over canonical decision id, quote id, and normalized amount in decimal text |
| add order | quote_id, side, amount_in, expected_amount_out | quote adapter response and order intent side enum |
| add order | initial status | fixed order status pending |
| add order | claim, attempt, retry, and last error fields | scheduler state on the pending intent |
| add trade | signature | provider fill response, or deterministic `paper:{order_id}` in paper mode |
| add trade | price | filled amount out divided by filled amount in at 18 decimal places |
| add trade | fee and fee_asset | provider fill response, with SOL as the paper default |
| close position | exit_price | closing fill price |
| close position | pnl | `(exit_price - entry_price) * amount` less fees converted at exit price |
| close position | stopped out status | exit path chosen by deterministic risk code |
| add alert | channel and recipient_ref | notification adapter id and keyring reference |
| add alert | status and error | Telegram adapter result and redacted error text |

**Key invariants**:

- History events are never updated or deleted. Only the declared current state columns change, and only through transition methods.
- Every event carries a full redacted payload. A hash alone is not enough for replay.
- An event append, its typed row, and any current state transition commit in one transaction. There is no third stored projection.
- A decision with action skip has no filled order, trade, or position.
- A rejected or cancelled order has no trade or position.
- A duplicate order key or trade signature returns the existing row and appends a duplicate audit event. Silent ignore is not allowed.
- The pending order or intent is created in the decision transaction, with claim owner, attempt count, next retry time, and last error available to the scheduler.
- The mode on every row comes from its run row. `orders.mode` is copied from `runs.mode` and never from an adapter.
- Caps are copied from the run config version and enforced in deterministic code outside this model.
- No secret value is written to any column or raw payload. Serialization uses an allowlist, redaction runs recursively through nested keys, and config hashing excludes every secret field. A database scan test proves this.
- Decimal values allow up to 18 places, reject NaN and Infinity, and encode as strings inside JSON.
- Candidate dedupe uses the 60 second bucket key, not exact discovered time equality.
- Startup fails closed on pending, unknown, or multiple migration heads. It takes a migration lock and never auto downgrades.
- Replay reads in one transaction from an ascending global sequence. A gap is an error, and the start sequence is inclusive.
- Current state repair uses a read connection and bounded batches so the single writer is not blocked at startup.
- Stop loss and take profit are stored intent until a price tick source exists. No open position pnl is reported without price ticks.

**Security model**:

One operator on the local machine. FastAPI stays bound to localhost and control actions keep Origin checks from spec 0001. The SQLite file gets normal Windows user file permissions. There is no application level login and no named compliance scope. Money handling still requires the append only audit trail above. Approval and alert recipient values are keyring references with the syntax `keyring:<service>:<account>`. Raw payloads pass through recursive redaction before storage.

**Configuration required**:

None. The config hash and approval reference are derived from validated settings and operator approval, not from new environment variables.

**Critical test scenarios**:

- Happy path: append a candidate, score, decision, pending order, placed order, trade, position open, and position close in one run, then replay from sequence and confirm the same order, verifies **AC-1**, **AC-2**, and **AC-4**.
- Failure case: a provider error writes a skip decision with reason from the fixed enum, provider name, and caps snapshot, and creates no filled order or trade, verifies **AC-3** and **AC-12**.
- Failure case: the same order idempotency key and trade signature are appended twice, and both repeats return the existing row and append duplicate audit events, verifies **AC-5**.
- Failure case: a migration is pending or unknown at startup, and the app stops before the loop starts, verifies **AC-9**.
- Failure case: `Decimal` NaN and Infinity inputs are rejected, and a price with many decimal places round trips unchanged, verifies **AC-11**.
- Security case: a fake payload with a token and private key is recursively redacted, and a database scan finds no secret, verifies **AC-7**.
- Auth case: a request from a foreign Origin cannot reach control endpoints, verifies the existing control rule from spec 0001 and supports **AC-6**.

## Build plan

1. Add Pydantic boundary schemas for ids, UTC timestamps, the Decimal contract, fixed vocabularies, the event envelope with full redacted payload, SHA-256 helpers, and the candidate key, satisfies **AC-1**, **AC-11**, and **AC-12**.
2. Add the custom SQLAlchemy `Decimal` text type and declarative models for all ten tables with foreign keys, checks, unique indexes, duplicate links, pending intent fields, and declared current state columns, satisfies **AC-1**, **AC-5**, **AC-8**, and **AC-11**.
3. Add one Alembic revision that creates all tables and indexes, plus a migration lock and fail closed check for pending, unknown, or multiple head revisions, satisfies **AC-1**, **AC-5**, and **AC-9**.
4. Implement the `EventStore` port with append, list by run, replay from sequence, duplicate audit events, and bounded current state repair from a read connection, satisfies **AC-2**, **AC-6**, and **AC-9**.
5. Implement run start, secret free config hash including mode, and approval reference on `config_versions`, satisfies **AC-4**, **AC-7**, and **AC-12**.
6. Implement skip decisions with fixed reason enum, provider name, and caps snapshot copied from the run config version, satisfies **AC-3** and **AC-12**.
7. Implement order idempotency hashing, the pending order in the decision transaction, claim fields, duplicate return with audit event, and rejected and cancelled paths, satisfies **AC-5**, **AC-8**, and **AC-12**.
8. Implement trade signature rules, fee asset, duplicate fill return with audit event, position open and close events, and realized pnl, satisfies **AC-2**, **AC-5**, and **AC-8**.
9. Implement cursor pagination, named read views, bounded limits, gap handling, and realized pnl only in summaries, satisfies **AC-6** and **AC-10**.
10. Add tests for replay, duplicate writes, skip decisions, fail closed migration, secret scan, Decimal bounds, candidate dedupe window, and position close evidence, satisfies **AC-2**, **AC-3**, **AC-5**, **AC-7**, **AC-8**, **AC-9**, **AC-10**, and **AC-11**.

## Consequences

**Positive**:

- Replay has a full redacted event payload and one authoritative order source.
- Typed rows give dashboard and reports fast reads without parsing JSON on every request.
- Paper and live share one schema, so later slices do not need a breaking migration.
- Duplicate protection, transition evidence, and secret exclusion are structural, not habits.
- Exact `Decimal` storage keeps money math auditable.

**Negative / tradeoffs**:

- Ten tables, full event payloads, and one migration are more code and more database size than a single table design.
- Every append must write an event and a typed row in one transaction, which adds care around the SQLite single writer.
- Transition methods add code compared with direct updates.
- Bounded current state repair at startup adds work before the loop can start.
- Append only history means corrections need new events, not edits.
- Stop loss and take profit are inert until a price tick source exists.

**Neutral**:

- The events table carries replay order and payloads while typed rows carry current state and report fields.
- Raw provider payloads stay beside typed rows for debugging, with redaction at the boundary.
- Candidate dedupe uses a 60 second bucket, which trades exact time equality for stable repeat detection.
- This spec stores caps snapshots but does not check risk rules.

## Follow-up

- [ ] Design the execution and safety contract before live orders. It must define provider idempotency, quote expiry, chain reconciliation, and deterministic cap checks. This spec only stores caps and approval references.
- [ ] Add a price tick source before enabling stop loss, take profit, or unrealized pnl.
- [ ] Verify backup and restore after the first long paper run, including a scan for secrets in the backup.

## Rationale

Reasoning and options: see [rationale.md](rationale.md).

Verify steps: see [verify.md](verify.md).
