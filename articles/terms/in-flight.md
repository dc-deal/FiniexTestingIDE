---
id: in-flight
article_kind: term
title: in flight
audience:
- algo
- code
- consumer
short_text: >-
  A pending order that was sent and not yet acknowledged: in a backtest the latency simulator still
  holds it, in a session the venue has not yet answered.
served_document: order-events
served_heading: 'One event, field by field'
---

`in_flight_ms` on an order event is how long that took, on the acceptance or refusal that answers
the submission — the modelled delay in a backtest, measured live, and empty where the answer was
learned by asking. See [Pending Orders](../../docs/architecture/pending_order_architecture.md).
