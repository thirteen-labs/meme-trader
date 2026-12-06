# 0003. Scoring depth and explanations

**Date**: 2026-11-30
**Status**: Proposed

## Summary

This decision gives every candidate one AI score with a verdict, a confidence number, and short reasons you can read. Deterministic code owns the cutoffs and the safety guards, while the model only proposes a score and text. One new column on the scores table stores the reasons so reports can filter them. The result is an auditable explanation for both trades and skips without a local model or a large prompt.

## Context

The bot needs a reason for every accepted and rejected candidate. A bare score does not tell the operator why a trade was taken or why a promising token was left alone, and reports cannot compare candidates without a stable reason vocabulary. The machine has about 4 GB of RAM and scoring uses a hosted API, so prompt size, call count, and spend all need hard limits. Spec 0002 already stores score, confidence, verdict, explanation, cost, latency, model, prompt version, and input hash, but it has no place for structured reasons and no verdict rule. That spec owns the fixed vocabularies and the read view contract, so this spec adds a pointer there rather than new vocabulary values.

> ⚠️ Premise note: This feature assumes the base scoring contract from scope feature 5, which has no spec. You chose to carry that base contract in this spec, so feature 11 can be built on its own. Scope feature 5 stays open until /scope reconciles it with this spec.

There is no named compliance scope and there is one local operator. Money handling still needs the append only evidence from spec 0002. Hard caps stay in deterministic code, outside the model prompt, as required by the project rules.

## Requirements

**User stories**:

- As the operator, I want a readable reason and confidence for every accepted and rejected candidate so that I can trust and audit the loop.
- As the trading loop, I want one validated score record that execution, logging, and the dashboard all use so that nobody guesses a field.
- As the operator, I want spend and memory guards that stop scoring before the budget or the machine is at risk.

**Acceptance criteria** (the contract, each criterion is independently checkable):

- **AC-1**: Every successful model call produces exactly one score row with a score and confidence from zero to one, a verdict, an ordered reasons list, and a short explanation, tied to one candidate and one input hash. A blocked or failed call produces no score row and instead produces a skip decision by the rules in spec 0002.
- **AC-2**: Deterministic code sets the verdict from the score. The default cutoffs are 0.70 for trade and 0.40 for watch, and validated settings must keep trade above watch above zero. Trade means 0.70 inclusive up to 1, watch means 0.40 inclusive up to 0.70 exclusive, and skip means below 0.40. Confidence below 0.50 caps the verdict at watch and adds the reason code `low_confidence`.
- **AC-3**: Reasons use only the fixed codes `liquidity_ok`, `liquidity_thin`, `volume_spike`, `volume_weak`, `age_fresh`, `age_old`, and `low_confidence`. A score has at most five codes with no repeats. Redaction runs before truncation, and the explanation is cut to at most 240 characters at a Unicode safe boundary with no secret inside.
- **AC-4**: A provider error, timeout, malformed response, or strict schema invalid response, meaning a missing or wrong score or confidence, gets one bounded retry with the same input hash. If it still fails, the loop writes a skip decision with reason `provider_error`, a redacted provider error, the provider name, and no score, trade, or position.
- **AC-5**: When the caps snapshot from `config_versions.caps_json` is at or above the daily or monthly AI spend cap, or process memory is at or above the configured guard of 800 MB, scoring does not call the model. The loop writes a skip decision with reason `caps_exceeded` and queues one alert for the guard episode. A failure to read memory fails closed the same way.
- **AC-6**: When the loop re enters after a crash and finds the same candidate and input hash already scored in that run, it reuses the existing score, appends a duplicate audit event naming the original score id, and makes no second model call.
- **AC-7**: One Alembic migration adds one nullable `reasons_json` column to the scores table, a JSON validity check, and a lookup index. Older rows remain valid and the executor contract does not change.
- **AC-8**: The recent decisions read view exposes verdict, score, confidence, and reasons for trade and skip decisions, with score fields nullable on skip rows. Reports filter through a named read filter over `decisions.reason` and `reasons_json`, with the same cursor and limit rules as spec 0002.
- **AC-9**: Every score carries the model id, configured prompt version, input hash, cost in USD, latency in milliseconds, and a redacted raw response. Cost comes from token usage and a configured price map, and a missing price skips the call with `provider_error`. JSON numbers parse by `Decimal(str(value))` under the 0002 rules, and Decimal values round trip exactly.
- **AC-10**: Spend cap, memory guard, and bad response each queue an alert with redacted detail, with one alert per failure class per run per 10 minutes. No secret appears in the database, event payload, alert, or log.
- **AC-11**: The prompt uses only the typed candidate fields symbol, source, price, liquidity, volume 24h, and age, escaped and delimited so feed text cannot act as instructions. The input hash stays as defined in spec 0002, and the prompt version is part of the prompt input so a version bump forces a new hash.
- **AC-12**: An unknown reason code is dropped from the list and logged while the score and confidence stay strict. Valid codes are kept, the first five valid codes in model order are stored, and `low_confidence` is prepended with the last code dropped when the list is full.
- **AC-13**: Every model call attempt, including retries and failures, increments a run state counter that the spend guard checks before the next call.

