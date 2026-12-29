---
id: fees-charged
article_kind: term
title: fees charged · total fees
qualifier: '`fees_charged`, `total_fees`'
audience:
- algo
- code
- consumer
short_text: >-
  What a run paid in fees, counted two ways: on the trades it closed, or on everything it was
  charged for, open positions included.
served_document: portfolio
served_heading: 'Two fee totals, and they answer different questions'
---

*Total fees* are the fees of the trades it CLOSED — the population every trade row, booking period
and trade analytic sums. *Fees charged* are everything the run charged, entry and exit fees and swap
on every position, open ones included. They differ by the fees of what is still open.
