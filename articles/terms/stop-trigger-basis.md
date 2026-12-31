---
id: stop-trigger-basis
article_kind: term
title: stop trigger basis
qualifier: '`stop_trigger_basis` on a broker row'
audience:
- algo
- code
- consumer
short_text: >-
  Which price a venue watches to fire a stop: `last`, its last traded price, or `bid_ask`, the
  quote.
served_document: broker
served_heading: 'How the venue decides a resting order'
---

The adapter declares it on its `OrderCapabilities`. A venue's declaration, which the backtest and a
dry run fire by; a tick with no traded price is judged on the quote. Not the *stop trigger*, the
price itself. See [Market model](../../docs/architecture/market_model.md).
