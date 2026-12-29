---
id: account
article_kind: term
title: account
audience:
- algo
- code
- consumer
short_text: >-
  One run unit's own balance.
served_document: run-kinds
served_heading: 'A unit is one account'
---

A backtest has one per scenario, each started from its own capital; an AutoTrader session has one. A
figure that means one account's value (`final_equity`, `max_equity`, the drawdown) is null wherever
it would have to speak for several, and a sum over several is a *total* that says so. See *total
final equity*.
