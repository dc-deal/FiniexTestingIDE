---
id: drawdown
article_kind: term
title: drawdown
audience:
- algo
- code
- consumer
short_text: >-
  How far an account fell below an earlier, higher value; the word is never used without saying
  which value that is.
served_document: deployments
served_heading: 'What adds up, and what never does'
---

Three readings carry it, each against its own reference. The *account drawdown* is the fall of the
account's equity curve below its running peak, the peak raised by every tick —
`account_max_drawdown` and `account_max_dd_pct` on a portfolio unit, the *drawdown periods*, and
`account_drawdown_pct` on a state frame. The *safety drawdown* is the circuit breaker's reading
against the baseline its configuration names, which can be a fixed starting value —
`safety_drawdown_pct`. The *period drawdown* is a booking period's own deepest fall against its own
peak — `period_max_drawdown`. See [State frames](../../docs/consumer/state-frames.md).
