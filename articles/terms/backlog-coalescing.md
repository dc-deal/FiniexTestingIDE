---
id: backlog-coalescing
article_kind: term
title: backlog coalescing
audience:
- algo
- code
short_text: >-
  What an AutoTrader session does with the ticks that arrived while a pass was still running: they
  become one *data slice* — split only at a timer's due time, between whole arrivals — so the broker
  path and the bars see every tick and the algo computes once, on the newest (#461).
---

The tick queue holds one item per arrival — one venue message, whose trades came in together — and
the ticks of every arrival before the newest are the session's *clipped* ticks. A replay never
coalesces: its queue fills because it runs faster than real time, so each of its arrivals — one
arrival millisecond, put whole — is a slice of its own, as in a backtest. See
[The Loop Core](../../docs/architecture/loop_core_architecture.md#the-autotraders-timeline-461).
