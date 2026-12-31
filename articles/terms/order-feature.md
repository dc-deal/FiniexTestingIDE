---
id: order-feature
article_kind: term
title: order feature
qualifier: '`OrderFeature`, `get_required_order_features`, `offered_order_features`'
audience:
- algo
- code
code: python/framework/types/trading_env_types/order_types.py::OrderFeature
short_text: >-
  What an order or a position carries beyond its type and a venue's API holds or does not: today a
  stop-loss and a take-profit level held for the position.
---

A decision logic declares the ones it uses, an adapter states the ones its API takes, and a run
refuses a declared one its venue lacks. Not an *own exit*, which no venue holds. See
[Quickstart — Own Exits](../../docs/user_guides/quickstart_guide.md).
