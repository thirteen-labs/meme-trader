# Rationale for 0003 paper loop wiring

## Context

> ⚠️ Premise note: This topic spans four distinct contracts, namely signal source, scoring, paper execution, and dashboard foundation. This spec focuses on the minimum of each contract needed for one working paper thread. Deeper work on those contracts stays in features 4 to 7.

The project has a working data model and a FastAPI shell with a health endpoint. The adapters directory is empty and there is no loop, no dashboard, and no provider call. The scope asks for a walking skeleton where one paper trade travels from candidate to decision to order to log to dashboard with no stubs. Until that thread exists, later features have no real boundary to deepen.

The machine has about 4 GB of RAM and one local operator. The hosted model decision is already chosen in spec 0001, so a local model is not an option. Live trading is blocked until approval and a safety spec exist. A real feed and a real quote are needed to prove the adapters, but a paper fill can be deterministic because no money moves.

The design source question was settled with the shadcnspace MCP. Its free blocks `statistics-01` and `blog-04` in base style give a card layout and an insights feed pattern. The installed stack has no `components.json` and no JavaScript lockfile, so installing the React block is wrong. Only the structure is transferred into Jinja and HTMX.

## Options considered

### Option 1: Real providers behind ports with deterministic paper execution

Use a DEX Screener feed, a hosted OpenAI compatible score, a Jupiter quote, and deterministic paper fill and exit. Persist through spec 0002 ports and read through its projection reader.

**Pros**:
- Proves every adapter boundary with a real response and no wallet key.
- Reuses the existing data model and keeps the record complete.
- Failures stay bounded and become typed skips with alerts.

**Cons**:
- Three network providers add cost and failure modes.
- The exit is simulated, so it proves the close path but not real market behavior.

### Option 2: Recorded fixtures for every provider

Read candidates, scores, and quotes from local files to wire the thread quickly.

**Pros**:
- Fastest to build and fully deterministic in tests.
- No API keys, quotas, or network failures.

**Cons**:
- It is a stub, which the scope explicitly rejects.
- Adapter contracts would be invented and then rewritten when real providers arrive.

### Option 3: Full live path with Jupiter order and execute

Use the live routing flow with no broadcast, plus wallet signing and a Telegram adapter.

**Pros**:
- Exercises more of the eventual live path.
- Alerts work end to end instead of only queuing a row.

**Cons**:
- Needs a wallet key and the safety spec that spec 0002 says must come first.
- Far larger than the thin thread and slower to get a working skeleton.

## Rationale

Option 1 is the only one that proves the thread with real provider contracts while respecting the paper only boundary. Spec 0001 already chose hosted scoring and Jupiter routing, and spec 0002 already fixed the record shape, so reusing both avoids inventing a parallel path. Fixtures would let the dashboard show a trade without proving that any adapter works, which is exactly the stub problem the scope warns against.

The deterministic exit is the right trade for this slice. A price tick source is feature 16, so any claim about real stop loss or take profit would be false. Storing the target and stop as intent and closing through the existing position close path keeps the close evidence auditable and leaves the real exit rule to its own spec.

The engineering choices made during the interview stay fixed here. The loop polls continuously, holds one open position at a time, and keeps its cursor in memory. Settings supply timing, thresholds, trade size, and exit values. The prompt version is a fixed constant so every score row can be compared later. A stop request finishes the current step to avoid a half written order. Every provider failure spends its retry budget first, then becomes a skip with a queued alert and redacted text.

The design source note matters for the build. The MCP gave a card and feed structure, not code the Jinja app can use. Following the catalog literally would add a React toolchain to a 4 GB local bot with no JavaScript build step. Translating the structure keeps the operator page plain and inspectable, which matches the stack decision.
