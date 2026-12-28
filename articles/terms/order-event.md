---
id: order-event
article_kind: term
title: order event · order-event stream
audience:
- algo
- code
short_text: >-
  One step in an order's life — submitted, accepted, triggered, a cancel or modification asked for
  and how it was answered, an answer lost and the asking that settled it, the fill or the ending —
  and the run's file that holds them, `io/order_events.jsonl`: written as the steps happen in a live
  session, with the report in a backtest.
---

The *order history* keeps a row for each submission and for each way an order ended; the stream
keeps every step. See [Order-Event Stream](../../docs/architecture/order_event_stream.md).
