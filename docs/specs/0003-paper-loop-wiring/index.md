# 0003. Paper loop wiring

**Date**: 2026-11-30
**Status**: Proposed

## Summary

This decision wires one thin paper trade through every layer of the bot. A real feed supplies a candidate, a hosted model scores it, a real quote prices a paper order, and deterministic code opens and closes a position. Every step writes an event and a typed row that the local operator page reads. Live orders, Telegram delivery, price ticks, and hard cap enforcement stay out of this slice.

## Requirements

**User stories**:

- As the operator, I want to press start and watch one real paper trade travel from candidate to decision to order to log to dashboard so that I know the whole path works.
- As the operator, I want a page that stays current without a WebSocket so that I can see the run state and the last closed position.
- As the loop, I want provider failures to become skip decisions with alerts so that a bad response never becomes a trade.

**Acceptance criteria** (the contract, each criterion is independently checkable):

- **AC-1**: One paper run starts and stops through local control endpoints with Origin checks. The loop cursor, poll timer, stop flag, and in flight guard stay in process memory, while every step is persisted through the ports in spec 0002. Before the loop starts, any run left in `running` from an earlier process is transitioned to `failed` with a `run_failed` event so the page never reports a live run that is not alive.
- **AC-2**: A real DEX Screener recent pairs response from `GET /latest/dex/pairs/solana` becomes a validated candidate through the existing `CandidateInput` port. The adapter sets `source` to `dexscreener`, selects the newest pair by `pairCreatedAt`, rejects a future `discovered_at`, and maps feed price, liquidity, volume, and raw payload. Freshness uses `BOT_MAX_CANDIDATE_AGE_SECONDS` and dedupe uses the spec 0002 `candidate_key`. A stale or duplicate candidate produces a skip decision with reason `stale_candidate` or `duplicate_detected`, a queued alert, and no score row. A duplicate skip names the existing candidate id.
- **AC-3**: A hosted OpenAI compatible response becomes a score row with model from `BOT_SCORING_MODEL`, prompt version `paper-v1`, `Decimal` score and confidence, fixed verdict, explanation, cost, latency, and redacted raw response. The response must echo the requested model or it is a provider error. Cost is computed from response usage and `BOT_SCORING_PRICE_IN_PER_MTOK` and `BOT_SCORING_PRICE_OUT_PER_MTOK`. Latency is measured locally as elapsed milliseconds around the HTTP call.
- **AC-4**: The loop trades only when the score verdict is `trade` and score and confidence both meet `BOT_SCORE_THRESHOLD` and `BOT_CONFIDENCE_MIN`. Every other verdict or threshold miss creates a skip with reason `score_below_threshold` and a queued alert. A successful trade creates one decision with reason `accepted`, a verbatim caps snapshot from the run config version, and one pending order. The order side is the fixed domain constant `buy`, validated against the spec 0002 side enum.
- **AC-5**: A Jupiter quote is fetched before the decision transaction. The adapter sends amount from `BOT_PAPER_AMOUNT_IN`, side `buy`, and slippage from `BOT_JUPITER_SLIPPAGE_BPS`. Quote id, expected amount out, and received time come from the response. Expiry is derived as received time plus `BOT_QUOTE_TTL_SECONDS`. An expired quote gets one re quote before the decision. A second unusable quote produces a skip with reason `provider_error`, a queued alert, and no decision or order.
- **AC-6**: A paper fill is deterministic from the quote, carries signature `paper:{order_id}`, and creates exactly one trade and one open position. The fee is the fixed domain constant zero in `SOL` units, so no price conversion is needed. Position amount is `filled_amount_out` in token units, entry price uses the spec 0002 divide rule, and stop loss and take profit are intent derived from settings.
- **AC-7**: The open position closes through the spec 0002 close path at the take profit price derived from entry price and `BOT_EXIT_TARGET_PCT`. The close event payload names `exit_reason` with value `target`. Stop loss stays inert intent until feature 16, so no stop close is claimed or tested here. Realized pnl uses exact `Decimal` math from spec 0002 with zero fees.
- **AC-8**: Every provider adapter uses `BOT_HTTP_TIMEOUT_SECONDS`, `BOT_HTTP_RETRIES` attempts, bounded backoff with jitter, and a circuit breaker with `BOT_CIRCUIT_BREAKER_THRESHOLD` and `BOT_CIRCUIT_BREAKER_RESET_SECONDS`. Provider ids are `dexscreener`, `openai-compatible`, and `jupiter`. An open breaker produces a `provider_error` skip and alert. After retries are spent, a failure produces a skip decision with redacted provider text, provider name, and a queued alert, with no trade or position. Reaching `BOT_MAX_CONSECUTIVE_SKIPS` transitions the run to `failed` with a `run_failed` event and stops the loop so a failing poll cannot fill the database with alerts.
- **AC-9**: A stop request received mid step lets the current step finish, then stops polling. The stop flag is checked before each decision, order placement, fill, close, and retry attempt. A stop before a decision writes a `manual_stop` skip. A stop after a decision but before placement cancels the pending order with status `cancelled`. The stop response reports the persisted run status plus the in memory stop flag.
- **AC-10**: The dashboard page shows run state, the open or last closed position, recent decisions, and the event trail from read paths over spec 0002 rows. It polls an HTMX fragment every 5 seconds and shows an empty state card before the first run. The page uses the latest run by `started_at`, shows persisted run status only, and limits decisions and events to 20 rows per fragment. The event trail uses `EventStore.list_by_run`. A new read method `ProjectionReader.last_closed_position` queries the existing positions table and adds no table or column.
- **AC-11**: The scoring API key reference has syntax `keyring:<service>:<account>` in `BOT_SCORING_KEY_REF` and is validated at startup. Missing keyring access fails closed before the loop starts. Alert rows use the fixed recipient reference `keyring:cryptomus-ai:telegram-bot` without sending. Redaction matches keys containing `private_key`, `api_key`, `token`, `authorization`, `secret`, or `password` case insensitively, plus values shaped like `Bearer <token>` and `api_key=<value>`. Raw payloads longer than `BOT_MAX_RAW_PAYLOAD_BYTES` are truncated with a redaction marker before storage. No secret value is written to a database column, event payload, raw payload, or log line.
- **AC-12**: This feature produces no live order, no Telegram delivery, and no new database table or Alembic revision. All new values come from validated settings, fixed domain constants, the fixed vocabularies in spec 0002, or derived values named below. While a position is open the loop pauses polling and writes no skip for candidates seen during that time. After a close, polling resumes.