## Options considered

### Option 1: One verdict plus reasons

The model returns one score, confidence, verdict proposal, up to five reason codes, and one short explanation. Deterministic code sets the final verdict from thresholds and the loop uses the decision reason from spec 0002 for rejects. This is the chosen option.

**Pros**:
- Small response and prompt, low cost, and a fixed shape for strict validation.
- Reasons can be filtered in reports, while the text keeps the nuance.
- The hard decision boundary stays in tested code, outside the model.

**Cons**:
- Less detail than named subscores when investigating a candidate.
- Reason codes need governance when new signals are added.

### Option 2: Subscores plus aggregate

The model returns named subscores such as liquidity and holder quality, plus one aggregate score and explanation.

**Pros**:
- Richer explanations and easier comparison of which signal carried a decision.
- Fits naturally with later analytics by signal.

**Cons**:
- Larger response, larger prompt, and higher cost on every candidate.
- More validation rules and more reason codes to keep in sync with the data model.

### Option 3: Screen then deep score

A cheap first pass filters candidates and only survivors get the deep explanation call.

**Pros**:
- Saves spend when most candidates are weak.
- Keeps the deep prompt small and focused.

**Cons**:
- Two calls per survivor and an extra state to reconcile after a crash.
- The first pass can discard a candidate that a deeper look would have accepted.

### Option 4: Model owns the verdict

The model returns the verdict directly and code only records it.

**Pros**:
- Least code and fastest to wire into the loop.
- The model can weigh signals that a fixed threshold misses.

**Cons**:
- The hard decision boundary moves into the model, which conflicts with the project rule on hard caps.
- Different model versions can silently shift trading behavior.

## Decision

**Chosen option**: Option 1: One verdict plus reasons.

One strict scoring response per candidate, with code owned thresholds, confidence capping, fixed reason codes, and guards before the model call.

**Implementation skills**: `pydantic` (`pydantic/pydantic`, `.agents/skills/pydantic/`) · `httpx` (`codeatcode/oss-ai-skills`, `.agents/skills/httpx/`) · `structlog` (`claude-dev-suite/claude-dev-suite`, `.agents/skills/structlog/`) · `fastapi` (`fastapi/fastapi`, `.agents/skills/fastapi/`)

## Rationale

The score shape is kept small because scoring runs on every candidate and the hosted API is billed per call. A fixed response with strict Pydantic validation also makes a malformed answer easy to detect and retry. Code owned cutoffs match the project rule that hard caps stay outside the AI, and they make a verdict stable across model changes.

Structured codes are stored beside the existing explanation text because reports need to group by reason, while the operator still wants a sentence. One nullable column is enough, so the migration stays small and older rows keep working. A separate reject reason column would conflict with the decision reason already in spec 0002 and could store a positive code as a rejection, so the label comes from the decision and the reasons list instead. The memory guard at 800 MB leaves headroom under the 1 GB peak from spec 0001, and the caps snapshot from spec 0002 is authoritative, so this feature enforces values already committed at run start.

Details I settled as the engineer on this decision: one migration instead of a staged schema change because the table is still new; all three failure alerts with throttling because a bad response can repeat for hours; a lookup index instead of a unique constraint because spec 0002 allows many scores per candidate; cost from token usage with a configured price map because hosted APIs rarely return USD cost; and counting call attempts as well as cost because failed calls still spend money. The runner up for the migration was two migrations split around the thin thread, which would add churn for no benefit here.

## Feature design

**Data model sketch**:

| Entity | Key | New fields | Links | Rules |
| --- | --- | --- | --- | --- |
| scores | score_id, already in spec 0002 | `reasons_json`, JSON text, nullable for old rows and app required for new rows | belongs to candidates and events as in spec 0002 | CHECK json_valid, list of up to five fixed codes, ordered, no repeats, unknown codes dropped |
| scores | score_id, already in spec 0002 | no second new column | lookup index on candidate id and input hash | index is not unique, so many scores per candidate stay allowed |

