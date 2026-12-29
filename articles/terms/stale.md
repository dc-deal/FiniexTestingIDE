---
id: stale
article_kind: term
title: stale · blind
qualifier: a run's market data or signal
audience:
- algo
- code
- consumer
short_text: >-
  An input that was too old when a decision used it is stale; one that held no value at all yet is
  blind.
served_document: signal
served_heading: 'fresh, stale and blind'
---

Too old means past the run's staleness threshold. Counted beside `fresh` over the ticks a unit
processed, these are its *decision basis*. Only a signal can be blind; market data is stale or not
(`market_stale` on a state frame). Not the `stale_orders` and `stale_positions` of a
*reconciliation*, which the session and the venue both hold and describe differently.
