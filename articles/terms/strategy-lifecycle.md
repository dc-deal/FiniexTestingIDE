---
id: strategy-lifecycle
article_kind: term
title: strategy lifecycle
audience:
- algo
- code
short_text: >-
  The way every change to a strategy goes: backtest, sweep, a confirmation over a window the sweep
  did not see, a stress test, a rehearsal, a dry run, real money, and afterwards the divergence of
  real money from its backtest — each change again from the step it touches.
---

Every AutoTrader profile names the backtest that tested it (*twin pairing*). Not the *lifecycle* of
an order, which its order events record. See
[Introduction](../../docs/introduction_to_the_ide.md#the-strategy-lifecycle).
