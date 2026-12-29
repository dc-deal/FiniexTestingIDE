---
id: fee-source
article_kind: term
title: fee source
qualifier: '`fee_source`, `fill_fees_by_source`'
audience:
- algo
- code
- consumer
short_text: >-
  Where the fee booked for a fill came from: `venue` — the figure the venue reported for that fill,
  in the answer that reported it, which is what the account was charged; `estimate` — our fee
  model's, the declared rate times the order's value.
served_document: portfolio
served_heading: 'Where each fill''s fee came from'
---

A backtest is always `estimate`; a live fill is `venue` wherever its venue reports the fee there.
Where the venue does is declared on the adapter (`fee_report`). On the portfolio report,
`fill_fees_by_source` counts a unit's fills per fee source (`fill_count`) and what their fees came
to (`fill_fees`) — neither of the two fee totals: swap is not a fill's fee. Not a *source* in the
signal sense. See [Portfolio](../../docs/consumer/portfolio.md).
