---
id: winning-trade
article_kind: term
title: winning trade · losing trade
audience:
- algo
- code
- consumer
short_text: >-
  A trade whose realised net P&L is above zero, or below it.
served_document: portfolio
served_heading: 'A trade that realised nothing is neither a winner nor a loser'
---

A trade that realised exactly nothing is neither, so it counts toward `total_trades` and toward no
side: `win_rate` is winners over all trades, and `avg_loss` divides by the losers alone.
