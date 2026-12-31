---
id: event-loop
article_kind: term
title: event loop
audience:
- algo
- code
short_text: >-
  The loop that drives a pipeline: it takes one *instant* at a time from its timeline and hands it
  to the *loop core*'s dispatcher — `execute_event_loop` for a backtest scenario,
  `AutotraderEventLoop` for an AutoTrader session (#460, #461).
---

Before 1.6 it was the *tick loop*, the name older issues use. Not `asyncio`'s event loop, on which
the Kraken tick source reads its WebSocket (`_asyncio_loop`). See
[The Loop Core](../../docs/architecture/loop_core_architecture.md).
