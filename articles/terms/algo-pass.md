---
id: algo-pass
article_kind: term
title: algo pass
qualifier: '`algo_passes` in the scenario details and the worker-decision report'
audience:
- algo
- code
- consumer
short_text: >-
  One computation of the algo; in a backtest it computes once for all the ticks that arrived in one
  millisecond.
served_document: worker-decision
served_heading: 'Coordination is counted in both pipelines'
---

There that is once per *data slice* with an unclipped tick, on its last tick (#460). Not a tick: a
sweep through the book is one algo pass over several ticks, and `ticks_processed` still counts the
ticks. A figure per pass divides by algo passes. See *ghost pass* and
[The Loop Core](../../docs/architecture/loop_core_architecture.md#the-backtests-timeline-460).
