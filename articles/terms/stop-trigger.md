---
id: stop-trigger
article_kind: term
title: stop trigger
qualifier: '`trigger_price` on an order event, `stop_price` on a venue order'
audience:
- algo
- code
- consumer
short_text: >-
  The price at which a stop order activates.
served_document: order-events
served_heading: 'One event, field by field'
---

A triggered stop fills at the market, not at its trigger — the distance the price moved through it
is real cost; a stop-limit becomes a limit at its limit price. The `triggered` order event records
the moment, in a backtest only: a live venue does not report it.
