---
id: drawdown-period
article_kind: term
title: drawdown period
qualifier: '`account_drawdown_periods` on a portfolio unit and a deployment''s session row'
audience:
- algo
- code
- consumer
short_text: >-
  One stretch of the account's equity curve below its running peak, from the first value below that
  peak until the curve is back at or above it; a new peak is the boundary, so two periods never
  share a fall.
served_document: portfolio
served_heading: 'The five deepest drawdown periods, not only the deepest'
---

Its depth is how far below the peak it went, as an amount and as a share of that peak; how long it
took, as `to_trough_s` to its deepest value and `duration_s` to its recovery, which a period still
open does not have yet. A unit lists its five deepest, ranked by that share. Not a trade's excursion
(MAE/MFE), which describes one position, and not a continuous losing stretch, which some books call
an individual drawdown. Where a document says "the decline", it means a depth — the amount — not a
period. See [Portfolio](../../docs/consumer/portfolio.md).
