# 0002. Data model for records and replay

**Date**: 2026-11-30
**Status**: Accepted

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
- **AC-3**: A provider error or rule reject produces a decision row with reason from a fixed enum, provider name, and caps snapshot copied from the run config version, and no trade or position is created. A trade decision uses the fixed reason `accepted`.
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

- All primary keys are UUID4 text. The event store generates `events.event_key`. Callers supply `idempotency_key` for external dedupe. `entity_id` is the typed row id.
- Timestamps are UTC ISO 8601 text from the application clock, except `discovered_at`, which comes from the feed and is bucketed for dedupe.
- Decimal values allow up to 18 decimal places, reject NaN and Infinity, and never round on storage. JSON payloads encode Decimal values as strings.
- Raw provider responses are JSON text columns on candidate, score, order, and trade rows. Event payloads are full redacted JSON, not hashes alone.
- `payload_hash` is SHA-256 over canonical redacted JSON with sorted keys.
- `candidate_key` is SHA-256 over canonical `source`, `pool_address`, `token_mint`, and the 60 second bucket of `discovered_at`.
- `config_hash` is SHA-256 over canonical validated settings including `mode`, with every secret excluded.
- `approval_ref` syntax is `keyring:<service>:<account>` and lives only on `config_versions`.
- `caps_json` is canonical JSON with integer `schema_version` set to 1 and `values` as an empty object. Decisions copy it verbatim into `caps_snapshot`. Empty values mean cap checks are not active yet, not that a zero cap was approved.
- SQLite connections enable WAL, foreign keys, `busy_timeout`, and `synchronous=FULL`. Writes retry bounded `SQLITE_BUSY` failures with jitter.
- A duplicate audit event payload carries the duplicate entity id and the original entity id.

**Fixed vocabularies**:

- mode: paper, live. The source is validated settings, never an adapter.
- entity_type: run, config_version, candidate, score, decision, order, trade, position, alert.
- event_type: run_started, run_stopped, run_failed, config_version_created, candidate_found, score_created, decision_made, order_pending, order_placed, order_filled, order_rejected, order_cancelled, position_opened, position_closed, position_stopped_out, alert_queued, alert_sent, alert_failed, duplicate_ignored.
- run status: starting, running, stopped, failed.
- order status: pending, placed, filled, rejected, cancelled.
- order side: buy, sell.
- chain: solana.
- fee asset: SOL in paper mode, adapter supplied asset id in live mode.
- alert channel: telegram.
- position status: open, closed, stopped out.
- alert status: queued, sent, failed.
- decision action: trade, skip.
- decision reason: accepted, provider_error, score_below_threshold, caps_exceeded, kill_switch, stale_candidate, duplicate_detected, manual_stop.
- score verdict: trade, watch, skip.
- scoring reason codes and the scoring verdict rule: see spec 0003. These codes apply to score rows only and never replace the decision reason vocabulary above.

**Data model sketch**:

| Entity | Required fields | Nullable fields | Links | Unique rules |
| --- | --- | --- | --- | --- |
| events | event_id, event_key, sequence, run_id, entity_type, entity_id, event_type, occurred_at, payload, payload_hash | idempotency_key | belongs to runs | sequence, event_key, idempotency_key where present |
| runs | run_id, mode, started_at, status, app_version, config_version_id | stopped_at | uses config_versions, has many events | none |
| config_versions | config_version_id, config_hash, mode, caps_json, created_at | approved_at, approval_ref | used by runs | config_hash |
| candidates | candidate_id, run_id, event_id, candidate_key, token_mint, symbol, chain, source, pool_address, discovered_at, price, liquidity, volume_24h, age_seconds, raw_payload | none | belongs to runs and events | candidate_key |
| scores | score_id, candidate_id, event_id, model, prompt_version, input_hash, score, confidence, verdict, explanation, cost_usd, latency_ms, raw_response | none | belongs to candidates and events | none |
| decisions | decision_id, run_id, candidate_id, event_id, action, reason, caps_snapshot | score_id, provider_name, provider_error | belongs to runs, candidates, scores, and events | none |
| orders | order_id, decision_id, event_id, quote_id, idempotency_key, mode, side, amount_in, expected_amount_out, status, attempt_count, next_retry_at | placed_at, provider_reference, claim_owner, last_error, duplicate_of_order_id | belongs to decisions and events | idempotency_key |
| trades | trade_id, order_id, event_id, signature, filled_amount_in, filled_amount_out, price, fee, fee_asset, filled_at | duplicate_of_trade_id | belongs to orders and events | signature |
| positions | position_id, run_id, trade_id, open_event_id, token_mint, amount, entry_price, status | close_event_id, exit_price, stop_loss, take_profit, pnl, closed_at | belongs to runs, trades, and events | trade_id |
| alerts | alert_id, run_id, event_id, event_type, channel, recipient_ref, status, created_at | sent_at, error | belongs to runs and events | none |

