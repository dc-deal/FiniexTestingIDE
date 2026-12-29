---
id: accepted
article_kind: term
title: accepted
qualifier: an order event
audience:
- algo
- code
- consumer
short_text: >-
  The venue took the order: it answered with its reference, the order started resting, or it filled
  in its answer.
served_document: order-events
served_heading: 'What happened — `event_type`'
---

Recorded once per order, before its first fill; in a backtest when the order arrives at the
simulated venue. Not an order-history status — the order history records how orders end. See
[Order-Event Stream](../../docs/architecture/order_event_stream.md).
