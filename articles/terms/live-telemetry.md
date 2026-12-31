---
id: live-telemetry
article_kind: term
title: live telemetry
audience:
- algo
- code
short_text: >-
  The real-time view of a run while it runs, in both pipelines: the progress display of a backtest
  batch and the dashboard of an AutoTrader session, fed by the stats a run exports as it goes.
---

Here *live* means "as it happens", which is why the code under this name (`live_progress_display`,
`live_stats_*`, `process_live_export`) belongs to every kind of run. See
[Live Telemetry](../../docs/architecture/live_telemetry_architecture.md).