The reject label comes from `decisions.reason` in spec 0002 plus the reasons list. All other score fields, the decision fields, and the event envelope stay exactly as in spec 0002. The new column is nullable so existing rows remain valid. A score row is immutable after insert.

**State transitions**:

No new state machine. Score rows are append only. The verdict is derived once at write time and never recomputed on read. A blocked or failed call creates no score row and goes straight to the skip decision rules from spec 0002. Decision action and order states stay as in spec 0002.

**API surface**:

These are in process ports, not HTTP endpoints. The dashboard reads through the existing query functions.

| Port function | Method | Key inputs | Key outputs | Auth | Key errors |
| --- | --- | --- | --- | --- | --- |
| `ScoreCandidate` | call | candidate_id, run_id, validated settings | tagged result: scored with score row, verdict, and reasons; blocked with `caps_exceeded`; or failed with `provider_error` | in process only | provider_error, caps_exceeded, schema_invalid, price unknown |
| `DecisionRepository.add` | call | tagged result from `ScoreCandidate`, caps snapshot, provider name and error | saved skip or trade decision row and event | in process only | invalid reason, missing score on a trade decision |
| `ProjectionReader.recent_decisions` | read | run_id, cursor, limit, optional reason filter and field | decision rows with nullable score, confidence, verdict, and reasons | in process only | unknown run, invalid cursor, limit outside 1 to 500, unknown filter field |
| `AlertRepository.enqueue` | call | event_type, channel, recipient_ref, redacted detail, throttle key | saved alert row or the existing throttled alert | in process only | invalid vocabulary, unknown run |

**Value sourcing**:

| Action | Value produced or displayed | Source |
| --- | --- | --- |
| score candidate | score and confidence | strict scoring response fields parsed by `Decimal(str(value))`, validated as Decimal from zero to one |
| score candidate | verdict | derived by code from the configured cutoffs and the confidence cap, with defaults 0.70 and 0.40 |
| score candidate | reasons | scoring response codes filtered against the fixed set, first five in model order, with `low_confidence` prepended when needed |
| score candidate | reject label | `decisions.reason` from spec 0002 plus the stored reasons list, not a stored column |
| score candidate | explanation | scoring response text, redacted recursively, then cut to 240 characters at a Unicode safe boundary |
| score candidate | model id and prompt version | validated settings, copied verbatim to the score row, prompt version also embedded in prompt input |
| score candidate | input hash | SHA-256 over canonical candidate and prompt input, exactly as in spec 0002 |
| score candidate | cost in USD | token counts from the adapter response multiplied by the configured price map, or skip with `provider_error` when price is unknown |
| score candidate | latency | application monotonic clock in milliseconds |
| score candidate | raw response | redacted adapter JSON text |
| score candidate | prompt fields | candidate row columns symbol, source, price, liquidity, volume 24h, and age, escaped and delimited |
| score candidate | memory reading | process RSS from `psutil` at the guard check, compared with the configured 800 MB default, fail closed on read error |
| score candidate | daily and monthly spend so far | sum of scores.cost_usd joined through score events to `events.occurred_at` in the current UTC day and month, compared with the caps snapshot |
| score candidate | attempt count | run state counter incremented before every model call, including failed calls |
| score candidate | duplicate flag | lookup by candidate id and input hash in the same run, naming the original score id in the audit event |
| decision | action and reason | spec 0002 rules, with watch and skip mapping to skip with `score_below_threshold`, and guard block mapping to `caps_exceeded` |
| decision | caps snapshot | `config_versions.caps_json` copied verbatim, as in spec 0002 |
| alert | channel and recipient reference | fixed telegram channel and keyring reference from settings, as in spec 0002 |
| alert | error detail and throttle key | redacted adapter or guard text and one key per failure class per run per 10 minutes |
| read view | cursor, page, and reason filter | last event sequence, bounded limit, and named filter over decision reason or reasons, as in spec 0002 |
| event append | payload and hash | redacted Pydantic dump and canonical SHA-256, as in spec 0002 |

**Key invariants**:

- The model never sets the final verdict, a cap decision, or an order. It can move only score, confidence, reason codes, and explanation text.
- A score below 0.40 never maps to trade, and confidence below 0.50 never maps to trade.
- Settings validation requires trade cutoff above watch cutoff above zero, so a bad setting cannot widen the trade range.
- A guard block makes no model call and writes no score. The authoritative values are the caps snapshot in `config_versions.caps_json`, built from settings at run start.
- A provider failure writes no score and no trade, as in spec 0002.
- Call attempts count against the spend guard even when no score row is written.
- Reason codes come only from the fixed six plus `low_confidence`. An unknown code is logged and dropped, not stored.
- Reasons are ordered, contain at most five entries, and contain no repeats. `low_confidence` is prepended when needed and the last code is dropped.
- The explanation is redacted first, then at most 240 characters at a Unicode safe boundary.
- A reused score produces a duplicate audit event that names the original score id and the re entered candidate reference.
- Every new score has a prompt version embedded in its prompt input, so a version bump changes the input hash.
- Alerts are throttled to one per failure class per run per 10 minutes.
- The scoring adapter uses the shared circuit breaker and an idempotency key from input hash plus attempt number.
- No secret value reaches a score row, event payload, alert, or log line.
- The executor contract from spec 0002 is unchanged. This feature only adds score detail and guards before the decision.

**Security model**:

One operator on the local machine. FastAPI stays bound to localhost and control actions keep the Origin checks from spec 0001. No new role or login is added. The AI key stays in Windows Credential Manager through keyring, and only a reference appears in settings. Candidate text is untrusted feed data, so the prompt escapes and delimits it and the response schema limits what the model can return. All model responses and errors pass through recursive redaction before storage or logging. There is no named compliance scope, but the append only evidence from spec 0002 stays intact for money decisions.

**Configuration required**:

- `BOT_SCORING_MODEL`: hosted model id, required, recorded on every score.
- `BOT_SCORING_PROMPT_VERSION`: short version such as `scoring-v1`, bumped by hand when prompt text changes and embedded in prompt input.
- `BOT_SCORING_TRADE_THRESHOLD`: score cutoff for trade, default 0.70, must exceed the watch cutoff.
- `BOT_SCORING_WATCH_THRESHOLD`: score cutoff for watch, default 0.40, must be above zero.
- `BOT_SCORING_CONFIDENCE_FLOOR`: confidence below this caps the verdict at watch, default 0.50.
- `BOT_SCORING_MAX_REASONS`: maximum reason codes, default 5.
- `BOT_SCORING_EXPLANATION_MAX_CHARS`: explanation limit, default 240.
- `BOT_SCORING_MEMORY_GUARD_MB`: memory guard, default 800.
- `BOT_SCORING_DAILY_SPEND_CAP_USD` and `BOT_SCORING_MONTHLY_SPEND_CAP_USD`: hosted AI caps from spec 0001, written to caps snapshot at run start and enforced before the call.
- `BOT_SCORING_PRICE_MAP`: token prices per million tokens by model id, used to compute USD cost. An unknown model skips with `provider_error`.
- `BOT_AI_API_KEY_REF`: keyring reference to the hosted AI key. The key value never enters settings or the database.

**Critical test scenarios**:

- Happy path: a candidate scores 0.82 with confidence 0.9 and three valid reasons, the verdict is trade, the explanation is readable, and the read view shows all of it, verifies **AC-1**, **AC-2**, **AC-3**, and **AC-8**.
- Boundary case: a candidate scores exactly 0.70 with confidence 0.9 and trades, a candidate at exactly 0.40 watches, and a candidate at 0.45 with confidence 0.3 watches with `low_confidence`, verifies **AC-2** and **AC-3**.
- Confidence cap case: a candidate scores 0.82 with confidence 0.3, the verdict is watch, `low_confidence` is prepended, and no trade decision is made, verifies **AC-2** and **AC-12**.
- Failure case: the model returns malformed JSON twice, the second attempt uses the same input hash, and the result is a skip decision with `provider_error`, redacted error, and no score or order, verifies **AC-4**.
- Failure case: the monthly spend cap is reached after repeated failed calls, process memory reads 810 MB, no model call is made, and two throttled alerts are queued with redacted detail, verifies **AC-5**, **AC-10**, and **AC-13**.
- Failure case: memory reading raises an error and the loop fails closed with `caps_exceeded` and one alert, verifies **AC-5**.
- Failure case: the same candidate and input hash are found after a crash re entry, the existing score is reused, a duplicate audit event names the original score id, and cost does not increase, verifies **AC-6**.
- Migration case: a database with rows from spec 0002 opens after the migration and those rows have null reasons, verifies **AC-7**.
- Data case: a response uses ten reason codes, two of them unknown, a code repeats, and the explanation is 500 characters. Stored reasons are five unique valid codes and the explanation is 240 characters, verifies **AC-3**, **AC-9**, and **AC-12**.
- Security case: a model error includes a bearer token and an API key, and feed text in `symbol` tries to give instructions. The error text in the decision, alert, event, and log is redacted and the prompt keeps feed text delimited, verifies **AC-10** and **AC-11**.
- Auth case: a request from a foreign Origin cannot reach a control action, using the rule from spec 0001, verifies **AC-8** and **AC-10**.

