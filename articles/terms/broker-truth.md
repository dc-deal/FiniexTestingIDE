---
id: broker-truth
article_kind: term
title: broker truth
qualifier: '`broker_truth` lines of the order-event stream'
audience:
- algo
- code
- consumer
short_text: >-
  What the venue reported when a live session asked it: its open orders, its balances and, on a
  margin account, its positions, written beside the session's own steps on the same counter.
served_document: order-events
served_heading: 'What the venue said — `broker_truth`'
---

`read_reason` says when — `session_start`, `session_end`, or `reconcile` when the reconciliation
picture changed. Each part is a value (an empty one says the venue holds nothing), unread (`null`
and named in `unread_parts`), or not read on that occasion (`null`, unnamed). Never in a backtest,
whose venue is its own book, and never in a dry run against a real venue, whose account reads never
reach it. See [Order events](../../docs/consumer/order-events.md) and *venue account*.
