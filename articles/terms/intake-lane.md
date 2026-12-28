---
id: intake-lane
article_kind: term
title: intake lane
audience:
- algo
- code
short_text: >-
  One of the two inputs of an AutoTrader session's timeline (#461), each with its own loss policy:
  the *market-data lane*, the tick queue, read whole and coalesced into one slice when the loop fell
  behind; and the *execution lane*, the venue's answers in the executor's inbox, never dropped or
  merged.
---

Not the bare *lane*, which the configuration cascade guide uses for something else. See
[The Loop Core](../../docs/architecture/loop_core_architecture.md#the-autotraders-timeline-461).
