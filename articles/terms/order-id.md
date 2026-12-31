---
id: order-id
article_kind: term
title: order id
qualifier: '`order_id` on an order-history row'
audience:
- algo
- code
- consumer
short_text: >-
  Not an order's own id: the id of the POSITION the order belongs to, minted when the position opens
  and carried by every later order of it, so it repeats across that position's rows.
served_document: order-history
served_heading: '`order_id` is the position''s id, so it repeats'
---

An open the run refused still consumed its number, so no id is used twice within a run unit. A close
refused before it was sent says `close_<position id>`, a guard refusal `guard_…`. With its
`scenario_name` it names the same position as a trade's `position_id`.
