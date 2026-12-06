# Scope: Local Solana AI memecoin trading bot

A local bot that finds early Solana memecoin candidates, lets AI decide, trades paper first and then a small live wallet under hard caps, and keeps a full record you can inspect. It serves one operator on a machine with about 4 GB of RAM.

**Build approach:** Tracer Bullet (prove one working thread through every layer, then thicken each part).
**Workflow:** GA (after `/develop`: `/check verify`, `/test`, a fresh model `/check review`, then `/document`). This is the project default level of rigor. `/architect` is the recommended first stop for a feature with a real decision, but skippable when you already know the build. Any feature can carry its own tag to do more or less.

_These are recommendations to keep your build orderly, not requirements. Skip anything that does not fit. If you already know how to build a feature, use `/develop` and skip `/architect`. You decide when a feature is done._

## At a glance

| # | Feature | Epic | Phase | Status |
|---|---------|------|-------|--------|
| 1 | Stack and architecture | Core | Foundation | done |
| 2 | Coding standards and tooling | Core | Foundation | done |
| 3 | Data model | Core | Foundation | in progress |
| 4 | Signal source contract | Core | Foundation | planned |
| 5 | Scoring contract | Core | Foundation | planned |
| 6 | Execution and safety contract | Core | Foundation | planned |
| 7 | Design system and dashboard foundation | Core | Foundation | planned |
| 8 | Paper loop wiring | Core | Slice 1: Paper loop | planned |
| 9 | Risk enforcement and kill switch | Control | Slice 2: Safety | planned |
| 10 | Early signal breadth | Control | Slice 3: Signal breadth | planned |
| 11 | Scoring depth and explanations | Control | Slice 4: Scoring depth | in progress |
| 12 | Live trading with manual approval | Control | Slice 5: Live mode | planned |
| 13 | Phone alerts and health checks | Control | Slice 6: Alerts and health | planned |
| 14 | Backtesting and replay | Control | Slice 7: Replay | planned |
| 15 | Performance analytics and trade reports | Control | Slice 8: Analytics | planned |
| 16 | Price tick source | Control | Slice 2: Safety | planned |

Epic rollups:

- [Core](core.md): 8 features, 2 done, 1 in progress, 5 planned. Covers stack, standards, data model, contracts, dashboard base, and the first paper loop.
- [Control](control.md): 8 features, 1 in progress, 7 planned. Covers safety, price ticks, signal breadth, scoring depth, live mode, alerts, replay, and analytics.

## Deferred

Out of scope for this pass, kept so the plan stays honest.

- Multi chain support: add chains beyond Solana.
- Cloud hosting: move the bot off your local machine.
- Social sentiment feeds: add chat and social signals to discovery.
- Multi wallet portfolios: run several wallets under one operator.
- Backup and restore verification, including a secret scan (from spec 0002).

## Legend

**The decision box.** Every feature that needs a decision carries exactly one box whose label ends with `(spec)`. Skills find it by that suffix. Every other box is an execution box.

**Feature lifecycle.** A planned feature that needs a decision shows one box, `Design it (spec): /architect <feature>`. Otherwise it shows one box, `/develop <feature>`, or `/audit` for standards and tooling. Once a spec is captured, `/architect` fills in the build ready shape with the design box ticked, a spec link, build milestones, and the check boxes for the effective workflow tier.

- **Next step** is the first unticked box, always a command or a tracked milestone.
- **needs a decision** means run `/architect` first. Otherwise go straight to `/develop`, or `/audit` for standards and tooling.
- **Atomic build tasks live in the spec**, not here. The scope carries only the milestone rollup.
- **Status** moves from planned to in progress to done, plus existing for pre workflow work and dropped for de scoped work.
- **Workflow** is the project default, what runs after `/develop`: Prototype = nothing, Alpha = `/check verify`, Beta = `/check verify` then `/test`, GA = adds a fresh model `/check review` then `/document`. A feature built on an unratified decision stays flagged, but that never blocks done.
- **Pointer line** appears only once a spec or code path exists.
