---
id: total-final-equity
article_kind: term
title: total final equity
qualifier: '`total_final_equity`'
audience:
- algo
- code
short_text: >-
  The closing equities of several *accounts* added up, beside `total_initial_balance`: a total no
  single account held.
---

On a run with one account it equals that account's `final_equity`. The results ledger carries it per
run and currency, so a sweep can rank by its combinations' end equity.