## Build plan

Ordered as a Tracer Bullet slice. The first tasks carry one candidate all the way from a validated response to the read view, then the guards and hardening are added around that thread.

1. Add strict Pydantic schemas for score and confidence, lenient reason codes, bounded explanation, decimal parsing by `Decimal(str(value))`, and redact before truncate, satisfies **AC-1**, **AC-3**, **AC-9**, **AC-10**, **AC-12**.
2. Add the prompt builder for escaped and delimited typed candidate fields, prompt version in the prompt input, and the 0002 input hash, satisfies **AC-1**, **AC-11**.
3. Add one Alembic migration for `reasons_json`, a JSON validity check, and the lookup index, satisfies **AC-7**, **AC-8**.
4. Wire the hosted scoring adapter with HTTPX timeout, one bounded retry, shared circuit breaker, idempotency key from input hash and attempt number, token based cost from the price map, latency, and redacted raw response, satisfies **AC-4**, **AC-9**, **AC-10**, **AC-13**.
5. Add deterministic verdict mapping with half open ranges, settings validation, confidence capping, reason cleanup, and the tagged scored, blocked, or failed result, satisfies **AC-1**, **AC-2**, **AC-3**, **AC-12**.
6. Add memory and spend guards before the call from the caps snapshot and a run state attempt counter, with skip decisions and throttled alerts, satisfies **AC-5**, **AC-10**, **AC-13**.
7. Add duplicate reuse by candidate id and input hash after crash re entry, with a duplicate audit event naming the original score id, satisfies **AC-6**.
8. Extend the recent decisions read view with nullable score fields and reasons, and add the named reason filter used by reports, satisfies **AC-8**.
9. Amend spec 0002 with the reason code pointer, the read view limit range, and nullable score fields on skip rows, satisfies **AC-7**, **AC-8**, **AC-12**.
10. Add structured logs for score, verdict, guard blocks, retries, attempt counts, and dropped codes, satisfies **AC-9**, **AC-10**, **AC-12**, **AC-13**.
11. Add tests for the happy path, verdict boundaries, confidence cap, bad responses, failed call spend, guards, duplicate reuse, migration compatibility, reason cleanup, redaction, prompt delimiting, and Origin checks, satisfies **AC-1** through **AC-13**.

## Consequences

**Positive**:

- Every accepted and rejected candidate has a stable, filterable reason and a confidence number.
- The model cannot move a hard boundary, so model changes cannot silently change trading rules.
- The score response is small and validated, which controls cost and makes failures obvious.
- Spend and memory guards act before a paid call, not after.
- Existing score evidence stays valid after a small nullable migration.

**Negative / tradeoffs**:

- Reason codes need upkeep when new signals arrive, or the fixed set will stop describing reality.
- A confidence cap can hold back a good candidate when the model is uncertain.
- The extra guard checks and lookup add work to every candidate.
- Structured reasons add one column and more validation code than plain explanation text.
- Reason codes are limited to fields the prompt actually carries, so later signals need a prompt change as well as a code change.
- A duplicate input hash reuses an old score, and the prompt version is part of that hash so a version bump forces rescoring.

**Neutral**:

- Feature 5 still exists in the scope and needs reconciliation with this spec.
- Alerts are queued through the existing port. The Telegram adapter lands with feature 13.
- The dashboard read view gains fields, but page design stays with feature 7.
- Spend totals come from score rows, so a failed call with no score does not consume budget in this accounting.

## Follow-up

- [ ] Reconcile scope feature 5 with this spec, since this spec carries the base scoring contract.
- [ ] Define signal freshness in the signal source contract before trusting age based reason codes.
- [ ] Add the Telegram delivery adapter in feature 13 for the alerts queued here.
- [ ] Verify the 800 MB guard with the memory smoke test from spec 0001 before the first long paper run.
- [ ] Set the live spend caps explicitly before live mode is approved in feature 12.