Cardinality: one run has many events, candidates, alerts, and positions. One candidate has many scores and decisions. One decision has many orders. One order has many trades. One trade has one position. One run uses one config version.

**Mutable current state columns**:

- runs: status, stopped_at.
- config_versions: approved_at, approval_ref.
- orders: status, placed_at, provider_reference, claim_owner, attempt_count, next_retry_at, last_error, duplicate_of_order_id.
- positions: status, close_event_id, exit_price, closed_at, pnl.
- alerts: status, sent_at, error.

Every other column is immutable after insert. A transition method appends an event and changes only the declared current state columns in the same transaction.

**State transitions**:

- run: starting to running to stopped, or starting to running to failed.
- order: pending to placed to filled, or pending to placed to rejected, or pending to placed to cancelled.
- position: open to closed, or open to stopped out.
- alert: queued to sent, or queued to failed.
- decision action: trade or skip. Skip is terminal. Provider errors and rule rejects use skip.

**Decision and order rules**:

- A trade action has reason `accepted` and needs a score verdict of `trade`. A score verdict of `watch` or `skip` produces a skip action with reason `score_below_threshold`.
- Adapter failures use reason `provider_error`, a redacted `provider_error` value, and the adapter id in `provider_name`. They have no score row.
- Rule rejects use `caps_exceeded`, `kill_switch`, `stale_candidate`, `duplicate_detected`, or `manual_stop`. A rule reject has no fill, trade, or position.
- A trade decision needs a quote with `quote_id`, side, `amount_in`, and `expected_amount_out` before the decision transaction. Only a trade decision creates the pending order in that same transaction. A skip creates no order.
- A pending order starts with status `pending`, null `placed_at`, null `provider_reference`, null `claim_owner`, null `last_error`, null `duplicate_of_order_id`, attempt count 0, and null `next_retry_at`. A scheduler claim sets `claim_owner` and `next_retry_at` and increments `attempt_count`. Placement sets `placed_at`, `provider_reference`, and status `placed`.
- Rejected and cancelled orders come from a provider rejection or an operator cancel action. They emit `order_rejected` or `order_cancelled` and create no trade or position.
- `orders.mode` is copied from `runs.mode`. `order_placed`, `order_filled`, `order_rejected`, and `order_cancelled` events carry the typed order row as payload.

**API surface**:

These are in process ports, not HTTP endpoints. The API and dashboard read through the query functions below.

| Port function | Method | Key inputs | Key outputs | Auth | Key errors |
| --- | --- | --- | --- | --- | --- |
| `EventStore.append` | append | event_type, entity_type, entity_id, run_id, occurred_at, payload, idempotency_key | event_id, event_key, sequence | in process only | duplicate event key, missing run, invalid vocabulary |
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
- recent_decisions returns decisions by event sequence for a run, bounded by the cursor and limit rules below, and score fields are nullable on decisions with no score row.
- run_summary reports run mode, status, start and stop times, decision counts, trade counts, and realized pnl only.
- alerts returns newest alerts by event sequence with status and redacted error text.
- A cursor is the last event sequence encoded as a string. The default limit is 100 and the maximum is 500. `next_cursor` is the last returned sequence. Events and open positions read upward. Recent decisions and alerts read downward from the newest sequence. Empty pages return an empty list and a null next cursor.

**Value sourcing**:

