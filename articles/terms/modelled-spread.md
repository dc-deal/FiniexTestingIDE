---
id: modelled-spread
article_kind: term
title: modelled spread
qualifier: '`modelled_spread_cost`, `modelled_spread_factor`'
audience:
- algo
- code
- consumer
short_text: >-
  The spread a backtest charges where the data recorded no quote: such a tick is given bid and ask
  half the spread estimated for the previous day below and above its traded price, times the factor,
  and a fill against it crosses that spread.
served_document: scenario-details
served_heading: 'Which data the scenario read'
---

Reported as its own figure beside `spread_cost`, which stays what was measured against a recorded
quote — the two add up. Not *synthetic*, which here means generated data. See
[Discovery System](../../docs/discovery_system.md).
