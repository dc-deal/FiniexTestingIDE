---
id: warmup-history
article_kind: term
title: warmup history
audience:
- algo
- code
short_text: >-
  The bars of each timeframe a run hands its workers before their first tick: the last N bars
  *complete at* that tick, N being what the most demanding worker reading the timeframe requires.
---

A backtest and a mock session select it from the archive, a live-adapter session reads it from the
venue. Not the *warmup requirement* a worker declares (that N), and not the history a recursive
average needs before it forgets its seed. See
[Warmup History](../../docs/architecture/warmup_history.md).
