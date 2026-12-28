---
id: stop-trigger-basis
article_kind: term
title: stop trigger basis
qualifier: '`stop_trigger_basis` on a broker row and on `OrderCapabilities`'
audience:
- algo
- code
short_text: >-
  Which price a venue watches to fire a stop: `last`, its last traded price, or `bid_ask`, the
  quote.
---

A venue's declaration, which the backtest and a dry run fire by; a tick with no traded price is
judged on the quote. Not the *stop trigger*, the price itself. See
[Market model](../../docs/architecture/market_model.md).
