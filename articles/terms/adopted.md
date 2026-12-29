---
id: adopted
article_kind: term
title: adopted
qualifier: '`adopted` order event, `orders_adopted`'
audience:
- algo
- code
- consumer
short_text: >-
  An order a previous session sent and this one took over at its start: a resting order found at the
  venue under this bot's key, or a market buy of its own the venue still works at the start,
  followed until it ends.
served_document: order-events
served_heading: 'What happened — `event_type`'
---

Counted apart from `orders_submitted`, which is what this session sent; an execution rate divides by
both. See *carry-over*.
