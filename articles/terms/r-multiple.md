---
id: r-multiple
article_kind: term
title: R · R-multiple
qualifier: '`r_multiple`, `expectancy`, `avg_win_r`'
audience:
- algo
- code
- consumer
short_text: >-
  A trade's result measured in what it risked: 1 R is the loss its stop loss would have taken.
served_document: trade-history
served_heading: 'How far it went while it was open'
---

A trade that risked 50 and earned 75 made +1.5 R; one stopped out at its level lost about 1 R. It
makes trades of different sizes comparable. A trade whose position carried no stop loss has no R —
undefined, not zero — so every average in R rests on fewer trades than closed, and the count beside
it says on how many.
