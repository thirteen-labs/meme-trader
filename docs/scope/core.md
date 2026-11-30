# Core

Foundations and the first paper loop for the local Solana AI memecoin trading bot. Back to [Scope](index.md).

## Foundations

### 1. Stack and architecture · done

Decide the local runtime, module boundaries, memory budget, and how the bot starts and stops on a machine with about 4 GB of RAM.

**Done when:** the stack is recorded in a spec and the empty scaffold boots locally and passes build.

- [x] Design it (spec): `/architect stack and architecture`
- [x] Build it: `/develop stack and architecture`

Spec [0001](../specs/0001-local-trading-bot-stack/index.md)
Code in `src/cryptomus_ai/`.

### 2. Coding standards and tooling · done

Capture conventions and tooling from the real scaffold, then enforce them in the local project.

**Done when:** root `AGENTS.md` reflects the real stack, and lint, format, and pre-commit run clean.

- [x] Capture conventions and tooling: `/audit`

Context in `AGENTS.md`. Hooks in `.pre-commit-config.yaml`. CI in `.github/workflows/ci.yml`.

### 3. Data model

Core records for candidates, scores, decisions, positions, orders, trades, alerts, runs, and config versions.

**Done when:** the data model supports paper and live modes, replay, audit trails, and reports without a breaking change later.

- [x] Design it (spec): `/architect data model`

Spec [0002](../specs/0002-data-model/index.md)

- [ ] Build it: `/develop data model`
  - [ ] Boundaries and schema: Pydantic ports, `Decimal` text, fixed vocabularies, ten tables, one Alembic revision (AC-1, AC-4, AC-11, AC-12)
  - [ ] Event store and transitions: full payload events, global sequence, duplicate audit, pending intent, current state repair (AC-2, AC-5, AC-8, AC-9)
  - [ ] Decision rules, reads, and safety checks: skip reasons, cursor paging, four read views, secret redaction, migration fail closed (AC-3, AC-6, AC-7, AC-10)
- [ ] Verify it: `/check verify data model`
- [ ] Test it: `/test data model`
- [ ] Review it (fresh model): `/check review data model`
- [ ] Document it: `/document data model`

### 4. Signal source contract · needs a decision

Define what counts as an early candidate and the single input shape the loop consumes before broader sources are added.

**Done when:** one real candidate feed produces the agreed candidate record and the first slice can read it without guessing fields.

- [ ] Design it (spec): `/architect signal source contract`

### 5. Scoring contract · needs a decision

Define the inputs, output, confidence, and explanation shape that the AI decision step must return for every candidate.

**Done when:** the loop has one clear decision record that execution, logging, and the dashboard all use.

- [ ] Design it (spec): `/architect scoring contract`

### 6. Execution and safety contract · needs a decision

Define how paper and live orders are represented, how wallet access is isolated, and how hard caps and the kill switch must behave.

**Done when:** the bot cannot place an order outside the agreed caps, and the kill switch can stop new orders at any time.

- [ ] Design it (spec): `/architect execution and safety contract`

### 7. Design system and dashboard foundation · needs a decision

Visual language and base components for the local operator view on paper trades, decisions, and safety state.

**Done when:** design notes cover type, color, spacing, and components, and base components handle focus and keyboard use.

- [ ] Design it (spec): `/architect design system and dashboard foundation`

## Slice 1: Paper loop

### 8. Paper loop wiring

Thin real thread that takes one candidate, scores it, opens and closes one paper position, writes a full log entry, and shows it in the dashboard. This is the walking skeleton.

**Done when:** one paper trade travels from candidate to decision to order to log to dashboard and back, with no stubs.

- [ ] Build it: `/develop paper loop wiring`
