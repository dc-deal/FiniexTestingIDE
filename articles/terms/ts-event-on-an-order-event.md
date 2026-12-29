---
id: ts-event-on-an-order-event
article_kind: term
title: ts_event
qualifier: on an order event
audience:
- algo
- code
- consumer
short_text: >-
  When the venue says a step happened, on the venue's own clock, as ISO-8601.
served_document: order-events
served_heading: 'Times and durations'
---

The loop event's field of the same name is in epoch milliseconds. Live only, and only where the
venue's answer gives a time: today a fill in full, at the time the venue closed the order (#461).
Null in a backtest, a mock session and a dry run. Kept beside the step's time on the *canonical
clock* and our receipt (`ts_init`), never in place of either. See
[Order events](../../docs/consumer/order-events.md).