| Action | Value produced or displayed | Source |
| --- | --- | --- |
| start run | run_id, config_version_id, candidate and order ids | UUID4 generated when the row is appended |
| start run | app_version | package metadata from the installed distribution |
| start run | mode and initial status | validated settings mode and fixed run status starting |
| start run | started_at and stopped_at | application UTC clock |
| start run | config version | hash of validated settings including mode and excluding secrets |
| start run | caps snapshot | canonical JSON with integer schema version 1 and empty values |
| approve live | approval time and reference | operator approval secret in Windows Credential Manager, reference only in `config_versions.approval_ref` |
| add candidate | candidate_key | SHA-256 over source, pool address, token mint, and 60 second bucket of feed discovered time |
| add candidate | token_mint, symbol, chain, source, pool_address, discovered_at, price, liquidity, volume_24h, age_seconds, raw_payload | feed payload validated by Pydantic at the port |
| append event | event_id and event_key | UUID4 generated by the event store |
| append event | entity_id | typed row id supplied by the caller |
| append event | event_type and entity_type | fixed vocabularies in this spec |
| append event | payload | redacted Pydantic model dump of the typed record |
| append event | payload_hash | SHA-256 over canonical redacted JSON |
| append event | sequence | global SQLite integer sequence with a unique index |
| append event | occurred_at and idempotency_key | application UTC clock at append time and caller supplied key |
| append duplicate event | payload | duplicate entity id and original entity id |
| add score | score_id | UUID4 generated when the score is appended |
| add score | model and prompt_version | scoring adapter response validated by Pydantic |
| add score | input_hash | SHA-256 over canonical candidate plus prompt input |
| add score | score and confidence | scoring adapter response as Decimal values bounded from 0 to 1 |
| add score | verdict, explanation, cost_usd, latency_ms, raw_response | fixed verdict enum, adapter response, USD Decimal, integer milliseconds, and redacted adapter text |
| add decision | action and reason | decision and order rules above, with `accepted` for trade actions |
| add decision | score_id | score id when scoring happened, null on a provider error before scoring |
| add decision | provider_name and provider_error | adapter id from the provider registry and redacted adapter exception text |
| add decision | caps_snapshot | `caps_json` copied verbatim from the run config version |
| add order | idempotency key | SHA-256 over canonical decision id, quote id, and normalized amount in decimal text |
| add order | quote_id, side, amount_in, expected_amount_out | quote adapter response and fixed order side enum |
| add order | mode, status, placed_at | copied from run mode, fixed status pending, and null until placement |
| add order | claim, attempt, retry, and last error fields | scheduler state on the pending intent |
| transition order | placed_at, provider_reference, status | provider acknowledgement and fixed event type for the transition |
| reject or cancel order | reason and event | provider rejection or operator cancel action, with no trade or position |
| add trade | signature | provider fill response, or deterministic `paper:{order_id}` in paper mode |
| add trade | filled_amount_in, filled_amount_out, filled_at | provider fill response or paper fill values in token units |
| add trade | price | filled amount out divided by filled amount in at 18 decimal places |
| add trade | fee and fee_asset | provider fill response in fee asset units, with SOL as the paper default |
| open position | token_mint, amount, entry_price | trade fill token, amount in token units, and fill price in quote units |
| open position | open_event_id and status | position opened event id and fixed status open |
| open position | stop_loss and take_profit | deterministic risk intent, stored before a price tick source exists |
| close position | exit_price and closed_at | closing fill price in quote units and application UTC clock |
| close position | pnl | `(exit_price - entry_price) * amount` less fees converted at exit price, in quote asset units |
| close position | stopped out status and close_event_id | exit path chosen by deterministic risk code and position closed event id |
| add alert | channel and recipient_ref | fixed telegram channel and keyring reference |
| add alert | status, error, created_at, sent_at | Telegram adapter result, redacted error text, and application UTC clock |
| read views | counts, statuses, realized pnl, cursors | typed rows and event sequences, with realized pnl only |

**Key invariants**:

- History events are never updated or deleted. Only the declared current state columns change, and only through transition methods.
- Every event carries a full redacted payload. A hash alone is not enough for replay.
- An event append, its typed row, and any current state transition commit in one transaction. There is no third stored projection.
- A trade action uses reason `accepted`, follows a score verdict of `trade`, and has one pending order in the decision transaction. A skip action has no order.
- A rejected or cancelled order has no trade or position.
- A duplicate order key or trade signature returns the existing row and appends a duplicate audit event that names both rows. Silent ignore is not allowed.
- The pending order or intent is created in the decision transaction, with claim owner, attempt count, next retry time, and last error available to the scheduler. `placed_at` stays null until placement.
- The mode on every row comes from its run row. `orders.mode` is copied from `runs.mode` and never from an adapter.
- Caps are copied verbatim from the run config version. Empty cap values do not imply active checks or a zero cap. Risk rules stay in deterministic code outside this model.
- No secret value is written to any column or raw payload. Serialization uses an allowlist, redaction runs recursively through nested keys, and config hashing excludes every secret field. A database scan test proves this.
- Decimal values allow up to 18 places, reject NaN and Infinity, and encode as strings inside JSON.
- Candidate dedupe uses the 60 second bucket key, not exact discovered time equality.
- Startup fails closed on pending, unknown, or multiple migration heads. A pending revision is any current revision below the single head. An unknown revision is any database revision absent from the migration scripts. Multiple heads always fail.
- Startup uses a lock file at `data/migration.lock` with a 30 second fail closed timeout. It never auto downgrades.
- Replay reads in one transaction from an ascending global sequence. A gap is an error, and the start sequence is inclusive.
- Current state repair uses a read connection and batches of 500 events so the single writer is not blocked at startup.
- Positions close only on a full fill. Realized pnl is in quote asset units and includes fees converted at the exit price.
- Stop loss and take profit are stored intent until a price tick source exists. No open position pnl is reported without price ticks.

