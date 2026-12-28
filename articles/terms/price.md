---
id: price
article_kind: term
title: price · mid · last
audience:
- algo
- code
short_text: >-
  `tick.price` is what the market trades at: the traded price where the venue prints one, else the
  mid.
---

The *mid* is `(bid + ask) / 2`; *last* is the traded price, absent (never zero) where the venue
prints none. Strategies read the price, valuation reads the mid. See
[Market Model](../../docs/architecture/market_model.md).
