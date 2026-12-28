---
id: pending-order-counters
article_kind: term
title: pending-order counters
qualifier: '`total_submitted`, `total_accepted`, `total_rejected`, `total_never_confirmed`, `total_expired` on the pending-orders report'
audience:
- algo
- code
short_text: >-
  How a unit's submissions left their *in-flight* phase, derived from its order-event stream: per
  submission, the first word from the venue — it took the order, refused it, never confirmed it, or
  the data's end met it on its way.
---

The four add up to `total_submitted`. An order a previous session sent is *adopted*, not submitted,
and is not counted. Not a fill count: an accepted limit order may still rest, expire or be
cancelled. See [Pending orders](../../docs/consumer/pending-orders.md).