**Security model**:

One operator on the local machine. FastAPI stays bound to localhost and control actions keep Origin checks from spec 0001. The SQLite file gets normal Windows user file permissions. There is no application level login and no named compliance scope. Money handling still requires the append only audit trail above. Approval and alert recipient values are keyring references with the syntax `keyring:<service>:<account>`. Raw payloads pass through recursive redaction before storage.

**Configuration required**:

None. The config hash and approval reference are derived from validated settings and operator approval, not from new environment variables.

**Critical test scenarios**:

- Happy path: append a candidate, score, trade decision with reason `accepted`, pending order, placed order, trade, position open, and position close in one run, then replay from sequence and confirm the same order, verifies **AC-1**, **AC-2**, and **AC-4**.
- Failure case: a provider error writes a skip decision with reason `provider_error`, redacted provider text, provider name, and caps snapshot, and creates no pending order, fill, trade, or position, verifies **AC-3** and **AC-12**.
- Failure case: the same order idempotency key and trade signature are appended twice, and both repeats return the existing row and append duplicate audit events, verifies **AC-5**.
- Failure case: a migration is pending or unknown at startup, and the app stops before the loop starts, verifies **AC-9**.
- Failure case: `Decimal` NaN and Infinity inputs are rejected, and a price with many decimal places round trips unchanged, verifies **AC-11**.
- Security case: a fake payload with a token and private key is recursively redacted, and a database scan finds no secret, verifies **AC-7**.
- Auth case: a request from a foreign Origin cannot reach control endpoints, verifies the existing control rule from spec 0001 and supports **AC-6**.

## Build plan

1. Add Pydantic boundary schemas for ids, UTC timestamps, the Decimal contract, all fixed vocabularies, the event envelope with full redacted payload, SHA-256 helpers, and the candidate key, satisfies **AC-1**, **AC-11**, and **AC-12**.
2. Add the custom SQLAlchemy `Decimal` text type and declarative models for all ten tables with foreign keys, checks, unique indexes, duplicate links, pending intent fields, and declared current state columns, satisfies **AC-1**, **AC-5**, **AC-8**, and **AC-11**.
3. Add one Alembic revision that creates all tables and indexes, plus a migration lock and fail closed check for pending, unknown, or multiple head revisions, satisfies **AC-1**, **AC-5**, and **AC-9**.
4. Implement the `EventStore` port with append, list by run, replay from sequence, duplicate audit events, and bounded current state repair from a read connection, satisfies **AC-2**, **AC-6**, and **AC-9**.
5. Implement run start, secret free config hash including mode, versioned empty caps snapshot copied verbatim, and approval reference on `config_versions`, satisfies **AC-4**, **AC-7**, and **AC-12**.
6. Implement trade and skip decisions with fixed reason enum, `accepted` for trade actions, score mapping, redacted provider errors, and caps snapshot copied from the run config version, satisfies **AC-3** and **AC-12**.
7. Implement order idempotency hashing, the pending order in the decision transaction, initial and claim fields, placement fields, duplicate return with audit event, and rejected and cancelled paths, satisfies **AC-5**, **AC-8**, and **AC-12**.
8. Implement trade signature rules, fee asset, duplicate fill return with audit event, position open and close events, and realized pnl, satisfies **AC-2**, **AC-5**, and **AC-8**.
9. Implement cursor pagination with the string cursor rule, named read views, bounded limits, gap handling, and realized pnl only in summaries, satisfies **AC-6** and **AC-10**.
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
