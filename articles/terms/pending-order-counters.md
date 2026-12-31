---
id: pending-order-counters
article_kind: term
title: pending-order counters
qualifier: '`total_submitted`, `total_accepted`, `total_rejected`, `total_never_confirmed`, `total_expired` on the pending-orders report'
audience:
- algo
- code
- consumer
short_text: >-
  How a unit's submissions were answered, counted by the venue's first word on each: it took the
  order, refused it, never confirmed it, or the data's end met it on its way.
served_document: pending-orders
served_heading: 'The counts'
---

That first word ends the order's *in flight* phase; the counts are derived from the unit's
order-event stream. The four add up to `total_submitted`. An order a previous session sent is
*adopted*, not submitted, and is not counted. Not a fill count: an accepted limit order may still
rest, expire or be cancelled. See [Pending orders](../../docs/consumer/pending-orders.md).
