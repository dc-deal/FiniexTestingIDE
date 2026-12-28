---
id: event-time
article_kind: term
title: event time
qualifier: '`event_time` on an order-history row and an order event'
audience:
- algo
- code
short_text: >-
  When that row's event happened, on the run's *canonical clock*: the submission on a `pending` row,
  the fill on an `executed` one, and on every other row the moment the order ended without a fill —
  refused, cancelled, expired, undelivered or unaccounted.
---

On an order event, when that step happened; empty only on a line written before the session's first
market data — an order adopted at its start, and the `session_start` *broker truth* line. A point in
time — not the *execution time*, which is a duration.
