---
id: order-history
article_kind: term
title: order history
audience:
- algo
- code
- consumer
short_text: >-
  The run's order-lifecycle records: one row per EVENT of an order, not one per order.
served_document: order-history
served_heading: 'A row is an event, not an order'
---

An order appears as `pending` when it enters the pipeline and once more for the way it ended —
`executed` when it fills, else `denied`, `rejected`, `cancelled`, `expired`, `undelivered` or
`unaccounted` — and a `close` row per close; a refused order states its side and symbol like any
other row. Rows are in the order they happened within their unit, and that position is their
identity — the order id repeats.
