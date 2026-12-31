---
id: clipping
article_kind: term
title: clipping · clipped tick
audience:
- algo
- code
- consumer
short_text: >-
  A tick the algo did not compute on, while the broker path and the bars still saw it.
served_document: profiling
served_heading: 'Clipping, and when it exists'
---

In a backtest, a tick the tick-processing budget flagged (`is_clipped`), because the algo would
still have been busy — simulated. In an AutoTrader session, a tick of an arrival — one venue message
— that waited behind a newer arrival of its slice, mostly because a pass was running (#461) —
observed, never simulated; the trades of one message are never clipped against each other, and a
replay never clips. The session's `clipping_ratio` is its clipped ticks over all its ticks. See
*backlog coalescing*, and
[Observability](../../docs/autotrader/autotrader_observability.md#clipping-monitor-197).