## Decision

**Chosen option**: Option 1: Real providers behind ports with deterministic paper execution.

Build the thin thread with a DEX Screener adapter, a hosted scoring adapter, a Jupiter quote adapter, and deterministic paper fill and exit. Persist through the data model ports from spec 0002 and read through its projection reader and event store. Keep the loop state in memory for this slice.

**Implementation skills**: `fastapi` (`fastapi/fastapi`, `.agents/skills/fastapi/`) · `pydantic` (`pydantic/pydantic`, `.agents/skills/pydantic/`) · `httpx` (`codeatcode/oss-ai-skills`, `.agents/skills/httpx/`) · `structlog` (`claude-dev-suite/claude-dev-suite`, `.agents/skills/structlog/`) · `dexscreener-api` (`agiprolabs/claude-trading-skills`, `.agents/skills/dexscreener-api/`) · `integrating-jupiter` (`jup-ag/agent-skills`, `.agents/skills/integrating-jupiter/`)

## Feature design

**Data model sketch**:

This feature reuses the ten tables from spec 0002 unchanged. No Alembic revision is added. The loop cursor, poll timer, stop flag, and in flight guard live in process memory. Every candidate, score, decision, order, trade, position, alert, and run transition still writes one event and one typed row in the same transaction.

| Entity | Primary key | Links | Use in this feature |
| --- | --- | --- | --- |
| events | event_id | run_id, unique sequence | Full redacted trail for replay |
| runs | run_id | config_version_id | One continuous paper run |
| config_versions | config_version_id | unique config_hash | Stores thresholds, timing, and resilience settings |
| candidates | candidate_id | run_id, event_id, unique candidate_key | One fresh feed candidate |
| scores | score_id | candidate_id, event_id | Hosted model verdict |
| decisions | decision_id | run_id, candidate_id, score_id | Trade or skip with reason |
| orders | order_id | decision_id, unique idempotency_key | Pending then placed or cancelled paper order |
| trades | trade_id | order_id, unique signature | Deterministic paper fill |
| positions | position_id | run_id, trade_id | Open then closed paper position |
| alerts | alert_id | run_id, event_id | Queued alert on skip or error |

