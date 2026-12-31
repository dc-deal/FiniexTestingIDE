---
id: active-orders
article_kind: term
title: active orders
qualifier: '`active_limit_orders`, `active_stop_orders` on the pending-orders report'
audience:
- algo
- code
- consumer
short_text: >-
  The orders still resting when a run unit's data ended.
served_document: pending-orders
served_heading: 'The orders still resting at the end'
---

In a backtest the same orders are recorded as *expired* in that same step, so the lists say what was
waiting at the end, never that it is still open. A LIMIT sits in the limit list, a STOP or
STOP_LIMIT whose trigger was not reached in the stop list. See *resting*.
