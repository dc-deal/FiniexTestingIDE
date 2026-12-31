---
id: on-its-way
article_kind: term
title: on its way
qualifier: '`Waiting for` on a stop''s panel, `on their way` in its lines'
audience:
- algo
- code
code: python/framework/types/trading_env_types/awaited_order_types.py::AwaitedOrder
short_text: >-
  What a *session's stop* waits for: an order in the request processor's pipeline, or a resting
  order with an operation in flight or no reference yet.
---

Wider than *in flight*, which ends with the venue's first answer: an order the venue took and has
not filled is still on its way. Not an order at the resolution ceiling, which nothing asks about any
more. In the code it is an `AwaitedOrder`, told apart by its id and its action, and
`get_awaited_orders` lists them. See
[Session End](../../docs/architecture/session_end_policy.md#what-waits-and-for-what).