Cardinality stays as in spec 0002. One run has many events, candidates, decisions, positions, and alerts. One candidate has one score in this thin thread. One trade opens one position.

**State transitions**:

- In memory loop: idle to running to stop requested to stopped. A handled skip does not stop the loop unless the consecutive skip limit is reached.
- Persisted run: starting to running to stopped, or starting to running to failed, using only spec 0002 vocabulary. The in memory stop requested state is never written to `runs.status`. An interrupted `running` row is failed with `run_failed` before the loop starts.
- Order: pending to placed to filled, or pending to placed to rejected or cancelled, using spec 0002 transitions. A skip creates no order. A stop after a decision cancels the pending order.
- Position: open to closed. Stop loss and take profit are stored intent until a price tick source exists. The target exit writes `exit_reason` as `target` in the event payload.
- Alert: queued only. Sending stays in feature 13.

**API surface**:

| Endpoint or port | Method | Key inputs | Key outputs | Auth | Key errors |
| --- | --- | --- | --- | --- | --- |
| `/` | GET | none | Operator page HTML | Localhost only, no Origin check on reads | 500 on store failure |
| `/fragments/status` | GET | none | HTMX fragment with run, position, decisions, and events | Localhost only | 500 on store failure |
| `/runs/start` | POST | none | run_id, persisted run status, in memory flag | Localhost plus Origin check | 409 when running, 422 invalid settings, 500 |
| `/runs/stop` | POST | none | persisted run status, in memory flag | Localhost plus Origin check | 409 when not running |
| `CandidateSource.fetch` | port | cursor, max age | validated candidate batch | In process only | provider error, empty batch |
| `ScoreProvider.score` | port | candidate, model, prompt version | verdict, score, confidence, explanation, usage, cost, latency | In process only | provider error, invalid output, model mismatch |
| `QuoteProvider.quote` | port | token mint, side, amount, slippage | quote id, expected out, received at, derived expiry | In process only | provider error, expired quote |
| `PaperExecutor.fill` | port | placed order, quote | fill values with paper signature and zero fee | In process only | invalid quote, duplicate fill |
| `ProjectionReader.last_closed_position` | port | run_id | latest closed position row or none | In process only | unknown run |

**Value sourcing**:

