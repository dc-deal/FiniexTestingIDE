---
id: alive-stamp
article_kind: term
title: alive stamp
qualifier: '`FiniexTickCollector.<symbol>`'
audience:
- algo
- code
short_text: >-
  The value an MT5 `TickCollector` writes every second into a global variable of its terminal: the
  computer's UTC time.
---

The terminal's keepalive reads it before each ping and pings only while every collected symbol's
stamp is fresh, so a collector that was never started stops the pings too. Not the *heartbeat*,
which is the event loop's idle pass, and not a *liveness ping*, which goes to the monitor. See
[Tick Collector](../../docs/data_pipeline/tick_collector_guide.md).
