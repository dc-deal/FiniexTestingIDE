---
id: live
article_kind: term
title: live
audience:
- algo
- code
short_text: >-
  Never used alone for a kind of run.
---

In code identifiers — `LiveTradeExecutor`, `ExecutorMode.LIVE`, `live_types/` — it names the live
execution stack that every AutoTrader session runs, mock sessions included. For the kinds of run say
*AutoTrader session*, *live-adapter session* or *real-money session*; for the other senses see
*compute basis*, *live transport*, *stream state* and *live telemetry*. A signal's `data_nature` is
`live` when the producer's output was real and `synthetic` when it was generated; the producer's own
envelope calls it `data_origin`, which is not the *data origin* entry.
