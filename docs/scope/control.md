# Control

Safety, live trading, alerts, replay, and reporting for the local Solana AI memecoin trading bot. Back to [Scope](index.md).

## Slice 2: Safety

### 9. Risk enforcement and kill switch

Apply position sizing, loss limits, daily caps, and a kill switch across scoring, execution, and the dashboard.

**Done when:** oversized or capped trades are blocked, losses stop new orders at the cap, and the kill switch halts new orders immediately.

- [ ] Build it: `/develop risk enforcement and kill switch`

### 16. Price tick source `from spec 0002`

Supply current prices for open positions so stop loss, take profit, and unrealized pnl can work.

**Done when:** a named adapter supplies fresh prices with bounded retries, and the dashboard can show unrealized pnl without guessing a source.

- [ ] Design it (spec): `/architect price tick source`

## Slice 3: Signal breadth

### 10. Early signal breadth · needs a decision

Add more early detection inputs and filters while keeping one candidate record shape.

**Done when:** the bot ranks candidates from several early sources and the added sources do not change the executor contract.

- [ ] Design it (spec): `/architect early signal breadth`

## Slice 4: Scoring depth

### 11. Scoring depth and explanations · in progress

Make the AI decision richer with confidence, reasons, and clearer reject reasons, while staying within the memory budget.

**Done when:** every accepted and rejected candidate has a readable reason and confidence, and the bot stays within the agreed memory limit.

- [x] Design it (spec): `/architect scoring depth and explanations`

Spec [0003](../specs/0003-scoring-depth-and-explanations.md)

- [ ] Build it: `/develop scoring depth and explanations`
  - [ ] Contract and prompt: strict scoring response, escaped typed prompt input, 0002 input hash, and the reasons migration (AC-1, AC-3, AC-7, AC-11, AC-12)
  - [ ] Scoring adapter: HTTPX timeout, one retry, shared circuit breaker, idempotency, token based cost, latency, and redacted raw response (AC-4, AC-9, AC-10, AC-13)
  - [ ] Verdict and guards: half open thresholds, confidence cap, tagged result, caps snapshot, attempt counter, and throttled alerts (AC-2, AC-5, AC-10, AC-13)
  - [ ] Reuse and reads: crash re entry duplicate reuse, recent decisions fields, named reason filter, and 0002 alignment (AC-6, AC-8)
  - [ ] Logs and tests: structured logs plus the full happy path, boundary, failure, migration, redaction, and Origin test set (AC-1 through AC-13)
- [ ] Verify it: `/check verify scoring depth and explanations`
- [ ] Test it: `/test scoring depth and explanations`
- [ ] Review it (fresh model): `/check review scoring depth and explanations`
- [ ] Document it: `/document scoring depth and explanations`

## Slice 5: Live mode

### 12. Live trading with manual approval · needs a decision

Enable a small live wallet only after you approve it, with all hard caps still active and a clear path back to paper mode.

**Done when:** live mode stays off until approval, the first live order respects every cap, and switching back to paper mode stops live orders.

- [ ] Design it (spec): `/architect live trading with manual approval`

## Slice 6: Alerts and health

### 13. Phone alerts and health checks · needs a decision

Push fill, loss, kill switch, and crash alerts to your phone, plus a local health view in the dashboard.

**Done when:** key events reach your phone, a stalled loop is detected, and the dashboard shows current health.

- [ ] Design it (spec): `/architect phone alerts and health checks`

## Slice 7: Replay

### 14. Backtesting and replay · needs a decision

Record past candidates and decisions so you can replay them and test changes before risking capital.

**Done when:** a recorded run can be replayed with the same decisions, and a changed strategy can be compared against it.

- [ ] Design it (spec): `/architect backtesting and replay`

## Slice 8: Analytics

### 15. Performance analytics and trade reports · needs a decision

Measure win rate, return, drawdown, and which signals work, then produce readable trade reports.

**Done when:** reports show results by signal and decision, and the numbers match the trade log.

- [ ] Design it (spec): `/architect performance analytics and trade reports`
