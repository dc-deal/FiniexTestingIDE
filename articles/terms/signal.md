---
id: signal
article_kind: term
title: signal
audience:
- algo
- code
short_text: >-
  A worker output that feeds a decision.
---

The *SIGNAL worker* is the type that reads external, pre-collected data such as sentiment. See
[Signal Data Source](../../docs/data_pipeline/signal_data_source.md). In a decision logic's
statistics the word means something else: `buy_signals`, `sell_signals` and `flat_signals` count
what its decisions asked for, and a *non-flat signal* (`non_flat_signals`, `total_non_flat_signals`)
is a decision that asked to buy or sell. One word for two things; the decision's meaning keeps its
served names until one name per quantity is settled (#657).
