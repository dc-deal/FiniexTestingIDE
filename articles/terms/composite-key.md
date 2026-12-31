---
id: composite-key
article_kind: term
title: composite key
audience:
- algo
- code
- consumer
short_text: >-
  The fingerprint of everything an account's results must share with another's before the two add up
  to one *composite*, in four parts recorded apart — strategy, conditions, account, run axes — so
  two runs can be compared on everything but one part.
served_document: run-header
served_heading: 'Twin pairing — the backtest a session was held against'
---

It is made from the account's rendered configuration under the *composite definition*; a setting the
two pipelines write under different paths, such as the signal source, is read under one name, so a
backtest and a session running the same strategy have one strategy part. Not the `param_hash` on a
ledger row, which covers the strategy alone and every value of it.
