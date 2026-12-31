---
id: order-event
article_kind: term
title: order event · order-event stream
audience:
- algo
- code
- consumer
short_text: >-
  One step in an order's life, such as submitted, accepted or filled; a run's order-event stream
  holds every one of them in order.
served_document: order-events
served_heading: 'What happened — `event_type`'
---

The other steps: triggered, a cancel or a modification asked for and how it was answered, an answer
lost and the asking that settled it, an ending without a fill. The stream is the run's file
`io/order_events.jsonl`, written as the steps happen in a live session and with the report in a
backtest. The *order history* keeps a row for each submission and for each way an order ended; the
stream keeps every step. See [Order-Event Stream](../../docs/architecture/order_event_stream.md).
