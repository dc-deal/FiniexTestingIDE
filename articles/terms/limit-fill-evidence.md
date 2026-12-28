---
id: limit-fill-evidence
article_kind: term
title: limit fill evidence
qualifier: '`limit_fill_evidence` on a broker row and on `OrderCapabilities`'
audience:
- algo
- code
short_text: >-
  What a venue counts as proof that a resting limit order filled: `public_trade`, a *public trade*
  through its price (a print below a buy limit, above a sell limit), or `quote`, only the quote
  crossing it.
---

The quote crossing a limit fills it under both. A venue's declaration, which the backtest and a dry
run fill by; a tick with no traded price is judged on the quote. See
[Market model](../../docs/architecture/market_model.md).