| Action | Value produced or displayed | Source |
| --- | --- | --- |
| start run | run_id, config_version_id | UUID4 when the row is appended, config hash of validated settings |
| start run | mode | validated settings, fixed to paper in this feature |
| start run | poll interval, freshness window | `BOT_POLL_SECONDS`, `BOT_MAX_CANDIDATE_AGE_SECONDS` |
| start run | retry, breaker, and skip limits | `BOT_HTTP_RETRIES`, `BOT_CIRCUIT_BREAKER_THRESHOLD`, `BOT_CIRCUIT_BREAKER_RESET_SECONDS`, `BOT_MAX_CONSECUTIVE_SKIPS` |
| fetch candidate | feed path | fixed `GET /latest/dex/pairs/solana` |
| fetch candidate | token mint, symbol, chain, source, pool address, discovered at, price, liquidity, volume, age, raw payload | DEX Screener recent pairs response validated by `CandidateInput`; `source` fixed to `dexscreener`; newest `pairCreatedAt` selected; future times rejected |
| fetch candidate | raw payload size | truncated to `BOT_MAX_RAW_PAYLOAD_BYTES` with a redaction marker |
| fetch candidate | candidate_key | spec 0002 SHA-256 helper over source, pool, mint, and 60 second bucket |
| skip candidate | reason | fixed decision reason from spec 0002, chosen by freshness, dedupe, or stop rule |
| score candidate | model | `BOT_SCORING_MODEL`, sent in the request and required in the response |
| score candidate | prompt version | fixed domain constant `paper-v1` |
| score candidate | score, confidence, verdict, explanation, raw response | hosted model structured output validated by Pydantic |
| score candidate | cost | response usage multiplied by `BOT_SCORING_PRICE_IN_PER_MTOK` and `BOT_SCORING_PRICE_OUT_PER_MTOK` |
| score candidate | latency | local wall clock milliseconds around the HTTP call |
| trade decision | action and reason | verdict `trade` plus both settings thresholds, with `accepted` for trade and `score_below_threshold` otherwise |
| trade decision | caps snapshot | verbatim `caps_json` from the run config version |
| quote order | amount in, slippage, quote time to live | `BOT_PAPER_AMOUNT_IN`, `BOT_JUPITER_SLIPPAGE_BPS`, `BOT_QUOTE_TTL_SECONDS` |
| quote order | side | fixed domain constant `buy`, validated against spec 0002 enum |
| quote order | quote id, expected amount out, received at | Jupiter quote response |
| quote order | expiry | received at plus `BOT_QUOTE_TTL_SECONDS` |
| place order | idempotency key | SHA-256 over decision id, quote id, and amount text per spec 0002 |
| fill order | signature | deterministic `paper:{order_id}` per spec 0002 |
| fill order | filled amounts and fill price | quote amount in and expected amount out, price from spec 0002 divide rule |
| fill order | fee and fee asset | fixed domain constant zero and `SOL` from spec 0002 paper vocabulary |
| open position | stop loss and take profit | `BOT_EXIT_STOP_PCT` and `BOT_EXIT_TARGET_PCT` applied to entry price |
| close position | exit price | entry price multiplied by one plus `BOT_EXIT_TARGET_PCT` |
| close position | exit_reason | fixed value `target` in the close event payload |
| close position | realized pnl | spec 0002 formula using exact `Decimal` values and zero fees |
| queue alert | channel, recipient ref, status, event type | fixed telegram channel, fixed `keyring:cryptomus-ai:telegram-bot` reference, fixed queued status, `alert_queued` |
| dashboard block | run state | persisted run row; in memory flag only in the control response |
| dashboard block | last position | `ProjectionReader.last_closed_position` for closed rows or `open_positions` for the live row |
| dashboard block | decisions and event trail | `recent_decisions` with limit 20 and `EventStore.list_by_run` with limit 20 |
| every write | redaction | recursive redaction at application boundary in spec 0002 with the patterns in AC-11 |
| scoring call | API key | keyring reference resolved at startup from `BOT_SCORING_KEY_REF`, never stored |

**Key invariants**:

- No live order is submitted. Jupiter is used for quotes only.
- One run holds at most one open position at a time. While it is open the loop pauses polling and writes no skip for candidates seen during that time.
- The quote is fetched before the decision transaction. An expired quote creates no decision and no order.
- A skip decision creates no order, trade, or position.
- A provider failure is retried within the adapter budget, then becomes a skip with a queued alert. Provider text is redacted before storage or logging. The stop flag is checked before each retry attempt.
- A quote older than its derived expiry gets one fresh quote. A second unusable quote becomes a skip.
- A duplicate candidate writes the dedupe audit path and a skip decision naming the existing candidate id.
- The stop flag is checked before each decision, placement, fill, close, and retry. A started step always reaches a terminal state before the loop stops.
- The page contains no sample data. Empty projections render the empty state card.
- All money math uses `Decimal` values and spec 0002 rounding rules. No float conversion is allowed. The paper fee is zero and the stop exit is inert intent.
- The design source is the shadcnspace MCP free blocks `statistics-01` and `blog-04`, base style. Their React code is not installed. The local page uses Jinja and HTMX with the same card and feed structure, plain text status, and no images.

**Security model**:

One operator on one Windows machine. The FastAPI app stays bound to localhost. Control endpoints reject a request with a foreign Origin, per spec 0001. There is no login and no role model. Money and audit evidence stay append only in SQLite. The scoring API key lives in Windows Credential Manager and only a keyring reference is recorded in settings. No wallet key is read in this feature.

**Configuration required**:

- `BOT_POLL_SECONDS`: seconds between feed polls, validated as an integer from 1 to 3600.
- `BOT_MAX_CANDIDATE_AGE_SECONDS`: freshness window for a feed candidate, validated as an integer from 1 to 3600.
- `BOT_PAPER_AMOUNT_IN`: quote units per paper trade, validated as a positive `Decimal` with at most 18 places.
- `BOT_SCORE_THRESHOLD`: minimum score for a trade, validated from 0 to 1.
- `BOT_CONFIDENCE_MIN`: minimum confidence for a trade, validated from 0 to 1.
- `BOT_EXIT_TARGET_PCT`: paper take profit target, validated as a positive `Decimal`.
- `BOT_EXIT_STOP_PCT`: paper stop loss intent, validated as a positive `Decimal` below the target.
- `BOT_SCORING_MODEL`: hosted model id recorded on every score row and required in each response.
- `BOT_SCORING_PRICE_IN_PER_MTOK` and `BOT_SCORING_PRICE_OUT_PER_MTOK`: positive `Decimal` prices used to compute score cost from response usage.
- `BOT_SCORING_KEY_REF`: keyring service and account reference with syntax `keyring:<service>:<account>`.
- `BOT_JUPITER_SLIPPAGE_BPS`: slippage in basis points, validated as an integer from 1 to 1000.
- `BOT_QUOTE_TTL_SECONDS`: quote lifetime added to provider received time, validated as an integer from 1 to 300.
- `BOT_HTTP_RETRIES`: retry attempts after the first call, validated as an integer from 0 to 3.
- `BOT_CIRCUIT_BREAKER_THRESHOLD`: consecutive failures before a provider opens, validated as an integer from 1 to 10.
- `BOT_CIRCUIT_BREAKER_RESET_SECONDS`: time before a half open probe, validated as an integer from 1 to 60.
- `BOT_MAX_CONSECUTIVE_SKIPS`: skip count that fails the run and stops polling, validated as an integer from 1 to 50.
- `BOT_MAX_RAW_PAYLOAD_BYTES`: raw payload cap before redaction and storage, validated as an integer from 256 to 65536.
- `BOT_DEXSCREENER_URL` and `BOT_JUPITER_URL`: provider base URLs with safe defaults, validated as HTTPS URLs.
- `BOT_HTTP_TIMEOUT_SECONDS`: existing timeout setting reused by every provider adapter.

**Critical test scenarios**:

- Happy path: a recorded DEX Screener response, a structured score, a Jupiter quote fetched before the decision, a paper fill, a target close, and the dashboard page all complete in one run, verifies **AC-1**, **AC-2**, **AC-3**, **AC-4**, **AC-5**, **AC-6**, **AC-7**, and **AC-10**.
- Failure case: the scoring provider times out and the adapter retries within budget before writing a skip decision and queued alert, verifies **AC-8** and **AC-11**.
- Failure case: a Jupiter quote is expired twice, the second failure produces a skip decision with no decision and no order, verifies **AC-5** and **AC-8**.
- Failure case: a stale and a duplicate candidate each produce a skip decision with the fixed reason and an alert row, verifies **AC-2**.
- Failure case: consecutive skips reach the configured limit and the run fails with one final alert, verifies **AC-8**.
- Control case: a stop request arrives during a score retry, the flag is checked before the next attempt, and polling stops, verifies **AC-9**.
- Security case: a request with a foreign Origin is rejected by the start and stop endpoints, verifies **AC-1**.
- Security case: a fake secret in a provider response and an oversized raw payload are redacted and truncated, and a database scan finds no secret, verifies **AC-11**.
- Boundary case: the dashboard is requested before any run and returns an empty state card with no sample numbers, verifies **AC-10**.
- Boundary case: a previous process left a run in `running`, and startup fails it with `run_failed` before the loop starts, verifies **AC-1** and **AC-10**.

