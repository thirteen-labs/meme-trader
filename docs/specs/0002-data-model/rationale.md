# 0002. Data model decision record

## Context

The bot needs one durable record that can serve three jobs at once. The trading loop needs current state, such as open positions and recent decisions. The operator needs an audit trail that shows exactly why a trade happened or was skipped. Replay and reports need the original order of events, not a best guess from timestamps.

The machine has about 4 GB of RAM and one local SQLite file. SQLite has one writer, so writes must stay short and predictable. The same schema must serve paper and live runs. Live mode stays blocked until approval exists, but the record shape must already hold the approval reference and config version so live mode does not force a breaking migration later.

Provider failures are normal in this system. A scoring call can fail, a feed can be stale, and an order can be rejected. The record must show the candidate, the reason, the provider, and the caps that were in force. It must also make a skipped candidate impossible to confuse with a trade. Secrets must never enter the file, because backups and logs of a local trading database are easy to copy.

## Options considered

### Option 1: Nine typed tables plus one event table

Every scope record gets a typed table with named columns and constraints. A single events table records the sequence, run, entity reference, full redacted payload, and payload hash. The typed tables carry current state and report fields, while the event table is the source of replay order.

**Pros**:

- Strong constraints for candidate identity, order keys, and trade signatures.
- Fast queries for dashboard and reports without parsing raw JSON.
- Replay order is explicit and stable under concurrent writes.
- Later slices can add fields through migrations without changing the record idea.

**Cons**:

- More tables and more migration code than a single table design.
- Every write must keep the event row and typed row in one transaction.
- Full event payloads grow the database over time.
- Corrections require new events instead of direct edits.

### Option 2: One events table with JSON payloads

All records live as event rows with a JSON payload. A flexible schema would let new providers add fields without migrations.

**Pros**:

- Smallest table count and fastest schema to start.
- New feed or provider fields need no structural change.
- Append logic is simple.

**Cons**:

- Unique rules and required fields become application conventions instead of database guarantees.
- Dashboard and report queries parse JSON on every read.
- A bad payload is harder to detect before it is stored.

### Option 3: Typed tables with history rows

Each entity has a current row and a history copy. Reports read history, and the loop reads current state.

**Pros**:

- Straightforward for ordinary CRUD thinking.
- Current reads are fast.

**Cons**:

- Replay order depends on timestamps and row versions, which can tie or arrive late.
- Two row shapes per entity double the mapping work.
- A missed history write is hard to detect.

### Option 4: Mutable state tables with audit triggers

Current tables are mutable and database triggers copy changes into an audit table.

**Pros**:

- Familiar update flow.
- Audit capture happens in the database even if application code forgets.

**Cons**:

- Updates remain possible, so replay depends on trigger correctness.
- Trigger logic is hard to test and easy to drift from the ORM.
- Late arriving provider data can rewrite history that reports already used.

## Rationale

The typed tables plus event table fit the forces in Context better than the alternatives. The loop needs current state views, and typed rows give those views named columns with checks and indexes. The audit and replay needs need an unambiguous order, and the events sequence provides that without relying on timestamps. The 4 GB machine and single SQLite writer make one short transaction per append more attractive than a second store or a background projection process.

One JSON event table would be simpler to start, but it would push uniqueness and required fields into application code. For money operations that is the wrong place to trust. Typed tables with history rows would make replay order indirect, and mutable tables with triggers would keep the tempting ability to edit the past. The extra tables in the chosen option are a fair price for constraints you can test and a replay order you can prove.

A cross check found that a hash only event cannot replay a row and that status changes need their own evidence. The decision now stores a full redacted payload on every event and uses explicit transition methods for runs, orders, positions, and alerts. Typed rows are the current state projections, so no third stored projection is needed. Fixed vocabularies, Decimal bounds, keyring reference syntax, SQLite pragmas, and a migration lock close the remaining places where a builder would otherwise invent a value.

A build check found two values the design had not named. A trade decision needs a reason value, so the fixed list now includes `accepted`. Skip decisions keep the rejection reasons. The settings at this stage have no cap values, so `caps_json` is a versioned empty object. The risk spec can fill its values later without a schema change. Both choices keep the stored decision complete without inventing trading limits.

A second cross check found that the narrow update still left value sources open. The design now fixes the decision to order rule, the event field sources, the empty caps shape, the remaining vocabularies, score and position units, and the cursor and migration rules. These are boring constraints on purpose. A builder should not have to guess whether a pending order has a placement time or which side value means a buy.

Exact `Decimal` text, Pydantic validation at ports, allowlist serialization, and recursive redaction close the remaining gaps. They keep money math exact, keep vendor details out of the domain, and keep secrets out of a file that will be copied for backups.
