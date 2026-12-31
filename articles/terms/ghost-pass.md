---
id: ghost-pass
article_kind: term
title: ghost pass
qualifier: '`ghost_passes`'
audience:
- algo
- code
- consumer
short_text: >-
  A heartbeat logic's decision between two ticks, on the loop's heartbeat: it runs with no tick and
  the workers' last results.
served_document: worker-decision
served_heading: 'Coordination is counted in both pipelines'
---

Only a logic that opts in (`wants_heartbeat()`) gets one, and a backtest makes none across a gap
longer than the gap threshold. Not an *algo pass*. See
[Simulation vs AutoTrader Flow](../../docs/architecture/simulation_vs_autotrader_flow.md).