## Build plan

1. Add and validate the new settings, including HTTPS provider URLs, keyring references, resilience limits, and the raw payload cap, then include them in the config hash through the spec 0002 config version path. Validate keyring access at startup and fail interrupted runs before the loop starts, satisfies **AC-1**, **AC-11**, and **AC-12**.
2. Define in process ports for candidate source, scoring, quote, paper fill, and last closed position. Implement HTTPX adapters with the shared timeout, configured retries and backoff, circuit breaker, provider ids, and redacted errors, satisfies **AC-2**, **AC-3**, **AC-5**, **AC-8**, and **AC-10**.
3. Implement the DEX Screener recent pairs adapter with endpoint mapping, newest pair selection, future time rejection, freshness filtering, dedupe skip reasons, and raw payload truncation, satisfies **AC-2** and **AC-11**.
4. Implement the hosted scoring adapter with strict Pydantic output, requested model validation, prompt version `paper-v1`, usage based cost, measured latency, and score row writes, satisfies **AC-3** and **AC-4**.
5. Implement the Jupiter quote adapter and the verdict and threshold rule. Fetch and validate the quote before the decision transaction, apply the one re quote rule, then create the accepted decision and pending order with idempotency, satisfies **AC-4**, **AC-5**, and **AC-12**.
6. Implement the deterministic paper fill with zero fee, trade signature, position open, stored exit intent, and the target close with `exit_reason` evidence and exact `Decimal` pnl, satisfies **AC-6** and **AC-7**.
7. Implement the asyncio loop scheduler and start and stop controls with in memory state, stop checkpoints, consecutive skip limit, queued alerts, and polling paused while a position is open, satisfies **AC-1**, **AC-8**, and **AC-9**.
8. Implement the Jinja templates, HTMX fragment, and control forms from projection readers and the event store, using the shadcnspace derived card and feed structure with an empty state and a 20 row limit, satisfies **AC-10**.
9. Add keyring resolution for the scoring key and database and log scan tests for secret leaks and oversized payloads, satisfies **AC-11**.
10. Add end to end and failure tests with respx for every provider, quote first ordering, retry and breaker behavior, stop checkpoints, Origin checks, interrupted run repair, and the dashboard empty state, satisfies **AC-1** through **AC-12**.

## Consequences

**Positive**:

- One thin thread proves every boundary before any later feature thickens it.
- The record stays complete because the existing event store is the only persistence path.
- Paper execution never touches a wallet key or submits a live transaction.
- Provider failures become typed skips with bounded alerts instead of silent gaps or alert storms.
- The dashboard reads the same rows the loop writes, so there is no second source of truth.

**Negative / tradeoffs**:

- The deterministic exit is not a real market exit. It proves the close path but does not test price movement, and the stop branch stays inert.
- The loop cursor and stop flag are lost on restart. Interrupted runs are failed at startup and no resume is added here.
- Three external providers add network failure modes and cost. The circuit breaker, skip path, and skip limit keep them bounded.
- The shadcnspace design source is a React component catalog, so only its card and feed structure transfers to Jinja. There is no shared component library.
- Features 4 to 7 receive their minimum contracts here, so their later depth work may revise adapter interfaces.

**Neutral**:

- No schema migration is needed. The last closed position read is a new method over an existing table.
- Alert rows are queued but not sent, which keeps Telegram out of this slice.
- Empty cap values from spec 0002 remain unchanged. Risk checks arrive in feature 9.

## Follow-up

- [ ] Design the price tick source in feature 16 before making stop loss, take profit, or unrealized pnl real.
- [ ] Design hard cap checks and the kill switch in feature 9 before any live order.
- [ ] Deepen the signal, scoring, execution, and design contracts in features 4 to 7 without changing the ports pinned here.
- [ ] Add persistent loop state only when a restart resume is worth the extra table.
- [ ] Capture the shadcnspace MCP and the prettysites MCP in the project context files through `/sync`, replacing the recorded decline if both are kept.

## Rationale

Reasoning and options: see [rationale.md](rationale.md).

Verify steps: see [verify.md](verify.md).
