---
id: slippage
article_kind: term
title: slippage
qualifier: '`slippage`, `slippage_pct`'
audience:
- algo
- code
- consumer
short_text: >-
  How far a fill landed from the price it is measured against, signed so that a positive figure is a
  cost.
served_document: order-history
served_heading: 'What one row carries'
---

What it is measured against is named beside it (`slippage_measured_against` on an order-history row,
`measured_against` in the execution statistics' `fill_slippage`): `submission_mid`, the mid when a
market order was sent; `limit_price`, the limit in force at the fill; `trigger_price`, the trigger
in force for a stop or a stop-limit; `protective_level`, the stop-loss or take-profit level that
closed the position. A trade's `entry_slippage` and `exit_slippage` (and their `_pct`) measure its
entry and exit price against the submission mid, except a protective exit, which is measured against
its level — where a backtest's take-profit reads 0, because it fills there, and its stop-loss the
gap it fell through. See [Order history](../../docs/consumer/order-history.md).
